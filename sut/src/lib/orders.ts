import { products } from "@/data/products";
import type { FaultId } from "@/lib/faults";
import { subtotal, total } from "@/lib/pricing";

export interface OrderRequest {
  items: Array<{ productId: string; quantity: number; price?: unknown }>;
  customer: {
    email: string;
    fullName: string;
    address: string;
    city: string;
    zipCode: string;
  };
}

export type OrderValidation =
  | { ok: true; order: OrderRequest }
  | { ok: false; details: Record<string, string> };

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const ZIP = /^\d{5}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function validateItems(
  items: unknown,
  details: Record<string, string>,
  faults: FaultId[],
): void {
  // Seeded fault orders-negative-quantity: only zero is rejected, so negative lines go through.
  const allowsNegative = faults.includes("orders-negative-quantity");
  if (!Array.isArray(items) || items.length === 0) {
    details.items = "At least one item is required";
    return;
  }
  items.forEach((item, index) => {
    if (
      !isRecord(item) ||
      !products.some((product) => product.id === item.productId)
    ) {
      details[`items[${index}].productId`] = "Unknown product";
    }
    const quantity = isRecord(item) ? item.quantity : undefined;
    if (
      typeof quantity !== "number" ||
      !Number.isInteger(quantity) ||
      (allowsNegative ? quantity === 0 : quantity < 1) ||
      quantity > 99
    ) {
      details[`items[${index}].quantity`] =
        "Quantity must be an integer from 1 to 99";
    }
  });
}

function validateCustomer(
  customer: unknown,
  details: Record<string, string>,
  faults: FaultId[],
): void {
  const c = isRecord(customer) ? customer : {};
  const text = (key: string) =>
    typeof c[key] === "string" ? (c[key] as string).trim() : "";
  if (!EMAIL.test(text("email"))) details.email = "Invalid email address";
  if (text("fullName").length < 3)
    details.fullName = "Name must be at least 3 characters";
  if (text("address").length < 5) details.address = "Address is required";
  if (text("city").length < 2) details.city = "City is required";
  if (
    !faults.includes("zip-validation-skipped") &&
    !ZIP.test(text("zipCode"))
  ) {
    details.zipCode = "Invalid ZIP code";
  }
}

export function validateOrder(
  body: unknown,
  faults: FaultId[],
): OrderValidation {
  const details: Record<string, string> = {};
  const b = isRecord(body) ? body : {};
  validateItems(b.items, details, faults);
  validateCustomer(b.customer, details, faults);
  if (Object.keys(details).length > 0) return { ok: false, details };
  return { ok: true, order: b as unknown as OrderRequest };
}

export function priceOrder(
  order: OrderRequest,
  faults: FaultId[] = [],
): {
  subtotal: number;
  total: number;
} {
  // Seeded fault orders-trust-client-price: a price sent by the client replaces the catalog price.
  const trustsClient = faults.includes("orders-trust-client-price");
  const lines = order.items.map((item) => ({
    price:
      trustsClient && typeof item.price === "number"
        ? item.price
        : products.find((product) => product.id === item.productId)!.price,
    quantity: item.quantity,
  }));
  const amount = subtotal(lines);
  return { subtotal: amount, total: total(amount) };
}

export function newOrderId(): string {
  return `ORD-${Date.now()}-${Math.random().toString(36).slice(2, 8).toUpperCase()}`;
}
