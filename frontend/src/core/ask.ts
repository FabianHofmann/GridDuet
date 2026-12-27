import { create } from "zustand";

/** A question for the agent that waits until the chat takes it. */
export const useQuestion = create<{ question: string | null }>(() => ({ question: null }));

/** Ask the agent from anywhere. */
export function askAgent(question: string) {
  useQuestion.setState({ question });
}
