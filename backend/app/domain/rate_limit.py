"""Configurable sliding-window and exponential-backoff rate limiters."""

import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from backend.app.domain.models import DomainError


@dataclass(frozen=True)
class RateLimitStatus:
    """Snapshot of remaining quota and reset timing for HTTP X-RateLimit headers."""

    limit: int
    remaining: int
    reset_seconds: int

    def to_headers(self) -> dict[str, str]:
        """Serialize standard X-RateLimit headers."""
        return {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(self.remaining),
            "X-RateLimit-Reset": str(self.reset_seconds),
        }


def merge_rate_limit_statuses(statuses: list[RateLimitStatus]) -> RateLimitStatus:
    """Return the strictest remaining quota across multiple enforced rate limiters."""
    if not statuses:
        return RateLimitStatus(limit=0, remaining=0, reset_seconds=0)
    tightest = min(statuses, key=lambda item: (item.remaining, item.limit))
    max_reset = max(item.reset_seconds for item in statuses)
    return RateLimitStatus(
        limit=tightest.limit,
        remaining=tightest.remaining,
        reset_seconds=max_reset,
    )


def _prune_window(events: deque[float], *, cutoff: float) -> None:
    while events and events[0] <= cutoff:
        events.popleft()


class SlidingWindowRateLimiter:
    """Bounded in-memory sliding-window rate limiter for single-container MVP enforcement."""

    def __init__(
        self,
        *,
        max_events: int,
        window_seconds: int,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_events < 1:
            raise ValueError("max_events must be >= 1.")
        if window_seconds < 1:
            raise ValueError("window_seconds must be >= 1.")
        self._max_events = max_events
        self._window_seconds = window_seconds
        self._max_keys = max(1, max_keys)
        self._clock = clock
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    @property
    def max_events(self) -> int:
        return self._max_events

    @property
    def window_seconds(self) -> int:
        return self._window_seconds

    def _evict_if_full(self, now: float) -> None:
        if len(self._buckets) < self._max_keys:
            return
        cutoff = now - self._window_seconds
        stale_keys = [
            key
            for key, bucket in self._buckets.items()
            if (not bucket or bucket[-1] <= cutoff)
        ]
        for key in stale_keys:
            self._buckets.pop(key, None)
        while len(self._buckets) >= self._max_keys:
            self._buckets.popitem(last=False)

    def _get_pruned_bucket(self, key: str, now: float, *, create: bool) -> deque[float] | None:
        bucket = self._buckets.get(key)
        if bucket is None:
            if not create:
                return None
            self._evict_if_full(now)
            bucket = deque()
            self._buckets[key] = bucket
        else:
            self._buckets.move_to_end(key)
            _prune_window(bucket, cutoff=now - self._window_seconds)
        return bucket

    def _status_for(self, bucket: deque[float] | None, now: float) -> RateLimitStatus:
        count = len(bucket) if bucket else 0
        remaining = max(0, self._max_events - count)
        if bucket:
            reset_seconds = max(1, math.ceil(self._window_seconds - (now - bucket[0])))
        else:
            reset_seconds = self._window_seconds
        return RateLimitStatus(
            limit=self._max_events,
            remaining=remaining,
            reset_seconds=reset_seconds,
        )

    def check_allowed(
        self,
        key: str,
        *,
        error_code: str,
        message: str,
    ) -> RateLimitStatus:
        """Raise 429 DomainError with Retry-After if key reached max_events in window."""
        now = self._clock()
        bucket = self._get_pruned_bucket(key, now, create=False)
        if bucket is not None and len(bucket) >= self._max_events:
            retry_after = max(1, math.ceil(self._window_seconds - (now - bucket[0])))
            raise DomainError(
                status_code=429,
                error_code=error_code,
                message=message,
                retryable=True,
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(self._max_events),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(retry_after),
                },
            )
        return self._status_for(bucket, now)

    def record(self, key: str) -> RateLimitStatus:
        """Record an event timestamp for key and return updated quota status."""
        now = self._clock()
        bucket = self._get_pruned_bucket(key, now, create=True)
        assert bucket is not None
        bucket.append(now)
        return self._status_for(bucket, now)

    def consume(self, key: str, *, error_code: str, message: str) -> RateLimitStatus:
        """Enforce rate limit and record one unit atomically if allowed."""
        self.check_allowed(key, error_code=error_code, message=message)
        return self.record(key)

    def reset(self, key: str) -> None:
        """Clear recorded events for key."""
        self._buckets.pop(key, None)


@dataclass
class _BackoffState:
    events: deque[float] = field(default_factory=deque)
    blocked_until: float = 0.0
    violations: int = 0
    last_violation_at: float = 0.0
    last_cooldown_seconds: float = 0.0
    last_seen: float = 0.0


class ExponentialBackoffRateLimiter:
    """Rate limiter enforcing temporary exponential backoff cooldowns instead of hard lockouts."""

    def __init__(
        self,
        *,
        max_events: int,
        window_seconds: int,
        backoff_base_seconds: float,
        backoff_multiplier: float = 2.0,
        backoff_max_seconds: float = 900.0,
        post_backoff_allowance: Literal["single", "full_window"] = "full_window",
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_events < 1:
            raise ValueError("max_events must be >= 1.")
        if window_seconds < 1:
            raise ValueError("window_seconds must be >= 1.")
        if backoff_base_seconds <= 0:
            raise ValueError("backoff_base_seconds must be > 0.")
        if backoff_multiplier < 1.0:
            raise ValueError("backoff_multiplier must be >= 1.0.")
        if backoff_max_seconds < backoff_base_seconds:
            raise ValueError("backoff_max_seconds must be >= backoff_base_seconds.")

        self._max_events = max_events
        self._window_seconds = window_seconds
        self._backoff_base_seconds = float(backoff_base_seconds)
        self._backoff_multiplier = float(backoff_multiplier)
        self._backoff_max_seconds = float(backoff_max_seconds)
        self._post_backoff_allowance = post_backoff_allowance
        self._max_keys = max(1, max_keys)
        self._clock = clock
        self._states: OrderedDict[str, _BackoffState] = OrderedDict()

    @property
    def max_events(self) -> int:
        return self._max_events

    @property
    def window_seconds(self) -> int:
        return self._window_seconds

    def _evict_if_full(self, now: float) -> None:
        if len(self._states) < self._max_keys:
            return
        # Prioritize evicting inactive unblocked entries so spoofed key floods cannot clear blocks.
        cutoff = now - self._window_seconds
        stale = [
            key
            for key, st in self._states.items()
            if st.blocked_until <= now
            and st.violations == 0
            and (not st.events or st.events[-1] <= cutoff)
        ]
        for key in stale:
            self._states.pop(key, None)
        if len(self._states) >= self._max_keys:
            unblocked = [key for key, st in self._states.items() if st.blocked_until <= now]
            for key in unblocked[: max(1, len(self._states) - self._max_keys + 1)]:
                self._states.pop(key, None)
        while len(self._states) >= self._max_keys:
            self._states.popitem(last=False)

    def _normalize_state(self, state: _BackoffState, now: float) -> None:
        if state.blocked_until > 0.0 and now >= state.blocked_until:
            state.blocked_until = 0.0
            if self._post_backoff_allowance == "full_window":
                state.events.clear()
            else:
                keep = max(0, self._max_events - 1)
                while len(state.events) > keep:
                    state.events.popleft()

        _prune_window(state.events, cutoff=now - self._window_seconds)

        if state.violations > 0 and state.blocked_until == 0.0:
            decay_after = (
                state.last_cooldown_seconds
                + max(float(self._window_seconds), self._backoff_base_seconds) * 2.0
            )
            if (now - state.last_violation_at) >= decay_after:
                state.violations = 0
                state.last_cooldown_seconds = 0.0

    def _get_state(self, key: str, now: float, *, create: bool) -> _BackoffState | None:
        state = self._states.get(key)
        if state is None:
            if not create:
                return None
            self._evict_if_full(now)
            state = _BackoffState(last_seen=now)
            self._states[key] = state
        else:
            self._states.move_to_end(key)
            state.last_seen = now
            self._normalize_state(state, now)
        return state

    def _status_for(self, state: _BackoffState | None, now: float) -> RateLimitStatus:
        count = len(state.events) if state else 0
        remaining = max(0, self._max_events - count)
        if state and state.events:
            reset_seconds = max(1, math.ceil(self._window_seconds - (now - state.events[0])))
        else:
            reset_seconds = self._window_seconds
        return RateLimitStatus(
            limit=self._max_events,
            remaining=remaining,
            reset_seconds=reset_seconds,
        )

    def _raise_rate_limited(self, *, retry_after: int, message: str, error_code: str) -> None:
        raise DomainError(
            status_code=429,
            error_code=error_code,
            message=message,
            retryable=True,
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(self._max_events),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(retry_after),
            },
        )

    def check_allowed(
        self,
        key: str,
        *,
        error_code: str,
        message: str,
    ) -> RateLimitStatus:
        """Check active backoff and threshold; escalate cooldown if exceeded."""
        now = self._clock()
        state = self._get_state(key, now, create=False)
        if state is None:
            return self._status_for(None, now)

        if state.blocked_until > now:
            retry_after = max(1, math.ceil(state.blocked_until - now))
            self._raise_rate_limited(
                retry_after=retry_after,
                error_code=error_code,
                message=message,
            )

        if len(state.events) >= self._max_events:
            state.violations += 1
            cooldown = min(
                self._backoff_max_seconds,
                self._backoff_base_seconds * (self._backoff_multiplier ** (state.violations - 1)),
            )
            state.blocked_until = now + cooldown
            state.last_violation_at = now
            state.last_cooldown_seconds = cooldown
            retry_after = max(1, math.ceil(cooldown))
            self._raise_rate_limited(
                retry_after=retry_after,
                error_code=error_code,
                message=message,
            )

        return self._status_for(state, now)

    def record(self, key: str) -> RateLimitStatus:
        """Record an event timestamp for key and return updated quota status."""
        now = self._clock()
        state = self._get_state(key, now, create=True)
        assert state is not None
        state.events.append(now)
        return self._status_for(state, now)

    def consume(self, key: str, *, error_code: str, message: str) -> RateLimitStatus:
        """Enforce backoff limit and record one event atomically when allowed."""
        self.check_allowed(key, error_code=error_code, message=message)
        return self.record(key)

    def reset(self, key: str) -> None:
        """Reset recorded events and escalation history for key (e.g., on successful auth)."""
        self._states.pop(key, None)


def enforce_dual_backoff_limits(
    *,
    ip_limiter: ExponentialBackoffRateLimiter,
    ip_key: str,
    account_limiter: ExponentialBackoffRateLimiter,
    account_key: str,
    error_code: str,
    message: str,
    record_events: bool = True,
) -> RateLimitStatus:
    """Check both per-IP and per-account backoff limiters before recording either."""
    errors: list[DomainError] = []
    ip_status: RateLimitStatus | None = None
    acct_status: RateLimitStatus | None = None

    try:
        ip_status = ip_limiter.check_allowed(ip_key, error_code=error_code, message=message)
    except DomainError as exc:
        errors.append(exc)

    try:
        acct_status = account_limiter.check_allowed(
            account_key, error_code=error_code, message=message
        )
    except DomainError as exc:
        errors.append(exc)

    if errors:
        raise max(errors, key=lambda err: int(err.headers.get("Retry-After", "0")))

    assert ip_status is not None and acct_status is not None
    if not record_events:
        return merge_rate_limit_statuses([ip_status, acct_status])
    ip_after = ip_limiter.record(ip_key)
    acct_after = account_limiter.record(account_key)
    return merge_rate_limit_statuses([ip_after, acct_after])
