import type { Attribute } from "./generated";

/** Whether the name of PyPSA says something that the plain words do not. */
export const isOther = ({ name, label }: Pick<Attribute, "name" | "label">) => Boolean(label) && label!.toLowerCase() !== name;

/** For a list to choose from, which has only text. */
export const inWords = (of: Pick<Attribute, "name" | "label">) =>
  isOther(of) ? `${of.label} (${of.name})` : (of.label ?? of.name);
