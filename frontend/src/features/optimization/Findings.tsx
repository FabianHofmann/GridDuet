import { TriangleAlert } from "lucide-react";
import type { NetworkCheck } from "../../core/generated";
import { select } from "../../core/store";
import { show } from "./drafts";

/** What is allowed, but hardly meant like this. The optimization itself does not tell. */
export function Findings({ findings }: Pick<NetworkCheck, "findings">) {
  if (findings.length === 0) return null;
  return (
    <section className="findings" aria-label="Worth a look before you optimize">
      <h2>
        <TriangleAlert /> Worth a look before you optimize
      </h2>
      <ul>
        {findings.map(({ about, name, names, type, text }) => (
          <li key={`${about} ${name} ${text}`}>
            {text}{" "}
            {about === "constraint" ? (
              <button data-agent="show_optimization.override" className="link" onClick={() => show({ override: name })}>
                Open it
              </button>
            ) : (
              <button
                data-agent="select"
                className="link"
                onClick={() => select((names ?? [name]).map((name) => ({ type: type ?? (about === "limit" ? "GlobalConstraint" : "Bus"), name })))}
              >
                Select {names && names.length > 1 ? "them" : name}
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
