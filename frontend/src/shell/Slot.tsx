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
        <button data-agent="page" onClick={() => location.reload()}>Reload the page</button>
      </p>
    );
  }
}

export function Show(props: { panel: Panel; visible?: boolean; withResults?: boolean }) {
  const { panel, visible = true, withResults } = props;
  return (
    <Contain title={panel.title}>
      <Suspense fallback={null}>
        <panel.component visible={visible} withResults={withResults} />
      </Suspense>
    </Contain>
  );
}

/** All panels of a slot, side by side. */
export const Slot = ({ name }: { name: SlotName }) =>
  panelsIn(name).map((panel) => <Show key={panel.id} panel={panel} />);
