import { create } from "zustand";
import { CATALOGUE } from "../../core/catalogue";
import type { Attribute, ComponentType, Item, Ref, RunSensitivityArgs, SweepInfo } from "../../core/generated";

export type Change = RunSensitivityArgs["change"];

/** What can be varied: some components of one type that belong together. */
export interface Subject {
  key: string;
  label: string;
  type: ComponentType;
  names: string[];
}

/** What is typed on the page. */
export interface Form {
  subject: string;
  attribute: string;
  change: Change;
  from: string;
  to: string;
  count: string;
  values: number[];
}

export const MOST_VALUES = 25;

/** By the id of the network. It stays while another page is open. */
export const useForms = create<Record<number, Form>>(() => ({}));

/** The last sensitivity of each network that the page has taken over. What is typed after it stays. */
export const useTaken = create<Record<number, number>>(() => ({}));

export const setForm = (network: number, form: Form) => useForms.setState({ [network]: form });

/** Limits first, then technologies, and what is selected. */
export function subjectsOf(items: Item[], selection: Ref[], sensitivity: SweepInfo | null): Subject[] {
  const found: Subject[] = items
    .filter(({ type }) => type === "GlobalConstraint")
    .map(({ type, name }) => ({ key: `limit ${name}`, label: `Limit: ${name}`, type, names: [name] }));
  const technologies = Map.groupBy(
    items.filter(({ type, values }) => type !== "Bus" && type !== "Load" && values.carrier),
    ({ type, values }) => JSON.stringify([type, values.carrier]),
  );
  const carriers = [...technologies.values()].map(([one]) => String(one!.values.carrier));
  for (const [key, of] of technologies) {
    const { type, values } = of[0]!;
    // A carrier such as hydrogen can have links and stores.
    const isTwice = carriers.filter((carrier) => carrier === values.carrier).length > 1;
    const label = `Technology: ${values.carrier}${isTwice ? ` (${plural(type)})` : ""}`;
    found.push({ key: `technology ${key}`, label, type, names: of.map(({ name }) => name) });
  }
  found.sort((a, b) => Number(b.type === "GlobalConstraint") - Number(a.type === "GlobalConstraint") || a.label.localeCompare(b.label));
  const loads = items.filter(({ type }) => type === "Load");
  if (loads.length > 0) found.push({ key: "loads", label: "All loads", type: "Load", names: loads.map(({ name }) => name) });
  const types = new Set(selection.map(({ type }) => type));
  if (selection.length > 0 && types.size === 1) {
    const { type, name } = selection[0]!;
    if (type !== "Carrier") {
      const label = `Selected: ${selection.length === 1 ? name : `${selection.length} ${plural(type)}`}`;
      found.push({ key: "selected", label, type, names: selection.map((one) => one.name) });
    }
  }
  // What the agent has varied can be anything.
  if (sensitivity) {
    const { type } = sensitivity;
    const names = sensitivity.names ?? items.filter((item) => item.type === type).map(({ name }) => name);
    if (!found.some((one) => isSame(one, type, names)))
      found.push({ key: "last", label: `Last time: ${names.length === 1 ? names[0] : `${names.length} ${plural(type)}`}`, type, names });
  }
  return found;
}

const plural = (type: ComponentType) => CATALOGUE[type].plural.replaceAll("_", " ");

const isSame = (subject: Subject, type: ComponentType, names: string[]) =>
  subject.type === type && subject.names.length === names.length && names.every((name) => subject.names.includes(name));

/** The attributes of a type that are numbers and change what is optimized. */
export const numbersOf = (schema: Attribute[]) =>
  schema.filter(({ kind, name }) => kind === "number" && !["x", "y", "investment_period", "scaling"].includes(name));

const USUAL = ["constant", "capital_cost", "marginal_cost", "p_set", "s_nom", "p_nom"];

export const usualAttribute = (type: ComponentType, attributes: Attribute[]) => {
  const names = attributes.map(({ name }) => name);
  const main = USUAL.filter((name) => names.includes(name) && (name !== "s_nom" || type !== "Generator"));
  return main[0] ?? names[0] ?? "";
};

/** The value that all of them have now, or null if they differ or change over time. */
export function valueNow(subject: Subject, attribute: Attribute | undefined, items: Item[]): number | null {
  if (!attribute) return null;
  const chosen = items.filter(({ type, name }) => type === subject.type && subject.names.includes(name));
  if (chosen.some((item) => item.series_attributes?.includes(attribute.name) || item.series?.[attribute.name])) return null;
  const values = new Set(chosen.map((item) => item.values[attribute.name] ?? attribute.default));
  const [value] = values;
  return values.size === 1 && typeof value === "number" ? value : null;
}

/** Without the last digits, which come from the steps. */
const round = (value: number) => Number(value.toPrecision(10));

/** Values with the same distance, from one end to the other. */
export function spread(from: number, to: number, count: number): number[] {
  if (![from, to, count].every(Number.isFinite) || count < 2 || from === to) return [];
  const steps = Math.min(Math.round(count), MOST_VALUES) - 1;
  const found = Array.from({ length: steps + 1 }, (_, i) => round(from + ((to - from) * i) / steps));
  return [...new Set(found)];
}

/** What to start with: down to zero for a limit, and around the present value for all else. */
export function startOf(subject: Subject, attribute: string, now: number | null): Form {
  const isLimit = subject.type === "GlobalConstraint";
  const change: Change = isLimit ? "set" : "multiply";
  const [from, to, count] = isLimit ? [now ?? 100, now === 0 ? 100 : 0, 6] : [0.7, 1.3, 7];
  return {
    subject: subject.key,
    attribute,
    change,
    from: String(from),
    to: String(to),
    count: String(count),
    values: spread(from, to, count),
  };
}

/** The ends that suit another way to change the value. */
export function withChange(form: Form, change: Change, now: number | null): Form {
  const size = Math.abs(now ?? 100) || 100;
  const ends = {
    set: now === null || now === 0 ? [0, size] : [round(now * 0.7), round(now * 1.3)],
    multiply: [0.7, 1.3],
    add: [round(-size * 0.3), round(size * 0.3)],
  }[change] as [number, number];
  return { ...form, change, from: String(ends[0]), to: String(ends[1]), values: spread(...ends, Number(form.count)) };
}

/** The same as the last sensitivity, such as one of the agent. */
export function formOf(sensitivity: SweepInfo, subjects: Subject[], items: Item[]): Form | null {
  const { type, attribute, change, runs } = sensitivity;
  const names = sensitivity.names ?? items.filter((item) => item.type === type).map(({ name }) => name);
  const subject = subjects.find((one) => isSame(one, type, names));
  if (!subject) return null;
  const values = runs.map(({ value }) => value);
  return {
    subject: subject.key,
    attribute,
    change,
    from: String(values[0]),
    to: String(values.at(-1)),
    count: String(values.length),
    values,
  };
}

/** How the server names a run. */
export function nameOf(change: Change, value: number): string {
  const text = value.toLocaleString("en", { maximumSignificantDigits: 10 });
  if (change === "multiply") return `× ${text}`;
  return change === "add" && value >= 0 ? `+${text}` : text;
}
