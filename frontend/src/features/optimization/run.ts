import { act } from "../../core/store";
import { load, toArguments } from "./settings";

/** Optimize with the settings that the user has chosen. */
export const optimize = () => act("optimize", toArguments(load()));
