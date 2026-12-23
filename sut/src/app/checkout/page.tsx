'use client';

import { useState, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { useFault } from '@/components/FaultsProvider';
import { subtotal, tax, total, TAX_RATE } from '@/lib/pricing';
import { useCartHydrated, useCartStore } from '@/store/useCartStore';

const CHECKOUT_TAX_RATE_WITH_FAULT = 0.08;

export default function CheckoutPage() {
  const router = useRouter();
  const { items, clearCart } = useCartStore();
  const hydrated = useCartHydrated();
  const qty3Fault = useFault('cart-subtotal-qty3');
  const overflowFault = useFault('mobile-checkout-overflow');
  const taxRate = useFault('checkout-tax-mismatch') ? CHECKOUT_TAX_RATE_WITH_FAULT : TAX_RATE;
  const skipZipCheck = useFault('zip-validation-skipped');
  const keepCart = useFault('cart-not-cleared');
  const payLabel = useFault('drift-pay-button-label') ? 'Place order ·' : 'Pay';
  const totalTestId = useFault('drift-order-total-testid') ? 'checkout-total' : 'order-total';
  const [isProcessing, setIsProcessing] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const isSubmittingRef = useRef(false);

  const [formData, setFormData] = useState({
    email: '',
    fullName: '',
    address: '',
    city: '',
    zipCode: '',
    cardNumber: '',
    cardExpiry: '',
    cardCvc: '',
  });

  useEffect(() => {
    if (hydrated && items.length === 0 && !isSubmittingRef.current) {
      router.push('/cart');
    }
  }, [hydrated, items.length, router]);

  if (!hydrated || (items.length === 0 && !isSubmittingRef.current)) {
    return null;
  }

  const totalPrice = subtotal(items, { qty3Fault });
  const finalTotal = total(totalPrice, taxRate);

  const validateForm = () => {
    const newErrors: Record<string, string> = {};

    if (!formData.email.includes('@')) {
      newErrors.email = 'Invalid email address';
    }
    if (formData.fullName.length < 3) {
      newErrors.fullName = 'Name must be at least 3 characters';
    }
    if (formData.address.length < 5) {
      newErrors.address = 'Address is required';
    }
    if (formData.city.length < 2) {
      newErrors.city = 'City is required';
    }
    if (!skipZipCheck && !/^\d{5}$/.test(formData.zipCode)) {
      newErrors.zipCode = 'Invalid ZIP code';
    }
    if (!/^\d{16}$/.test(formData.cardNumber.replace(/\s/g, ''))) {
      newErrors.cardNumber = 'Invalid card number';
    }
    if (!/^\d{2}\/\d{2}$/.test(formData.cardExpiry)) {
      newErrors.cardExpiry = 'Invalid expiry (MM/YY)';
    }
    if (!/^\d{3}$/.test(formData.cardCvc)) {
      newErrors.cardCvc = 'Invalid CVC';
    }

    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!validateForm()) {
      return;
    }

    setIsProcessing(true);
    setSubmitError(null);
    isSubmittingRef.current = true;

    const { email, fullName, address, city, zipCode } = formData;
    try {
      const response = await fetch('/api/orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items: items.map((item) => ({ productId: item.id, quantity: item.quantity })),
          customer: { email, fullName, address, city, zipCode },
        }),
      });
      if (!response.ok) {
        throw new Error(`Order failed with status ${response.status}`);
      }
      const order: { orderId: string; total: number } = await response.json();
      if (!keepCart) {
        clearCart();
      }
      const firstName = fullName.trim().split(/\s+/)[0];
      router.push(
        `/success?order=${encodeURIComponent(order.orderId)}&total=${order.total.toFixed(2)}&name=${encodeURIComponent(firstName)}`,
      );
    } catch {
      isSubmittingRef.current = false;
      setIsProcessing(false);
      setSubmitError('We could not place your order. Please try again.');
    }
  };

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));

    // Clear error when user starts typing
    if (errors[name]) {
      setErrors((prev) => {
        const newErrors = { ...prev };
        delete newErrors[name];
        return newErrors;
      });
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <h1 className="text-3xl font-bold text-gray-900 mb-8" data-testid="checkout-title">
        Checkout
      </h1>

      {/* Seeded fault mobile-checkout-overflow: a fixed minimum width breaks phone layouts. */}
      <div
        className="grid grid-cols-1 lg:grid-cols-3 gap-8"
        style={overflowFault ? { minWidth: 560 } : undefined}
      >
        <div className="lg:col-span-2">
          <form onSubmit={handleSubmit} noValidate className="space-y-6" data-testid="checkout-form">
            {/* Contact Information */}
            <div className="bg-white rounded-lg shadow p-6">
              <h2 className="text-xl font-bold text-gray-900 mb-4">
                Contact Information
              </h2>
              <div>
                <label htmlFor="email" className="block text-sm font-medium text-gray-700 mb-1">
                  Email
                </label>
                <input
                  type="email"
                  id="email"
                  name="email"
                  value={formData.email}
                  onChange={handleInputChange}
                  className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                    errors.email ? 'border-red-500' : 'border-gray-300'
                  }`}
                  data-testid="email-input"
                  required
                />
                {errors.email && (
                  <p className="text-red-500 text-sm mt-1" data-testid="email-error">
                    {errors.email}
                  </p>
                )}
              </div>
            </div>

            {/* Shipping Address */}
            <div className="bg-white rounded-lg shadow p-6">
              <h2 className="text-xl font-bold text-gray-900 mb-4">
                Shipping Address
              </h2>
              <div className="space-y-4">
                <div>
                  <label htmlFor="fullName" className="block text-sm font-medium text-gray-700 mb-1">
                    Full Name
                  </label>
                  <input
                    type="text"
                    id="fullName"
                    name="fullName"
                    value={formData.fullName}
                    onChange={handleInputChange}
                    className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                      errors.fullName ? 'border-red-500' : 'border-gray-300'
                    }`}
                    data-testid="fullname-input"
                    required
                  />
                  {errors.fullName && (
                    <p className="text-red-500 text-sm mt-1" data-testid="fullname-error">
                      {errors.fullName}
                    </p>
                  )}
                </div>

                <div>
                  <label htmlFor="address" className="block text-sm font-medium text-gray-700 mb-1">
                    Address
                  </label>
                  <input
                    type="text"
                    id="address"
                    name="address"
                    value={formData.address}
                    onChange={handleInputChange}
                    className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                      errors.address ? 'border-red-500' : 'border-gray-300'
                    }`}
                    data-testid="address-input"
                    required
                  />
                  {errors.address && (
                    <p className="text-red-500 text-sm mt-1" data-testid="address-error">
                      {errors.address}
                    </p>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="city" className="block text-sm font-medium text-gray-700 mb-1">
                      City
                    </label>
                    <input
                      type="text"
                      id="city"
                      name="city"
                      value={formData.city}
                      onChange={handleInputChange}
                      className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                        errors.city ? 'border-red-500' : 'border-gray-300'
                      }`}
                      data-testid="city-input"
                      required
                    />
                    {errors.city && (
                      <p className="text-red-500 text-sm mt-1" data-testid="city-error">
                        {errors.city}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="zipCode" className="block text-sm font-medium text-gray-700 mb-1">
                      ZIP Code
                    </label>
                    <input
                      type="text"
                      id="zipCode"
                      name="zipCode"
                      value={formData.zipCode}
                      onChange={handleInputChange}
                      className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                        errors.zipCode ? 'border-red-500' : 'border-gray-300'
                      }`}
                      data-testid="zipcode-input"
                      required
                    />
                    {errors.zipCode && (
                      <p className="text-red-500 text-sm mt-1" data-testid="zipcode-error">
                        {errors.zipCode}
                      </p>
                    )}
                  </div>
                </div>
              </div>
            </div>

            {/* Payment Information */}
            <div className="bg-white rounded-lg shadow p-6">
              <h2 className="text-xl font-bold text-gray-900 mb-4">
                Payment Information
              </h2>
              <div className="space-y-4">
                <div>
                  <label htmlFor="cardNumber" className="block text-sm font-medium text-gray-700 mb-1">
                    Card Number
                  </label>
                  <input
                    type="text"
                    id="cardNumber"
                    name="cardNumber"
                    value={formData.cardNumber}
                    onChange={handleInputChange}
                    placeholder="1234 5678 9012 3456"
                    maxLength={19}
                    className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                      errors.cardNumber ? 'border-red-500' : 'border-gray-300'
                    }`}
                    data-testid="card-number-input"
                    required
                  />
                  {errors.cardNumber && (
                    <p className="text-red-500 text-sm mt-1" data-testid="card-number-error">
                      {errors.cardNumber}
                    </p>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="cardExpiry" className="block text-sm font-medium text-gray-700 mb-1">
                      Expiry Date
                    </label>
                    <input
                      type="text"
                      id="cardExpiry"
                      name="cardExpiry"
                      value={formData.cardExpiry}
                      onChange={handleInputChange}
                      placeholder="MM/YY"
                      maxLength={5}
                      className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                        errors.cardExpiry ? 'border-red-500' : 'border-gray-300'
                      }`}
                      data-testid="card-expiry-input"
                      required
                    />
                    {errors.cardExpiry && (
                      <p className="text-red-500 text-sm mt-1" data-testid="card-expiry-error">
                        {errors.cardExpiry}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="cardCvc" className="block text-sm font-medium text-gray-700 mb-1">
                      CVC
                    </label>
                    <input
                      type="text"
                      id="cardCvc"
                      name="cardCvc"
                      value={formData.cardCvc}
                      onChange={handleInputChange}
                      placeholder="123"
                      maxLength={3}
                      className={`w-full px-4 py-2 border rounded-lg focus:ring-2 focus:ring-primary-500 ${
                        errors.cardCvc ? 'border-red-500' : 'border-gray-300'
                      }`}
                      data-testid="card-cvc-input"
                      required
                    />
                    {errors.cardCvc && (
                      <p className="text-red-500 text-sm mt-1" data-testid="card-cvc-error">
                        {errors.cardCvc}
                      </p>
                    )}
                  </div>
                </div>
              </div>
            </div>

            {submitError && (
              <p role="alert" className="text-red-600" data-testid="submit-error">
                {submitError}
              </p>
            )}

            <button
              type="submit"
              disabled={isProcessing}
              className="w-full bg-primary-600 text-white px-6 py-3 rounded-lg hover:bg-primary-700 transition disabled:opacity-50 disabled:cursor-not-allowed"
              data-testid="place-order-btn"
            >
              {isProcessing ? 'Processing...' : `${payLabel} $${finalTotal.toFixed(2)}`}
            </button>
          </form>
        </div>

        <div className="lg:col-span-1">
          <div className="bg-white rounded-lg shadow p-6 sticky top-4" data-testid="order-summary">
            <h2 className="text-xl font-bold text-gray-900 mb-4">
              Order Summary
            </h2>

            <div className="space-y-3 mb-6">
              {items.map((item) => (
                <div key={item.id} className="flex justify-between text-sm">
                  <span className="text-gray-600">
                    {item.name} x {item.quantity}
                  </span>
                  <span className="font-semibold">
                    ${(item.price * item.quantity).toFixed(2)}
                  </span>
                </div>
              ))}
            </div>

            <div className="space-y-2 border-t pt-4">
              <div className="flex justify-between text-gray-600">
                <span>Subtotal</span>
                <span>${totalPrice.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-gray-600">
                <span>Tax</span>
                <span data-testid="order-tax">${tax(totalPrice, taxRate).toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-lg font-bold text-gray-900 pt-2 border-t">
                <span>Total</span>
                <span data-testid={totalTestId}>${finalTotal.toFixed(2)}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
