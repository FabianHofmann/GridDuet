import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { visible } from "../../../core/colors";
import { INPUT_METRICS, type Block, type SetupSummary, type Shown, type ShownCases, type Statistics } from "../../../core/generated";
import { between } from "../../../core/cases";
import { namesOf } from "../../../core/changes";
import { explain } from "../../../core/explained";
import { useStore } from "../../../core/store";
import { format, formatShort, readable, shortTime } from "../../../ui/scale";
import { ChartView } from "../analysis/AnalysisPanel";
import { Tooltip, type OnTip, type ShownTip, type Tip } from "../analysis/parts";
import { resolve, setupOf, SetupContext, storeOf } from "../analysis/state";
import { ChangesAnswer } from "../changes/ChangesAnswer";
import { nameOf } from "../../../core/chosen";
import { Answer } from "../explain/Explain";
import { Figures } from "../Figures";
import { ProblemContext, SourceContext } from "../source";
import { useResult } from "../useResult";

export type Content = Omit<Block, "id" | "is_stale" | "at" | "kept">;

export const isOfInputs = ({ kind, metric }: Content) =>
  kind === "text" || kind === "setup" || (kind === "chart" && INPUT_METRICS.includes(metric ?? ""));

const placeOf = (components: Shown[] | null) => (components?.length ? nameOf(components) : "the whole network");

/** What a block is called that has no title of its own. */
export function usualTitle({ kind, metric, components, before, after }: Content, kept: Block["kept"] = null): string {
  const place = placeOf(components);
  const statistic = (metric ?? "chart").replaceAll("_", " ");
  return {
    text: "Text",
    setup: "Setup",
    numbers: `Results of ${place}`,
    chart: `${statistic[0]!.toUpperCase()}${statistic.slice(1)}${components?.length ? ` of ${place}` : ""}`,
    explanation: `What drives ${place}`,
    comparison: before && after ? `What changes ${between(before, after, kept?.networks ?? namesOf(before, after))}` : "What changes",
  }[kind];
}

export const Prose = ({ text }: { text: string }) => (
  <div className="prose">
    <Markdown
      remarkPlugins={[remarkGfm]}
      // A picture from the internet would tell its server who reads the report.
      disallowedElements={["img"]}
      components={{
        a: ({ href, children }) => (
          <a data-agent="page" href={href} target="_blank" rel="noreferrer">
            {children}
          </a>
        ),
      }}
    >
      {text}
    </Markdown>
  </div>
);

/** What a block shows. The numbers are always those of the last run. */
export function Shows(props: { block: Content; kept: Block["kept"]; at: number | null; onPart: (part: string) => void }) {
  const { block, kept, at, onPart } = props;
  const hasResults = useStore((s) => s.results !== null);
  const [problem, setProblem] = useState<string | null>(null);
  const known = JSON.stringify(block);
  const results = useStore((s) => s.results);
  useEffect(() => setProblem(null), [known, results]);
  const onProblem = useCallback(
    (error: unknown) => setProblem(error instanceof Error ? error.message : String(error)),
    [],
  );
  // Before the first run, a comparison is about the inputs.
  const isOfAny = isOfInputs(block) || block.kind === "comparison";
  if (!hasResults && !isOfAny) return <p className="muted">Optimize the network to see this.</p>;
  return (
    <ProblemContext value={onProblem}>
      {problem && <p className="warning">This cannot be shown any more. {problem}</p>}
      <SourceContext value={isOfInputs(block) || !hasResults ? "inputs" : "results"}>
        {block.kind === "setup" && <SetupTable />}
        {block.kind === "numbers" && <Numbers components={block.components} />}
        {block.kind === "chart" && <Chart key={known} block={block} onPart={onPart} />}
        {block.kind === "explanation" && <Explained components={block.components} snapshot={at} />}
        {block.kind === "comparison" && (kept ? <ChangesAnswer {...kept} /> : <Compared before={block.before} after={block.after} />)}
      </SourceContext>
    </ProblemContext>
  );
}

function Numbers({ components }: { components: Shown[] | null }) {
  const data = useResult("get_statistics", { components }).data as Statistics | null;
  return data && <Figures data={data} isWhole={!components?.length} />;
}

function Explained({ components, snapshot }: { components: Shown[] | null; snapshot: number | null }) {
  const { data } = useResult("explain_result", { components, snapshot });
  return (
    data && (
      <div className="explain">
        <p className="muted">{data.snapshot ? `At ${shortTime(data.snapshot)}` : "In the whole period"}</p>
        <Answer data={data} heading={placeOf(components)} />
      </div>
    )
  );
}

/** Two scenarios or periods of this network. What another one said is kept in the report. */
function Compared({ before, after }: Pick<Content, "before" | "after">) {
  const { data } = useResult("explain_changes", { before, after, limit: 1 });
  return data && <ChangesAnswer topics={data.topics} note={data.note} />;
}

/** Nothing in particular, so the scenario and the period that all views show. */
const SHOWN: ShownCases = { networks: [], runs: [], scenarios: [], expected: false, periods: [], total: false, difference: null, reference: null };

function Chart({ block, onPart }: { block: Content; onPart: (part: string) => void }) {
  const { metric, chart, group_by, split_by, where, part } = block;
  const components = block.components?.length ? block.components : null;
  const network = useStore((s) => s.session!.network.id);
  const source = isOfInputs(block) ? "inputs" : "results";
  const { data: choices } = useResult("get_analysis_choices", { source });
  const store = useMemo(
    () => storeOf(setupOf(network, { metric: metric!, chart, group_by, split_by, where, part }, components)),
    [],
  );
  // A click on another part of a day pattern stays in the report.
  useEffect(
    () => store.subscribe((now, before) => now.part && now.part !== before.part && onPart(now.part.key)),
    [store],
  );
  const [isEmpty, setEmpty] = useState(false);
  const [tip, setTip] = useState<ShownTip | null>(null);
  const onTip = useCallback<OnTip>(
    (event: { clientX: number; clientY: number } | null, content?: Tip) =>
      setTip(event && content ? { ...content, x: event.clientX, y: event.clientY } : null),
    [],
  );
  if (!choices) return null;
  const setup = resolve(store.getState(), choices, components);
  return (
    <SetupContext value={store}>
      <div className="report-chart" data-view={setup.view}>
        <ChartView
          choices={choices}
          setup={setup}
          only={components}
          wanted={block.cases ?? SHOWN}
          hint="Click a time to see in the overview what drives it"
          onMoment={explain}
          onTip={onTip}
          onEmpty={setEmpty}
        />
      </div>
      {isEmpty && components && <p className="muted">There is nothing of this in {nameOf(components)}.</p>}
      <Tooltip tip={tip} />
    </SetupContext>
  );
}

const number = (value: unknown) => (typeof value === "number" ? value : null);
const amount = (value: unknown, unit: string) => {
  if (value === "inf") return "unlimited";
  const known = number(value);
  if (known === null) return "–";
  const { factor, unit: name } = readable([known], unit);
  return `${formatShort(known / factor)} ${name}`;
};

function SetupTable() {
  const { data } = useResult("get_setup_summary");
  if (!data) return null;
  const { technologies: rows } = data;
  const some = (key: "marginal_cost" | "capital_cost" | "expandable") => rows.some((row) => row[key]);
  const columns: [string, boolean, (row: SetupSummary["technologies"][number]) => ReactNode][] = [
    ["Number", true, ({ count }) => count.toLocaleString()],
    ["Capacity before", true, ({ capacity, unit }) => amount(capacity, unit)],
    ["Can expand", some("expandable"), ({ expandable, count }) => (expandable === 0 ? "–" : expandable === count ? "yes" : `${expandable} of ${count}`)],
    ["Running cost", some("marginal_cost"), ({ marginal_cost }) => (marginal_cost === null ? "–" : format(number(marginal_cost) ?? 0, 2))],
    ["Cost of new capacity", some("capital_cost"), ({ capital_cost }) => (capital_cost === null ? "–" : formatShort(number(capital_cost) ?? 0))],
  ];
  const shown = columns.filter(([, isShown]) => isShown);
  return (
    <>
      <p>{inWords(data)}</p>
      {rows.length > 0 && (
        <table className="setup">
          <thead>
            <tr>
              <th>Technology</th>
              {shown.map(([title]) => (
                <th key={title} className="number">
                  {title}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={`${row.type}/${row.carrier}`}>
                <td>
                  <i className="dot" style={{ background: visible(row.color) }} /> {row.label} <small>{row.type}</small>
                </td>
                {shown.map(([title, , text]) => (
                  <td key={title} className="number">
                    {text(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {data.limits.length > 0 && (
        <ul>
          {data.limits.map(({ name, text }) => (
            <li key={name}>
              <strong>{name}</strong>: {text}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** The size of the network and its time in one or two sentences. */
export function inWords({ counts, snapshots, hours, demand }: SetupSummary): string {
  const several = (count: number, one: string, many: string) => `${count.toLocaleString()} ${count === 1 ? one : many}`;
  const size = [several(counts.Bus ?? 0, "bus", "buses")];
  if (counts.Line) size.push(several(counts.Line, "line", "lines"));
  if (counts.Transformer) size.push(several(counts.Transformer, "transformer", "transformers"));
  const { count, first, last } = snapshots;
  const time =
    count === 1
      ? `one snapshot, ${shortTime(first)}`
      : `${count.toLocaleString()} snapshots from ${shortTime(first)} to ${shortTime(last)}`;
  const weighted = number(hours) !== null && Math.abs(number(hours)! - count) > 1e-6 * count;
  const stands = weighted ? `, which stand for ${format(number(hours)!)} hours` : "";
  const needs = demand.map(({ bus_carrier, energy, unit }) => `${amount(energy, unit)}${bus_carrier ? ` of ${bus_carrier}` : ""}`);
  const used = needs.length ? ` The demand is ${needs.join(", ")}.` : "";
  return `The network has ${size.length > 1 ? `${size.slice(0, -1).join(", ")} and ${size.at(-1)}` : size[0]}. It covers ${time}${stands}.${used}`;
}
