import { useEffect, useState } from "react";
import { callAction, type ActionName, type Arguments } from "../../core/api";
import type { Actions } from "../../core/generated";
import { inputsVersion, useStore } from "../../core/store";
import { useAnswers, useProblem, useSource } from "./source";

/** How many answers the views wait for. A file of the page must not come before them. */
export const loading = { count: 0 };

/** Call a reading action, and again when its arguments, or the results or inputs that it reads, change. */
export function useResult<N extends ActionName>(name: N, ...args: Arguments<N>) {
  const source = useSource();
  const onProblem = useProblem();
  const kept = (useAnswers()?.[name] ?? null) as Actions[N]["result"] | null;
  const isKept = kept !== null;
  const read = useStore((s) =>
    source === "results" ? s.results : `${inputsVersion(s.session!)}/${s.session!.parts.period}`,
  );
  // What a chart compares can change while another network is shown.
  const compared = useStore(({ session }) =>
    session!.networks.length > 1
      ? JSON.stringify([session!.parts.cases.networks, session!.networks])
      : (session!.currency ?? ""),
  );
  const asked = JSON.stringify(args);
  const [data, setData] = useState<Actions[N]["result"] | null>(null);
  /** The arguments that the data answers. */
  const [answered, setAnswered] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (isKept) return;
    let current = true;
    loading.count += 1;
    callAction(name, ...args)
      .then((next) => {
        if (!current) return;
        setData(next);
        setAnswered(asked);
        setFailed(false);
      })
      .catch((error) => {
        if (!current) return;
        // Old numbers would look like an answer to the new question.
        setData(null);
        setFailed(true);
        onProblem(error);
      })
      .finally(() => {
        loading.count -= 1;
      });
    return () => {
      current = false;
    };
  }, [name, asked, read, compared, isKept]);
  if (isKept) return { data: kept, failed: false, isCurrent: true };
  return { data, failed, isCurrent: answered === asked };
}
