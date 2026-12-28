import { useEffect } from "react";
import { callAction } from "../../../core/api";
import { compare, drawChanges, hasNetworks, hasPeriods, useChanges, useIsDrawing, useOpenChanges, type By } from "../../../core/changes";
import type { SessionState } from "../../../core/generated";
import { useRequest } from "../../../core/opened";
import { EVERYTHING, showError, useStore } from "../../../core/store";
import { useTold } from "../../../core/view";
import { loading } from "../useResult";

/** What the answer depends on, beside what was chosen. */
function readBy(by: By, session: SessionState, chosen: (number | null | undefined)[] | null) {
  const { networks, network, parts, results } = session;
  const { cases } = parts;
  const counts = (id: number) => (by === "period" ? id === network.id : !chosen || chosen.includes(id));
  return [
    networks.filter(({ id }) => counts(id)).map(({ id, state_id, results_id }) => [id, state_id, results_id]),
    // The scenario and the period are those of the views, if they were not chosen.
    [parts.scenario, results?.scenario, by === "network" && [parts.period, results?.period]],
    chosen ? null : [network.id, by === "period" ? [cases.periods, parts.period, results?.period] : cases.networks],
  ];
}

/** Asks what differs between the two cases, for the open view and the drawing above it. Shows nothing. */
export function CompareCases() {
  const { by, chosen, answers } = useChanges();
  const isDrawing = useIsDrawing();
  const session = useStore((s) => s.session);
  const cases = session?.parts.cases;
  const pair = by && chosen[by];
  const isPossible = session !== null && by !== null && (by === "network" ? hasNetworks(session) : hasPeriods(session));

  // The choice in a view lasts until others are compared, or another network has the periods.
  const networks = JSON.stringify(cases?.networks.length ? cases.networks : []);
  const periods = JSON.stringify([cases?.periods, session?.network.id]);
  useEffect(() => void (cases && cases.networks.length > 1 && compare("network", null)), [networks]);
  useEffect(() => compare("period", null), [periods]);
  useRequest("show_changes", ({ by, before, after, draw }) => {
    if (by && before && after) compare(by, { before, after });
    drawChanges(draw ?? true);
  });

  const asked = isPossible
    ? JSON.stringify([by, pair, readBy(by, session, pair && [pair.before.network, pair.after.network])])
    : "";
  useEffect(() => {
    useChanges.setState({ asked });
    // The answer takes a while, so it is kept for when the view opens again.
    if (!by || !asked || answers[by]?.asked === asked) return;
    let current = true;
    loading.count += 1;
    callAction("explain_changes", { by, ...pair, limit: EVERYTHING })
      .then((data) => {
        if (current) useChanges.setState(({ answers }) => ({ answers: { ...answers, [by]: { data, asked } } }));
      })
      .catch((error) => {
        if (!current) return;
        // What was chosen may be gone. The usual choice is always there.
        if (pair) return compare(by, null);
        useChanges.setState(({ answers }) => ({ answers: { ...answers, [by]: undefined } }));
        showError(error);
      })
      .finally(() => {
        loading.count -= 1;
      });
    return () => {
      current = false;
    };
  }, [asked]);
  const data = useOpenChanges();
  useTold("changes", isPossible && data ? { by, before: data.before, after: data.after, draw: isDrawing } : undefined);
  return null;
}
