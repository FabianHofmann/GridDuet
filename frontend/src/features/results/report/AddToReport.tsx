import { FilePlus2 } from "lucide-react";
import { useEffect } from "react";
import { callAction } from "../../../core/api";
import { setAdded, useFigures } from "../../../core/figures";
import type { NewBlock } from "../../../core/generated";
import { act, useStore } from "../../../core/store";

/** Not of `crypto`, which has no ids for pages of other computers without https. */
const newId = () => `fig-${Math.random().toString(36).slice(2, 10)}`;

let isAdding = false;

/** Add it where the last one went, or to the end. A card then asks for a title. */
export async function addToReport(block: NewBlock, position: number | null = null) {
  // A double click is meant once.
  if (isAdding) return;
  isAdding = true;
  try {
    await add(block, position);
  } finally {
    isAdding = false;
  }
}

async function add(block: NewBlock, position: number | null) {
  const network = useStore.getState().session!.network.id;
  const id = newId();
  let section = position === null ? useFigures.getState().sections[network] : undefined;
  if (section && !(await callAction("get_report").catch(() => null))?.blocks.some((one) => one.id === section && one.kind === "section")) {
    section = undefined;
    useFigures.setState(({ sections: { [network]: _, ...sections } }) => ({ sections }));
  }
  if (await act("edit_report", { add: [{ ...block, id }], ...(position !== null && { position }), ...(section && { section }) })) setAdded(network, id);
}

/** Put what is shown here into the report. */
export function AddToReport({ block, disabled }: { block: NewBlock; disabled?: string }) {
  const content = JSON.stringify(block);
  // An open figure of the report can become this, see `FigureBar`.
  useEffect(() => {
    const now = disabled === undefined ? block : null;
    useFigures.setState({ now });
    return () => useFigures.setState((s) => (s.now === now ? { now: null } : s));
  }, [content, disabled]);
  return (
    <button
      data-agent="edit_report.add edit_report.section"
      className="add-to-report"
      disabled={disabled !== undefined}
      title={disabled ?? "Add this to the report"}
      onClick={() => addToReport(block)}
    >
      <FilePlus2 /> Add to report
    </button>
  );
}
