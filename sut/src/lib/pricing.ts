export const TAX_RATE = 0.1;

export interface PricedLine {
  price: number;
  quantity: number;
}

export function roundCents(value: number): number {
  return Math.round(value * 100) / 100;
}

export function lineTotal(
  line: PricedLine,
  opts: { qty3Fault?: boolean } = {},
): number {
  // Seeded fault cart-subtotal-qty3: from 3 units on, only 2 are charged.
  const chargedQuantity =
    opts.qty3Fault && line.quantity >= 3 ? 2 : line.quantity;
  return roundCents(line.price * chargedQuantity);
}

export function subtotal(
  lines: PricedLine[],
  opts: { qty3Fault?: boolean } = {},
): number {
  return roundCents(
    lines.reduce((sum, line) => sum + lineTotal(line, opts), 0),
  );
}

export function tax(amount: number, rate: number = TAX_RATE): number {
  return roundCents(amount * rate);
}

export function total(amount: number, rate: number = TAX_RATE): number {
  return roundCents(amount + tax(amount, rate));
}
