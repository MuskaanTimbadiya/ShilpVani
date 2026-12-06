import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CookieConsentBanner } from "./components/CookieConsentBanner";
import { LegalComplianceModal } from "./components/LegalComplianceModal";

describe("Compliance & Privacy UI", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders equal-prominence cookie choices without dark patterns", () => {
    const onDecide = vi.fn();
    const onOpenPolicy = vi.fn();

    render(
      <CookieConsentBanner decision="unset" onDecide={onDecide} onOpenPolicy={onOpenPolicy} />
    );

    const declineBtn = screen.getByRole("button", { name: "Decline Non-Essential" });
    const acceptBtn = screen.getByRole("button", { name: "Accept Preferences" });
    expect(declineBtn).toBeInTheDocument();
    expect(acceptBtn).toBeInTheDocument();

    fireEvent.click(declineBtn);
    expect(onDecide).toHaveBeenCalledWith("essential");

    fireEvent.click(screen.getByRole("button", { name: "Cookie Policy" }));
    expect(onOpenPolicy).toHaveBeenCalledTimes(1);
  });

  it("supports keyboard tab navigation, Escape dismissal, and validated DPDP deletion requests", async () => {
    const onClose = vi.fn();
    const fetchMock = vi.fn(async () => ({
      ok: true,
      json: async () => ({
        request_id: "DEL-1A2B3C4D",
        status: "RECEIVED",
        sla_days: 15,
        recorded_at: "2026-12-06T07:00:00Z",
        message: "Deletion request logged cleanly.",
      }),
    }));
    vi.stubGlobal("fetch", fetchMock);

    render(
      <LegalComplianceModal
        isOpen
        initialTab="privacy"
        onClose={onClose}
        onOpenCookiePreferences={() => undefined}
        onClearLocalPreferences={() => undefined}
      />
    );

    expect(screen.getByRole("dialog", { name: /Legal & Privacy Center/i })).toBeInTheDocument();
    expect(screen.getByText(/Strict Data Minimization/i)).toBeInTheDocument();

    const privacyTab = screen.getByRole("tab", { name: "Privacy Policy" });
    privacyTab.focus();
    fireEvent.keyDown(privacyTab, { key: "End" });
    expect(screen.getByRole("tab", { name: "Delete Data" })).toHaveAttribute(
      "aria-selected",
      "true"
    );

    // Ensure deletion consent starts unchecked and submission fails safely without consent
    const consentBox = screen.getByRole("checkbox");
    expect(consentBox).not.toBeChecked();

    fireEvent.change(screen.getByLabelText(/Full Name/i), {
      target: { value: "Ananya Agarwal" },
    });
    fireEvent.change(screen.getByLabelText(/WhatsApp \(\+91\.\.\.\) or Email/i), {
      target: { value: "+919829044556" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Deletion Request" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Please tick the explicit confirmation checkbox before submitting."
    );
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(consentBox);
    fireEvent.click(screen.getByRole("button", { name: "Submit Deletion Request" }));

    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent("DEL-1A2B3C4D");
    });

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
