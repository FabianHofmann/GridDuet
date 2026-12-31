import { ArrowLeft, FilePlus2, RefreshCw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useArea } from "../../../core/area";
import { reportIsOpen, openFigure, useFigures } from "../../../core/figures";
import type { Block, NewBlock } from "../../../core/generated";
import { notify } from "../../../core/notice";
import { act, useStore } from "../../../core/store";
import { useTold } from "../../../core/view";
import { addToReport } from "./AddToReport";
import { usualTitle } from "./content";
import { changesFrom } from "./sections";
import { useReport } from "./useReport";
import "./report.css";

/** Above Analyze while a figure of the report is open there: the way back, and what to do with a new version. */
export default function FigureBar() {
  const network = useStore((s) => s.session!.network.id);
  const isReport = useArea(({ group }) => group === "report");
  const open = useFigures((s) => s.open);
  useEffect(() => {
    if (isReport) reportIsOpen(network);
  }, [isReport, network]);
  useEffect(() => {
    if (open && open.network !== network) openFigure(null);
  }, [open, network]);
  const report = useReport(open !== null);
  const index = report?.found?.blocks.findIndex(({ id }) => id === open?.id) ?? -1;
  if (!open || isReport || index < 0) return null;
  return <Bar key={open.id} block={report!.found!.blocks[index]!} index={index} note={open.note} wasChanged={open.isChanged ?? false} />;
}

/** The view shows the figure a moment after it was asked for. */
const SETTLES = 400;
const fits = (now: NewBlock, block: Block) =>
  now.kind === block.kind && (block.kind !== "chart" || (now.metric === block.metric && now.chart === block.chart));

function Bar({ block, index, note, wasChanged }: { block: Block; index: number; note: string; wasChanged: boolean }) {
  const { id, label, title, kind } = block;
  const now = useFigures((s) => s.now);
  // What the view offers for the figure as it is, to see later what was changed there.
  const [before, setBefore] = useState<NewBlock | null>(null);
  const shown = JSON.stringify(now);
  useEffect(() => {
    if (before || wasChanged || !now || !fits(now, block)) return;
    const timer = window.setTimeout(() => setBefore(now), SETTLES);
    return () => clearTimeout(timer);
  }, [shown, before, wasChanged]);
  useTold("open_figure", { id, label });
  const name = label || title || usualTitle(block);
  const canBecome = now !== null && now.kind === kind;
  const changes = canBecome && (before || wasChanged) ? changesFrom(before ?? {}, now, block.where) : {};
  const isChanged = Object.keys(changes).length > 0;
  const isOld = Boolean(block.kept_chart?.is_outdated && !block.kept_chart.missing);
  const update = async () => {
    if (!(await act("edit_report", isChanged ? { change: [{ id, ...changes }] } : { renew: [id] }))) return;
    setBefore(now);
    notify({ text: `${name} of the report is updated` });
  };
  return (
    <div className="figure-bar" role="group" aria-label="From the report">
      <button data-agent="show_report_block.id" onClick={() => act("show_report_block", { id })}>
        <ArrowLeft /> Report
      </button>
      <span className="figure-name">
        <strong>{name}</strong> {label && title}
      </span>
      {note && <small className="muted">{note}</small>}
      <span className="spacer" />
      {canBecome && (
        <>
          <button data-agent="edit_report.add edit_report.position" onClick={() => addToReport(now, index + 1)}>
            <FilePlus2 /> Add as a new one
          </button>
          <button
            data-agent="edit_report.change edit_report.renew"
            className="primary"
            disabled={!isChanged && !isOld}
            title={isChanged || isOld ? "Its title and text stay" : "Change something here first"}
            onClick={update}
          >
            <RefreshCw /> Update {label || "it"}
          </button>
        </>
      )}
      <button data-agent="page" className="quiet icon" aria-label="Close" title="Go on without the figure" onClick={() => openFigure(null)}>
        <X />
      </button>
    </div>
  );
}
