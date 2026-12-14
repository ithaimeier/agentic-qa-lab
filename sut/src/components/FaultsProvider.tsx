"use client";

import { createContext, useContext } from "react";
import type { FaultId } from "@/lib/faults";

const FaultsContext = createContext<ReadonlySet<FaultId>>(new Set());

export function FaultsProvider({
  faults,
  children,
}: {
  faults: FaultId[];
  children: React.ReactNode;
}) {
  return (
    <FaultsContext.Provider value={new Set(faults)}>
      {children}
    </FaultsContext.Provider>
  );
}

export function useFault(id: FaultId): boolean {
  return useContext(FaultsContext).has(id);
}
