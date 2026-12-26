import { FilePlus2 } from "lucide-react";
import { useEffect, useState } from "react";
import type { NewBlock } from "../../../core/generated";
import { openPanel } from "../../../core/opened";
import { act } from "../../../core/store";

/** Put what is shown here into the report. */
export function AddToReport({ block, disabled }: { block: NewBlock; disabled?: string }) {
  const [isAdded, setAdded] = useState(false);
  const content = JSON.stringify(block);
  useEffect(() => setAdded(false), [content]);
  if (isAdded)
    return (
      <button data-agent="open_panel.panel" className="add-to-report" onClick={() => openPanel("report")}>
        <FilePlus2 /> Added. Open the report
      </button>
    );
  return (
    <button
      data-agent="edit_report.add"
      className="add-to-report"
      disabled={disabled !== undefined}
      title={disabled ?? "Add this to the report"}
      onClick={async () => setAdded(await act("edit_report", { add: [block] }))}
    >
      <FilePlus2 /> Add to report
    </button>
  );
}
