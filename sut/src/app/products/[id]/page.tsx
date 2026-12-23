"use client";

import Image from "next/image";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useFault } from "@/components/FaultsProvider";
import { products } from "@/data/products";
import type { ReviewSummary, VideoReview } from "@/data/reviews";
import { useCartStore } from "@/store/useCartStore";

type Video = Omit<VideoReview, "reference">;
type LoadState<T> =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; data: T };

function formatTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}

function useJson<T>(url: string): LoadState<T> {
  const [state, setState] = useState<LoadState<T>>({ status: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    fetch(url, { signal: controller.signal })
      .then((response) =>
        response.ok
          ? response.json()
          : Promise.reject(new Error(String(response.status))),
      )
      .then((data: T) => setState({ status: "ready", data }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ status: "error" });
      });
    return () => controller.abort();
  }, [url]);
  return state;
}

export default function ProductPage() {
  const { id } = useParams<{ id: string }>();
  const product = products.find((candidate) => candidate.id === id);
  const addItem = useCartStore((state) => state.addItem);
  const newAddLabel = useFault("drift-add-button-label");
  const crashes = useFault("product-page-crash") && id === "prod-5";

  if (crashes) {
    throw new Error("Cannot read properties of undefined (reading 'rating')");
  }

  if (!product) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-16 text-center">
        <h1 className="text-2xl font-bold mb-4">Product not found</h1>
        <Link href="/" className="text-primary-600 underline">
          Back to products
        </Link>
      </div>
    );
  }

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      <section
        className="grid md:grid-cols-2 gap-8 bg-white rounded-lg shadow p-6"
        aria-labelledby="product-title"
      >
        <div className="relative h-72 bg-gray-200 rounded">
          <Image
            src={product.image}
            alt={product.name}
            fill
            className="object-cover rounded"
            unoptimized
          />
        </div>
        <div>
          <p className="text-sm text-gray-500">{product.category}</p>
          <h1
            id="product-title"
            className="text-3xl font-bold text-gray-900 mb-2"
            data-testid="product-title"
          >
            {product.name}
          </h1>
          <p className="text-gray-600 mb-4">{product.description}</p>
          <p
            className="text-2xl font-bold text-primary-600 mb-6"
            data-testid="product-price"
          >
            ${product.price.toFixed(2)}
          </p>
          <button
            type="button"
            onClick={() => addItem(product)}
            className="bg-primary-600 text-white px-6 py-3 rounded-lg hover:bg-primary-700 transition"
            data-testid="add-to-cart-btn"
            aria-label={newAddLabel ? `Add to cart: ${product.name}` : `Add ${product.name} to cart`}
          >
            Add to Cart
          </button>
        </div>
      </section>

      <VideoReviewSection productId={product.id} />
    </div>
  );
}

function VideoReviewSection({ productId }: { productId: string }) {
  const video = useJson<Video>(`/api/products/${productId}/review`);
  const summary = useJson<ReviewSummary>(
    `/api/products/${productId}/review-summary`,
  );

  return (
    <section
      className="bg-white rounded-lg shadow p-6 space-y-6"
      aria-labelledby="review-heading"
    >
      <h2 id="review-heading" className="text-2xl font-bold text-gray-900">
        Video review
      </h2>

      {video.status === "loading" && <p>Loading video review…</p>}
      {video.status === "error" && (
        <p role="alert">The video review could not be loaded.</p>
      )}
      {video.status === "ready" && (
        <div data-testid="video-review">
          <p className="font-semibold">{video.data.title}</p>
          <p className="text-sm text-gray-500">
            {video.data.reviewer} ·{" "}
            <span data-testid="video-duration">
              {formatTime(video.data.durationSeconds)}
            </span>
          </p>
          <details className="mt-3">
            <summary className="cursor-pointer text-primary-600">
              Show transcript
            </summary>
            <ol
              className="mt-2 space-y-1 text-sm text-gray-700"
              data-testid="transcript"
            >
              {video.data.transcript.map((segment) => (
                <li key={segment.t}>
                  <span className="font-mono text-gray-500">
                    {formatTime(segment.t)}
                  </span>{" "}
                  {segment.text}
                </li>
              ))}
            </ol>
          </details>
        </div>
      )}

      <div aria-labelledby="summary-heading" data-testid="ai-summary">
        <h3
          id="summary-heading"
          className="text-xl font-semibold text-gray-900 mb-2"
        >
          AI review summary
        </h3>
        {summary.status === "loading" && <p>Summarising the review…</p>}
        {summary.status === "error" && <p role="alert">Summary unavailable.</p>}
        {summary.status === "ready" && <SummaryView summary={summary.data} />}
      </div>
    </section>
  );
}

function SummaryView({ summary }: { summary: ReviewSummary }) {
  return (
    <div className="space-y-4">
      <p>
        <span
          className="inline-block rounded bg-gray-100 px-2 py-0.5 text-sm mr-2"
          data-testid="summary-sentiment"
        >
          Overall: {summary.sentiment}
        </span>
        <span data-testid="summary-text">{summary.summary}</span>
      </p>
      <div className="grid md:grid-cols-2 gap-4">
        <div>
          <h4 className="font-semibold">Pros</h4>
          <ul className="list-disc ml-5" data-testid="summary-pros">
            {summary.pros.map((pro) => (
              <li key={pro}>{pro}</li>
            ))}
          </ul>
        </div>
        <div>
          <h4 className="font-semibold">Cons</h4>
          <ul className="list-disc ml-5" data-testid="summary-cons">
            {summary.cons.map((con) => (
              <li key={con}>{con}</li>
            ))}
          </ul>
        </div>
      </div>
      <div>
        <h4 className="font-semibold">Key moments</h4>
        <ul data-testid="summary-key-moments">
          {summary.key_moments.map((moment) => (
            <li key={`${moment.t_seconds}-${moment.label}`}>
              <span className="font-mono text-gray-500">
                {formatTime(moment.t_seconds)}
              </span>{" "}
              {moment.label}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
