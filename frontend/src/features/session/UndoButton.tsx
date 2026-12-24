import { Undo2 } from "lucide-react";
import { act, useStore } from "../../core/store";

export function UndoButton() {
  const next = useStore((s) => s.session!.next_undo);
  return (
    <button
      className="quiet"
      disabled={!next}
      title={next ?? ""}
      onClick={() => act("undo")}
    >
      <Undo2 /> Undo
    </button>
  );
}
