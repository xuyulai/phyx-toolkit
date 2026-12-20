"use client";
/**
 * Cross-widget workspace state (FSD "entities" layer): the current
 * session id, uploaded coatings, the energy grid, and the list of
 * schemes the user has built. Lifted here (rather than into each
 * widget) because ⑤⑥⑦ all need to know "which schemes exist" and
 * "which coatings are available".
 */
import React, { createContext, useContext, useState } from "react";
import type { Coating, Scheme } from "@/shared/lib/api";

type WorkspaceState = {
  coatings: Coating[];
  setCoatings: (c: Coating[]) => void;
  kevList: number[];
  setKevList: (k: number[]) => void;
  schemes: Scheme[];
  setSchemes: React.Dispatch<React.SetStateAction<Scheme[]>>;
  refreshKey: number;
  bumpRefresh: () => void; // widgets call this after a mutation so ⑤⑥⑦ re-fetch
};

const WorkspaceContext = createContext<WorkspaceState | null>(null);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [coatings, setCoatings] = useState<Coating[]>([]);
  const [kevList, setKevList] = useState<number[]>([33, 48, 65, 83, 100, 118, 130, 164]);
  const [schemes, setSchemes] = useState<Scheme[]>([]);
  const [refreshKey, setRefreshKey] = useState(0);

  const value: WorkspaceState = {
    coatings, setCoatings, kevList, setKevList, schemes, setSchemes,
    refreshKey, bumpRefresh: () => setRefreshKey((k) => k + 1),
  };
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used within WorkspaceProvider");
  return ctx;
}
