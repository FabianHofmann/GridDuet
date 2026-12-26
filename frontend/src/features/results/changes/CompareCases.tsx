import { useEffect, useRef } from "react";
import { callAction } from "../../../core/api";
import { hasCases, useIsDrawing, useChanges } from "../../../core/changes";
import { useRequest } from "../../../core/opened";
import { EVERYTHING, showError, useStore } from "../../../core/store";
import { useTold } from "../../../core/view";
import { loading } from "../useResult";

/** Asks what differs between the two cases, for the view and the drawing above it. Shows nothing. */
export function CompareCases() {
  const { before, after, isOpen, data } = useChanges();
  const isDrawing = useIsDrawing();
  const session = useStore((s) => s.session);
  const cases = session?.parts.cases;
  /** Only what is compared, so that the choice stays while the views show another case. */
  const compared = JSON.stringify(
    [cases?.networks, cases?.scenarios, cases?.periods, cases?.difference].map((one) => (one && one.length > 1 ? one : null)),
  );
  const networks = session?.networks ?? [];
  const chosen = before && after ? [before.network, after.network] : null;
  /** Changes with what the answer depends on. It lists the cases of all networks, and those come from the last run. */
  const read = JSON.stringify([
    networks.map(({ id, state_id, results_id, scenarios, periods }) => [
      id,
      scenarios,
      periods,
      results_id,
      !chosen || chosen.includes(id) ? state_id : null,
    ]),
    chosen ? null : [compared, session?.network.id],
  ]);
  const isPossible = session !== null && hasCases(session);
  const isWanted = isPossible && isOpen;

  // The choice in the panel lasts until others are compared.
  useEffect(() => useChanges.setState({ before: null, after: null }), [compared]);
  useRequest("show_changes", ({ before, after, draw }) =>
    useChanges.setState({ ...(before && after ? { before, after } : {}), isDrawn: draw ?? true }),
  );
  const asked = JSON.stringify([before, after, read]);
  const answered = useRef<string>(null);
  useEffect(() => {
    // The answer takes a while, so keep it for when the view opens again.
    const isKnown = answered.current === asked;
    useChanges.setState({ isCurrent: isKnown });
    if (!isWanted || isKnown) return;
    let current = true;
    loading.count += 1;
    callAction("explain_changes", { before, after, limit: EVERYTHING })
      .then((next) => {
        if (!current) return;
        answered.current = asked;
        useChanges.setState({ data: next, isCurrent: true });
      })
      .catch((error) => {
        if (!current) return;
        // What was chosen may be gone. The usual choice is always there.
        if (before || after) {
          const ids = useStore.getState().session?.networks.map(({ id }) => id) ?? [];
          const left = [before, after].map((one) => (one?.network != null && ids.includes(one.network) ? one : null));
          const isGone = left.includes(null) && left.some(Boolean);
          return useChanges.setState(isGone ? { before: left[0], after: left[1] } : { before: null, after: null });
        }
        answered.current = null;
        useChanges.setState({ data: null });
        showError(error);
      })
      .finally(() => {
        loading.count -= 1;
      });
    return () => {
      current = false;
    };
  }, [isWanted, asked]);
  useTold("changes", isWanted && data ? { before: data.before, after: data.after, draw: isDrawing } : undefined);
  return null;
}
