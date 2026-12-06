import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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

  it("renders live consoleStore orders and slab metrics inside Sales Analytics", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            db: "connected",
            whatsapp_mode: "SANDBOX",
            max_auto_discount_pct: 5.0,
            app_env: "development",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/api/v1/auth/session")) {
        return new Response(
          JSON.stringify({
            session_id: "SES-LIVE-1",
            role: "SHOP_OWNER",
            mode: "SHOWROOM",
            expires_at: "2026-12-06T12:00:00Z",
            owner_verified: true,
            session_token: "signed.token",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/v1/inventory")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                slab_id: "SLB-101",
                marble_type: "Makrana Albeta",
                height_inches: 36,
                width_inches: 24,
                depth_inches: 14,
                rate_per_sqft: 6200,
                status: "RESERVED",
              },
              {
                slab_id: "SLB-102",
                marble_type: "Vietnam White",
                height_inches: 30,
                width_inches: 20,
                depth_inches: 12,
                rate_per_sqft: 4800,
                status: "AVAILABLE",
              },
            ],
            total: 2,
            limit: 200,
            offset: 0,
            has_more: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/v1/orders") && !url.includes("/logs")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                order_id: "ORD-LIVE-1",
                slab_id: "SLB-101",
                customer_name: "Meera Patel",
                customer_phone: "+919829011223",
                deity_name: "Radha-Krishna",
                size_inches: 24,
                marble_type: "Makrana Albeta",
                quoted_amount: 145000,
                discount_pct: 4.0,
                approval_status: "AUTO_APPROVED",
                current_stage: "FINE_DETAILING",
                assigned_karigar: "Ramesh Shilpkar",
                receipt_status: "MOCK_SENT",
                updated_at: "2026-12-06T04:00:00Z",
              },
            ],
            total: 1,
            limit: 200,
            offset: 0,
            has_more: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ items: [], total: 0, limit: 200, offset: 0, has_more: false }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<App />);
    await screen.findByText("Session Active");

    fireEvent.click(screen.getByRole("tab", { name: "Sales Analytics" }));

    expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByText("Slabs allocated")).toBeInTheDocument();
    expect(screen.getByText("Approval rate")).toBeInTheDocument();
    expect(screen.getByText("Marble order mix")).toBeInTheDocument();
    expect(screen.getByText("Unit-Economics ROI & 85 dB Grinder Proof")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Monthly orders volume"), { target: { value: "40" } });
    expect(screen.getByText("40 commissions")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Open orders/i }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Orders" })).toBeInTheDocument();
      expect(screen.getByText("ORD-LIVE-1")).toBeInTheDocument();
      expect(screen.getByText("Meera Patel")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("ORD-LIVE-1"));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Open Stage Audit" })).toBeInTheDocument();
    });
  });
});
