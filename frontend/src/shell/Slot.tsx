import { Suspense } from "react";
import type { Panel, Slot as SlotName } from "../core/panels";
import { panelsIn } from "./features";

export function Show({ panel, visible = true }: { panel: Panel; visible?: boolean }) {
  return (
    <Suspense fallback={null}>
      <panel.component visible={visible} />
    </Suspense>
  );
}

/** All panels of a slot, side by side. */
export const Slot = ({ name }: { name: SlotName }) =>
  panelsIn(name).map((panel) => <Show key={panel.id} panel={panel} />);
