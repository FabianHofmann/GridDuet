import { createContext, useContext } from "react";

/** What the charts below sum up. */
export type Source = "results" | "inputs";
export const SourceContext = createContext<Source>("results");
export const useSource = () => useContext(SourceContext);
