import { create } from "zustand";

/** How much of the height the network gets above the numbers in an overview, or null for the usual part. */
export const useSplit = create<{ share: number | null }>(() => ({ share: null }));

export const SMALLEST = 0.15;
export const setSplit = (share: number | null) =>
  useSplit.setState({ share: share === null ? null : Math.min(1 - SMALLEST, Math.max(SMALLEST, share)) });
