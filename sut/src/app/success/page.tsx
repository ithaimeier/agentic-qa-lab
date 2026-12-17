'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense } from 'react';
import { useFault } from '@/components/FaultsProvider';

export default function SuccessPage() {
  return (
    <Suspense fallback={null}>
      <OrderConfirmation />
    </Suspense>
  );
}

function OrderConfirmation() {
  const params = useSearchParams();
  const orderId = params.get('order') ?? 'unknown';
  const total = params.get('total');
  const name = params.get('name');
  const rendersMarkup = useFault('xss-confirmation-name');

  return (
    <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
      <div className="bg-white rounded-lg shadow-lg p-8 text-center" data-testid="success-container">
        <div className="mb-6">
          <div className="mx-auto w-16 h-16 bg-green-100 rounded-full flex items-center justify-center">
            <svg
              className="w-10 h-10 text-green-600"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              data-testid="success-icon"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M5 13l4 4L19 7"
              />
            </svg>
          </div>
        </div>

        <h1 className="text-3xl font-bold text-gray-900 mb-4" data-testid="success-title">
          Order Confirmed!
        </h1>

        {name &&
          (rendersMarkup ? (
            // Seeded fault xss-confirmation-name: the name from the URL is rendered as HTML.
            <p className="text-lg text-gray-900 mb-2" data-testid="success-greeting" dangerouslySetInnerHTML={{ __html: `Thank you, ${name}!` }} />
          ) : (
            <p className="text-lg text-gray-900 mb-2" data-testid="success-greeting">
              Thank you, {name}!
            </p>
          ))}

        <p className="text-gray-600 mb-2" data-testid="success-message">
          Thank you for your purchase. Your order has been successfully processed.
        </p>

        <p className="text-sm text-gray-500 mb-8">
          Order ID: <span className="font-mono font-semibold" data-testid="order-id">{orderId}</span>
        </p>
        {total && (
          <p className="text-sm text-gray-500 mb-8">
            Amount charged: <span className="font-semibold" data-testid="charged-total">${total}</span>
          </p>
        )}

        <div className="bg-gray-50 rounded-lg p-6 mb-8">
          <h2 className="font-semibold text-gray-900 mb-2">What's Next?</h2>
          <ul className="text-sm text-gray-600 space-y-2 text-left">
            <li>• You'll receive a confirmation email shortly</li>
            <li>• Your order will be processed within 1-2 business days</li>
            <li>• Track your shipment using the tracking number in your email</li>
          </ul>
        </div>

        <div className="flex gap-4 justify-center">
          <Link
            href="/"
            className="bg-primary-600 text-white px-6 py-3 rounded-lg hover:bg-primary-700 transition"
            data-testid="continue-shopping-btn"
          >
            Continue Shopping
          </Link>
        </div>
      </div>
    </div>
  );
}
