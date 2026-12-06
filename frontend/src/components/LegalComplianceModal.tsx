import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Building2, CheckCircle2, Cookie, FileText, RotateCcw, ShieldCheck, Trash2, X } from "lucide-react";

import { ApiClientError, submitDataDeletionRequest } from "../services/apiClient";
import type { DataDeletionResponse } from "../types/contracts";

export type LegalTab = "privacy" | "terms" | "refunds" | "cookies" | "business" | "delete";

interface LegalComplianceModalProps {
  isOpen: boolean;
  initialTab?: LegalTab;
  onClose: () => void;
  onOpenCookiePreferences: () => void;
  onClearLocalPreferences: () => void;
}

const LEGAL_TABS: { id: LegalTab; label: string; icon: typeof ShieldCheck }[] = [
  { id: "privacy", label: "Privacy Policy", icon: ShieldCheck },
  { id: "terms", label: "Terms of Service", icon: FileText },
  { id: "refunds", label: "Refund Policy", icon: RotateCcw },
  { id: "cookies", label: "Cookie Policy", icon: Cookie },
  { id: "business", label: "Business & SDKs", icon: Building2 },
  { id: "delete", label: "Delete Data", icon: Trash2 },
];

export function LegalComplianceModal({
  isOpen,
  initialTab = "privacy",
  onClose,
  onOpenCookiePreferences,
  onClearLocalPreferences,
}: LegalComplianceModalProps) {
  const [activeTab, setActiveTab] = useState<LegalTab>(initialTab);
  const [requesterName, setRequesterName] = useState("");
  const [contact, setContact] = useState("");
  const [orderId, setOrderId] = useState("");
  const [reason, setReason] = useState("");
  const [consentChecked, setConsentChecked] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitResult, setSubmitResult] = useState<DataDeletionResponse | null>(null);
  const [prefsClearedNote, setPrefsClearedNote] = useState<string | null>(null);

  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    if (isOpen) {
      setActiveTab(initialTab);
    }
  }, [initialTab, isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    closeBtnRef.current?.focus();
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, currentIndex: number) => {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") {
      nextIndex = (currentIndex + 1) % LEGAL_TABS.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex = (currentIndex - 1 + LEGAL_TABS.length) % LEGAL_TABS.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = LEGAL_TABS.length - 1;
    }
    if (nextIndex !== null) {
      event.preventDefault();
      const targetTab = LEGAL_TABS[nextIndex];
      setActiveTab(targetTab.id);
      tabRefs.current[targetTab.id]?.focus();
    }
  };

  const handleDeletionSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    setSubmitResult(null);

    if (!requesterName.trim()) {
      setSubmitError("Please enter your full name so we can verify your request.");
      return;
    }
    if (!contact.trim()) {
      setSubmitError("Please provide your +91 WhatsApp number or email address.");
      return;
    }
    if (!consentChecked) {
      setSubmitError("Please tick the explicit confirmation checkbox before submitting.");
      return;
    }

    setIsSubmitting(true);
    try {
      const response = await submitDataDeletionRequest({
        requester_name: requesterName,
        contact,
        order_id: orderId || undefined,
        reason: reason || undefined,
        consent_confirmed: true,
      });
      setSubmitResult(response);
      setRequesterName("");
      setContact("");
      setOrderId("");
      setReason("");
      setConsentChecked(false);
    } catch (error) {
      if (error instanceof ApiClientError) {
        setSubmitError(error.message);
      } else {
        setSubmitError("Unable to reach the privacy request service. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--backdrop-scrim)] p-3 backdrop-blur-md sm:p-5"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="legal-modal-title"
        className="sv-glass-elevated flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden rounded-card border border-border-strong text-ink-primary shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-border-subtle px-5 py-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-muted">
              Trust, Compliance &amp; DPDP Act 2023
            </p>
            <h2 id="legal-modal-title" className="mt-0.5 text-lg font-bold tracking-tight text-ink-primary">
              Legal &amp; Privacy Center
            </h2>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            onClick={onClose}
            aria-label="Close Legal & Privacy Center"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border-subtle bg-[var(--surface-control)] text-ink-secondary transition-colors hover:border-border-strong hover:text-ink-primary"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div
          role="tablist"
          aria-label="Legal and compliance sections"
          className="flex flex-wrap gap-1.5 border-b border-border-subtle bg-[var(--surface-control)] px-5 py-2.5"
        >
          {LEGAL_TABS.map((tab, idx) => {
            const Icon = tab.icon;
            const selected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[tab.id] = el;
                }}
                type="button"
                role="tab"
                id={`legal-tab-${tab.id}`}
                aria-selected={selected}
                aria-controls={`legal-panel-${tab.id}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => setActiveTab(tab.id)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
                className={`inline-flex shrink-0 items-center gap-1.5 rounded-badge px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                  selected
                    ? "bg-corbel-pill text-corbel-onPill shadow-sm"
                    : "border border-border-subtle bg-surface-elevated text-ink-secondary hover:border-border-strong hover:text-ink-primary"
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                {tab.label}
              </button>
            );
          })}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4 text-[13.5px] leading-relaxed text-ink-secondary">
          {activeTab === "privacy" && (
            <section
              role="tabpanel"
              id="legal-panel-privacy"
              aria-labelledby="legal-tab-privacy"
              className="space-y-4"
            >
              <div>
                <h3 className="text-sm font-bold text-ink-primary">1. Data Fiduciary &amp; Scope</h3>
                <p className="mt-1">
                  This operational console is operated by{" "}
                  <strong className="text-ink-primary">ShilpVani Marble Artistry Pvt. Ltd.</strong> (Jaipur Flagship
                  Showroom &amp; Makrana Carving Workshop, Rajasthan, India) in accordance with India&apos;s{" "}
                  <strong className="text-ink-primary">Digital Personal Data Protection (DPDP) Act, 2023</strong>.
                </p>
              </div>
              <div>
                <h3 className="text-sm font-bold text-ink-primary">2. Strict Data Minimization</h3>
                <p className="mt-1">
                  We collect strictly the minimum operational data required to quote, carve, and dispatch marble moortis:
                </p>
                <ul className="mt-1.5 list-disc space-y-1 pl-5">
                  <li>
                    <strong className="text-ink-primary">Customer Name &amp; +91 Phone:</strong> Used solely for
                    itemized INR quotations, Makrana stone slab reservation, and opted-in WhatsApp GST receipt alerts.
                  </li>
                  <li>
                    <strong className="text-ink-primary">Live Voice Audio:</strong> Streamed strictly when an authorized
                    operator activates the microphone for quoting or karigar stage updates and never archived for
                    advertising.
                  </li>
                  <li>
                    <strong className="text-ink-primary">Zero Ad Profiling:</strong> We do not capture device
                    fingerprints, precise GPS telemetry, or sell or share personal data with ad brokers.
                  </li>
                </ul>
              </div>
              <div>
                <h3 className="text-sm font-bold text-ink-primary">3. Your DPDP Act Rights</h3>
                <p className="mt-1">
                  You may access, correct (via the Quote Contact Editor), withdraw consent, or request erasure anytime
                  via the <strong className="text-ink-primary">Delete Data</strong> tab or by writing to our Grievance
                  Officer at <span className="font-mono text-ink-primary">grievance@shilpvani.in</span>.
                </p>
              </div>
            </section>
          )}

          {activeTab === "terms" && (
            <section
              role="tabpanel"
              id="legal-panel-terms"
              aria-labelledby="legal-tab-terms"
              className="space-y-4"
            >
              <div>
                <h3 className="text-sm font-bold text-ink-primary">
                  1. Transparent INR Pricing &amp; Zero Hidden Fees
                </h3>
                <p className="mt-1">
                  Every quotation generated displays base artisanal stone &amp; carving value, permitted showroom
                  discount, and final INR amount with{" "}
                  <strong className="text-ink-primary">GST &amp; standard wooden crating included upfront</strong>. No
                  surprise convenience fees or hidden shipping markups are ever added.
                </p>
              </div>
              <div>
                <h3 className="text-sm font-bold text-ink-primary">2. Approval Governance &amp; Slab Allocation</h3>
                <p className="mt-1">
                  Discounts up to 5% qualify for automated showroom approval. Discounts exceeding 5% require Shop Owner
                  PIN verification before reserving natural Makrana Albeta, Dungri, or Vietnam White marble blocks.
                </p>
              </div>
              <div>
                <h3 className="text-sm font-bold text-ink-primary">3. Governing Law &amp; Jurisdiction</h3>
                <p className="mt-1">
                  All estimates, reservations, and dispatches are governed by Indian law under courts in{" "}
                  <strong className="text-ink-primary">Jaipur, Rajasthan</strong>.
                </p>
              </div>
            </section>
          )}

          {activeTab === "refunds" && (
            <section
              role="tabpanel"
              id="legal-panel-refunds"
              aria-labelledby="legal-tab-refunds"
              className="space-y-4"
            >
              <div>
                <h3 className="text-sm font-bold text-ink-primary">1. Pre-Cutting 100% Cancellation Refund</h3>
                <p className="mt-1">
                  Commissions cancelled within <strong className="text-ink-primary">48 hours of booking</strong> and
                  prior to the Makrana <strong className="text-ink-primary">Block Cutting</strong> stage qualify for a
                  full 100% INR refund to the original payment source within 5–7 working days.
                </p>
              </div>
              <div>
                <h3 className="text-sm font-bold text-ink-primary">2. In-Progress Sculpting Stage Policy</h3>
                <p className="mt-1">
                  Once carving begins (<strong className="text-ink-primary">Rough Carving</strong> through{" "}
                  <strong className="text-ink-primary">Polishing</strong>), refunds cover any unutilized balance after
                  itemized stone slab allocation and completed artisan stage work.
                </p>
              </div>
              <div>
                <h3 className="text-sm font-bold text-ink-primary">3. Transit &amp; Crating Protection</h3>
                <p className="mt-1">
                  Transit damage reported with unboxing photographs within{" "}
                  <strong className="text-ink-primary">48 hours of delivery</strong> qualifies for complimentary
                  artisan restoration or replacement dispatch.
                </p>
              </div>
            </section>
          )}

          {activeTab === "cookies" && (
            <section
              role="tabpanel"
              id="legal-panel-cookies"
              aria-labelledby="legal-tab-cookies"
              className="space-y-4"
            >
              <div>
                <h3 className="text-sm font-bold text-ink-primary">1. Essential &amp; Opt-In Preference Storage</h3>
                <p className="mt-1">
                  We use zero third-party advertising cookies, behavioral analytics trackers, or cross-site pixels.
                </p>
              </div>
              <div className="overflow-x-auto rounded-control border border-border-subtle">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="bg-[var(--surface-control)] text-ink-primary">
                    <tr>
                      <th className="px-3 py-2 font-semibold">Key / Cookie</th>
                      <th className="px-3 py-2 font-semibold">Category</th>
                      <th className="px-3 py-2 font-semibold">Purpose</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-subtle">
                    <tr>
                      <td className="px-3 py-2 font-mono text-ink-primary">shilpvani_session</td>
                      <td className="px-3 py-2 font-semibold text-ink-primary">Strictly Essential</td>
                      <td className="px-3 py-2">HTTP-only security cookie authenticating your active role session.</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 font-mono text-ink-primary">shilpvani_cookie_consent_v1</td>
                      <td className="px-3 py-2 font-semibold text-ink-primary">Strictly Essential</td>
                      <td className="px-3 py-2">Records your consent decision so no banner reappears unnecessarily.</td>
                    </tr>
                    <tr>
                      <td className="px-3 py-2 font-mono text-ink-primary">shilpvani_theme</td>
                      <td className="px-3 py-2">Preference (Opt-in)</td>
                      <td className="px-3 py-2">Remembers Light/Dark visual appearance when preference storage is accepted.</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => {
                    onOpenCookiePreferences();
                    onClose();
                  }}
                  className="rounded-badge border border-border-strong bg-[var(--surface-control)] px-3.5 py-1.5 text-xs font-semibold text-ink-primary hover:bg-[var(--surface-card-hover)]"
                >
                  Reopen Cookie Banner
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onClearLocalPreferences();
                    setPrefsClearedNote("Non-essential browser UI preferences cleared.");
                  }}
                  className="rounded-badge border border-border-subtle bg-surface-elevated px-3.5 py-1.5 text-xs font-semibold text-ink-primary hover:bg-[var(--surface-control)]"
                >
                  Clear Local Preferences
                </button>
              </div>
              {prefsClearedNote && (
                <p role="status" className="text-xs font-semibold text-status-success">
                  {prefsClearedNote}
                </p>
              )}
            </section>
          )}

          {activeTab === "business" && (
            <section
              role="tabpanel"
              id="legal-panel-business"
              aria-labelledby="legal-tab-business"
              className="space-y-4"
            >
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-control border border-border-subtle bg-[var(--surface-control)] p-3.5">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                    Registered Business &amp; Locations
                  </h3>
                  <p className="mt-1.5 text-xs font-semibold text-ink-primary">
                    ShilpVani Marble Artistry Pvt. Ltd.
                  </p>
                  <p className="mt-1 text-xs">
                    <strong className="text-ink-primary">Showroom:</strong> 142 Khajane Walon Ka Rasta, Chandpole,
                    Jaipur, Rajasthan 302001, India
                  </p>
                  <p className="mt-1 text-xs">
                    <strong className="text-ink-primary">Workshop:</strong> Plot 18, Bidiyad Marble Area, Makrana,
                    Nagaur, Rajasthan 341505, India
                  </p>
                  <p className="mt-1.5 text-xs">
                    <strong className="text-ink-primary">Grievance Officer:</strong> Meera R. Desai &bull;{" "}
                    <span className="font-mono text-ink-primary">grievance@shilpvani.in</span> &bull; +91 141 236 0421
                  </p>
                </div>
                <div className="rounded-control border border-border-subtle bg-[var(--surface-control)] p-3.5">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                    Licensed Fonts &amp; Graphic Assets
                  </h3>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs">
                    <li>
                      <strong className="text-ink-primary">Typography:</strong> Inter, Urbanist, JetBrains Mono, and
                      Noto Sans Devanagari (Google Fonts — SIL Open Font License v1.1).
                    </li>
                    <li>
                      <strong className="text-ink-primary">Icons &amp; Emblem:</strong>{" "}
                      <span className="font-mono">lucide-react</span> vector icons (MIT License) &amp; custom
                      first-party SVG emblem.
                    </li>
                    <li>Zero unlicensed stock images or proprietary third-party media assets are bundled.</li>
                  </ul>
                </div>
              </div>

              <div className="rounded-control border border-border-subtle bg-[var(--surface-control)] p-3.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                  Verified Third-Party SDK Audit (Zero Ad / Tracking SDKs)
                </h3>
                <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs">
                  <li>
                    <strong className="text-ink-primary">Frontend Dependencies (`frontend/package.json`):</strong>{" "}
                    <span className="font-mono">react</span>, <span className="font-mono">react-dom</span>,{" "}
                    <span className="font-mono">motion</span>, <span className="font-mono">lucide-react</span>,{" "}
                    <span className="font-mono">clsx</span>, <span className="font-mono">tailwind-merge</span>.
                  </li>
                  <li>
                    <strong className="text-ink-primary">Backend Dependencies (`backend/pyproject.toml`):</strong>{" "}
                    <span className="font-mono">fastapi</span>, <span className="font-mono">uvicorn</span>,{" "}
                    <span className="font-mono">pydantic</span>, <span className="font-mono">aiosqlite</span>,{" "}
                    <span className="font-mono">google-genai</span> (voice co-pilot inference),{" "}
                    <span className="font-mono">twilio</span> (opt-in WhatsApp receipt delivery only).
                  </li>
                  <li>
                    Audit verified: zero Google Analytics, Meta Pixel, Mixpanel, Segment, Hotjar, or fingerprinter SDKs.
                  </li>
                </ul>
              </div>
            </section>
          )}

          {activeTab === "delete" && (
            <section
              role="tabpanel"
              id="legal-panel-delete"
              aria-labelledby="legal-tab-delete"
              className="space-y-4"
            >
              <div>
                <h3 className="text-sm font-bold text-ink-primary">
                  Request Personal Data Erasure (DPDP Act, 2023)
                </h3>
                <p className="mt-1">
                  Submit a verifiable deletion request for customer name, WhatsApp number, or quote details. Mandatory
                  GST ledger records required under Indian tax law are retained strictly as statutory records.
                </p>
              </div>

              {submitResult && (
                <div
                  role="status"
                  className="rounded-control border border-status-success/40 bg-[var(--status-success-tint)] p-3.5 text-xs text-ink-primary"
                >
                  <div className="flex items-center gap-2 font-bold text-status-success">
                    <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                    Request Logged: <span className="font-mono">{submitResult.request_id}</span>
                  </div>
                  <p className="mt-1 text-ink-secondary">{submitResult.message}</p>
                  <p className="mt-1 font-mono text-[11px] text-ink-muted">
                    Status: {submitResult.status} &bull; SLA: {submitResult.sla_days} days &bull; Recorded:{" "}
                    {submitResult.recorded_at}
                  </p>
                </div>
              )}

              {submitError && (
                <div
                  role="alert"
                  className="rounded-control border border-status-danger/40 bg-[var(--status-danger-tint)] p-3 text-xs font-semibold text-status-danger"
                >
                  {submitError}
                </div>
              )}

              <form onSubmit={handleDeletionSubmit} className="space-y-3" noValidate>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <label className="block text-xs font-semibold text-ink-primary" htmlFor="del-name">
                    Full Name <span aria-hidden="true">*</span>
                    <input
                      id="del-name"
                      type="text"
                      required
                      maxLength={100}
                      value={requesterName}
                      onChange={(e) => setRequesterName(e.target.value)}
                      placeholder="e.g., Ananya Agarwal"
                      className="mt-1 block h-10 w-full rounded-control border border-border-strong bg-[var(--surface-control)] px-3 text-xs text-ink-primary focus:border-border-focus focus:outline-none"
                    />
                  </label>
                  <label className="block text-xs font-semibold text-ink-primary" htmlFor="del-contact">
                    WhatsApp (+91...) or Email <span aria-hidden="true">*</span>
                    <input
                      id="del-contact"
                      type="text"
                      required
                      maxLength={120}
                      value={contact}
                      onChange={(e) => setContact(e.target.value)}
                      placeholder="+919829044556 or name@example.in"
                      className="mt-1 block h-10 w-full rounded-control border border-border-strong bg-[var(--surface-control)] px-3 font-mono text-xs text-ink-primary focus:border-border-focus focus:outline-none"
                    />
                  </label>
                </div>

                <label className="block text-xs font-semibold text-ink-primary" htmlFor="del-order-id">
                  Order Reference (Optional)
                  <input
                    id="del-order-id"
                    type="text"
                    maxLength={45}
                    value={orderId}
                    onChange={(e) => setOrderId(e.target.value)}
                    placeholder="ORD-2026-102"
                    className="mt-1 block h-10 w-full rounded-control border border-border-strong bg-[var(--surface-control)] px-3 font-mono text-xs text-ink-primary focus:border-border-focus focus:outline-none"
                  />
                </label>

                <label className="block text-xs font-semibold text-ink-primary" htmlFor="del-reason">
                  Notes (Optional)
                  <textarea
                    id="del-reason"
                    rows={2}
                    maxLength={300}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Specify contact details or quote records to erase."
                    className="mt-1 block w-full rounded-control border border-border-strong bg-[var(--surface-control)] px-3 py-2 text-xs text-ink-primary focus:border-border-focus focus:outline-none"
                  />
                </label>

                <label
                  htmlFor="del-consent"
                  className="flex cursor-pointer items-start gap-2.5 rounded-control border border-border-subtle bg-[var(--surface-control)] p-3 text-xs text-ink-primary"
                >
                  <input
                    id="del-consent"
                    type="checkbox"
                    checked={consentChecked}
                    onChange={(e) => setConsentChecked(e.target.checked)}
                    className="mt-0.5 h-4 w-4 shrink-0"
                  />
                  <span>
                    I confirm this personal data erasure request under India&apos;s DPDP Act, 2023 and consent to
                    processing my contact details solely to verify and complete erasure within 15 days.
                  </span>
                </label>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="inline-flex min-h-[38px] items-center justify-center rounded-badge bg-corbel-pill px-4 py-2 text-xs font-semibold text-corbel-onPill shadow-sm transition-opacity hover:opacity-90 disabled:opacity-60"
                  >
                    {isSubmitting ? "Submitting Request..." : "Submit Deletion Request"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onClearLocalPreferences();
                      setPrefsClearedNote("Browser UI theme preference removed.");
                    }}
                    className="min-h-[38px] rounded-badge border border-border-strong bg-[var(--surface-control)] px-3.5 py-2 text-xs font-semibold text-ink-primary hover:bg-[var(--surface-card-hover)]"
                  >
                    Clear Local UI Preferences
                  </button>
                </div>
                {prefsClearedNote && (
                  <p role="status" className="text-xs font-semibold text-status-success">
                    {prefsClearedNote}
                  </p>
                )}
              </form>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
