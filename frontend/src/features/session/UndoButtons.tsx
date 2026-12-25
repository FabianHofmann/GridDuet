import { Redo2, Undo2 } from "lucide-react";
import { act, useStore } from "../../core/store";
import { useShortcut } from "../../ui/shortcuts";

export function UndoButtons() {
  const undo = useStore((s) => s.session!.next_undo);
  const redo = useStore((s) => s.session!.next_redo);
  // data-agent: undo redo
  useShortcut((event) => {
    if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
    const key = event.key.toLowerCase();
    const isRedo = key === "y" || (key === "z" && event.shiftKey);
    if (!isRedo && key !== "z") return;
    event.preventDefault();
    if (isRedo && redo) void act("redo");
    if (!isRedo && undo) void act("undo");
  });
  return (
    <>
      <button
        data-agent="undo"
        className="quiet"
        disabled={!undo}
        title={undo ? `${undo} (Ctrl+Z)` : ""}
        onClick={() => act("undo")}
      >
        <Undo2 /> Undo
      </button>
      <button
        data-agent="redo"
        className="quiet"
        disabled={!redo}
        title={redo ? `${redo} (Ctrl+Shift+Z)` : ""}
        onClick={() => act("redo")}
      >
        <Redo2 /> Redo
      </button>
    </>
  );
}
