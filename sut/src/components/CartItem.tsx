"use client";

import Image from "next/image";
import { useFault } from "@/components/FaultsProvider";
import { lineTotal } from "@/lib/pricing";
import { CartItem as CartItemType, useCartStore } from "@/store/useCartStore";

export default function CartItem({ item }: { item: CartItemType }) {
  const { items, updateQuantity, removeItem } = useCartStore();
  const removesFirst = useFault("remove-removes-first");
  const keepsZero = useFault("quantity-zero-kept");
  const qty3Fault = useFault("cart-subtotal-qty3");
  // Seeded fault cart-buttons-unlabelled: icon-only buttons with no accessible name.
  const unlabelled = useFault("cart-buttons-unlabelled");
  const removeReadsDelete = useFault("drift-remove-label");

  const decrease = () => {
    if (keepsZero && item.quantity === 1) {
      useCartStore.setState({
        items: items.map((line) =>
          line.id === item.id ? { ...line, quantity: 0 } : line,
        ),
      });
      return;
    }
    updateQuantity(item.id, item.quantity - 1);
  };

  const remove = () => removeItem(removesFirst ? items[0].id : item.id);

  return (
    <div
      className="flex flex-wrap items-center gap-4 py-4 border-b"
      data-testid={`cart-item-${item.id}`}
    >
      <div className="relative h-20 w-20 flex-shrink-0 bg-gray-200 rounded">
        <Image
          src={item.image}
          alt={item.name}
          fill
          className="object-cover rounded"
          unoptimized
        />
      </div>

      <div className="flex-1 min-w-[8rem]">
        <h3
          className="font-semibold text-gray-900"
          data-testid="cart-item-name"
        >
          {item.name}
        </h3>
        <p className="text-sm text-gray-600">${item.price.toFixed(2)}</p>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={decrease}
          className="w-8 h-8 flex items-center justify-center border rounded hover:bg-gray-100"
          data-testid="decrease-quantity-btn"
          aria-label={unlabelled ? undefined : `Decrease quantity of ${item.name}`}
        >
          {unlabelled ? <span aria-hidden="true">-</span> : "-"}
        </button>
        <span
          className="w-12 text-center font-semibold"
          data-testid="cart-item-quantity"
          aria-label={`Quantity of ${item.name}`}
        >
          {item.quantity}
        </span>
        <button
          type="button"
          onClick={() => updateQuantity(item.id, item.quantity + 1)}
          className="w-8 h-8 flex items-center justify-center border rounded hover:bg-gray-100"
          data-testid="increase-quantity-btn"
          aria-label={unlabelled ? undefined : `Increase quantity of ${item.name}`}
        >
          {unlabelled ? <span aria-hidden="true">+</span> : "+"}
        </button>
      </div>

      <div
        className="w-24 text-right font-semibold"
        data-testid="cart-item-total"
      >
        ${lineTotal(item, { qty3Fault }).toFixed(2)}
      </div>

      <button
        type="button"
        onClick={remove}
        className="text-red-600 hover:text-red-800"
        data-testid="remove-item-btn"
        aria-label={`${removeReadsDelete ? "Delete" : "Remove"} ${item.name}`}
      >
        {removeReadsDelete ? "Delete" : "Remove"}
      </button>
    </div>
  );
}
