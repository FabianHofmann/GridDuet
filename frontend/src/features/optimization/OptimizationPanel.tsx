import { BookOpen, Plus, Repeat, SlidersHorizontal, Workflow } from "lucide-react";
import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { OverrideInfo, Overrides } from "../../core/generated";
import { useRequest } from "../../core/opened";
import { SIGNS } from "../../core/preview";
import { inputsVersion, showError, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { Editor } from "./Editor";
import { Formulation } from "./Formulation";
import { Findings } from "./Findings";
import { Limits } from "./Limits";
import { inWords } from "./Outcome";
import { useCheck } from "./check";
import { SensitivityPage } from "./SensitivityPage";
import { WorkflowPage } from "./WorkflowPage";
import { SettingsPage } from "./SettingsPage";
import { TIME, useNetworkSettings } from "./network";
import { enter, show, startNew, useConstraints } from "./drafts";
import "./constraints.css";

/** What PyPSA optimizes and how: its arguments, the solver, and the constraints of the user. */
export default function OptimizationPanel() {
  const version = useStore((s) => inputsVersion(s.session!));
  const network = useStore((s) => s.session!.network.id);
  const [found, setFound] = useState<Overrides | null>(null);
  const proposed = useStore((s) => s.preview?.overrides) ?? [];
  const { open, drafts, search, kind } = useConstraints();
  const check = useCheck();
  const sensitivity = useStore((s) => s.session!.sensitivity);
  const workflow = useStore((s) => s.session!.workflow);
  useEffect(() => enter(network), [network]);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_overrides").then((next) => isCurrent && setFound(next), showError);
    return () => {
      isCurrent = false;
    };
  }, [version]);
  useRequest("show_optimization", ({ part, override, search = "", kind = "constraints" }) => {
    enter(network);
    if (override) show({ override });
    else if (part === "formulation") useConstraints.setState({ open: "formulation", search, kind });
    else show(part === "sensitivity" || part === "workflow" ? part : "settings");
  });
  const changed = useNetworkSettings((s) => s.found?.changed.filter((name) => !TIME.includes(name)).length ?? 0);

  const own = found?.overrides ?? [];
  const name = open !== null && typeof open === "object" && "override" in open ? open.override : null;
  const draftKey = open !== null && typeof open === "object" && "draft" in open ? open.draft : name;
  // New ones, and those whose constraint is gone, for example after undo.
  const unsaved = Object.entries(drafts).filter(([key]) => !own.some((o) => o.name === key));
  const draft = unsaved.find(([key]) => key === draftKey)?.[0];
  const chosen = own.find((o) => o.name === name);
  const proposal = proposed.find((o) => o.name === name);
  const isNew = open === "new";
  const isSettings = open === null || open === "settings";
  useTold("optimization", {
    part: isSettings || open === "formulation" || open === "sensitivity" || open === "workflow" ? (open ?? "settings") : null,
    override: name,
    ...(open === "formulation" ? { search, kind } : {}),
    is_editing: Object.keys(drafts).length > 0,
  });
  if (!found) return null;

  return (
    <section className="view constraints" aria-label="Optimization">
      <div className="constraints-list">
        <button
          data-agent="show_optimization.part"
          className="entry"
          aria-pressed={isSettings}
          onClick={() => show("settings")}
        >
          <span>
            <SlidersHorizontal /> Settings
          </span>
          <small>{changed > 0 ? `${changed} changed` : "arguments and solver"}</small>
        </button>
        <button
          data-agent="show_optimization.part"
          className="entry"
          aria-pressed={open === "sensitivity"}
          onClick={() => show("sensitivity")}
        >
          <span>
            <Repeat /> Sensitivity
          </span>
          <small>{sensitivity ? `${sensitivity.title}, ${sensitivity.runs.length} runs` : "one value, several runs"}</small>
        </button>
        <button
          data-agent="show_optimization.part"
          className="entry"
          aria-pressed={open === "workflow"}
          onClick={() => show("workflow")}
        >
          <span>
            <Workflow /> Workflow
          </span>
          <small>{workflow ? workflow.runs.map(({ name }) => name).join(", ") : "several stages, one after the other"}</small>
        </button>
        <Limits check={check} />
        <h3>
          Custom constraints
          <button
            data-agent="set_override"
            className="quiet icon"
            aria-label="New constraint"
            title="New constraint"
            onClick={() => show("new")}
          >
            <Plus />
          </button>
        </h3>
        {own.map((override) => {
          const mark = proposed.find((o) => o.name === override.name)?.kind;
          return (
            <button
              data-agent="show_optimization.override"
              key={override.name}
              className="entry"
              aria-pressed={override.name === name}
              onClick={() => show({ override: override.name })}
            >
              <span>
                {mark && <Sign kind={mark} />}
                {override.name}
                {drafts[override.name] && <i title="Not saved yet"> •</i>}
              </span>
              <small className={override.findings.length > 0 ? "warning-text" : ""}>
                {override.findings.length > 0 ? "may have no effect" : summary(override)}
              </small>
            </button>
          );
        })}
        {proposed
          .filter((o) => o.kind === "added")
          .map((o) => (
            <button
              data-agent="show_optimization.override"
              key={`proposed ${o.name}`}
              className="entry"
              aria-pressed={o.name === name}
              onClick={() => show({ override: o.name })}
            >
              <span>
                <Sign kind="added" />
                {o.name}
              </span>
              <small>proposed by the agent</small>
            </button>
          ))}
        {unsaved.map(([key, { name }]) => (
          <button
            data-agent="step"
            key={`draft ${key}`}
            className="entry"
            aria-pressed={key === draftKey}
            onClick={() => show(key.startsWith(":") ? { draft: key } : { override: key })}
          >
            <span>
              {name || "New constraint"}
              <i title="Not saved yet"> •</i>
            </span>
            <small>not saved yet</small>
          </button>
        ))}
        {own.length === 0 && unsaved.length === 0 && <p className="muted">None yet.</p>}
        <button
          data-agent="show_optimization.part"
          className="entry formulation-entry"
          aria-pressed={open === "formulation"}
          onClick={() => show("formulation")}
        >
          <span>
            <BookOpen /> Formulation
          </span>
          <small>all that PyPSA optimizes</small>
        </button>
      </div>
      <div className="constraints-main">
        {found.problem && !isSettings && (
          <p className="warning" role="alert">
            PyPSA cannot use these constraints: {found.problem} Check all of them. Saving one accepts
            the others as they are, too.
          </p>
        )}
        {proposal && (
          <div className="proposed-override">
            <h2>
              <Sign kind={proposal.kind} />
              {proposal.name}
            </h2>
            <p className="muted">
              {proposal.kind === "removed"
                ? "The agent proposes to remove this. "
                : "The agent proposes this. "}
              Apply or discard it in the bar above.
            </p>
            <pre>{proposal.definition}</pre>
          </div>
        )}
        {isSettings && check && <Findings findings={check.findings} />}
        {isSettings ? (
          <SettingsPage key={network} />
        ) : open === "sensitivity" ? (
          <SensitivityPage key={network} />
        ) : open === "workflow" ? (
          <WorkflowPage key={network} />
        ) : open === "formulation" ? (
          <Formulation version={version} />
        ) : chosen && !proposal ? (
          <Editor
            key={`${network} ${chosen.name}`}
            id={chosen.name}
            override={chosen}
            isBroken={found.problem !== null}
            outcome={inWords(check, chosen.name)}
          />
        ) : draft !== undefined && !proposal ? (
          <Editor key={`${network} ${draft}`} id={draft} override={null} isBroken={false} outcome={null} />
        ) : (
          isNew && <Start examples={found.examples} />
        )}
        {name && !chosen && !proposal && draft === undefined && (
          <p className="muted gone">There is no constraint “{name}” now.</p>
        )}
      </div>
    </section>
  );
}

const Sign = ({ kind }: { kind: keyof typeof SIGNS }) => (
  <span className="sign" data-kind={kind} title={`${kind}, proposed by the agent`}>
    {SIGNS[kind]}
  </span>
);

function summary({ effects }: OverrideInfo) {
  const count = (kind: string, effect: string) =>
    effects.filter((e) => e.effect === effect && (kind === "") === (e.kind !== "parameters")).length;
  return (["adds", "changes", "removes"] as const)
    .filter((effect) => count("", effect) > 0)
    .map((effect) => `${effect} ${count("", effect)}`)
    .join(", ");
}

function Start({ examples }: Pick<Overrides, "examples">) {
  return (
    <div className="constraints-start">
      <h2>New constraint</h2>
      <p className="muted">
        PyPSA has many constraints already, such as the balance at each bus. Add your own, or change
        and remove those of PyPSA. They are saved with the network, and each optimization uses them.
      </p>
      <p>Start with an example:</p>
      <ul>
        {examples.map(({ name, title, definition }) => (
          <li key={name}>
            <button data-agent="set_override" onClick={() => startNew(name, definition)}>
              {title}
            </button>
          </li>
        ))}
      </ul>
      <p className="muted">
        Or describe it to the agent, such as “Lignite may produce at most 20 GWh”.
      </p>
    </div>
  );
}
