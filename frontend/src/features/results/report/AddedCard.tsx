import { Undo2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { forget, useFigures } from "../../../core/figures";
import type { Block } from "../../../core/generated";
import { openPanel } from "../../../core/opened";
import { act, useStore } from "../../../core/store";
import { usualTitle } from "./content";
import { headingOf, movedTo, sectionAt } from "./sections";
import { useReport } from "./useReport";
import "./report.css";

/** Long enough to read it and to begin with the title. It stays while one uses it. */
const STAYS = 15_000;
const close = () => useFigures.setState({ added: null });

/** Says what was added to the report, and asks for its title and place without leaving the view. */
export default function AddedCard() {
  const added = useFigures((s) => s.added);
  const network = useStore((s) => s.session!.network.id);
  const news = useFigures((s) => s.news[network]);
  const report = useReport(added !== null || Boolean(news?.length));
  const blocks = report?.found?.blocks ?? [];
  const index = blocks.findIndex(({ id }) => id === added?.id);
  useEffect(() => {
    if (added && added.network !== network) close();
  }, [added, network]);
  // What was there and is gone is no news. The report may still be on its way.
  const seen = useRef(new Set<string>());
  useEffect(() => {
    const ids = new Set(report?.found?.blocks.map(({ id }) => id));
    const gone = (news ?? []).filter((id) => seen.current.has(id) && !ids.has(id));
    for (const id of ids) seen.current.add(id);
    if (report && gone.length > 0) forget(network, gone);
  }, [report, news]);
  if (!added || added.network !== network || index < 0) return null;
  return <Card key={added.id} block={blocks[index]!} blocks={blocks} index={index} />;
}

function Card({ block, blocks, index }: { block: Block; blocks: Block[]; index: number }) {
  const { id, title, label } = block;
  const [text, setText] = useState(title);
  const [isUsed, setUsed] = useState(false);
  const network = useStore((s) => s.session!.network.id);
  const sections = blocks.filter(({ kind }) => kind === "section");
  useEffect(() => {
    if (isUsed) return;
    const timer = window.setTimeout(close, STAYS);
    return () => clearTimeout(timer);
  }, [isUsed]);
  const saved = useRef(title);
  const save = async () => {
    const next = text.trim();
    if (next === saved.current) return;
    // At once, because the button beside it takes the focus away and saves, too.
    saved.current = next;
    await act("edit_report", { change: [{ id, title: next }] });
  };
  const card = useRef<HTMLDivElement>(null);
  const isIn = (element: EventTarget | null) => element instanceof Node && card.current!.contains(element);
  return (
    <div
      ref={card}
      data-agent="page"
      className="added-card"
      role="group"
      aria-label="Added to the report"
      onPointerEnter={() => setUsed(true)}
      onPointerLeave={() => setUsed(isIn(document.activeElement))}
      onFocus={() => setUsed(true)}
      onBlur={(event) => setUsed(isIn(event.relatedTarget))}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        void save();
        close();
      }}
    >
      <header>
        <strong role="status">Added to the report{label && ` as ${label}`}</strong>
        <button data-agent="page" className="quiet icon" aria-label="Close" onClick={close}>
          <X />
        </button>
      </header>
      <input
        data-agent="edit_report.change"
        aria-label="Title"
        placeholder={`Title, such as “${usualTitle(block, null, block.kept_chart?.over)}”`}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={save}
        onKeyDown={(event) => {
          if (event.key === "Enter") event.currentTarget.blur();
        }}
      />
      {sections.length > 0 && (
        <label>
          Section
          <select
            data-agent="edit_report.order edit_report.section"
            value={sectionAt(blocks, index) ?? ""}
            onChange={async (event) => {
              const section = event.target.value || null;
              // The next one goes there, too.
              if (await act("edit_report", { order: movedTo(blocks, id, section) }))
                useFigures.setState(({ sections: { [network]: _, ...others } }) => ({
                  sections: section === null ? others : { ...others, [network]: section },
                }));
            }}
          >
            <option value="">Before the first one</option>
            {sections.map((one) => (
              <option key={one.id} value={one.id}>
                {headingOf(one)}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="actions">
        <button
          data-agent="show_report_block.id"
          className="primary"
          onClick={async () => {
            await save();
            if (!(await act("show_report_block", { id }))) openPanel("report");
          }}
        >
          Open in the report
        </button>
        <button
          data-agent="edit_report.remove"
          onClick={async () => {
            if (!(await act("edit_report", { remove: [id] }))) return;
            close();
          }}
        >
          <Undo2 /> Take it out
        </button>
      </div>
    </div>
  );
}
