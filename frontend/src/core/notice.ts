import { create } from "zustand";

interface Notice {
  text: string;
  /** What to do next, for example to look at what the notice is about. */
  next?: { label: string; run: () => unknown };
}

/** A short word about what has just happened. It goes away on its own. */
export const useNotice = create<{ notice: Notice | null }>(() => ({ notice: null }));

export const notify = (notice: Notice) => useNotice.setState({ notice });
