import { act, useStore } from "../../core/store";

export function UndoButton() {
  const next = useStore((s) => s.session!.next_undo);
  return (
    <button disabled={!next} title={next ?? ""} onClick={() => act("undo")}>
      Undo
    </button>
  );
}
