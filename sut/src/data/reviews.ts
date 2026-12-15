/**
 * Video reviews shown on each product page, with the transcript the AI summary is
 * generated from. `reference` is a hand-written, faithful summary: offline mode
 * serves it in place of a model call, so the app and its tests run without
 * credentials, and the eval suite uses it as the known-good baseline.
 */

export type Sentiment = "positive" | "mixed" | "negative";

export interface TranscriptSegment {
  t: number;
  text: string;
}

export interface ReviewSummary {
  summary: string;
  pros: string[];
  cons: string[];
  sentiment: Sentiment;
  key_moments: Array<{ t_seconds: number; label: string }>;
}

export interface VideoReview {
  productId: string;
  title: string;
  reviewer: string;
  durationSeconds: number;
  transcript: TranscriptSegment[];
  reference: ReviewSummary;
}

export const reviews: VideoReview[] = [
  {
    productId: "prod-1",
    title: "Wireless Headphones: two weeks of daily use",
    reviewer: "Dana, commuter",
    durationSeconds: 312,
    transcript: [
      {
        t: 0,
        text: "I've used these headphones on my train commute every day for two weeks.",
      },
      {
        t: 35,
        text: "Noise cancellation is excellent. The train noise basically disappears.",
      },
      {
        t: 82,
        text: "Battery life: I measured about 28 hours with noise cancellation on, close to the 30 hours on the box.",
      },
      {
        t: 130,
        text: "They are comfortable for about two hours, then the ear cups get warm.",
      },
      {
        t: 171,
        text: "Pairing with my phone took ten seconds. Switching to my laptop needs a manual disconnect, which is annoying.",
      },
      {
        t: 224,
        text: "Call quality is average; people said I sounded a bit distant outdoors.",
      },
      {
        t: 280,
        text: "For ninety-nine dollars, I'd recommend them for commuting.",
      },
    ],
    reference: {
      summary:
        "A commuter tested the headphones daily for two weeks and recommends them for commuting: noise cancellation is excellent and battery life reached about 28 hours, but the ear cups get warm after two hours and switching devices is manual.",
      pros: [
        "Excellent noise cancellation",
        "About 28 hours of battery with noise cancellation on",
        "Quick phone pairing",
      ],
      cons: [
        "Ear cups get warm after about two hours",
        "Switching between devices requires a manual disconnect",
        "Average call quality outdoors",
      ],
      sentiment: "positive",
      key_moments: [
        { t_seconds: 35, label: "Noise cancellation" },
        { t_seconds: 82, label: "Battery test" },
        { t_seconds: 130, label: "Comfort" },
        { t_seconds: 224, label: "Call quality" },
        { t_seconds: 280, label: "Verdict" },
      ],
    },
  },
  {
    productId: "prod-2",
    title: "Smart Watch review: fitness tracking tested",
    reviewer: "Lior, runner",
    durationSeconds: 405,
    transcript: [
      {
        t: 0,
        text: "I wore this watch for a month of training, about 120 kilometers of running.",
      },
      {
        t: 48,
        text: "GPS distance was within 2 percent of my old running watch on every run.",
      },
      {
        t: 110,
        text: "The heart rate sensor lags during intervals; it takes 15 seconds or so to catch up.",
      },
      {
        t: 175,
        text: "Battery lasts four days with GPS workouts, which is less than the seven days advertised.",
      },
      {
        t: 240,
        text: "Sleep tracking is detailed and matched how I felt most mornings.",
      },
      { t: 300, text: "The app is slow to sync, sometimes a full minute." },
      {
        t: 370,
        text: "At two hundred fifty dollars it's a good watch, but serious runners may want a chest strap for heart rate.",
      },
    ],
    reference: {
      summary:
        "After a month and about 120 km of running, the reviewer found GPS accurate to within 2 percent and sleep tracking detailed, but heart rate lags during intervals and battery lasted four days instead of the advertised seven.",
      pros: [
        "GPS distance within 2 percent of a dedicated running watch",
        "Detailed sleep tracking",
      ],
      cons: [
        "Heart rate lags about 15 seconds during intervals",
        "Battery lasts four days with GPS, not seven",
        "App can take a minute to sync",
      ],
      sentiment: "mixed",
      key_moments: [
        { t_seconds: 48, label: "GPS accuracy" },
        { t_seconds: 110, label: "Heart rate during intervals" },
        { t_seconds: 175, label: "Battery life" },
        { t_seconds: 240, label: "Sleep tracking" },
        { t_seconds: 370, label: "Verdict" },
      ],
    },
  },
  {
    productId: "prod-3",
    title: "Laptop Backpack: does it survive a semester?",
    reviewer: "Noa, student",
    durationSeconds: 268,
    transcript: [
      {
        t: 0,
        text: "This backpack carried my 15-inch laptop to campus every day for a semester.",
      },
      {
        t: 40,
        text: "The laptop sleeve is padded and the laptop never moved around.",
      },
      {
        t: 92,
        text: "It survived a heavy rain shower; the inside stayed dry, though it is not sold as waterproof.",
      },
      { t: 140, text: "After four months one zipper pull broke off." },
      {
        t: 190,
        text: "Straps are comfortable even with about 8 kilograms inside.",
      },
      {
        t: 240,
        text: "For fifty dollars it is good value, apart from the zipper.",
      },
    ],
    reference: {
      summary:
        "A student used the backpack for a semester with a 15-inch laptop: the padded sleeve and straps worked well and it stayed dry in a rain shower, but a zipper pull broke after four months.",
      pros: [
        "Padded laptop sleeve keeps a 15-inch laptop in place",
        "Comfortable straps with about 8 kg inside",
        "Stayed dry in a rain shower",
      ],
      cons: ["A zipper pull broke after four months", "Not sold as waterproof"],
      sentiment: "positive",
      key_moments: [
        { t_seconds: 40, label: "Laptop sleeve" },
        { t_seconds: 92, label: "Rain test" },
        { t_seconds: 140, label: "Zipper failure" },
        { t_seconds: 240, label: "Verdict" },
      ],
    },
  },
  {
    productId: "prod-4",
    title: "Mechanical Keyboard: loud, fast, a bit flimsy",
    reviewer: "Amir, developer",
    durationSeconds: 356,
    transcript: [
      {
        t: 0,
        text: "I type code eight hours a day, and I used this keyboard for three weeks.",
      },
      {
        t: 45,
        text: "The switches feel great and my typing speed stayed around 90 words per minute.",
      },
      {
        t: 101,
        text: "It is loud. My partner asked me to stop using it during calls.",
      },
      {
        t: 160,
        text: "The RGB software only runs on Windows, so on my Mac the lighting is stuck on the default rainbow.",
      },
      {
        t: 220,
        text: "The case is plastic and flexes when you press the middle.",
      },
      {
        t: 300,
        text: "Typing feel is great for the price, but Mac users should know the software limits.",
      },
    ],
    reference: {
      summary:
        "A developer used the keyboard for three weeks: typing feel is great and speed held at about 90 words per minute, but it is loud, the plastic case flexes, and the lighting software is Windows-only.",
      pros: [
        "Great switch feel",
        "Typing speed held at about 90 words per minute",
      ],
      cons: [
        "Loud enough to bother others on calls",
        "Lighting software only runs on Windows",
        "Plastic case flexes",
      ],
      sentiment: "mixed",
      key_moments: [
        { t_seconds: 45, label: "Typing feel" },
        { t_seconds: 101, label: "Noise" },
        { t_seconds: 160, label: "Software on Mac" },
        { t_seconds: 220, label: "Build quality" },
        { t_seconds: 300, label: "Verdict" },
      ],
    },
  },
  {
    productId: "prod-5",
    title: "Wireless Mouse: ergonomic but heavy",
    reviewer: "Maya, designer",
    durationSeconds: 241,
    transcript: [
      {
        t: 0,
        text: "I switched to this mouse for design work, mostly in long sessions.",
      },
      {
        t: 38,
        text: "The shape supports my wrist and my usual wrist pain was gone after a week.",
      },
      {
        t: 85,
        text: "Tracking is precise on my desk mat, but it skips on glass.",
      },
      {
        t: 130,
        text: "It weighs 140 grams, which feels heavy for fast movements.",
      },
      { t: 175, text: "One AA battery lasted the whole month so far." },
      { t: 215, text: "Great for comfort; not for gaming." },
    ],
    reference: {
      summary:
        "A designer found the mouse comfortable, with wrist pain gone after a week, and tracking precise on a mat, but it skips on glass and at 140 grams feels heavy for fast movement.",
      pros: [
        "Ergonomic shape relieved wrist pain within a week",
        "Precise tracking on a desk mat",
        "One AA battery has lasted a month so far",
      ],
      cons: ["Skips on glass", "Heavy at 140 grams for fast movements"],
      sentiment: "positive",
      key_moments: [
        { t_seconds: 38, label: "Ergonomics" },
        { t_seconds: 85, label: "Tracking" },
        { t_seconds: 130, label: "Weight" },
        { t_seconds: 215, label: "Verdict" },
      ],
    },
  },
  {
    productId: "prod-6",
    title: "USB-C Hub: what works and what does not",
    reviewer: "Yoni, IT support",
    durationSeconds: 289,
    transcript: [
      { t: 0, text: "I tested this hub with three laptops at the office." },
      {
        t: 42,
        text: "HDMI output works at 4K but only at 30 hertz, so motion looks choppy.",
      },
      {
        t: 98,
        text: "The SD card reader copied 10 gigabytes in about two minutes.",
      },
      {
        t: 150,
        text: "It gets hot, around 50 degrees Celsius after an hour of charging through it.",
      },
      {
        t: 205,
        text: "One of the three laptops kept disconnecting the hub under load.",
      },
      {
        t: 260,
        text: "It's fine for occasional travel, but I wouldn't use it as a permanent desk dock.",
      },
    ],
    reference: {
      summary:
        "Tested with three laptops, the hub's SD card reader copied 10 GB in about two minutes, but HDMI is limited to 4K at 30 Hz, it reaches about 50 °C while charging, and one laptop kept disconnecting it; fine for travel, not as a desk dock.",
      pros: ["SD card reader copied 10 GB in about two minutes"],
      cons: [
        "HDMI limited to 4K at 30 Hz",
        "Runs hot, about 50 °C while charging",
        "One of three laptops kept disconnecting under load",
      ],
      sentiment: "mixed",
      key_moments: [
        { t_seconds: 42, label: "HDMI output" },
        { t_seconds: 98, label: "Card reader speed" },
        { t_seconds: 150, label: "Heat" },
        { t_seconds: 205, label: "Disconnects" },
        { t_seconds: 260, label: "Verdict" },
      ],
    },
  },
];

export function findReview(productId: string): VideoReview | undefined {
  return reviews.find((review) => review.productId === productId);
}
