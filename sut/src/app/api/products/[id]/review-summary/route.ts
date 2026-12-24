import { NextRequest, NextResponse } from "next/server";
import { findReview } from "@/data/reviews";
import { faultsFromRequest } from "@/lib/faults";
import { summarizeReview } from "@/lib/summarizer";

export const dynamic = "force-dynamic";

export async function GET(
  request: NextRequest,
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
  const fresh = request.nextUrl.searchParams.get("fresh") === "1";
  try {
    const { summary, model, prompt } = await summarizeReview(
      review,
      faultsFromRequest(request),
      { fresh },
    );
    return NextResponse.json(
      { product_id: id, model, ...(summary as object) },
      { headers: { "x-summary-prompt": prompt } },
    );
  } catch (error) {
    console.error("review summary failed", error);
    return NextResponse.json({ error: "Summary unavailable" }, { status: 502 });
  }
}
