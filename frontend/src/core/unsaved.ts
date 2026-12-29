import { create } from "zustand";

/** What the user has typed, but not saved yet, so that neither a run nor a file has it. */
export interface Unsaved {
  /** Such as `the custom constraint gas_limit`. */
  what: string;
  /** Changes with what is typed. */
  text: string;
  /** False if it cannot be saved. The user then sees why. */
  save: () => Promise<boolean>;
}

interface Question {
  unsaved: Unsaved;
  /** What is about to happen, such as `optimize`. */
  verb: string;
  go: () => unknown;
}

export const useUnsaved = create<{ unsaved: Unsaved | null; question: Question | null }>(() => ({
  unsaved: null,
  question: null,
}));

/** What the user has decided to go on without. It is not asked again until it changes. */
let left: string | null = null;
export const leaveOut = ({ text }: Unsaved) => void (left = text);

/** Do something that uses the network, and ask first if something of it is not saved. */
export function withUnsaved(verb: string, go: () => unknown): unknown {
  const { unsaved } = useUnsaved.getState();
  if (!unsaved || unsaved.text === left) return go();
  useUnsaved.setState({ question: { unsaved, verb, go } });
}
