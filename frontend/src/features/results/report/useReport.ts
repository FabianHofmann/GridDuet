import { useEffect, useState } from "react";
import { callAction } from "../../../core/api";
import type { Report } from "../../../core/generated";
import { showError, useStore } from "../../../core/store";

/** The last answer, because the page, its outline and the way back to it all need the same. */
let last: { asked: string; answer: Promise<Report | null> } | null = null;

function read(asked: string) {
  if (last?.asked !== asked) {
    const answer = callAction("get_report") as Promise<Report | null>;
    const mine = { asked, answer };
    last = mine;
    // It may work the next time.
    answer.catch(() => last === mine && (last = null));
  }
  return last!.answer;
}

/** The report, or null without one. It is read again whenever somebody changes it. */
export function useReport(isWanted = true) {
  const asked = useStore((s) => {
    const { network, notes_id, networks } = s.session!;
    // What compares networks or runs says whether they have changed since.
    return JSON.stringify([network.id, notes_id, s.resultsId, networks.map(({ id, name, state_id, results_id }) => [id, name, state_id, results_id])]);
  });
  const network = useStore((s) => s.session!.network.id);
  const [report, setReport] = useState<{ network: number; found: Report | null } | null>(null);
  useEffect(() => {
    if (!isWanted) return;
    let isCurrent = true;
    read(asked)
      .then((found) => isCurrent && setReport({ network, found }))
      .catch((error: unknown) => isCurrent && showError(error));
    return () => {
      isCurrent = false;
    };
  }, [asked, isWanted]);
  return report?.network === network ? report : null;
}
