import { Undo2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useFigures } from "../../../core/figures";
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
  const report = useReport(added !== null);
  const blocks = report?.found?.blocks ?? [];
  const index = blocks.findIndex(({ id }) => id === added?.id);
  useEffect(() => {
    if (added && added.network !== network) close();
  }, [added, network]);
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
  const save = () => text.trim() === title || act("edit_report", { change: [{ id, title: text.trim() }] });
  return (
    <div
      data-agent="page"
      className="added-card"
      role="group"
      aria-label="Added to the report"
      onPointerEnter={() => setUsed(true)}
      onFocus={() => setUsed(true)}
      onKeyDown={(event) => {
        if (event.key === "Escape") close();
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
            useFigures.setState(({ news }) => ({ news: { ...news, [network]: Math.max(0, (news[network] ?? 0) - 1) } }));
            close();
          }}
        >
          <Undo2 /> Take it out
        </button>
      </div>
    </div>
  );
}
