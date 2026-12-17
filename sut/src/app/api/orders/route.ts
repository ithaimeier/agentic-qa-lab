import { NextRequest, NextResponse } from "next/server";
import { faultsFromRequest } from "@/lib/faults";
import { newOrderId, priceOrder, validateOrder } from "@/lib/orders";

export async function POST(request: NextRequest) {
  const faults = faultsFromRequest(request);

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json(
      { error: "Request body must be JSON" },
      { status: 400 },
    );
  }

  const validation = validateOrder(body, faults);
  if (!validation.ok) {
    return NextResponse.json(
      { error: "Invalid order", details: validation.details },
      { status: 400 },
    );
  }

  if (
    faults.includes("orders-500-backpack") &&
    validation.order.items.some((item) => item.productId === "prod-3")
  ) {
    return NextResponse.json(
      { error: "Internal server error" },
      { status: 500 },
    );
  }

  const { subtotal, total } = priceOrder(validation.order, faults);
  return NextResponse.json(
    { orderId: newOrderId(), subtotal, total },
    { status: 201 },
  );
}
