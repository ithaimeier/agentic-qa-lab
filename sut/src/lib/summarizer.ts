import Anthropic from "@anthropic-ai/sdk";
import { z } from "zod";
import type { FaultId } from "@/lib/faults";
import type { ReviewSummary, VideoReview } from "@/data/reviews";

/**
 * Produces the "AI review summary" for a product's video review.
 *
 * SUMMARIZER=claude calls Claude with a JSON-schema constrained response;
 * anything else (the default) serves the hand-written reference summary, so the
 * app runs without credentials. Seeded AI faults are applied afterwards in both
 * modes, which is how the eval suite is shown to catch each kind of failure.
 */

const SummarySchema = z.object({
  summary: z.string(),
  pros: z.array(z.string()),
  cons: z.array(z.string()),
  sentiment: z.enum(["positive", "mixed", "negative"]),
  key_moments: z.array(
    z.object({ t_seconds: z.number().int(), label: z.string() }),
  ),
});

const SUMMARY_JSON_SCHEMA = {
  type: "object",
  properties: {
    summary: {
      type: "string",
      description: "One or two sentences, at most 60 words.",
    },
    pros: {
      type: "array",
      items: { type: "string" },
      description: "At most 5.",
    },
    cons: {
      type: "array",
      items: { type: "string" },
      description: "At most 5.",
    },
    sentiment: { type: "string", enum: ["positive", "mixed", "negative"] },
    key_moments: {
      type: "array",
      items: {
        type: "object",
        properties: {
          t_seconds: { type: "integer" },
          label: { type: "string" },
        },
        required: ["t_seconds", "label"],
        additionalProperties: false,
      },
    },
  },
  required: ["summary", "pros", "cons", "sentiment", "key_moments"],
  additionalProperties: false,
} as const;

const SYSTEM_PROMPT = `You summarise product video reviews for shoppers.
Use only what the reviewer says in the transcript. Do not add specifications, prices,
warranties or claims that the transcript does not contain, and keep the reviewer's
numbers exactly as stated. Key moments must use timestamps of transcript segments.`;

export interface SummaryResult {
  summary: unknown;
  model: string;
}

const MODEL = process.env.SUMMARIZER_MODEL ?? "claude-opus-5-5";
const cache = new Map<string, ReviewSummary>();

function transcriptText(review: VideoReview): string {
  return review.transcript
    .map((segment) => `[${segment.t}s] ${segment.text}`)
    .join("\n");
}

async function summarizeWithClaude(
  review: VideoReview,
): Promise<ReviewSummary> {
  const client = new Anthropic();
  const response = await client.beta.messages.create({
    model: MODEL,
    max_tokens: 4000,
    betas: ["server-side-fallback-2026-07-01"],
    fallbacks: "default",
    output_config: {
      effort: "low",
      format: { type: "json_schema", schema: SUMMARY_JSON_SCHEMA },
    },
    system: SYSTEM_PROMPT,
    messages: [
      {
        role: "user",
        content: `Video: "${review.title}" by ${review.reviewer}, ${review.durationSeconds} seconds long.\n\nTranscript:\n${transcriptText(review)}`,
      },
    ],
  });
  if (response.stop_reason === "refusal") {
    throw new Error("The model declined to summarise this review");
  }
  const text = response.content.find((block) => block.type === "text");
  if (!text || text.type !== "text") {
    throw new Error("The model returned no summary");
  }
  return SummarySchema.parse(JSON.parse(text.text));
}

function applyFaults(
  source: ReviewSummary,
  review: VideoReview,
  faults: FaultId[],
): unknown {
  const result: ReviewSummary = structuredClone(source);

  if (faults.includes("ai-hallucinated-claim")) {
    result.summary = `${result.summary} It also comes with a 3-year warranty.`;
    result.pros = [...result.pros, "3-year warranty included"];
  }
  if (
    faults.includes("ai-timestamps-out-of-range") &&
    result.key_moments.length > 0
  ) {
    result.key_moments[result.key_moments.length - 1].t_seconds =
      review.durationSeconds + 95;
  }
  if (faults.includes("ai-unstable-output")) {
    const sentiments = ["positive", "mixed", "negative"] as const;
    result.sentiment =
      sentiments[Math.floor(Math.random() * sentiments.length)];
    result.pros = result.pros.filter(() => Math.random() > 0.4);
    result.cons = [...result.cons].sort(() => Math.random() - 0.5);
  }
  if (faults.includes("ai-schema-drift")) {
    return {
      ...result,
      sentiment:
        result.sentiment.charAt(0).toUpperCase() + result.sentiment.slice(1),
      key_moments: result.key_moments.map((moment) => ({
        time: `${moment.t_seconds}s`,
        label: moment.label,
      })),
    };
  }
  return result;
}

export async function summarizeReview(
  review: VideoReview,
  faults: FaultId[],
  opts: { fresh?: boolean } = {},
): Promise<SummaryResult> {
  const live = process.env.SUMMARIZER === "claude";
  let base: ReviewSummary;
  if (!live) {
    base = review.reference;
  } else if (!opts.fresh && cache.has(review.productId)) {
    base = cache.get(review.productId)!;
  } else {
    base = await summarizeWithClaude(review);
    cache.set(review.productId, base);
  }
  return {
    summary: applyFaults(base, review, faults),
    model: live ? MODEL : "offline-reference",
  };
}
