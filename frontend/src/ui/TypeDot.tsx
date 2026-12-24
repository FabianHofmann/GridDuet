import { CATALOGUE } from "../core/catalogue";
import type { ComponentType } from "../core/generated";

/** The colour of a component type, optionally with its symbol. */
export function TypeDot({ type, symbol = false }: { type: ComponentType; symbol?: boolean }) {
  return (
    <i className="dot" style={{ background: CATALOGUE[type].color }}>
      {symbol && CATALOGUE[type].symbol}
    </i>
  );
}
