import { useCallback, useEffect, useMemo, useState, type ComponentProps, type ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { visible } from "../../../core/colors";
import { INPUT_METRICS, type Block, type SetupSummary, type Shown, type ShownCases, type Statistics } from "../../../core/generated";
import { between } from "../../../core/cases";
import { keptNames, namesOf } from "../../../core/changes";
import { explain } from "../../../core/explained";
import { useShortTime } from "../../../ui/useShortTime";
import { useStore } from "../../../core/store";
import { format, formatShort, hasYears, readable, shortTime } from "../../../ui/scale";
import { ChartView } from "../analysis/AnalysisPanel";
import { Tooltip, type OnTip, type ShownTip, type Tip } from "../analysis/parts";
import { resolve, setupOf, SetupContext, storeOf, type Resolved } from "../analysis/state";
import { ChangesAnswer } from "../changes/ChangesAnswer";
import { nameOf } from "../../../core/chosen";
import { Answer } from "../explain/Explain";
import { Figures } from "../Figures";
import { AnswersContext, ProblemContext, SourceContext } from "../source";
import { useResult } from "../useResult";

export type Content = Omit<Block, "id" | "label" | "broken" | "is_stale" | "at" | "kept" | "kept_chart">;

export const isOfInputs = ({ kind, metric }: Content) =>
  kind === "section" || kind === "text" || kind === "setup" || (kind === "chart" && INPUT_METRICS.includes(metric ?? ""));

const placeOf = (components: Shown[] | null) => (components?.length ? nameOf(components) : "the whole network");

/** What a block is called that has no title of its own. */
export function usualTitle({ kind, metric, chart, second, components, before, after }: Content, kept: Block["kept"] = null, over: string | null = null): string {
  const place = placeOf(components);
  const statistic = chart === "sankey" ? "energy flows" : [metric ?? "chart", ...(second ? [second] : [])].join(" and ").replaceAll("_", " ");
  return {
    section: "Section",
    text: "Text",
    setup: "Setup",
    numbers: `Results of ${place}`,
    chart: `${statistic[0]!.toUpperCase()}${statistic.slice(1)}${components?.length ? ` of ${place}` : ""}${over ? ` over ${over}` : kind === "chart" && chart === "years" ? " over the years" : ""}`,
    explanation: `What drives ${place}`,
    comparison: before && after ? `What changes ${between(before, after, kept ? keptNames(kept) : namesOf(before, after))}` : "What changes",
  }[kind];
}

interface Node {
  type: string;
  value?: string;
  url?: string;
  children?: Node[];
}
const REFERENCE = /\[@([A-Za-z0-9_-]{1,40})\]/g;
const MISSING = "#missing";

/** `[@id]` becomes a link that says the number of the block, see `numbering.py`. */
const references = (labels: Record<string, string>) => () => (tree: Node) => {
  const visit = (node: Node) => {
    node.children = node.children?.flatMap((child) => {
      // A link cannot have another one inside.
      if (child.type === "link") return [child];
      if (child.type !== "text") return visit(child), [child];
      const parts = child.value!.split(REFERENCE);
      // Every second part is an id.
      return parts.flatMap((part, i): Node[] =>
        i % 2 === 0
          ? part ? [{ type: "text", value: part }] : []
          : [{ type: "link", url: labels[part] ? `#block-${part}` : MISSING, children: [{ type: "text", value: labels[part] ?? `[@${part}]` }] }],
      );
    });
  };
  visit(tree);
};
const NONE = {};

/** Go to a block of the report, or to its form, which can hide it. */
export function scrollToBlock(id: string, how: ScrollIntoViewOptions = { block: "start" }): HTMLElement | null {
  const block = document.getElementById(`block-${id}`);
  const shown = block?.offsetParent ? block : ((block?.nextElementSibling as HTMLElement | null) ?? null);
  shown?.scrollIntoView(how);
  return shown;
}

export const Prose = ({ text, labels = NONE }: { text: string; labels?: Record<string, string> }) => (
  <div className="prose">
    <Markdown
      remarkPlugins={[remarkGfm, references(labels)]}
      // A picture from the internet would tell its server who reads the report.
      disallowedElements={["img"]}
      components={{
        a: ({ href, children }) => href === MISSING ? (
          <span className="warning" title="There is no such part any more">{children}</span>
        ) : href?.startsWith("#block-") ? (
          <a
            data-agent="show_report_block.id"
            href={href}
            onClick={(event) => {
              event.preventDefault();
              scrollToBlock(href.slice("#block-".length), { block: "center", behavior: "smooth" });
            }}
          >
            {children}
          </a>
        ) : (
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

/** What a block shows. The numbers are those of the last run, unless it keeps some of other networks or runs. */
export function Shows(props: { id: string; block: Content; kept: Block["kept"]; keptChart: Block["kept_chart"]; at: number | null; onPart: (part: string) => void }) {
  const { id, block, kept, keptChart, at, onPart } = props;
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
  const isOfAny = isOfInputs(block) || block.kind === "comparison" || keptChart !== null;
  if (!hasResults && !isOfAny) return <p className="muted">Optimize the network to see this.</p>;
  return (
    <ProblemContext value={onProblem}>
      {problem && <p className="warning">This cannot be shown any more. {problem}</p>}
      <SourceContext value={isOfInputs(block) || (!hasResults && !keptChart) ? "inputs" : "results"}>
        {block.kind === "setup" && <SetupTable />}
        {block.kind === "numbers" && <Numbers components={block.components} />}
        {block.kind === "chart" &&
          (keptChart ? <KeptChart key={keptChart.key} id={id} block={block} about={keptChart} /> : <Chart key={known} block={block} onPart={onPart} />)}
        {block.kind === "explanation" && <Explained components={block.components} snapshot={at} />}
        {block.kind === "comparison" && (kept ? <ChangesAnswer topics={kept.topics} note={kept.note} /> : <Compared before={block.before} after={block.after} />)}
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
  const shortTime = useShortTime();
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
export const SHOWN: ShownCases = { networks: [], runs: [], scenarios: [], expected: false, periods: [], total: false, difference: null, reference: null };

/** What a chart draws, and the store for the choices of a click in it. */
function useSetupOf(block: Content) {
  const { metric, chart, group_by, split_by, where, per, most, lines, lines_by, second, part } = block;
  const components = block.components?.length ? block.components : null;
  const network = useStore((s) => s.session!.network.id);
  const store = useMemo(
    () => storeOf(setupOf(network, { metric: metric!, chart, group_by, split_by, where, per, most, lines, lines_by, second, part }, components)),
    [],
  );
  return { store, components };
}

function Chart({ block, onPart }: { block: Content; onPart: (part: string) => void }) {
  const { store, components } = useSetupOf(block);
  const network = useStore((s) => s.session!.network.id);
  const { data: choices } = useResult("get_analysis_choices", { source: isOfInputs(block) ? "inputs" : "results" });
  // A click on another part of a day pattern stays in the report.
  useEffect(
    () => store.subscribe((now, before) => now.part && now.part !== before.part && onPart(now.part.key)),
    [store],
  );
  if (!choices) return null;
  const setup = resolve(store.getState(), choices, components);
  return (
    <SetupContext value={store}>
      <Drawing choices={choices} setup={setup} only={components} wanted={block.chart === "years" ? { ...(block.cases ?? SHOWN), networks: [network] } : (block.cases ?? SHOWN)} hint="Click a time to see in the overview what drives it" onMoment={explain} />
    </SetupContext>
  );
}

/** About the room that the text above a chart and each of its panes need. */
const [HEAD, PANE] = [40, 150];

/** It compares networks or runs, and shows the numbers of when it was made. */
function KeptChart({ id, block, about }: { id: string; block: Content; about: NonNullable<Block["kept_chart"]> }) {
  const network = useStore((s) => s.session!.network.id);
  const { store, components } = useSetupOf(block);
  const { data } = useResult("get_report", { numbers_of: id });
  const kept = data?.numbers;
  if (!kept) return null;
  const { choices, group_by, split_by, analysis, over_time, flows } = kept;
  const setup: Resolved = {
    metric: choices.metrics[0]!,
    view: block.chart,
    groupBy: group_by,
    splitBy: split_by,
    place: group_by,
    where: block.where ?? {},
    per: block.per,
    most: block.most,
    lines: block.lines,
    linesBy: block.lines_by,
    second: block.second,
    filters: 0,
    carrier: null,
    carriers: [],
  };
  // The page says which scenario and period the others show, but this one stays as it was.
  const { scenarios, expected, periods, total } = kept.cases;
  const single = [
    // Of several networks, the chart itself has the names.
    about.networks.length === 1 && about.ids[0] !== network && about.networks[0],
    scenarios.length === 1 && !expected && group_by !== "scenario" && `the scenario ${scenarios[0]}`,
    periods.length === 1 && !total && group_by !== "period" && `the period ${periods[0]}`,
  ].filter(Boolean);
  const count = over_time?.cases.length ?? 1;
  const rows = Math.ceil(count / (count > 3 ? 2 : 1));
  return (
    <SetupContext value={store}>
      <AnswersContext value={{ get_analysis: analysis ?? undefined, get_analysis_over_time: over_time ?? undefined, get_energy_flows: flows ?? undefined }}>
        {single.length > 0 && <p className="muted">Shows {single.join(" and ")}.</p>}
        <Drawing choices={choices} setup={setup} only={components} wanted={kept.cases} hint={null} kept={kept} height={rows > 1 ? HEAD + rows * PANE : undefined} />
      </AnswersContext>
    </SetupContext>
  );
}

function Drawing({ height, ...props }: Omit<ComponentProps<typeof ChartView>, "onTip" | "onEmpty"> & { height?: number }) {
  const { setup, only } = props;
  const [isEmpty, setEmpty] = useState(false);
  const [tip, setTip] = useState<ShownTip | null>(null);
  const onTip = useCallback<OnTip>(
    (event: { clientX: number; clientY: number } | null, content?: Tip) =>
      setTip(event && content ? { ...content, x: event.clientX, y: event.clientY } : null),
    [],
  );
  return (
    <>
      <div className="report-chart" data-view={setup.view} style={{ height }}>
        <ChartView {...props} isFixed onTip={onTip} onEmpty={setEmpty} />
      </div>
      {isEmpty && only && <p className="muted">There is nothing of this in {nameOf(only)}.</p>}
      <Tooltip tip={tip} />
    </>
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
      {data.sources.length > 0 && (
        <p>
          Data:{" "}
          {data.sources.map(({ dataset, name, version, licence, link }, i) => (
            <span key={dataset}>
              {i > 0 && ", "}
              <a data-agent="get_setup_summary" href={link} target="_blank" rel="noreferrer">
                {name}
              </a>{" "}
              {version} (licence: {licence})
            </span>
          ))}
          .
        </p>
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
  const withYear = hasYears(first, last);
  const time =
    count === 1
      ? `one snapshot, ${shortTime(first)}`
      : `${count.toLocaleString()} snapshots from ${shortTime(first, withYear)} to ${shortTime(last, withYear)}`;
  const weighted = number(hours) !== null && Math.abs(number(hours)! - count) > 1e-6 * count;
  const stands = weighted ? `, which stand for ${format(number(hours)!)} hours` : "";
  const needs = demand.map(({ bus_carrier, energy, unit }) => `${amount(energy, unit)}${bus_carrier ? ` of ${bus_carrier}` : ""}`);
  const used = needs.length ? ` The demand is ${needs.join(", ")}.` : "";
  return `The network has ${size.length > 1 ? `${size.slice(0, -1).join(", ")} and ${size.at(-1)}` : size[0]}. It covers ${time}${stands}.${used}`;
}
