import Anthropic from "@anthropic-ai/sdk";
import { z } from "zod";
import type { FaultId } from "@/lib/faults";
import type { ReviewSummary, VideoReview } from "@/data/reviews";
import { SUMMARY_PROMPTS, promptVersion } from "@/lib/summary-prompts";

/**
 * Produces the "AI review summary" for a product's video review.
 *
 * SUMMARIZER=claude calls Claude and SUMMARIZER=gemini calls Gemini, both with a
 * JSON-schema constrained response and the system prompt SUMMARY_PROMPT selects.
 * Anything else (the default) serves the hand-written reference summary, so the
 * app runs without credentials. Seeded AI faults are applied afterwards in every
 * mode, which is how the eval suite is shown to catch each kind of failure.
 */

/** A review to summarise; ad-hoc eval inputs may come without a reference summary. */
export type ReviewInput = Omit<VideoReview, "reference"> & {
  reference?: ReviewSummary;
};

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

export interface SummaryResult {
  summary: unknown;
  model: string;
  /** The SUMMARY_PROMPTS version used, or "none" when no model was called. */
  prompt: string;
}

type Mode = "claude" | "gemini" | "offline";
const MODE: Mode =
  process.env.SUMMARIZER === "claude" || process.env.SUMMARIZER === "gemini"
    ? process.env.SUMMARIZER
    : "offline";
const MODEL =
  process.env.SUMMARIZER_MODEL ??
  (MODE === "gemini" ? "gemini-3.5-flash-lite" : "claude-opus-5-5");
const GEMINI_ATTEMPTS = 6;
const GEMINI_MAX_DELAY_MS = 60_000;
const cache = new Map<string, ReviewSummary>();

function transcriptText(review: ReviewInput): string {
  return review.transcript
    .map((segment) => `[${segment.t}s] ${segment.text}`)
    .join("\n");
}

function userMessage(review: ReviewInput): string {
  return `Video: "${review.title}" by ${review.reviewer}, ${review.durationSeconds} seconds long.\n\nTranscript:\n${transcriptText(review)}`;
}

async function summarizeWithClaude(
  review: ReviewInput,
  system: string,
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
    system,
    messages: [{ role: "user", content: userMessage(review) }],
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

interface GeminiResponse {
  candidates?: Array<{
    content?: { parts?: Array<{ text?: string; thought?: boolean }> };
  }>;
  error?: { message?: string };
}

/**
 * Gemini's REST API, so the shop needs no extra SDK. Capacity errors (429, 5xx) are
 * retried with backoff; a used-up daily quota is not, since it lasts until the reset.
 */
async function summarizeWithGemini(
  review: ReviewInput,
  system: string,
): Promise<ReviewSummary> {
  const key = process.env.GEMINI_API_KEY;
  if (!key) {
    throw new Error("SUMMARIZER=gemini needs GEMINI_API_KEY");
  }
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`;
  const body = JSON.stringify({
    systemInstruction: { parts: [{ text: system }] },
    contents: [{ role: "user", parts: [{ text: userMessage(review) }] }],
    generationConfig: {
      responseMimeType: "application/json",
      responseJsonSchema: SUMMARY_JSON_SCHEMA,
    },
  });
  for (let attempt = 1; ; attempt++) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "content-type": "application/json", "x-goog-api-key": key },
      body,
    });
    const data = (await response.json()) as GeminiResponse;
    if (response.ok) {
      const text = (data.candidates?.[0]?.content?.parts ?? [])
        .filter((part) => part.text && !part.thought)
        .map((part) => part.text)
        .join("");
      if (!text) {
        throw new Error("The model returned no summary");
      }
      return SummarySchema.parse(JSON.parse(text));
    }
    const message = data.error?.message ?? response.statusText;
    const retryable = response.status === 429 || response.status >= 500;
    if (!retryable || message.includes("PerDay") || attempt >= GEMINI_ATTEMPTS) {
      throw new Error(`Gemini ${response.status}: ${message}`);
    }
    const delay = Math.min(2500 * 2 ** attempt, GEMINI_MAX_DELAY_MS);
    await new Promise((resolve) => setTimeout(resolve, delay));
  }
}

function applyFaults(
  source: ReviewSummary,
  review: ReviewInput,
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

/** Whether reviews are summarised by a model, or served from their reference summaries. */
export function summarizerIsLive(): boolean {
  return MODE !== "offline";
}

export async function summarizeReview(
  review: ReviewInput,
  faults: FaultId[],
  opts: { fresh?: boolean } = {},
): Promise<SummaryResult> {
  let base: ReviewSummary;
  if (MODE === "offline") {
    if (!review.reference) {
      throw new Error("The offline summarizer needs a reference summary");
    }
    base = review.reference;
  } else if (!opts.fresh && cache.has(review.productId)) {
    base = cache.get(review.productId)!;
  } else {
    const system = SUMMARY_PROMPTS[promptVersion()];
    base =
      MODE === "gemini"
        ? await summarizeWithGemini(review, system)
        : await summarizeWithClaude(review, system);
    cache.set(review.productId, base);
  }
  return {
    summary: applyFaults(base, review, faults),
    model: MODE === "offline" ? "offline-reference" : MODEL,
    prompt: MODE === "offline" ? "none" : promptVersion(),
  };
}
