'use client';

import Link from 'next/link';
import CartItem from '@/components/CartItem';
import { useFault } from '@/components/FaultsProvider';
import { subtotal, tax, total } from '@/lib/pricing';
import { useCartHydrated, useCartStore } from '@/store/useCartStore';

export default function CartPage() {
  const items = useCartStore((state) => state.items);
  const hydrated = useCartHydrated();
  const qty3Fault = useFault('cart-subtotal-qty3');
  // Seeded fault low-contrast-total: the total is almost invisible on the white panel.
  const faintTotal = useFault('low-contrast-total');
  const newCheckoutLabel = useFault('drift-checkout-link-label');
  const totalPrice = subtotal(items, { qty3Fault });

  if (!hydrated) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16" data-testid="cart-loading">
        <p className="text-gray-600">Loading your cart...</p>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
        <div className="text-center" data-testid="empty-cart">
          <h1 className="text-3xl font-bold text-gray-900 mb-4">
            Your Cart is Empty
          </h1>
          <p className="text-gray-600 mb-8">
            Add some products to get started!
          </p>
          <Link
            href="/"
            className="inline-block bg-primary-600 text-white px-6 py-3 rounded-lg hover:bg-primary-700 transition"
            data-testid="continue-shopping-btn"
          >
            Continue Shopping
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <h1 className="text-3xl font-bold text-gray-900 mb-8" data-testid="cart-title">
        Shopping Cart
      </h1>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        <div className="lg:col-span-2">
          <div className="bg-white rounded-lg shadow p-6" data-testid="cart-items-container">
            {items.map((item) => (
              <CartItem key={item.id} item={item} />
            ))}
          </div>
        </div>

        <div className="lg:col-span-1">
          <div className="bg-white rounded-lg shadow p-6 sticky top-4" data-testid="cart-summary">
            <h2 className="text-xl font-bold text-gray-900 mb-4">
              Order Summary
            </h2>

            <div className="space-y-2 mb-6">
              <div className="flex justify-between text-gray-600">
                <span>Subtotal</span>
                <span data-testid="subtotal">${totalPrice.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-gray-600">
                <span>Shipping</span>
                <span data-testid="shipping">$0.00</span>
              </div>
              <div className="flex justify-between text-gray-600">
                <span>Tax</span>
                <span data-testid="tax">${tax(totalPrice).toFixed(2)}</span>
              </div>
              <div className="border-t pt-2 mt-2">
                <div className="flex justify-between text-lg font-bold text-gray-900">
                  <span>Total</span>
                  <span data-testid="total" className={faintTotal ? 'text-gray-200' : undefined}>
                    ${total(totalPrice).toFixed(2)}
                  </span>
                </div>
              </div>
            </div>

            <Link
              href="/checkout"
              className="block w-full bg-primary-600 text-white text-center px-6 py-3 rounded-lg hover:bg-primary-700 transition"
              data-testid="checkout-btn"
            >
              {newCheckoutLabel ? 'Go to checkout' : 'Proceed to Checkout'}
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
