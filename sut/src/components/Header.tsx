'use client';

import Link from 'next/link';
import { useCartStore } from '@/store/useCartStore';

export default function Header() {
  const totalItems = useCartStore((state) => state.getTotalItems());

  return (
    <header className="bg-white shadow-sm border-b" data-testid="header">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between items-center h-16">
          <Link href="/" className="flex items-center" data-testid="logo-link">
            <h1 className="text-2xl font-bold text-primary-600">
              E-Shop
            </h1>
          </Link>

          <nav className="flex items-center gap-6">
            <Link
              href="/"
              className="text-gray-700 hover:text-primary-600 transition"
              data-testid="home-link"
            >
              Products
            </Link>
            <Link
              href="/cart"
              className="relative text-gray-700 hover:text-primary-600 transition"
              data-testid="cart-link"
            >
              <span>Cart</span>
              {totalItems > 0 && (
                <span
                  className="absolute -top-2 -right-3 bg-primary-600 text-white text-xs rounded-full h-5 w-5 flex items-center justify-center"
                  data-testid="cart-count"
                >
                  {totalItems}
                </span>
              )}
            </Link>
          </nav>
        </div>
      </div>
    </header>
  );
}
