"""Unit and integration tests for tiered, configurable rate limiting and backoff."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.domain.models import DomainError, UserRole
from backend.app.domain.policy import PolicyService, hash_owner_pin
from backend.app.domain.rate_limit import ExponentialBackoffRateLimiter
from backend.app.main import create_app


class _FakeClock:
    def __init__(self, initial: float = 1_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_tiered_rate_limit_defaults_and_config_validation() -> None:
    """Verify strictness ordering of default tiers and validation of backoff bounds."""
    defaults = Settings()
    assert defaults.auth_rate_limit_account_max_requests < defaults.auth_rate_limit_ip_max_requests
    assert defaults.auth_rate_limit_ip_max_requests < defaults.public_rate_limit_max_requests
    assert defaults.public_rate_limit_max_requests < defaults.user_action_rate_limit_max_requests
    assert (
        defaults.user_action_rate_limit_max_requests <= defaults.user_read_rate_limit_max_requests
    )

    with pytest.raises(ValueError, match="AUTH_BACKOFF_MAX_SECONDS"):
        Settings(auth_backoff_base_seconds=60, auth_backoff_max_seconds=30)

    with pytest.raises(ValueError, match="PIN_BACKOFF_MAX_SECONDS"):
        Settings(pin_backoff_base_seconds=60, pin_backoff_max_seconds=10)


def test_exponential_backoff_recovers_without_hard_lockout() -> None:
    """Verify backoff doubles up to max cap, never locks permanently, and decays cleanly."""
    clock = _FakeClock()
    limiter = ExponentialBackoffRateLimiter(
        max_events=2,
        window_seconds=60,
        backoff_base_seconds=5,
        backoff_multiplier=2.0,
        backoff_max_seconds=12,
        post_backoff_allowance="full_window",
        clock=clock,
    )

    # First two events succeed.
    assert limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait").remaining == 1
    assert limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait").remaining == 0

    # Violation 1 -> 5s cooldown.
    with pytest.raises(DomainError) as exc1:
        limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    assert exc1.value.status_code == 429
    assert exc1.value.headers["Retry-After"] == "5"

    # Retrying mid-cooldown stays blocked without escalating violation counter.
    clock.advance(2.0)
    with pytest.raises(DomainError) as mid:
        limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    assert mid.value.headers["Retry-After"] == "3"

    # Advancing past cooldown restores access (not a permanent hard lockout).
    clock.advance(3.5)
    assert limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait").remaining == 1
    assert limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait").remaining == 0

    # Violation 2 -> doubles to 10s.
    with pytest.raises(DomainError) as exc2:
        limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    assert exc2.value.headers["Retry-After"] == "10"

    clock.advance(10.1)
    limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")

    # Violation 3 -> capped at 12s (instead of 20s).
    with pytest.raises(DomainError) as exc3:
        limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    assert exc3.value.headers["Retry-After"] == "12"

    # Clean idle period decays escalation back down to violation #1 (5s base).
    clock.advance(200.0)
    limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    with pytest.raises(DomainError) as exc_reset:
        limiter.consume("ip:1", error_code="AUTH_RATE_LIMITED", message="wait")
    assert exc_reset.value.headers["Retry-After"] == "5"


def test_pin_exponential_backoff_and_recovery_on_success() -> None:
    """Verify Owner PIN uses configurable exponential backoff and resets on valid PIN."""
    clock = _FakeClock()
    pin_limiter = ExponentialBackoffRateLimiter(
        max_events=2,
        window_seconds=300,
        backoff_base_seconds=4,
        backoff_multiplier=2.0,
        backoff_max_seconds=16,
        post_backoff_allowance="single",
        clock=clock,
    )
    policy = PolicyService(
        max_auto_discount_pct=5.0,
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        pin_limiter=pin_limiter,
    )

    for _ in range(2):
        with pytest.raises(DomainError) as bad:
            policy.authorize_pin_approval(
                role=UserRole.SHOP_OWNER,
                pin="0000",
                rate_key="pin:ip:1",
                account_key="pin:acct:SHOP_OWNER",
            )
        assert bad.value.error_code == "INVALID_OWNER_PIN"

    # 3rd call hits cooldown = 4s.
    with pytest.raises(DomainError) as lock1:
        policy.authorize_pin_approval(
            role=UserRole.SHOP_OWNER,
            pin="4829",
            rate_key="pin:ip:1",
            account_key="pin:acct:SHOP_OWNER",
        )
    assert lock1.value.status_code == 429
    assert lock1.value.headers["Retry-After"] == "4"

    # After waiting 4s, wrong PIN fails (1 retry allowed), next attempt gets 8s cooldown.
    clock.advance(4.1)
    with pytest.raises(DomainError) as retry_bad:
        policy.authorize_pin_approval(
            role=UserRole.SHOP_OWNER,
            pin="1111",
            rate_key="pin:ip:1",
            account_key="pin:acct:SHOP_OWNER",
        )
    assert retry_bad.value.error_code == "INVALID_OWNER_PIN"

    with pytest.raises(DomainError) as lock2:
        policy.authorize_pin_approval(
            role=UserRole.SHOP_OWNER,
            pin="4829",
            rate_key="pin:ip:1",
            account_key="pin:acct:SHOP_OWNER",
        )
    assert lock2.value.status_code == 429
    assert lock2.value.headers["Retry-After"] == "8"

    # After 8s cooldown, correct PIN succeeds and resets all backoff state.
    clock.advance(8.1)
    policy.authorize_pin_approval(
        role=UserRole.SHOP_OWNER,
        pin="4829",
        rate_key="pin:ip:1",
        account_key="pin:acct:SHOP_OWNER",
    )


def test_auth_per_account_and_per_ip_rate_limits_on_http_routes(tmp_path: Path) -> None:
    """Verify auth endpoints combine per-account and per-IP exponential backoff limits."""
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'auth_rl.db'}",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        auth_rate_limit_account_max_requests=2,
        auth_rate_limit_ip_max_requests=3,
        auth_rate_limit_window_seconds=60,
        auth_backoff_base_seconds=12,
        pin_rate_limit_max_attempts=2,
        pin_backoff_base_seconds=20,
    )
    with TestClient(create_app(settings)) as client:
        # 2 requests for SALESPERSON succeed (hits per-account limit = 2).
        for _ in range(2):
            resp = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"})
            assert resp.status_code == 200
            assert "X-RateLimit-Remaining" in resp.headers

        # 3rd SALESPERSON request triggers per-account backoff (12s), even though IP < 3?
        # Note IP now recorded 3rd request, while SALESPERSON account rejects with 429.
        r_acct = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"})
        assert r_acct.status_code == 429
        assert r_acct.json()["error_code"] == "AUTH_RATE_LIMITED"
        assert int(r_acct.headers["Retry-After"]) >= 1

        # 4th request to a different role now hits per-IP limit (3) and triggers IP backoff.
        r_ip = client.post("/api/v1/auth/session", json={"role": "SUPERVISOR"})
        assert r_ip.status_code == 429
        assert r_ip.json()["error_code"] == "AUTH_RATE_LIMITED"
        assert int(r_ip.headers["Retry-After"]) >= 1


def test_cross_session_owner_pin_brute_force_blocked_by_shared_account_and_ip(
    tmp_path: Path,
) -> None:
    """Verify rotating session_id does not reset Owner PIN exponential backoff."""
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'pin_cross.db'}",
        owner_pin_hash=hash_owner_pin("4829", iterations=15_000),
        auth_rate_limit_ip_max_requests=20,
        auth_rate_limit_account_max_requests=20,
        pin_rate_limit_max_attempts=2,
        pin_backoff_base_seconds=25,
    )
    with TestClient(create_app(settings)) as client:
        for _ in range(2):
            r_bad = client.post(
                "/api/v1/auth/session",
                json={"role": "SHOP_OWNER", "pin": "9999"},
            )
            assert r_bad.status_code == 403
            assert r_bad.json()["error_code"] == "INVALID_OWNER_PIN"

        # New session switching into SHOP_OWNER with another PIN hits PIN backoff immediately.
        s2 = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).json()
        r_locked = client.post(
            "/api/v1/auth/role",
            headers={"Authorization": f"Bearer {s2['session_token']}"},
            json={"role": "SHOP_OWNER", "pin": "4829"},
        )
        assert r_locked.status_code == 429
        assert r_locked.json()["error_code"] == "PIN_LOCKED"
        assert int(r_locked.headers["Retry-After"]) >= 1


def test_tiered_public_vs_authenticated_action_and_read_limits(tmp_path: Path) -> None:
    """Verify public endpoints are moderate while authenticated user reads/actions are looser."""
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'tiers.db'}",
        auth_rate_limit_ip_max_requests=1,
        auth_rate_limit_account_max_requests=1,
        public_rate_limit_max_requests=2,
        public_rate_limit_window_seconds=60,
        user_action_rate_limit_max_requests=4,
        user_action_rate_limit_window_seconds=60,
        user_read_rate_limit_max_requests=6,
        user_read_rate_limit_window_seconds=60,
    )
    with TestClient(create_app(settings)) as client:
        # 1. Authenticate once (auth limit = 1), 2nd auth attempt rate limited.
        s1 = client.post("/api/v1/auth/session", json={"role": "SALESPERSON"})
        assert s1.status_code == 200
        headers = {"Authorization": f"Bearer {s1.json()['session_token']}"}
        assert client.post("/api/v1/auth/session", json={"role": "SALESPERSON"}).status_code == 429

        # 2. Public endpoints (/health + webhook share public pool = 2).
        h1 = client.get("/api/v1/health")
        assert h1.status_code == 200
        assert h1.headers["X-RateLimit-Limit"] == "2"
        assert h1.headers["X-RateLimit-Remaining"] == "1"

        w1 = client.post("/api/v1/webhooks/twilio/status", data={"MessageStatus": "delivered"})
        assert w1.status_code == 403  # Disabled webhook still consumed 1 public slot
        assert client.get("/api/v1/health").status_code == 429

        # 3. Authenticated user actions allow 4 requests (looser than public 2 & auth 1).
        for idx in range(4):
            r_act = client.patch(
                "/api/v1/orders/ORD-2026-101/customer",
                headers=headers,
                json={"customer_name": f"Meera {idx}", "customer_phone": "+919829011111"},
            )
            assert r_act.status_code == 200
        r_act_over = client.patch(
            "/api/v1/orders/ORD-2026-101/customer",
            headers=headers,
            json={"customer_name": "Meera Extra", "customer_phone": "+919829011111"},
        )
        assert r_act_over.status_code == 429
        assert r_act_over.json()["error_code"] == "RATE_LIMITED"

        # 4. Authenticated reads allow 6 requests (looser than actions 4).
        for _ in range(6):
            assert client.get("/api/v1/inventory", headers=headers).status_code == 200
        r_read_over = client.get("/api/v1/orders", headers=headers)
        assert r_read_over.status_code == 429
        assert r_read_over.json()["error_code"] == "RATE_LIMITED"


def test_proxy_header_isolation_and_bounded_key_eviction(tmp_path: Path) -> None:
    """Verify spoofed X-Forwarded-For cannot bypass IP limits and active blocks resist eviction."""
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'xff.db'}",
        public_rate_limit_max_requests=1,
        rate_limit_trust_proxy_headers=False,
    )
    with TestClient(create_app(settings)) as client:
        r1 = client.get("/api/v1/health", headers={"X-Forwarded-For": "203.0.113.10"})
        assert r1.status_code == 200
        # Different spoofed X-Forwarded-For still shares real peer IP bucket when disabled.
        r2 = client.get("/api/v1/health", headers={"X-Forwarded-For": "203.0.113.99"})
        assert r2.status_code == 429

    # Bounded key storage keeps active blocked IP locked while evicting stale keys.
    clock = _FakeClock()
    limiter = ExponentialBackoffRateLimiter(
        max_events=1,
        window_seconds=60,
        backoff_base_seconds=30,
        backoff_max_seconds=60,
        max_keys=3,
        clock=clock,
    )
    limiter.consume("attacker", error_code="AUTH_RATE_LIMITED", message="wait")
    with pytest.raises(DomainError):
        limiter.consume("attacker", error_code="AUTH_RATE_LIMITED", message="wait")
    for idx in range(5):
        limiter.consume(f"noise-{idx}", error_code="AUTH_RATE_LIMITED", message="wait")

    with pytest.raises(DomainError) as still_blocked:
        limiter.consume("attacker", error_code="AUTH_RATE_LIMITED", message="wait")
    assert still_blocked.value.status_code == 429
