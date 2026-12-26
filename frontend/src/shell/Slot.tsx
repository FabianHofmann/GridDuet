import { Component, Suspense, type ReactNode, type RefObject } from "react";
import type { Panel, Slot as SlotName } from "../core/panels";
import { goTo, useFocusRequest } from "../core/opened";
import { withKeys } from "../core/keys";
import type { Command } from "../core/commands";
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

/** The commands that open these panels. */
export const openCommands = (panels: Panel[]): Command[] =>
  panels.map(({ id, title, keys }) => ({
    title,
    section: "Go to",
    words: "open show panel",
    ...(keys && { keys: [keys] }),
    run: () => goTo(id),
  }));

export const tabTitle = ({ title, keys }: Panel) => keys && withKeys(title, keys);

/** Give the open tab the cursor if keys have opened it, unless its panel takes it. */
export function useTabFocus(panel: Panel | undefined, tabs: RefObject<HTMLElement | null>) {
  useFocusRequest(panel?.id, () => {
    tabs.current?.querySelector<HTMLElement>("[role=tab][data-open=true]")?.focus();
    return !panel?.takesFocus;
  });
}

/** All panels of a slot, side by side. */
export const Slot = ({ name }: { name: SlotName }) =>
  panelsIn(name).map((panel) => <Show key={panel.id} panel={panel} />);
