import { useState } from "react";
import { caseChoices } from "../../../core/cases";
import type { AnalysisChoices } from "../../../core/generated";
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
  onChange: (changes: Partial<Content>) => void;
  onSave: () => Promise<boolean>;
  onClose: () => void;
}) {
  const { block, onChange: change, onSave, onClose } = props;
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
          placeholder={isText ? "None" : usualTitle(block)}
          onChange={(e) => change({ title: e.target.value })}
        />
      </label>
      {kind === "chart" && <ChartFields block={block} change={change} />}
      {kind === "chart" && <Compares block={block} change={change} />}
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
