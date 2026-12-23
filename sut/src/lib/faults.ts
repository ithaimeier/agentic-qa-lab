/**
 * Seeded faults: known bugs that can be switched on per browser session, so a test
 * suite or an exploring agent can be scored on whether it finds them.
 *
 * Faults are read from the `qa_faults` cookie (comma-separated ids) and from the
 * FAULTS environment variable. The cookie lets one running server serve a clean
 * session and a faulty one side by side, which is what the benchmark relies on.
 * The catalog with the expected symptom of each fault lives in
 * qa_lab/bench/faults.yaml; the two lists must stay in sync.
 */
export const FAULT_IDS = [
  "cart-subtotal-qty3",
  "checkout-tax-mismatch",
  "zip-validation-skipped",
  "remove-removes-first",
  "quantity-zero-kept",
  "cart-not-cleared",
  "orders-500-backpack",
  "product-page-crash",
  "ai-hallucinated-claim",
  "ai-timestamps-out-of-range",
  "ai-unstable-output",
  "ai-schema-drift",
  "orders-trust-client-price",
  "orders-negative-quantity",
  "xss-confirmation-name",
  "mobile-checkout-overflow",
  "cart-buttons-unlabelled",
  "low-contrast-total",
] as const;

/**
 * Planned UI changes, not bugs: the app still does what the spec says, but labels and test
 * ids move the way they do between releases. They break the scripted suite's locators,
 * which is what the self-healing benchmark (qa_lab/heal/cases.yaml) needs. Switched on
 * like faults.
 */
export const DRIFT_IDS = [
  "drift-add-button-label",
  "drift-remove-label",
  "drift-checkout-link-label",
  "drift-pay-button-label",
  "drift-order-total-testid",
] as const;

export type FaultId = (typeof FAULT_IDS)[number] | (typeof DRIFT_IDS)[number];

export const FAULT_COOKIE = "qa_faults";

const known = new Set<string>([...FAULT_IDS, ...DRIFT_IDS]);

export function parseFaults(
  ...sources: Array<string | undefined | null>
): FaultId[] {
  const ids = sources
    .flatMap((source) => (source ?? "").split(","))
    .map((id) => id.trim())
    .filter((id): id is FaultId => known.has(id));
  return Array.from(new Set(ids));
}

/** Faults active for a server-side request (route handlers). */
export function faultsFromRequest(request: {
  cookies: { get(name: string): { value: string } | undefined };
}): FaultId[] {
  return parseFaults(
    process.env.FAULTS,
    request.cookies.get(FAULT_COOKIE)?.value,
  );
}
