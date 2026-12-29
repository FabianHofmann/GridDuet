import type { NetworkCheck } from "../../core/generated";

type Outcomes = NetworkCheck["outcomes"];

const format = (value: number) => value.toLocaleString(undefined, { maximumSignificantDigits: 5 });

/** How much of a limit the last run has used, in words. Null if it was not in that run. */
export function inWords(check: NetworkCheck | null, name: string): string | null {
  const found = check?.outcomes.filter((outcome) => outcome.name === name) ?? [];
  if (found.length === 0) return null;
  const when = check!.outdated ? "Before the last changes" : "In the last run";
  if (found.every(({ places }) => places === 0)) return `${when}: no effect, it covered nothing`;
  const each = found.filter(({ places }) => places > 0).map((outcome) => oneInWords(outcome));
  return `${when}: ${each.join("; ")}`;
}

function oneInWords({ used, allowed, sense, places, binding, at }: Outcomes[number]) {
  if (used === null || allowed === null) return "no numbers";
  const where = places > 1 ? ` (${at ? `tightest at ${at}, ` : ""}reached in ${binding} of ${places})` : "";
  // With variables on both sides, the numbers alone say little.
  if (sense !== "==" && allowed <= 0) {
    const left = Math.abs(allowed - used);
    return `${binding > 0 ? "reached" : `not reached, ${format(left)} left`}${where}`;
  }
  if (sense === ">=") return `${format(used)}, at least ${format(allowed)} needed${where}`;
  if (sense === "==") return `${format(used)}, as required${where}`;
  const share = allowed > 0 ? `, ${((100 * used) / allowed).toFixed(0)} %` : "";
  return `${format(used)} of ${format(allowed)} used${share}${where}`;
}
