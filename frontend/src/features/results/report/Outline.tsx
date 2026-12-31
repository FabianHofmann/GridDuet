import { useList } from "../../../core/left";
import type { Block } from "../../../core/generated";
import { act } from "../../../core/store";
import { usualTitle } from "./content";
import { headingOf } from "./sections";
import { useReport } from "./useReport";
import "./report.css";

/** What needs a look, in words, or null. */
function troubleOf({ is_stale, broken, kept, kept_chart }: Block) {
  if (broken.length > 0) return "It refers to something that is not there";
  if (is_stale) return "Its numbers may be of an earlier run";
  if ((kept ?? kept_chart)?.is_outdated) return "What it compares has changed since";
  return null;
}

/** The sections of the report with their figures and tables, to go to each of them. */
export default function Outline() {
  const isShown = useList() === "outline";
  const report = useReport(isShown);
  if (!isShown || !report) return null;
  const blocks = report.found?.blocks ?? [];
  let depth = 0;
  return (
    <div className="outline" role="navigation" aria-label="Outline of the report">
      {blocks.length === 0 && <p className="muted none">The report has no parts yet.</p>}
      <ul>
        {blocks.map((block) => {
          const { id, kind, label, title } = block;
          const isSection = kind === "section";
          if (isSection) depth = label.includes(".") ? 1 : 0;
          const name = title || usualTitle(block, block.kept, block.kept_chart?.over);
          const trouble = troubleOf(block);
          // Text without a title belongs to what is above it, unless it needs a look.
          if (kind === "text" && !title && !trouble) return null;
          return (
            <li key={id} data-kind={kind} style={{ paddingLeft: 14 * (isSection || !blocks.some(({ kind }) => kind === "section") ? depth : depth + 1) }}>
              <button data-agent="show_report_block.id" onClick={() => act("show_report_block", { id })}>
                {isSection ? headingOf(block) : (
                  <span>
                    {label && <small>{label}</small>} {name}
                  </span>
                )}
                {trouble && <i className="trouble" role="img" aria-label={trouble} title={trouble} />}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
