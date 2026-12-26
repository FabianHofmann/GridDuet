import { create } from "zustand";
import { openPanel } from "./opened";

/** A question for the agent that waits until the chat takes it. */
export const useQuestion = create<{ question: string | null }>(() => ({ question: null }));

/** Ask the agent from anywhere. This gives the chat room and sends the question. */
export function askAgent(question: string) {
  useQuestion.setState({ question });
  openPanel("agent");
}
