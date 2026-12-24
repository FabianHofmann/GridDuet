import { CATALOGUE, type ComponentType } from "./generated";

export { CATALOGUE };
export const TYPES = Object.keys(CATALOGUE) as ComponentType[];

const attributes = (type: ComponentType): readonly string[] => CATALOGUE[type].main_attributes;

/** Connects two buses, like a line. */
export const isBranch = (type: ComponentType) => attributes(type).includes("bus0");
/** Belongs to one bus, like a generator. */
export const isAttached = (type: ComponentType) => attributes(type).includes("bus");
