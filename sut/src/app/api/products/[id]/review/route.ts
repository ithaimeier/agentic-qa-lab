import { NextResponse } from "next/server";
import { findReview } from "@/data/reviews";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const review = findReview(id);
  if (!review) {
    return NextResponse.json(
      { error: `No review for product ${id}` },
      { status: 404 },
    );
  }
  const { reference: _reference, ...video } = review;
  return NextResponse.json(video);
}
