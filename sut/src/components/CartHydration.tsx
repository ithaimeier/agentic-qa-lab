'use client';

import { useEffect } from 'react';
import { useCartStore } from '@/store/useCartStore';

/** Loads the saved cart once the page has hydrated (see skipHydration in the cart store). */
export default function CartHydration() {
  useEffect(() => {
    void useCartStore.persist.rehydrate();
  }, []);
  return null;
}
