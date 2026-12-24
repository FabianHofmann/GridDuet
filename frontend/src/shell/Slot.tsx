import { Component, Suspense, type ReactNode } from "react";
import type { Panel, Slot as SlotName } from "../core/panels";
import { panelsIn } from "./features";

/** Keeps the rest of the page alive if a panel cannot be loaded or shown. */
class Contain extends Component<{ title: string; children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError = () => ({ failed: true });

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <p className="panel" role="alert">
        {this.props.title} cannot be shown.{" "}
        <button onClick={() => location.reload()}>Reload the page</button>
      </p>
    );
  }
}

export function Show({ panel, visible = true }: { panel: Panel; visible?: boolean }) {
  return (
    <Contain title={panel.title}>
      <Suspense fallback={null}>
        <panel.component visible={visible} />
      </Suspense>
    </Contain>
  );
}

/** All panels of a slot, side by side. */
export const Slot = ({ name }: { name: SlotName }) =>
  panelsIn(name).map((panel) => <Show key={panel.id} panel={panel} />);
