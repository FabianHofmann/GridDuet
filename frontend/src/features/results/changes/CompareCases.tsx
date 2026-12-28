import { useEffect } from "react";
import { callAction } from "../../../core/api";
import { drawChanges, useChanges, useIsDrawing } from "../../../core/changes";
import { EVERYTHING, showError, useStore } from "../../../core/store";
import { useTold } from "../../../core/view";
import { loading } from "../useResult";

/** Asks what differs between the two cases that the overview has in its colours. Shows nothing. */
export function CompareCases() {
  const { pair } = useChanges();
  const isDrawing = useIsDrawing();
  const networks = useStore((s) => s.session!.networks);
  const chosen = pair && [pair.before.network, pair.after.network];
  const isOpen = chosen === null || chosen.every((id) => networks.some((one) => one.id === id));
  /** Changes with what the answer depends on. */
  const read = JSON.stringify(
    networks.filter(({ id }) => chosen?.includes(id)).map(({ id, state_id, results_id }) => [id, state_id, results_id]),
  );
  useEffect(() => {
    if (!pair) return;
    if (!isOpen) return drawChanges(null);
    let current = true;
    loading.count += 1;
    callAction("explain_changes", { ...pair, limit: EVERYTHING })
      .then((data) => current && useChanges.setState({ data }))
      .catch((error) => {
        if (!current) return;
        // One of both may be gone.
        drawChanges(null);
        showError(error);
      })
      .finally(() => {
        loading.count -= 1;
      });
    return () => {
      current = false;
    };
  }, [pair, isOpen, read]);
  useTold("changes", pair && isDrawing ? { ...pair, draw: true } : undefined);
  return null;
}
