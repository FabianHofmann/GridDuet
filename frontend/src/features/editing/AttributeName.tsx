import type { Attribute } from "../../core/generated";

/** What it is in plain words, and below that the name of PyPSA with the unit. */
export function AttributeName({ of }: { of: Pick<Attribute, "name" | "label" | "unit"> }) {
  const unit = of.unit && of.unit !== "n/a" ? of.unit : null;
  const isSame = !of.label || of.label.toLowerCase() === of.name;
  return (
    <>
      {of.label ?? of.name}
      {(!isSame || unit) && <small> {[isSame ? null : of.name, unit].filter(Boolean).join(" · ")}</small>}
    </>
  );
}

/** For a list to choose from, which has only text. */
export const inWords = ({ name, label }: Pick<Attribute, "name" | "label">) =>
  label && label.toLowerCase() !== name ? `${label} (${name})` : (label ?? name);
