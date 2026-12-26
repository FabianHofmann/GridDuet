import { createContext, useContext } from "react";
import { showError } from "../../core/store";

/** What the charts below sum up. */
export type Source = "results" | "inputs";
export const SourceContext = createContext<Source>("results");
export const useSource = () => useContext(SourceContext);

/** Where a chart says that it cannot be drawn. By default at the top of the page. */
export const ProblemContext = createContext<(error: unknown) => void>(showError);
export const useProblem = () => useContext(ProblemContext);
