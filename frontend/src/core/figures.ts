import { create } from "zustand";
import type { NewBlock } from "./generated";

/** The way between Analyze and the report: what is taken there, and what came from there. */
interface Figures {
  /** A part of the report that is open in Analyze, to look closer or to change it. */
  open: { network: number; id: string; note: string } | null;
  /** What was added last, which a card asks a title for. */
  added: { network: number; id: string } | null;
  /** How many were added to the report of each network since it was last open. */
  news: Record<number, number>;
  /** Where the user wanted the last figure of each network, and so the next one. */
  sections: Record<number, string>;
  /** What "Add to report" would take now. */
  now: NewBlock | null;
}

export const useFigures = create<Figures>(() => ({ open: null, added: null, news: {}, sections: {}, now: null }));

export const openFigure = (open: Figures["open"]) => useFigures.setState({ open });

export const setAdded = (network: number, id: string) =>
  useFigures.setState(({ news }) => ({ added: { network, id }, news: { ...news, [network]: (news[network] ?? 0) + 1 } }));

/** The report is open now, so there is nothing new in it and no way back to it. */
export const reportIsOpen = (network: number) =>
  useFigures.setState(({ news }) => ({ open: null, added: null, news: { ...news, [network]: 0 } }));
