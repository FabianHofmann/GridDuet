import { create } from "zustand";

/** Whether a run has brought results that nobody has looked at yet. */
export const useFresh = create<{ isNew: boolean }>(() => ({ isNew: false }));

export const setFresh = (isNew: boolean) => useFresh.setState({ isNew });
