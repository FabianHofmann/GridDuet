import { create } from "zustand";
import { openPanel } from "./opened";

/** A question for the agent that waits until the chat takes it. */
export const useQuestion = create<{ question: string | null }>(() => ({ question: null }));

/** Ask the agent from anywhere, and show its answer. */
export function askAgent(question: string) {
  openPanel("agent");
  useQuestion.setState({ question });
}
