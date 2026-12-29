import { withUnsaved } from "../../core/unsaved";
import { act, settled } from "../../core/store";
import { toArguments, useSolver } from "./settings";

/** Optimize with the solver that the user has chosen, once all changes have arrived. */
export const optimize = () =>
  withUnsaved("Optimize", async () => {
    // A click on the button also ends the typing in a field, which then sends its value.
    if (await settled()) await act("optimize", toArguments(useSolver.getState()));
  });
