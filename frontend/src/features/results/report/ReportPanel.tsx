import {
  ArrowDown, ArrowUp, ChartColumn, FileDown, Heading, GitCompareArrows, Lightbulb, MessageCircleQuestion, Pencil, Printer, Sigma, SlidersHorizontal, SquareArrowOutUpRight, Trash2, Type, Undo2,
} from "lucide-react";
import { Fragment, useEffect, useRef, useState } from "react";
import { askAgent } from "../../../core/ask";
import { caseChoices } from "../../../core/cases";
import { comparable } from "../../../core/changes";
import { useCommands } from "../../../core/commands";
import { withKeys } from "../../../core/keys";
import { notify } from "../../../core/notice";
import type { Block, NewBlock, Report } from "../../../core/generated";
import { useRequest } from "../../../core/opened";
import { act, showError, useResultsReady, useStore } from "../../../core/store";
import { useTold } from "../../../core/view";
import { useChosen } from "../../../core/useChosen";
import { loading } from "../useResult";
import { BlockForm } from "./BlockForm";
import { isOfInputs, Prose, scrollToBlock, Shows, usualTitle, type Content } from "./content";
import { changeForm, changesOf, closeForm, formKey, openForm, useForms } from "./forms";
import { print, saveHtml } from "./save";
import { headingOf, rowsOfMaps } from "./sections";
import { BesideContext } from "../analysis/beside";
import { useReport } from "./useReport";
import "../results.css";
import "./report.css";

const EMPTY: Omit<Content, "kind"> = {
  title: "",
  level: null,
  text: "",
  components: null,
  snapshot: null,
  metric: null,
  chart: "bars",
  group_by: null,
  split_by: null,
  where: null,
  cases: null,
  in_groups: null,
  per: null,
  most: null,
  lines: null,
  lines_by: null,
  second: null,
  part: null,
  width: null,
  before: null,
  after: null,
};
const USUAL = "Write a report about this network: the setup, what the results say, and what drives them.";

export default function ReportPanel() {
  const network = useStore((s) => s.session!.network.id);
  return <Loaded key={network} />;
}

function Loaded() {
  const report = useReport();
  if (!report) return null;
  return report.found ? <Page report={report.found} /> : <Start />;
}

function Start() {
  return (
    <section className="report" aria-label="Report">
      <div className="report-start">
        <h2>A report about this network</h2>
        <p className="muted">
          Put text, charts and explanations together, on your own or with the agent. Charts and numbers follow each run.
          The report is saved with the network.
        </p>
        <Brief />
        <div className="report-tools">
          <button data-agent="start_report" onClick={() => act("start_report")}>
            Start with a summary
          </button>
          <button data-agent="start_report.template" onClick={() => act("start_report", { template: "empty" })}>
            Start empty
          </button>
        </div>
      </div>
    </section>
  );
}

/** Tell the agent what to write. */
function Brief({ onSent }: { onSent?: () => void }) {
  const [text, setText] = useState("");
  const send = () => {
    const own = text.trim();
    askAgent(own ? `Write this into the report: ${own}` : USUAL);
    setText("");
    onSent?.();
  };
  return (
    <form
      data-agent="conversation"
      className="report-brief"
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      <textarea
        data-agent="conversation"
        rows={2}
        aria-label="What the agent should write"
        placeholder={USUAL}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
          event.preventDefault();
          send();
        }}
      />
      <button className="primary">
        <MessageCircleQuestion /> Let the agent write it
      </button>
    </form>
  );
}

/** Charts load on their own. A file must not come before them. */
async function whenDrawn() {
  // An answer can lead to the next question, and the last chart still measures its size.
  for (let i = 0, quiet = 0; i < 200 && quiet < 5; i++) {
    await new Promise((resolve) => setTimeout(resolve, 50));
    quiet = loading.count === 0 ? quiet + 1 : 0;
  }
}

function Page({ report }: { report: Report }) {
  const { blocks } = report;
  const page = useRef<HTMLElement>(null);
  const forms = useForms((s) => s.forms);
  // Also those of blocks that somebody has removed since.
  const network = useStore((s) => s.session!.network.id);
  const drafts = Object.entries(forms).filter(
    ([, form]) => form.network === network && !blocks.some(({ id }) => id === form.id),
  );
  const [isBriefing, setBriefing] = useState(false);
  const { refs } = useChosen();
  const hasResults = useStore((s) => s.results !== null);
  const moment = useStore((s) => s.moment);
  const canCompare = useStore((s) => comparable(s.session!).length > 1);
  const end = useRef<HTMLDivElement>(null);
  useTold("report", { title: report.title, blocks: blocks.length });

  const save = async (format: "html" | "pdf") => {
    await whenDrawn();
    await (format === "html" ? saveHtml : print)(page.current!, report.title);
  };
  // Not before the page has the last changes and results.
  const version = useStore((s) => s.session!.notes_id);
  const isRead = useResultsReady();
  const noResults = useStore((s) => s.session!.results === null);
  useRequest("export_report", ({ format }) => save(format ?? "html"), {
    ready: report.notes_id === version && (isRead || noResults),
  });
  /** The scenario and the period, which a reader of the file cannot see elsewhere. */
  const shown = useStore((s) => {
    const { scenario, period } = caseChoices(s.session!, true);
    return [scenario && `the scenario ${scenario}`, period && `the period ${period}`].filter(Boolean).join(" and ");
  });
  const outdated = useStore((s) => s.results?.outdated ?? false);

  // Go to what was added, by whomever.
  const known = useRef(new Set(blocks.map(({ id }) => id)));
  useEffect(() => {
    const added = blocks.find(({ id }) => !known.current.has(id));
    known.current = new Set(blocks.map(({ id }) => id));
    if (added) document.getElementById(`block-${added.id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [blocks]);
  const beside = rowsOfMaps(blocks);
  const labels = Object.fromEntries(blocks.filter(({ label }) => label).map(({ id, label }) => [id, label]));
  useRequest("show_report_block", ({ id }) => {
    const block = scrollToBlock(id);
    if (!block) return;
    // It is seen among the others for a moment.
    block.dataset.found = "true";
    setTimeout(() => delete block.dataset.found, 2000);
  }, { ready: report.notes_id === version });
  const drafted = useRef(drafts.length);
  useEffect(() => {
    if (drafts.length > drafted.current) end.current?.scrollIntoView({ block: "nearest" });
    drafted.current = drafts.length;
  }, [drafts.length]);

  const undo = async () => {
    if (!report.can_undo) return notify({ text: "There is nothing to undo in the report." });
    if (await act("undo_report")) notify({ text: "Undone: the last change of the report" });
  };
  // data-agent: undo_report
  useCommands([
    {
      title: "Undo in the report",
      section: "View",
      keys: ["Mod+Z"],
      notInFields: true,
      repeats: true,
      // Undo is about what the user looks at. The button in the bar above undoes in the network.
      isFirst: true,
      run: undo,
    },
    {
      title: "Redo in the report",
      section: "View",
      keys: ["Mod+Shift+Z", "Mod+Y"],
      notInFields: true,
      isFirst: true,
      isDisabled: true,
      run: () => undefined,
    },
  ]);

  const add = (block: NewBlock) => act("edit_report", { add: [block] });
  const move = (index: number, by: number) => {
    const order = blocks.map(({ id }) => id);
    [order[index], order[index + by]] = [order[index + by]!, order[index]!];
    return act("edit_report", { order });
  };
  const start = (content: Partial<Content> & Pick<Content, "kind">) => openForm(network, null, { ...EMPTY, ...content });
  const formOf = (key: string, isNew: boolean) => {
    const form = forms[key]!;
    return (
      <BlockForm
        key={`form ${key}`}
        block={form.now}
        targets={blocks.filter(({ id, label }) => label && id !== form.id)}
        kept={blocks.find(({ id }) => id === form.id)?.kept ?? null}
        // Until others are chosen, it compares the same networks and runs as before.
        keptChart={(isSame(form.now.cases, form.was.cases) && blocks.find(({ id }) => id === form.id)?.kept_chart) || null}
        onChange={(changes) => changeForm(key, changes)}
        onSave={async () => {
          if (isNew) return add(form.now);
          const changes = changesOf(form);
          return Object.keys(changes).length === 0 || act("edit_report", { change: [{ id: form.id!, ...changes }] });
        }}
        onClose={() => closeForm(key)}
      />
    );
  };

  return (
    <section className="report" aria-label="Report">
      <div className="report-tools" role="toolbar" aria-label="Report">
        <button data-agent="edit_report.add" title="A numbered heading" onClick={() => start({ kind: "section" })}>
          <Heading /> Section
        </button>
        <button data-agent="edit_report.add" onClick={() => start({ kind: "text" })}>
          <Type /> Text
        </button>
        <button
          data-agent="edit_report.add"
          onClick={() => start({ kind: "chart", metric: hasResults ? "energy_balance" : "installed_capacity", components: refs })}
        >
          <ChartColumn /> Chart
        </button>
        <button data-agent="edit_report.add" disabled={!hasResults} onClick={() => add({ kind: "numbers", components: refs })}>
          <Sigma /> Numbers
        </button>
        <button
          data-agent="edit_report.add"
          disabled={!hasResults}
          onClick={() => add({ kind: "explanation", components: refs, snapshot: moment?.index ?? null })}
        >
          <Lightbulb /> Explanation
        </button>
        <button
          data-agent="edit_report.add"
          disabled={!canCompare}
          title={canCompare ? "What differs between two cases, and why" : "Open another network, or add a scenario or an investment period, to compare"}
          onClick={() => start({ kind: "comparison" })}
        >
          <GitCompareArrows /> Comparison
        </button>
        <button data-agent="edit_report.add" onClick={() => add({ kind: "setup" })}>
          <SlidersHorizontal /> Setup
        </button>
        <span className="space" />
        <button data-agent="undo_report" className="quiet icon" aria-label="Undo in the report" title={withKeys("Undo the last change of the report", "Mod+Z")} disabled={!report.can_undo} onClick={undo}>
          <Undo2 />
        </button>
        <button data-agent="conversation" aria-expanded={isBriefing} onClick={() => setBriefing(!isBriefing)}>
          <MessageCircleQuestion /> Ask the agent
        </button>
        <button data-agent="export_report.format" title="Save as a file that opens in any browser" onClick={() => save("html").catch(showError)}>
          <FileDown /> HTML
        </button>
        <button data-agent="export_report.format" title="Print, or save as PDF" onClick={() => save("pdf").catch(showError)}>
          <Printer /> PDF
        </button>
      </div>
      {isBriefing && <Brief onSent={() => setBriefing(false)} />}
      <div className="report-scroll">
        <article className="report-page" ref={page}>
          <Title title={report.title} />
          {shown && blocks.some(({ kind }) => !["section", "text", "comparison"].includes(kind)) && (
            <p className="muted">Shows {shown}, where nothing else is said.</p>
          )}
          {outdated && blocks.some((block) => !block.kept_chart && !block.kept && !isOfInputs(contentOf(block))) && (
            <p className="warning" role="note">
              The network has changed since the last run, so its results are outdated.
            </p>
          )}
          {blocks.map((block, i) => (
            <Fragment key={block.id}>
              <BesideContext value={beside[i]!}>
                <BlockView
                  block={block}
                  labels={labels}
                  onEdit={() => openForm(network, block.id, contentOf(block))}
                  onUp={i > 0 ? () => move(i, -1) : null}
                  onDown={i < blocks.length - 1 ? () => move(i, 1) : null}
                />
              </BesideContext>
              {forms[formKey(network, block.id)] && formOf(formKey(network, block.id), false)}
            </Fragment>
          ))}
          {drafts.map(([key]) => formOf(key, true))}
          {blocks.length === 0 && drafts.length === 0 && (
            <p className="muted" data-screen>
              Nothing here yet. Add something with the buttons above, or press “Add to report” beside a chart in Statistics.
            </p>
          )}
          <div ref={end} />
        </article>
      </div>
    </section>
  );
}

const isSame = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const contentOf = ({ id: _, label: ______, broken: _______, is_stale: __, at: ___, kept: ____, kept_chart: _____, ...content }: Block): Content => content;

function Title({ title }: { title: string }) {
  const [text, setText] = useState<string | null>(null);
  const save = async () => {
    if (text !== null && text.trim() && text !== title) await act("edit_report", { title: text.trim() });
    setText(null);
  };
  return (
    <>
      <h1 className="report-title">{title}</h1>
      <input
        data-screen
        data-agent="edit_report.title"
        className="report-title"
        aria-label="Title of the report"
        value={text ?? title}
        onChange={(e) => setText(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
        }}
      />
    </>
  );
}

function BlockView(props: {
  block: Block;
  labels: Record<string, string>;
  onEdit: () => void;
  onUp: (() => void) | null;
  onDown: (() => void) | null;
}) {
  const { block, labels, onEdit, onUp, onDown } = props;
  const { id, kind, title, text, label } = block;
  const fresh = block.kept ?? block.kept_chart;
  const name = title || usualTitle(block, block.kept, block.kept_chart?.over);
  const isFigure = kind === "chart";
  const isTable = isFigure && block.chart === "table";
  const caption = isFigure && (
    <div className="caption">
      <strong>
        {label}. {name}
        {/[.?!]$/.test(name) ? "" : "."}
      </strong>
      {text && <Prose text={text} labels={labels} />}
    </div>
  );
  return (
    <section className="report-block" id={`block-${id}`} aria-label={name} data-kind={kind} data-width={block.width ?? undefined} data-untitled={!title}>
      <div className="block-tools" data-screen role="group" aria-label={`Change ${name}`}>
        {["chart", "numbers", "explanation"].includes(kind) && (
          <button
            data-agent="show_report_block.in_analyze"
            className="quiet"
            title="See it in the live views, to look closer or to change it"
            onClick={() => act("show_report_block", { id, in_analyze: true })}
          >
            <SquareArrowOutUpRight /> Open in {isFigure && isOfInputs(contentOf(block)) ? "Prepare" : "Analyze"}
          </button>
        )}
        <button data-agent="edit_report.change" className="quiet icon" aria-label="Edit" title="Edit" onClick={onEdit}>
          <Pencil />
        </button>
        <button data-agent="edit_report.order" className="quiet icon" aria-label="Move up" title="Move up" disabled={!onUp} onClick={() => onUp?.()}>
          <ArrowUp />
        </button>
        <button data-agent="edit_report.order" className="quiet icon" aria-label="Move down" title="Move down" disabled={!onDown} onClick={() => onDown?.()}>
          <ArrowDown />
        </button>
        <button data-agent="edit_report.remove" className="quiet icon" aria-label="Remove" title="Remove" onClick={() => act("edit_report", { remove: [id] })}>
          <Trash2 />
        </button>
      </div>
      {kind === "section" && (label.includes(".") ? <h3 className="report-section">{headingOf(block)}</h3> : <h2 className="report-section">{headingOf(block)}</h2>)}
      {isTable && caption}
      {!isFigure && kind !== "section" && (title || kind !== "text") && <h2>{name}</h2>}
      {kind !== "text" && kind !== "section" && (
        <div className="report-shows">
          <Shows
            id={id}
            block={contentOf(block)}
            kept={block.kept}
            keptChart={block.kept_chart}
            at={block.at}
            onPart={(part) => act("edit_report", { change: [{ id, part }] })}
          />
        </div>
      )}
      {fresh?.is_outdated && <Renew id={id} missing={fresh.missing} />}
      {isFigure ? !isTable && caption : text && <Prose text={text} labels={labels} />}
      {block.is_stale && (
        <p className="warning" role="note" data-screen>
          This was not written for the last run, so its numbers may be wrong.{" "}
          <button data-agent="edit_report.change" onClick={() => act("edit_report", { change: [{ id, text }] })}>
            They still hold
          </button>{" "}
          <button
            data-agent="conversation"
            onClick={() => askAgent(`Compare the text “${title || text.slice(0, 60)}” of the report with the last run, and correct it.`)}
          >
            Let the agent correct it
          </button>
        </p>
      )}
    </section>
  );
}

/** Other networks and runs may be gone, so what was said about them stays until somebody renews it. */
function Renew({ id, missing }: { id: string; missing: string }) {
  return (
    <p className="warning" role="note">
      What this compares has changed since.{" "}
      {missing ? (
        <span data-screen>{missing}</span>
      ) : (
        <button data-screen data-agent="edit_report.renew" onClick={() => act("edit_report", { renew: [id] })}>
          Update it
        </button>
      )}
    </p>
  );
}
