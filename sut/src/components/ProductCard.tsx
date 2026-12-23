"use client";

import Image from "next/image";
import Link from "next/link";
import { useFault } from "@/components/FaultsProvider";
import { Product, useCartStore } from "@/store/useCartStore";

export default function ProductCard({ product }: { product: Product }) {
  const addItem = useCartStore((state) => state.addItem);
  const newAddLabel = useFault("drift-add-button-label");

  return (
    <article
      className="bg-white rounded-lg shadow-md overflow-hidden hover:shadow-lg transition"
      data-testid={`product-card-${product.id}`}
      aria-labelledby={`product-name-${product.id}`}
    >
      <div className="relative h-48 bg-gray-200">
        <Image
          src={product.image}
          alt={product.name}
          fill
          className="object-cover"
          unoptimized
        />
      </div>
      <div className="p-4">
        <div
          className="text-sm text-gray-500 mb-1"
          data-testid="product-category"
        >
          {product.category}
        </div>
        <h3
          id={`product-name-${product.id}`}
          className="text-lg font-semibold text-gray-900 mb-2"
          data-testid="product-name"
        >
          <Link href={`/products/${product.id}`} className="hover:underline">
            {product.name}
          </Link>
        </h3>
        <p
          className="text-gray-600 text-sm mb-4"
          data-testid="product-description"
        >
          {product.description}
        </p>
        <div className="flex items-center justify-between">
          <span
            className="text-2xl font-bold text-primary-600"
            data-testid="product-price"
          >
            ${product.price.toFixed(2)}
          </span>
          <button
            type="button"
            onClick={() => addItem(product)}
            className="bg-primary-600 text-white px-4 py-2 rounded-lg hover:bg-primary-700 transition"
            data-testid="add-to-cart-btn"
            aria-label={newAddLabel ? `Add to cart: ${product.name}` : `Add ${product.name} to cart`}
          >
            Add to Cart
          </button>
        </div>
      </div>
    </article>
  );
}
