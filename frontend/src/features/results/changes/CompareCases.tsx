import { useEffect } from "react";
import { callAction } from "../../../core/api";
import { caseChoices } from "../../../core/cases";
import { drawChanges, useChanges } from "../../../core/changes";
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
  const compared = JSON.stringify([session?.results?.cases ?? session?.parts.cases]);
  const network = session?.network.id;
  const { scenarios, periods } = session ? caseChoices(session, session.results !== null) : { scenarios: [], periods: [] };
  const hasCases = scenarios.length > 1 || periods.length > 1;
  const isWanted = hasCases && (isOpen || isDrawn);
  const read = `${resultsId}/${session && inputsVersion(session)}/${compared}`;

  // The choice in the panel lasts until others are compared.
  useEffect(() => useChanges.setState({ before: null, after: null }), [compared, network]);
  useEffect(() => {
    if (session && (!session.results || !hasCases)) drawChanges(false);
  }, [session?.results === null, hasCases]);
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
