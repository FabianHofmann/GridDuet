import { markOf, refKey, type Element } from "../core/catalogue";
import { css, isLight, palette } from "../core/colors";
import { useTechnologyColors } from "../core/focus";
import type { Item } from "../core/generated";
import { useStore } from "../core/store";

const known = new WeakMap<Item[], Map<string, string>>();

/** The technology of these, or null if they have none, or several. */
function sharedTechnology(items: Item[], type: string, of: { name: string }[]): string | null {
  let carriers = known.get(items);
  if (!carriers) {
    carriers = new Map(items.map((item) => [refKey(item), String(item.values.carrier ?? "")]));
    known.set(items, carriers);
  }
  const [first, ...others] = new Set(of.map(({ name }) => carriers.get(refKey({ type, name })) ?? ""));
  return first && others.length === 0 ? first : null;
}

interface Props {
  type: Element["type"];
  symbol?: boolean;
  /** What it stands for, to give it the colour of their technology. */
  of?: { name: string }[];
}

/** The colour of a technology, or else of the type of component or composite, optionally with its symbol. */
export function TypeDot({ type, symbol = false, of }: Props) {
  const mark = markOf(type);
  const colorOf = useTechnologyColors();
  const carrier = useStore((s) => (of && type !== "Bus" && type !== "Load" ? sharedTechnology(s.items, type, of) : null));
  const color = (carrier && colorOf(carrier)) || palette().types[type];
  return (
    <i className="dot" style={{ background: css(color), color: isLight(color) ? "var(--on-light)" : undefined }}>
      {symbol && mark.symbol}
    </i>
  );
}
