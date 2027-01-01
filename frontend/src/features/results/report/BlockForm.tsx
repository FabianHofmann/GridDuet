import { useEffect, useRef, useState } from "react";
import { caseChoices } from "../../../core/cases";
import { comparable, nameOf as nameOfCase } from "../../../core/changes";
import type { AnalysisChoices, Block, OneCase, ShownCases } from "../../../core/generated";
import { useShortTime } from "../../../ui/useShortTime";
import { useStore } from "../../../core/store";
import { comparesComposites, fitsPer, fitsView, groupingsOf, lineGroups, LINES, LINES_BY, MOST, NO_CASES, RELATIVE, secondsOf, VIEWS, type LineValue, type Metric, type Per, type View } from "../analysis/state";
import { haveYears, PATHWAY } from "../analysis/years";
import { usualGroups } from "../analysis/usual";
import { forReport, namesOf } from "../analysis/compared";
import { nameOf } from "../../../core/chosen";
import { useChosen } from "../../../core/useChosen";
import { useResult } from "../useResult";
import { isOfInputs, SHOWN, usualTitle, type Content } from "./content";

const CHARTS = ["bars", "runs", "years", "time", "duration", "days", "map", "table"] as const;

/** Change a block, or write a new one. */
export function BlockForm(props: {
  block: Content;
  /** The sections, figures and tables that a text can refer to. */
  targets: Block[];
  /** What a comparison with another network said, which has the name of that. */
  kept: Block["kept"];
  /** The networks and runs of a chart that keeps its numbers. */
  keptChart: Block["kept_chart"];
  onChange: (changes: Partial<Content>) => void;
  onSave: () => Promise<boolean>;
  onClose: () => void;
}) {
  const { block, targets, kept, keptChart, onChange: change, onSave, onClose } = props;
  const [isSaving, setSaving] = useState(false);
  const { kind } = block;
  const isText = kind === "text";
  const isSection = kind === "section";
  const textName = isText ? "Text" : kind === "chart" ? "Rest of the caption" : "Note below";
  const words = useRef<HTMLTextAreaElement>(null);
  /** Where the cursor was in the text. */
  const refer = (id: string) => {
    const { selectionStart: from, selectionEnd: to } = words.current!;
    change({ text: `${block.text.slice(0, from)}[@${id}]${block.text.slice(to)}` });
  };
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
          autoFocus={isSection}
          placeholder={isText ? "None" : isSection ? "Such as Results" : usualTitle(block, kept, block.chart === "runs" ? keptChart?.over : null)}
          onChange={(e) => change({ title: e.target.value })}
        />
      </label>
      {isSection && (
        <label>
          Level
          <select data-agent="step" value={block.level ?? 1} onChange={(e) => change({ level: Number(e.target.value) as 1 | 2 })}>
            <option value={1}>A section, such as 2</option>
            <option value={2}>A part of the section above, such as 2.1</option>
          </select>
        </label>
      )}
      {kind === "chart" && <ChartFields block={block} change={change} />}
      {kind === "chart" && <Compares block={block} keptChart={keptChart} change={change} />}
      {kind === "comparison" && <Pair block={block} kept={kept} change={change} />}
      {["numbers", "chart", "explanation"].includes(kind) && <Scope block={block} change={change} />}
      {!isSection && (
        <label>
          Width
          <select data-agent="step" value={block.width ?? ""} onChange={(e) => change({ width: (e.target.value || null) as Content["width"] })}>
            <option value="">The whole page</option>
            <option value="half">Half, two beside each other</option>
          </select>
        </label>
      )}
      {!isSection && <label>
        {textName}
        <textarea
          data-agent="step"
          ref={words}
          aria-label={textName}
          autoFocus={isText}
          rows={isText ? 8 : 2}
          placeholder="Markdown, such as **bold** or - for a list"
          value={block.text}
          onChange={(e) => change({ text: e.target.value })}
        />
      </label>}
      {!isSection && targets.length > 0 && (
        <label className="block-refer">
          Refer to
          <select data-agent="step" value="" onChange={(e) => refer(e.target.value)}>
            <option value="" disabled>
              Choose a figure, table or section
            </option>
            {targets.map((one) => (
              <option key={one.id} value={one.id}>
                {one.label}{one.title && `: ${one.title}`}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="block-form-end">
        <button className="primary" disabled={isSaving || (isText && !block.text.trim()) || (isSection && !block.title.trim())}>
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
  // The inputs come last, and are the only ones without results.
  const isResult = choices !== all.at(-1);
  const inputs = new Set(all.at(-1)!.metrics.map(({ key }) => key));
  const isCase = choices.groupings.some(({ key, is_case }) => is_case && key === block.group_by);
  const sensitivity = useStore((s) => s.session!.sensitivity);
  const networks = useStore((s) => s.session!.networks);
  const charts = CHARTS.filter((key) => key === block.chart || ((key !== "runs" || sensitivity) && (key !== "years" || haveYears(networks))));
  // The runs are on the axis already, and a day pattern shows one case.
  const isMap = block.chart === "map";
  const groups = groupingsOf(metric, choices).filter(({ is_case, is_place }) => isMap ? is_place : !is_case || !NO_CASES.includes(block.chart));
  const areComposites = comparesComposites(metric, choices, block.components);
  const usual = usualGroups(metric, block.chart, block.group_by, block.split_by, areComposites);
  const [group, splitBy] = [isMap ? (block.group_by ?? "bus") : usual.groupBy, usual.splitBy];
  const relations = (Object.keys(RELATIVE) as Per[]).filter((key) => !block.second && fitsPer(metric, block.chart, key) && (key !== "reference" || block.cases?.difference));
  const kinds = choices.groupings.find(({ key }) => key === "bus_carrier")?.values ?? [];
  const { bus_carrier: kind, ...others } = block.where ?? {};
  const canSplit = metric.is_sum && ["bars", "table", "map"].includes(block.chart);
  const seconds = isMap && !block.cases?.difference ? secondsOf(metric, choices, splitBy) : [];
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
              chart: (isTime && !next.over_time) || (block.chart === "runs" && inputs.has(next.key)) ? "bars" : block.chart,
              ...(inputs.has(next.key) ? { lines: null, lines_by: null } : {}),
              group_by: null,
              split_by: null,
              where: null,
              per: null,
              second: null,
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
          aria-label="Chart"
          value={block.chart}
          onChange={(e) =>
            change({
              chart: e.target.value as Content["chart"],
              split_by: null,
              part: null,
              lines: null,
              lines_by: null,
              second: null,
              ...(e.target.value === "years" && block.cases?.difference ? { cases: { ...block.cases, difference: null, reference: null } } : {}),
              ...(["time", "duration", "days"].includes(e.target.value) ? { per: null, most: null } : {}),
              ...(isMap || e.target.value === "map" || group === PATHWAY || (isCase && NO_CASES.includes(e.target.value as View)) ? { group_by: null } : {}),
            })
          }
        >
          {charts.map((key) => (
            <option key={key} value={key} disabled={!fitsView(metric, key) || (key === "runs" && !isResult)}>
              {key === "runs" && sensitivity ? `Over ${sensitivity.title}` : VIEWS[key]}
            </option>
          ))}
        </select>
      </label>
      <label>
        {isMap ? "Place" : "By"}
        <select
          data-agent="step"
          value={group}
          onChange={(e) =>
            change({ group_by: e.target.value, part: null, split_by: splitBy === e.target.value ? null : splitBy })
          }
        >
          {block.chart === "years" && <option value={PATHWAY}>Pathway</option>}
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
          <select data-agent="step" value={splitBy ?? (isMap ? "carrier" : "")} onChange={(e) => change({ group_by: group, split_by: e.target.value || null, ...(secondsOf(metric, choices, e.target.value).some(({ key }) => key === block.second) ? {} : { second: null }) })}>
            {!isMap && <option value="">Nothing</option>}
            {groupingsOf(metric, choices)
              .filter(({ key, is_case }) => key !== group && (!isMap || !is_case))
              .map(({ key, label }) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
          </select>
        </label>
      )}
      {isMap && isResult && (
        <label>
          Lines
          <select data-agent="step" aria-label="Lines" value={block.lines ?? ""} onChange={(e) => change({ lines: (e.target.value || null) as LineValue | null, ...(e.target.value ? {} : { lines_by: null }) })}>
            <option value="">Only the grid</option>
            {Object.entries(LINES).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
      )}
      {isMap && block.lines && (
        <label>
          Lines by
          <select data-agent="step" value={block.lines_by ?? LINES_BY} onChange={(e) => change({ lines_by: e.target.value })}>
            {lineGroups(choices).map(({ key, label }) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
      {seconds.length > 0 && (
        <label>
          Below it
          <select data-agent="step" aria-label="Second statistic" value={block.second ?? ""} onChange={(e) => change({ second: (e.target.value || null) as Metric | null, per: null })}>
            <option value="">Nothing</option>
            {seconds.map(({ key, label }) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      )}
      {relations.length > 0 && (
        <label>
          Relative to
          <select data-agent="step" value={block.per ?? ""} onChange={(e) => change({ per: (e.target.value || null) as Per | null })}>
            <option value="">Nothing</option>
            {relations.map((key) => (
              <option key={key} value={key}>
                {RELATIVE[key]}
              </option>
            ))}
          </select>
        </label>
      )}
      {!["time", "duration", "days"].includes(block.chart) && group !== PATHWAY && (metric.is_sum || !isMap) && (
        <label>
          Show
          <select data-agent="step" value={block.most ?? ""} onChange={(e) => change({ most: Number(e.target.value) || null })}>
            <option value="">The largest</option>
            {[...new Set([...MOST, ...(block.most ? [block.most] : [])])].sort((a, b) => a - b).map((count) => (
              <option key={count} value={count}>
                The largest {count}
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

/** A map has one network, which can be another one than that of the report. */
function WhichNetwork({ block, keptChart, change }: FieldsProps & { keptChart: Block["kept_chart"] }) {
  const { networks, network } = useStore((s) => s.session!);
  const shown = keptChart?.ids[0] ?? block.cases?.networks[0] ?? network.id;
  return (
    <div className="block-fields">
      <label>
        Network
        <select data-agent="step" value={shown} onChange={(e) => change({ cases: Number(e.target.value) === network.id ? null : { ...SHOWN, networks: [Number(e.target.value)] } })}>
          {networks.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

/** What a chart compares: nothing, what it did before, or what the statistics compare now. */
function Compares({ block, keptChart, change }: FieldsProps & { keptChart: Block["kept_chart"] }) {
  const session = useStore((s) => s.session!);
  const cases = forReport(caseChoices(session, !isOfInputs(block)).cases, block.chart);
  const names = (all: ShownCases) => namesOf(all, session.networks).join(", ");
  const isSame = JSON.stringify(block.cases) === JSON.stringify(cases);
  // This chart always has the runs of the network, by default all of them.
  const isOverRuns = block.chart === "runs";
  if (block.chart === "map" && !cases?.difference && !block.cases?.difference && session.networks.length > 1) return <WhichNetwork block={block} keptChart={keptChart} change={change} />;
  // And this one all that has a year.
  const isOverYears = block.chart === "years";
  if (isOverRuns ? !keptChart : !block.cases && !cases && !isOverYears) return null;
  const now = keptChart ? keptChart.compares.join(", ") : block.cases ? names(block.cases) : isOverYears ? "all networks or periods with a year" : "the scenario and period that all views show";
  return (
    <div className="block-scope">
      <span>
        Shows <strong>{now}</strong>
      </span>
      {keptChart?.missing && <span className="muted">{keptChart.missing}</span>}
      {!isOverRuns && cases && !isSame && names(cases) !== now && (
        <button data-agent="step" type="button" onClick={() => change({ cases, ...(cases.difference ? { second: null } : {}) })}>
          Compare {names(cases)}
        </button>
      )}
      {!isOverRuns && block.cases && (
        <button data-agent="step" type="button" onClick={() => change({ cases: null })}>
          {isOverYears ? "All years" : "Only what is shown"}
        </button>
      )}
    </div>
  );
}

/** The two cases of a comparison. */
function Pair(props: FieldsProps & { kept: Block["kept"] }) {
  const { kept } = props;
  const canCompare = useStore((s) => comparable(s.session!).length > 1);
  if (kept?.ids.includes(null)) return <p className="muted">{kept.missing} Then you can choose other cases, too.</p>;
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
    const usual = kept ? kept.ids[i] : session.network.id;
    return { ...one, network: one?.network ?? usual };
  };
  const chosen = [full(block.before, 0), full(block.after, 1)] as const;
  const isSame = (a: OneCase, b: OneCase) =>
    a.network === b.network && (!a.run || !b.run || a.run === b.run) && (a.scenario ?? null) === (b.scenario ?? null) && (a.period ?? null) === (b.period ?? null);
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
  const shortTime = useShortTime();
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
