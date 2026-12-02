import { render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import App from "./App";
import { StatusBadge } from "./components/StatusBadge";
import { setSessionToken } from "./services/apiClient";
import { formatInr } from "./utils/formatters";

describe("Phase 1 & Auth Foundation", () => {
  afterEach(() => {
    setSessionToken(null);
    vi.restoreAllMocks();
  });

  it("formats INR values using Indian numbering system", () => {
    expect(formatInr(145000)).toBe("₹1,45,000");
  });

  it("renders StatusBadge with explicit label", () => {
    render(<StatusBadge label="SANDBOX" tone="warning" />);
    expect(screen.getByText("SANDBOX")).toBeInTheDocument();
  });

  it("renders console shell, initializes session, and displays active status", async () => {
    vi.spyOn(globalThis, "fetch")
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
            session_id: "SES-TEST-1",
            role: "SALESPERSON",
            mode: "SHOWROOM",
            expires_at: "2026-12-03T05:00:00Z",
            owner_verified: false,
            session_token: "signed.token",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    render(<App />);
    expect(screen.getByText("ShilpVani")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Session Active")).toBeInTheDocument();
      expect(screen.getByText("SANDBOX")).toBeInTheDocument();
      expect(screen.getByLabelText("Operational Role")).toHaveValue("SALESPERSON");
    });
  });
});
