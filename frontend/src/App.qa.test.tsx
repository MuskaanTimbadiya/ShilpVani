import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import App from "./App";
import { setSessionToken } from "./services/apiClient";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Frontend QA States & Role Controls", () => {
  afterEach(() => {
    setSessionToken(null);
    vi.restoreAllMocks();
  });

  it("shows a loading/connecting state rather than 'Session Ended' while initial auth is in flight", () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise(() => {}));

    render(<App />);
    expect(screen.queryByText("Session Ended")).not.toBeInTheDocument();
    expect(screen.getByText("Connecting...")).toBeInTheDocument();
  });

  it("renders error banner state cleanly when backend is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network offline"));

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Auth / API Issue")).toBeInTheDocument();
      expect(screen.getByText(/Network offline/i)).toBeInTheDocument();
    });
  });

  it("supports server-synced role switching, logout, and restarting a session", async () => {
    let sessionCount = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/health")) {
        return jsonResponse({
          status: "ok",
          db: "connected",
          whatsapp_mode: "SANDBOX",
          max_auto_discount_pct: 5.0,
          app_env: "development",
        });
      }
      if (url.endsWith("/api/v1/auth/session")) {
        sessionCount += 1;
        return jsonResponse({
          session_id: `SES-${sessionCount}`,
          role: "SALESPERSON",
          mode: "SHOWROOM",
          expires_at: "2026-12-03T05:00:00Z",
          owner_verified: false,
          session_token: `tok-${sessionCount}`,
        });
      }
      if (url.endsWith("/api/v1/auth/role")) {
        return jsonResponse({
          session_id: "SES-1",
          role: "SHOP_OWNER",
          mode: "SHOWROOM",
          expires_at: "2026-12-03T05:00:00Z",
          owner_verified: false,
        });
      }
      if (url.endsWith("/api/v1/auth/logout")) {
        return jsonResponse({ status: "logged_out" });
      }
      if (url.includes("/api/v1/inventory") || url.includes("/api/v1/orders")) {
        return jsonResponse({ items: [], total: 0, limit: 200, offset: 0, has_more: false });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    const roleSelect = await screen.findByLabelText("Operational Role");
    fireEvent.change(roleSelect, { target: { value: "SHOP_OWNER" } });

    await waitFor(() => {
      expect(screen.getByLabelText("Operational Role")).toHaveValue("SHOP_OWNER");
    });

    fireEvent.click(screen.getByRole("button", { name: "End Session" }));
    await waitFor(() => {
      expect(screen.getByText("Session Ended")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Start Session" }));
    await waitFor(() => {
      expect(screen.getByText("Session Active")).toBeInTheDocument();
    });
  });

  it("maintains responsive 2-column desktop split and mobile scroll classes on main console", () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise(() => {}));
    const { container } = render(<App />);
    const mainEl = container.querySelector("main");
    expect(mainEl?.className).toContain("grid-cols-1");
    expect(mainEl?.className).toContain("overflow-y-auto");
    expect(mainEl?.className).toContain("lg:grid-cols-[minmax(380px,40%)_1fr]");
    expect(mainEl?.className).toContain("lg:overflow-hidden");
  });
});
