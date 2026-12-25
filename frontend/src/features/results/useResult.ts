import { useEffect, useState } from "react";
import { callAction, type ActionName, type Arguments } from "../../core/api";
import type { Actions } from "../../core/generated";
import { inputsVersion, showError, useStore } from "../../core/store";
import { useSource } from "./source";

/** Call a reading action, and again when its arguments, or the results or inputs that it reads, change. */
export function useResult<N extends ActionName>(name: N, ...args: Arguments<N>) {
  const source = useSource();
  const read = useStore((s) =>
    source === "results" ? s.results : `${inputsVersion(s.session!)}/${s.session!.parts.period}`,
  );
  const asked = JSON.stringify(args);
  const [data, setData] = useState<Actions[N]["result"] | null>(null);
  /** The arguments that the data answers. */
  const [answered, setAnswered] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let current = true;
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
        showError(error);
      });
    return () => {
      current = false;
    };
  }, [name, asked, read]);
  return { data, failed, isCurrent: answered === asked };
}
