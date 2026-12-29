import { TriangleAlert } from "lucide-react";
import type { NetworkCheck } from "../../core/generated";
import { select } from "../../core/store";
import { goTo } from "../../core/opened";
import { show } from "./drafts";

/** What is allowed, but hardly meant like this. The optimization itself does not tell. */
export function Findings({ findings, title = "Worth a look before you optimize" }: Pick<NetworkCheck, "findings"> & { title?: string }) {
  if (findings.length === 0) return null;
  return (
    <section className="findings" aria-label={title}>
      <h2>
        <TriangleAlert /> {title}
      </h2>
      <ul>
        {findings.map(({ about, name, names, type, text }) => (
          <li key={`${about} ${name} ${text}`}>
            {text}{" "}
            {about === "constraint" ? (
              <button data-agent="show_optimization.override" className="link" onClick={() => (goTo("optimization"), show({ override: name }))}>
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
