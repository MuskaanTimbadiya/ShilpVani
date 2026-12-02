import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import App from "./App";
import { setSessionToken } from "./services/apiClient";

describe("Frontend QA States & Role Controls", () => {
  afterEach(() => {
    setSessionToken(null);
    vi.restoreAllMocks();
  });

  it("shows a loading/connecting state rather than 'Session Ended' while initial auth is in flight", () => {
    // Keep promises pending to inspect true loading state UI.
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
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            status: "ok",
            db: "connected",
            whatsapp_mode: "SANDBOX",
            max_auto_discount_pct: 5.0,
            app_env: "development",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            session_id: "SES-1",
            role: "SALESPERSON",
            mode: "SHOWROOM",
            expires_at: "2026-12-03T05:00:00Z",
            owner_verified: false,
            session_token: "tok-1",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            session_id: "SES-1",
            role: "SHOP_OWNER",
            mode: "SHOWROOM",
            expires_at: "2026-12-03T05:00:00Z",
            owner_verified: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "logged_out" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            session_id: "SES-2",
            role: "SALESPERSON",
            mode: "SHOWROOM",
            expires_at: "2026-12-03T06:00:00Z",
            owner_verified: false,
            session_token: "tok-2",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    render(<App />);
    const roleSelect = await screen.findByLabelText("Operational Role");
    fireEvent.change(roleSelect, { target: { value: "SHOP_OWNER" } });

    await waitFor(() => {
      expect(screen.getByText(/Active role: Shop Owner/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "End Session" }));
    await waitFor(() => {
      expect(screen.getByText("Session Ended")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Start Session" }));
    await waitFor(() => {
      expect(screen.getByText("Session Active")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledTimes(5);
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
