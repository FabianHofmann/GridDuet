import { useEffect } from "react";
import { callAction } from "../../../core/api";
import { drawChanges, hasCases, useChanges } from "../../../core/changes";
import { useRequest } from "../../../core/opened";
import { EVERYTHING, inputsVersion, showError, useStore } from "../../../core/store";
import { useTold } from "../../../core/view";
import { loading } from "../useResult";
import { create } from "zustand";

/** Whether the panel is open, which needs the answer as the drawing does. */
export const usePanelOpen = create(() => ({ isOpen: false }));

/** Asks what differs between the two cases, for the panel and for the drawings. Shows nothing. */
export function CompareCases() {
  const { before, after, isDrawn, data } = useChanges();
  const { isOpen } = usePanelOpen();
  const session = useStore((s) => s.session);
  const resultsId = useStore((s) => s.resultsId);
  const cases = session?.parts.cases;
  /** Only what is compared, so that the choice stays while the views show another case. */
  const compared = JSON.stringify(
    [cases?.networks, cases?.scenarios, cases?.periods, cases?.difference].map((one) => (one && one.length > 1 ? one : null)),
  );
  const networks = JSON.stringify(session?.networks.map((n) => [n.id, n.name, n.state_id, n.results_id]));
  const shown = JSON.stringify([session?.network.id, session?.results?.scenario, session?.results?.period, session?.parts.scenario]);
  const isPossible = session !== null && hasCases(session);
  const isWanted = isPossible && (isOpen || isDrawn);
  const read = `${resultsId}/${session && inputsVersion(session)}/${compared}/${networks}/${shown}`;

  // The choice in the panel lasts until others are compared.
  useEffect(() => useChanges.setState({ before: null, after: null }), [compared]);
  useEffect(() => {
    if (session && (!session.results || !isPossible)) drawChanges(false);
  }, [session?.results === null, isPossible]);
  useRequest("show_changes", ({ before, after, draw }) =>
    useChanges.setState({ ...(before && after ? { before, after } : {}), isDrawn: draw ?? true }),
  );
  useEffect(() => {
    useChanges.setState({ isCurrent: false });
    if (!isWanted) return;
    let current = true;
    loading.count += 1;
    callAction("explain_changes", { before, after, limit: EVERYTHING })
      .then((next) => current && useChanges.setState({ data: next, isCurrent: true }))
      .catch((error) => {
        if (!current) return;
        // What was chosen may be gone. The usual choice is always there.
        if (before || after) return useChanges.setState({ before: null, after: null });
        useChanges.setState({ data: null, isDrawn: false });
        showError(error);
      })
      .finally(() => {
        loading.count -= 1;
      });
    return () => {
      current = false;
    };
  }, [isWanted, JSON.stringify([before, after]), read]);
  useTold("changes", isWanted && data ? { before: data.before, after: data.after, draw: isDrawn } : undefined);
  return null;
}
