import { useEffect, useState } from "react";
import { caseChoices } from "../../../core/cases";
import { comparable, nameOf as nameOfCase, networksOf } from "../../../core/changes";
import type { AnalysisChoices, Block, OneCase } from "../../../core/generated";
import { useStore } from "../../../core/store";
import { shortTime } from "../../../ui/scale";
import { comparesComposites, groupingsOf, VIEWS, type Metric } from "../analysis/state";
import { usualGroups } from "../analysis/usual";
import { isCompared, namesOf, ofOneNetwork } from "../analysis/compared";
import { nameOf } from "../../../core/chosen";
import { useChosen } from "../../../core/useChosen";
import { useResult } from "../useResult";
import { isOfInputs, usualTitle, type Content } from "./content";

const CHARTS = ["bars", "time", "duration", "days", "table"] as const;

/** Change a block, or write a new one. */
export function BlockForm(props: {
  block: Content;
  /** What a comparison with another network said, which has the name of that. */
  kept: Block["kept"];
  onChange: (changes: Partial<Content>) => void;
  onSave: () => Promise<boolean>;
  onClose: () => void;
}) {
  const { block, kept, onChange: change, onSave, onClose } = props;
  const [isSaving, setSaving] = useState(false);
  const { kind } = block;
  const isText = kind === "text";
  const save = async () => {
    setSaving(true);
    if (await onSave()) onClose();
    else setSaving(false);
  };
  return (
    <form
      data-agent="edit_report.add edit_report.change"
      data-screen
      className="block-form"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) void save();
      }}
    >
      <label>
        Title
        <input
          data-agent="step"
          value={block.title}
          placeholder={isText ? "None" : usualTitle(block, kept)}
          onChange={(e) => change({ title: e.target.value })}
        />
      </label>
      {kind === "chart" && <ChartFields block={block} change={change} />}
      {kind === "chart" && <Compares block={block} change={change} />}
      {kind === "comparison" && <Pair block={block} kept={kept} change={change} />}
      {["numbers", "chart", "explanation"].includes(kind) && <Scope block={block} change={change} />}
      <label>
        {isText ? "Text" : "Note below"}
        <textarea
          data-agent="step"
          aria-label={isText ? "Text" : "Note below"}
          autoFocus={isText}
          rows={isText ? 8 : 2}
          placeholder="Markdown, such as **bold** or - for a list"
          value={block.text}
          onChange={(e) => change({ text: e.target.value })}
        />
      </label>
      <div className="block-form-end">
        <button className="primary" disabled={isSaving || (isText && !block.text.trim())}>
          Save
        </button>
        <button data-agent="step" type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

interface FieldsProps {
  block: Content;
  change: (changes: Partial<Content>) => void;
}

function ChartFields({ block, change }: FieldsProps) {
  const hasResults = useStore((s) => s.results !== null);
  const { data: inputs } = useResult("get_analysis_choices", { source: "inputs" });
  if (!hasResults) return inputs && <Fields block={block} change={change} all={[inputs]} />;
  return inputs && <WithResults block={block} change={change} inputs={inputs} />;
}

function WithResults({ inputs, ...props }: FieldsProps & { inputs: AnalysisChoices }) {
  const { data } = useResult("get_analysis_choices", { source: "results" });
  return data && <Fields {...props} all={[data, inputs]} />;
}

function Fields({ block, change, all }: FieldsProps & { all: AnalysisChoices[] }) {
  const choices = all.find(({ metrics }) => metrics.some(({ key }) => key === block.metric)) ?? all[0]!;
  const metric = choices.metrics.find(({ key }) => key === block.metric) ?? choices.metrics[0]!;
  const groups = groupingsOf(metric, choices);
  const areComposites = comparesComposites(metric, choices, block.components);
  const { groupBy: group, splitBy } = usualGroups(metric, block.chart, block.group_by, block.split_by, areComposites);
  const kinds = choices.groupings.find(({ key }) => key === "bus_carrier")?.values ?? [];
  const { bus_carrier: kind, ...others } = block.where ?? {};
  const canSplit = metric.is_sum && (block.chart === "bars" || block.chart === "table");
  return (
    <div className="block-fields">
      <label>
        Statistic
        <select
          data-agent="step"
          value={metric.key}
          onChange={(e) => {
            const next = all.flatMap(({ metrics }) => metrics).find(({ key }) => key === e.target.value)!;
            const isTime = ["time", "duration", "days"].includes(block.chart);
            // Another statistic may not have what the last one was grouped by.
            change({
              metric: next.key as Metric,
              chart: isTime && !next.over_time ? "bars" : block.chart,
              group_by: null,
              split_by: null,
              where: null,
              part: null,
            });
          }}
        >
          {all.map(({ metrics }, i) => (
            <optgroup key={i} label={i === all.length - 1 ? "Inputs" : "Results"}>
              {metrics.map(({ key, label }) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      <label>
        Chart
        <select
          data-agent="step"
          value={block.chart}
          onChange={(e) => change({ chart: e.target.value as Content["chart"], split_by: null, part: null })}
        >
          {CHARTS.map((key) => (
            <option key={key} value={key} disabled={["time", "duration", "days"].includes(key) && !metric.over_time}>
              {VIEWS[key]}
            </option>
          ))}
        </select>
      </label>
      <label>
        By
        <select
          data-agent="step"
          value={group}
          onChange={(e) =>
            change({ group_by: e.target.value, part: null, split_by: splitBy === e.target.value ? null : splitBy })
          }
        >
          {groups.map(({ key, label }) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {kinds.length > 1 && (
        <label>
          Energy carrier
          <select
            data-agent="step"
            value={kind?.length === 1 ? kind[0] : ""}
            onChange={(e) =>
              change({ where: { ...others, ...(e.target.value ? { bus_carrier: [e.target.value] } : {}) }, part: null })
            }
          >
            <option value="">All together</option>
            {kinds.map(({ key, label }) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
      {canSplit && (
        <label>
          Split by
          <select data-agent="step" value={splitBy ?? ""} onChange={(e) => change({ group_by: group, split_by: e.target.value || null })}>
            <option value="">Nothing</option>
            {groups
              .filter(({ key }) => key !== group)
              .map(({ key, label }) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
          </select>
        </label>
      )}
    </div>
  );
}

const whenOf = (snapshot: Content["snapshot"]) =>
  snapshot === null
    ? "in the whole period"
    : snapshot === "highest_price"
      ? "where the price is highest"
      : `at snapshot ${snapshot + 1}`;

/** Which scenarios and periods a chart compares: one, or what the statistics compare now. */
function Compares({ block, change }: FieldsProps) {
  const chosen = caseChoices(useStore((s) => s.session!), !isOfInputs(block)).cases;
  const cases = ofOneNetwork(chosen);
  const isSame = JSON.stringify(block.cases) === JSON.stringify(cases);
  const isSeveral = isCompared(cases);
  if (!block.cases && !isSeveral) return null;
  return (
    <div className="block-scope">
      <span>
        Shows <strong>{block.cases ? namesOf(block.cases).join(", ") : "the scenario and period that all views show"}</strong>
      </span>
      {isSeveral && !isSame && (
        <button data-agent="step" type="button" onClick={() => change({ cases })}>
          Compare {namesOf(cases).join(", ")}
        </button>
      )}
      {block.cases && (
        <button data-agent="step" type="button" onClick={() => change({ cases: null })}>
          Only what is shown
        </button>
      )}
    </div>
  );
}

/** The two cases of a comparison. */
function Pair(props: FieldsProps & { kept: Block["kept"] }) {
  const { kept } = props;
  const canCompare = useStore((s) => comparable(s.session!).length > 1);
  if (kept && kept.other === null)
    return <p className="muted">Open {kept.networks[1 - kept.own]} to compare it again, or to choose other cases.</p>;
  if (!canCompare) return <p className="muted">There is only one case now, so there are no others to choose.</p>;
  return <PairFields {...props} />;
}

function PairFields({ block, kept, change }: FieldsProps & { kept: Block["kept"] }) {
  const session = useStore((s) => s.session!);
  const { data } = useResult("explain_changes", { limit: 1 });
  useEffect(() => {
    // What it starts with is what it would take anyway, but now it can be seen and changed.
    if (data && !block.before && !block.after) change({ before: data.before, after: data.after });
  }, [data]);
  if (!data) return null;
  /** The report names no network, because its ids last only as long as the app is open. */
  const full = (one: OneCase | null, i: 0 | 1): OneCase => {
    const usual = kept ? networksOf(kept, session)?.[i] : session.network.id;
    return { ...one, network: one?.network ?? usual };
  };
  const chosen = [full(block.before, 0), full(block.after, 1)] as const;
  const isSame = (a: OneCase, b: OneCase) =>
    a.network === b.network && (a.scenario ?? null) === (b.scenario ?? null) && (a.period ?? null) === (b.period ?? null);
  const choose = (i: 0 | 1, next: OneCase) => {
    // Both, because one of them can be in a network that the report does not name.
    const [before, after] = i === 0 ? [next, chosen[1]] : [chosen[0], next];
    change({ before, after });
  };
  return (
    <div className="block-fields">
      {(["From", "To"] as const).map((label, side) => {
        const i = side as 0 | 1;
        const index = data.choices.findIndex((one) => isSame(one, chosen[i]));
        return (
          <label key={label}>
            {label}
            <select data-agent="step" aria-label={label} value={index} onChange={(e) => choose(i, data.choices[Number(e.target.value)]!)}>
              {index < 0 && (
                <option value={-1} disabled>
                  Not there any more
                </option>
              )}
              {data.choices.map((one, at) => (
                <option key={at} value={at} disabled={isSame(one, chosen[1 - i]!)}>
                  {nameOfCase(one)}
                </option>
              ))}
            </select>
          </label>
        );
      })}
    </div>
  );
}

/** What it is about: the whole network, or what is selected now. */
function Scope({ block, change }: FieldsProps) {
  const { refs, name } = useChosen();
  const moment = useStore((s) => s.moment);
  const { components, snapshot, kind } = block;
  const isSame = JSON.stringify(components ?? null) === JSON.stringify(refs);
  return (
    <div className="block-scope">
      <span>
        About <strong>{components?.length ? nameOf(components) : "the whole network"}</strong>
        {kind === "explanation" && `, ${whenOf(snapshot)}`}
      </span>
      {refs && !isSame && (
        <button data-agent="step" type="button" onClick={() => change({ components: refs })}>
          Use the selection, {name}
        </button>
      )}
      {components?.length ? (
        <button data-agent="step" type="button" onClick={() => change({ components: null })}>
          Whole network
        </button>
      ) : null}
      {kind === "explanation" && moment && moment.index !== snapshot && (
        <button data-agent="step" type="button" onClick={() => change({ snapshot: moment.index })}>
          Use {shortTime(moment.snapshot)}
        </button>
      )}
      {kind === "explanation" && snapshot !== "highest_price" && (
        <button data-agent="step" type="button" onClick={() => change({ snapshot: "highest_price" })}>
          Highest price
        </button>
      )}
      {kind === "explanation" && snapshot !== null && (
        <button data-agent="step" type="button" onClick={() => change({ snapshot: null })}>
          Whole period
        </button>
      )}
    </div>
  );
}
