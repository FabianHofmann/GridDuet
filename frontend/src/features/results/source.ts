import { createContext, useContext } from "react";
import type { Actions } from "../../core/generated";
import { showError } from "../../core/store";

/** What the charts below sum up. */
export type Source = "results" | "inputs";
export const SourceContext = createContext<Source>("results");
export const useSource = () => useContext(SourceContext);

/** Answers that a report has kept. The charts below draw these and do not ask again. */
export type Answers = { [N in keyof Actions]?: Actions[N]["result"] };
export const AnswersContext = createContext<Answers | null>(null);
export const useAnswers = () => useContext(AnswersContext);

/** Where a chart says that it cannot be drawn. By default at the top of the page. */
export const ProblemContext = createContext<(error: unknown) => void>(showError);
export const useProblem = () => useContext(ProblemContext);
