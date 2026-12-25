import { markOf, type Element } from "../core/catalogue";

/** The colour of a type of component or of a composite, optionally with its symbol. */
export function TypeDot({ type, symbol = false }: { type: Element["type"]; symbol?: boolean }) {
  const mark = markOf(type);
  return (
    <i className="dot" style={{ background: mark.color }}>
      {symbol && mark.symbol}
    </i>
  );
}
