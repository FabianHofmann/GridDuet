import { Redo2, Undo2 } from "lucide-react";
import { useCommands } from "../../core/commands";
import { withKeys } from "../../core/keys";
import { act, useStore } from "../../core/store";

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
      run: () => act("undo"),
    },
    {
      title: "Redo",
      section: "Network",
      keys: ["Mod+Shift+Z", "Mod+Y"],
      notInFields: true,
      repeats: true,
      isDisabled: !redo,
      run: () => act("redo"),
    },
  ]);
  return (
    <>
      <button
        data-agent="undo"
        className="quiet"
        disabled={!undo}
        title={undo ? withKeys(undo, "Mod+Z") : ""}
        onClick={() => act("undo")}
      >
        <Undo2 /> Undo
      </button>
      <button
        data-agent="redo"
        className="quiet"
        disabled={!redo}
        title={redo ? withKeys(redo, "Mod+Shift+Z") : ""}
        onClick={() => act("redo")}
      >
        <Redo2 /> Redo
      </button>
    </>
  );
}
