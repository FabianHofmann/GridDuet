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

export interface Question {
  unsaved: Unsaved;
  /** What is about to happen, such as `optimize`. */
  verb: string;
  go: () => unknown;
}

export const useUnsaved = create<{ unsaved: Unsaved | null; question: Question | null }>(() => ({
  unsaved: null,
  question: null,
}));

/** What the user has decided to go on without. The same question does not come again until it changes. */
let left: Record<string, string> = {};
export const leaveOut = ({ unsaved, verb }: Question) => void (left = { ...left, [verb]: unsaved.text });

/** Do something that uses the network, and ask first if something of it is not saved. */
export function withUnsaved(verb: string, go: () => unknown): unknown {
  const { unsaved } = useUnsaved.getState();
  if (!unsaved || unsaved.text === left[verb]) return go();
  useUnsaved.setState({ question: { unsaved, verb, go } });
}
