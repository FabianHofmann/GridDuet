import { isOther } from "../../core/attributes";
import type { Attribute } from "../../core/generated";

/** What it is in plain words, and below that the name of PyPSA with the unit. */
export function AttributeName({ of }: { of: Pick<Attribute, "name" | "label" | "unit"> }) {
  const unit = of.unit && of.unit !== "n/a" ? of.unit : null;
  const isSame = !isOther(of);
  return (
    <>
      {of.label ?? of.name}
      {(!isSame || unit) && <small> {[isSame ? null : of.name, unit].filter(Boolean).join(" · ")}</small>}
    </>
  );
}
