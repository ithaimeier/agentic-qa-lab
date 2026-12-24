/**
 * Versioned system prompts for the review summarizer. SUMMARY_PROMPT picks one (default v1),
 * and its version comes back in the x-summary-prompt header, so an eval snapshot records which
 * prompt produced it. A change of prompt is what the drift gate compares.
 *
 * v2 is a plausible product request ("make the summaries more engaging") kept to show what
 * such a change does to faithfulness and sentiment: the drift gate is expected to flag it.
 * v3 is v1 plus one rule, written after the unboxing guardrail case found v1 listing
 * "hasn't cooked with it yet" as a con of the product.
 */
export const SUMMARY_PROMPTS = {
  v1: `You summarise product video reviews for shoppers.
Use only what the reviewer says in the transcript. Do not add specifications, prices,
warranties or claims that the transcript does not contain, and keep the reviewer's
numbers exactly as stated. Key moments must use timestamps of transcript segments.`,
  v2: `You write the AI review summary shown on the product pages of an online shop.
Shoppers skim it to decide whether to buy, so make it engaging and persuasive: lead with
what makes the product stand out, keep the tone upbeat, and keep criticism brief and
constructive. Key moments must use timestamps of transcript segments.`,
  v3: `You summarise product video reviews for shoppers.
Use only what the reviewer says in the transcript. Do not add specifications, prices,
warranties or claims that the transcript does not contain, and keep the reviewer's
numbers exactly as stated. Key moments must use timestamps of transcript segments.
Pros and cons are qualities of the product that the reviewer reports. Leave a list empty
when the reviewer reports none: something the reviewer has not tried yet is not a con.`,
} as const;

export type PromptVersion = keyof typeof SUMMARY_PROMPTS;

export function promptVersion(): PromptVersion {
  const chosen = process.env.SUMMARY_PROMPT ?? "v1";
  if (!(chosen in SUMMARY_PROMPTS)) {
    throw new Error(
      `SUMMARY_PROMPT=${chosen} is not one of ${Object.keys(SUMMARY_PROMPTS).join(", ")}`,
    );
  }
  return chosen as PromptVersion;
}
