import { Redo2, Undo2 } from "lucide-react";
import { useCommands } from "../../core/commands";
import { withKeys } from "../../core/keys";
import { callAction } from "../../core/api";
import { notify } from "../../core/notice";
import { attempt, useStore } from "../../core/store";

/** Say what it was, because it can be out of sight. */
const undoLast = () =>
  attempt(async () => {
    const answer = await callAction("undo");
    if ("undone" in answer) notify({ text: `Undone in the network: ${answer.undone}` });
  });
const redoLast = () =>
  attempt(async () => {
    const answer = await callAction("redo");
    if ("redone" in answer) notify({ text: `Repeated in the network: ${answer.redone}` });
  });

export function UndoButtons() {
  const undo = useStore((s) => s.session!.next_undo);
  const redo = useStore((s) => s.session!.next_redo);
  // data-agent: undo redo
  useCommands([
    {
      title: "Undo",
      section: "Network",
      keys: ["Mod+Z"],
      notInFields: true,
      repeats: true,
      isDisabled: !undo,
      run: undoLast,
    },
    {
      title: "Redo",
      section: "Network",
      keys: ["Mod+Shift+Z", "Mod+Y"],
      notInFields: true,
      repeats: true,
      isDisabled: !redo,
      run: redoLast,
    },
  ]);
  return (
    <>
      <button
        data-agent="undo"
        className="quiet"
        disabled={!undo}
        title={undo ? withKeys(undo, "Mod+Z") : ""}
        onClick={undoLast}
      >
        <Undo2 /> Undo
      </button>
      <button
        data-agent="redo"
        className="quiet"
        disabled={!redo}
        title={redo ? withKeys(redo, "Mod+Shift+Z") : ""}
        onClick={redoLast}
      >
        <Redo2 /> Redo
      </button>
    </>
  );
}
