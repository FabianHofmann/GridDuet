import { create } from "zustand";
import type { ComponentType } from "../../core/generated";

export interface SeriesRef {
  type: ComponentType;
  name: string;
  attribute: string;
}

/** The time series that is open in the editor. */
export const useSeries = create<{ open: SeriesRef | null; isEdited: boolean }>(() => ({
  open: null,
  /** It has text that is not saved. */
  isEdited: false,
}));
export const openSeries = (open: SeriesRef | null) => 
  useSeries.setState({ open, isEdited: false });

/**
 * Numbers between spaces, line breaks, commas or semicolons, such as a pasted column. In
 * several lines, a comma could also mean decimals, so it is not accepted.
 */
export function parseSeries(text: string): { values: number[]; wrong: string | null } {
  const parts = text.split(/\S\s*\n\s*\S/.test(text) ? /[\s;]+/ : /[\s,;]+/).filter(Boolean);
  const wrong = parts.find((part) => !Number.isFinite(Number(part))) ?? null;
  return { values: wrong === null ? parts.map(Number) : [], wrong };
}

/** One value per line. The factor avoids results like 0.30000000000000004. */
export const seriesText = (values: number[]) =>
  values.map((value) => String(Number(value.toPrecision(12)))).join("\n");

/** Repeat a day, for example, until all snapshots have a value. */
export const repeat = (values: number[], count: number) =>
  Array.from({ length: count }, (_, i) => values[i % values.length]!);

/** Let the user choose a CSV file, and read it. */
export function chooseCsv(): Promise<string | null> {
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".csv,.txt,.tsv,text/csv";
    // data-agent: caller
    input.addEventListener("change", () => {
      const file = input.files?.[0];
      resolve(file ? file.text() : null);
    });
    // data-agent: caller
    input.addEventListener("cancel", () => resolve(null));
    input.click();
  });
}
