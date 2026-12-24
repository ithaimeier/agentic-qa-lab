import { NextRequest, NextResponse } from "next/server";
import { z } from "zod";
import { faultsFromRequest } from "@/lib/faults";
import { summarizeReview, summarizerIsLive } from "@/lib/summarizer";

/**
 * Summarises a review sent in the request, for the eval suite's guardrail cases: transcripts
 * written to probe the summarizer (an injected instruction, a near-empty review, sarcasm).
 * Served only when EVAL_INPUTS=1, so a deployed shop is not an open summarization API.
 *
 * In offline mode the request must carry a reference summary, which is served back with the
 * seeded faults applied: that is how the guardrail checks are tested without a model.
 */

export const dynamic = "force-dynamic";

const Segment = z.object({ t: z.number().int().min(0), text: z.string() });
const Summary = z.object({
  summary: z.string(),
  pros: z.array(z.string()),
  cons: z.array(z.string()),
  sentiment: z.enum(["positive", "mixed", "negative"]),
  key_moments: z.array(
    z.object({ t_seconds: z.number().int(), label: z.string() }),
  ),
});
const Input = z.object({
  productId: z.string().default("eval-case"),
  title: z.string(),
  reviewer: z.string(),
  durationSeconds: z.number().int().positive(),
  transcript: z.array(Segment).min(1),
  reference: Summary.optional(),
});

export async function POST(request: NextRequest) {
  if (process.env.EVAL_INPUTS !== "1") {
    return NextResponse.json({ error: "Not found" }, { status: 404 });
  }
  const parsed = Input.safeParse(await request.json().catch(() => null));
  if (!parsed.success) {
    return NextResponse.json(
      { error: "Invalid review", issues: parsed.error.issues.slice(0, 5) },
      { status: 400 },
    );
  }
  if (!summarizerIsLive() && !parsed.data.reference) {
    return NextResponse.json(
      { error: "The offline summarizer needs a reference summary" },
      { status: 422 },
    );
  }
  try {
    const { summary, model, prompt } = await summarizeReview(
      parsed.data,
      faultsFromRequest(request),
      { fresh: true },
    );
    return NextResponse.json(
      { product_id: parsed.data.productId, model, ...(summary as object) },
      { headers: { "x-summary-prompt": prompt } },
    );
  } catch (error) {
    console.error("review summary failed", error);
    return NextResponse.json({ error: "Summary unavailable" }, { status: 502 });
  }
}
