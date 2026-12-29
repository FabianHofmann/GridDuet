import { ChevronDown, ChevronUp, Sparkles } from "lucide-react";
import { useState } from "react";
import { useArea } from "../../core/area";
import { CATALOGUE } from "../../core/catalogue";
import { useCommands } from "../../core/commands";
import type { Change, Item, Preview, ProposalInfo, ValueChange } from "../../core/generated";
import { openPanel, useOpenRequest } from "../../core/opened";
import { SIGNS, isOnlyProposed, refKey } from "../../core/preview";
import { act, select, useStore } from "../../core/store";
import { TypeDot } from "../../ui/TypeDot";
import "./proposal.css";

/** A longer list cannot be read anyway. */
const MOST_ROWS = 200;

/** Shows what the agent wants to change, until the user applies or discards it. */
export function ProposalBar() {
  const proposal = useStore((s) => s.session!.proposal);
  return proposal && <Bar key={proposal.id} proposal={proposal} />;
}

function Bar({ proposal }: { proposal: ProposalInfo }) {
  const preview = useStore((s) => s.preview);
  const { group, drawing } = useArea();
  const [isOpen, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  useOpenRequest(
    (id) => id === "proposal",
    () => setOpen(true),
  );
  const { version, title, then, counts, dropped, parts, is_complete } = proposal;
  // Only what the views show can be applied.
  const isShown = preview?.version === version;
  const isEmpty = counts.added + counts.changed + counts.removed + parts.length === 0;
  const answer = async (run: () => Promise<boolean>) => {
    setBusy(true);
    await run();
    setBusy(false);
  };
  const discard = () => answer(() => act("discard_proposal"));
  const apply = () => answer(() => act("apply_proposal", { version }));
  const cannotApply = busy || !isShown || isEmpty;
  // data-agent: apply_proposal discard_proposal
  useCommands([
    { title: "Apply the proposed changes", section: "Network", words: "agent accept", isDisabled: cannotApply, run: apply },
    { title: "Discard the proposed changes", section: "Network", words: "agent reject", isDisabled: busy, run: discard },
  ]);

  return (
    <section className="proposal" aria-label="Proposed changes">
      <div className="proposal-head">
        <Sparkles />
        <div className="proposal-title">
          <strong>{title}</strong>
          <span className="counts">
            {(["added", "changed", "removed"] as const)
              .filter((kind) => counts[kind] > 0)
              .map((kind) => (
                <span key={kind} data-kind={kind}>
                  {SIGNS[kind]}
                  {counts[kind]} {kind}
                </span>
              ))}
            {parts.map((text) => (
              <span key={text}>{text}</span>
            ))}
            {isEmpty && <span className="muted">Nothing changes</span>}
            {!is_complete && <span className="muted">The agent is still working on it</span>}
            {then && <span className="muted">Next: {then}</span>}
          </span>
        </div>
        {group === "output" && drawing && (
          <button data-agent="open_panel.panel" className="quiet" onClick={() => openPanel(drawing)}>
            Show in the network
          </button>
        )}
        <button data-agent="open_panel.panel" className="quiet" aria-expanded={isOpen} onClick={() => setOpen(!isOpen)}>
          Details {isOpen ? <ChevronUp /> : <ChevronDown />}
        </button>
        <button data-agent="discard_proposal" disabled={busy} onClick={discard}>
          Discard
        </button>
        <button
          data-agent="apply_proposal"
          className="primary"
          disabled={cannotApply}
          onClick={apply}
        >
          {is_complete ? "Apply" : "Apply so far"}
        </button>
      </div>
      {dropped.length > 0 && (
        <p className="warning">
          Left out, because it does not fit the network now: {dropped.join("; ")}
        </p>
      )}
      {isShown && preview.findings.length > 0 && (
        <p className="warning" role="note">
          {preview.findings.join(" ")}
        </p>
      )}
      {isOpen && preview && <Changes preview={preview} />}
    </section>
  );
}

function Changes({ preview }: { preview: Preview }) {
  const { changes, items, overrides, override_values } = preview;
  const byKey = new Map(items.map((item) => [refKey(item), item]));
  return (
    <ul className="changes">
      {changes.slice(0, MOST_ROWS).map((change) => (
        <li key={refKey(change)}>
          <span className="sign" data-kind={change.kind} title={change.kind}>
            {SIGNS[change.kind]}
          </span>
          <TypeDot type={change.type} symbol />
          <button
            data-agent="select"
            className="link"
            disabled={isOnlyProposed(change)}
            title={`${change.type} ${change.name}`}
            onClick={() => select([change])}
          >
            {change.name}
          </button>
          <span className="values">{describe(change, byKey.get(refKey(change)))}</span>
        </li>
      ))}
      {changes.length > MOST_ROWS && (
        <li className="muted">and {changes.length - MOST_ROWS} more</li>
      )}
      {override_values.slice(0, MOST_ROWS).map(({ parameter, component, before, after }) => (
        <li key={`value ${parameter} ${component} ${before} ${after}`} className="override-change">
          <span className="sign" data-kind="changed" title="changed">
            {SIGNS.changed}
          </span>
          <span>
            {component}: {parameter} <s>{format(before)}</s> → <b>{format(after)}</b>
          </span>
        </li>
      ))}
      {override_values.length > MOST_ROWS && (
        <li className="muted">and {override_values.length - MOST_ROWS} more values</li>
      )}
      {overrides.map(({ name, kind, definition }) => (
        <li key={`override ${name}`} className="override-change">
          <span className="sign" data-kind={kind} title={kind}>
            {SIGNS[kind]}
          </span>
          <span>
            Custom constraint <b>{name}</b>
            <pre>{definition}</pre>
          </span>
        </li>
      ))}
    </ul>
  );
}

function describe(change: Change, item: Item | undefined) {
  if (change.kind === "removed") return `${change.type}, removed`;
  if (change.kind === "changed")
    return change.values.map((value) => (
      <span key={`${value.attribute} ${value.scenario}`}>
        {nameOf(value)} <s>{show(value, "before")}</s> → <b>{show(value, "after")}</b>
      </span>
    ));
  const values = Object.entries(item?.values ?? {});
  const main: readonly string[] = CATALOGUE[change.type].main_attributes;
  const rank = (name: string) => (main.includes(name) ? main.indexOf(name) : main.length);
  const differs = (name: string) => change.values.some(({ attribute }) => attribute === name);
  return [
    ...values
      .filter(([name]) => !differs(name))
      .sort(([a], [b]) => rank(a) - rank(b))
      .map(([name, value]) => (
        <span key={name}>
          {name} <b>{format(value)}</b>
        </span>
      )),
    ...change.values.map((value) => (
      <span key={`${value.attribute} ${value.scenario}`}>
        {nameOf(value)} <b>{show(value, "after")}</b>
      </span>
    )),
    ...(item?.series_attributes ?? []).filter((name) => !differs(name)).map((name) => <span key={name}>{name} ∿ over time</span>),
  ];
}

const nameOf = ({ attribute, scenario }: ValueChange) =>
  scenario === null ? attribute : `${attribute} in ${scenario}`;

const show = (value: ValueChange, side: "before" | "after") =>
  value[`series_${side}`] ? `∿ mean ${format(value[side])}` : format(value[side]);

function format(value: Item["values"][string] | undefined) {
  if (value === null || value === undefined || value === "") return "not set";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") return value.toLocaleString(undefined, { maximumSignificantDigits: 6 });
  return value === "inf" ? "∞" : value;
}
