/** Shared formatting helpers aligned with Design.md Section 2.2. */

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

/** Format numeric rupee amount using the Indian numbering system (e.g., ₹1,45,000). */
export function formatInr(amount: number): string {
  return Number.isFinite(amount) ? inrFormatter.format(Math.round(amount)) : "₹0";
}
