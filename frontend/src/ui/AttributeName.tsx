import type { Attribute } from "../core/generated";

/** Whether the name of PyPSA says something that the plain words do not. */
export const isOther = ({ name, label }: Pick<Attribute, "name" | "label">) => Boolean(label) && label!.toLowerCase() !== name;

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

/** In one line, with the unit behind the value. */
export const nameAndUnit = (of: Pick<Attribute, "name" | "label" | "unit"> | undefined, name: string) => ({
  name: of?.label ?? name,
  unit: of?.unit && of.unit !== "n/a" ? ` ${of.unit}` : "",
});

/** For a list to choose from, which has only text. */
export const inWords = (of: Pick<Attribute, "name" | "label">) =>
  isOther(of) ? `${of.label} (${of.name})` : (of.label ?? of.name);
