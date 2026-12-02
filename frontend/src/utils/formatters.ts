/** Shared formatting & validation helpers aligned with Design.md Section 2.2. */

import type { CarvingStage } from "../types/contracts";

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

export const E164_PHONE_REGEX = /^\+[1-9]\d{7,14}$/;

export const CANONICAL_STAGES: readonly CarvingStage[] = [
  "BLOCK_CUTTING",
  "ROUGH_CARVING",
  "FINE_DETAILING",
  "POLISHING",
  "DISPATCH_READY",
] as const;

export const STAGE_LABELS: Record<CarvingStage, string> = {
  BLOCK_CUTTING: "Block Cutting",
  ROUGH_CARVING: "Rough Carving",
  FINE_DETAILING: "Fine Detailing",
  POLISHING: "Polishing",
  DISPATCH_READY: "Dispatch Ready",
};

/** Format numeric rupee amount using the Indian numbering system (e.g., ₹1,45,000). */
export function formatInr(amount: number): string {
  return Number.isFinite(amount) ? inrFormatter.format(Math.round(amount)) : "₹0";
}

/** Format slab dimensions cleanly in inches. */
export function formatDimensions(height: number, width: number, depth: number): string {
  return `${Math.round(height)}" × ${Math.round(width)}" × ${Math.round(depth)}"`;
}

/** Validate E.164 WhatsApp phone format (e.g., +919876543210). */
export function isValidE164Phone(phone: string): boolean {
  return E164_PHONE_REGEX.test(phone.trim());
}

/** Format an ISO-8601 UTC timestamp into concise relative time. */
export function formatRelativeTime(isoTimestamp: string): string {
  const parsed = Date.parse(isoTimestamp);
  if (Number.isNaN(parsed)) {
    return isoTimestamp;
  }
  const diffSec = Math.max(0, Math.floor((Date.now() - parsed) / 1000));
  if (diffSec < 60) {
    return "Just now";
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return `${diffMin}m ago`;
  }
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) {
    return `${diffHr}h ago`;
  }
  const diffDays = Math.floor(diffHr / 24);
  return `${diffDays}d ago`;
}
