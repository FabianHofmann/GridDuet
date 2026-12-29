import { create } from "zustand";
import type { SessionState } from "./generated";
import { useStore } from "./store";

/** The network and scenarios for which the user has chosen to edit only the shown one. */
const useScope = create<{ chosenFor: string | null }>(() => ({ chosenFor: null }));

const identity = ({ network, parts }: SessionState) =>
  JSON.stringify([network.id, parts.scenarios.map(({ name }) => name)]);

/** Whether edits change only the shown scenario. Another network starts with all. */
export function useOnlyShown() {
  const current = useStore((s) => identity(s.session!));
  return useScope((s) => s.chosenFor) === current;
}

export const setOnlyShown = (onlyShown: boolean) =>
  useScope.setState({ chosenFor: onlyShown ? identity(useStore.getState().session!) : null });

/** What each edit of values sends along: the scenario that it changes, or null for all. */
export function editedScenario(): string | null {
  const { session } = useStore.getState();
  const isChosen = session && useScope.getState().chosenFor === identity(session);
  return isChosen ? session.parts.scenario : null;
}

/** Which scenarios an edit changes, in words. Null for a network without scenarios. */
export function useEditedScenarios(): string | null {
  const scenario = useStore((s) => s.session!.parts.scenario);
  const count = useStore((s) => s.session!.parts.scenarios.length);
  const onlyShown = useOnlyShown();
  if (scenario === null) return null;
  return onlyShown ? `only in ${scenario}` : `in all ${count} scenarios`;
}

/** The snapshots of the shown period. */
export const useResultSnapshots = () =>
  useStore(({ session }) => session!.results?.snapshots ?? session!.network.snapshots);
