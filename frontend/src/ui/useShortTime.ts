import { useResultSnapshots } from "../core/parts";
import { hasYears, shortTime } from "./scale";

/** How to write a snapshot: with its year, if the shown period or these labels span several. */
export function useShortTime(labels: string[] = []): (snapshot: string) => string {
  const { first, last } = useResultSnapshots();
  const withYear = hasYears(first, last) || hasYears(labels[0], labels.at(-1));
  return (snapshot) => shortTime(snapshot, withYear);
}
