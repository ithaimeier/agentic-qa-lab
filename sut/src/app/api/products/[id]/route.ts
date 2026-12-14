import { NextResponse } from "next/server";
import { products } from "@/data/products";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const product = products.find((candidate) => candidate.id === id);
  if (!product) {
    return NextResponse.json(
      { error: `Product ${id} not found` },
      { status: 404 },
    );
  }
  return NextResponse.json(product);
}
