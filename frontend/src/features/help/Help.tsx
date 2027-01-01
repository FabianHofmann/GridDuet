import { CircleHelp, ExternalLink } from "lucide-react";
import { useRef, useState } from "react";
import { SECTIONS, allCommands, useCommands, type Command } from "../../core/commands";
import { keyLabel, withKeys } from "../../core/keys";
import { openPanel, useOpenRequest } from "../../core/opened";
import "./help.css";

const PANEL = "help";
const KEYS = "F1";
const GUIDE = "https://github.com/FabianHofmann/GridDuet#readme";

/** Keys and clicks that no command has. */
const OTHERS: [string, string][] = [
  ["Ctrl or ⌘ + click", "Add to the selection, or take out of it"],
  ["Shift + drag", "Select buses with a box, on the map or in the schematic"],
  ["Right-click", "Menu of a component"],
  ["Double-click or F2", "Edit the text of a cell"],
  ["Alt+Enter", "Open the time series of a cell"],
  ["Esc", "Clear the selection, or close a window"],
];

/** A short guide, and all keys that work now. */
export function Help() {
  const dialog = useRef<HTMLDialogElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const [commands, setCommands] = useState<Command[]>([]);
  const show = () => {
    if (dialog.current?.open) return;
    setCommands(allCommands().filter(({ keys }) => keys));
    dialog.current?.showModal();
    close.current?.focus();
  };
  // Whatever else opens would be behind it.
  useOpenRequest(
    () => true,
    (id) => (id === PANEL ? show() : dialog.current?.close()),
  );
  // data-agent: open_panel.panel
  useCommands([
    { title: "Help", section: "Go to", words: "guide keys shortcuts keyboard manual documentation about", keys: [KEYS], run: () => openPanel(PANEL) },
  ]);

  return (
    <>
      <button data-agent="open_panel.panel" className="quiet icon" aria-label="Help" title={withKeys("Help", KEYS)} onClick={() => openPanel(PANEL)}>
        <CircleHelp />
      </button>
      <dialog ref={dialog} className="help" aria-label="Help">
        <h2>Help</h2>
        <div className="help-text">
          <p>
            GridDuet edits and optimizes an energy network. You and the agent work on the same network at the same time, and
            you can undo what either of you does.
          </p>
          <ol>
            <li>
              <strong>Prepare</strong> has the network: its map, its components in a table, its time axis, and the settings of the
              optimization.
            </li>
            <li>
              <strong>Optimize</strong> finds the cheapest way to meet the demand in every hour, and which capacities to
              build where they can expand.
            </li>
            <li>
              <strong>Analyze</strong> shows the result: flows, prices and costs. Select something to see only that.
            </li>
            <li>
              <strong>Cases</strong>, at the top left, holds the open networks. Duplicate one to try something, and compare
              both.
            </li>
            <li>
              <strong>Agent</strong>, on the right, can do all that you can do here. With <em>Preview changes first</em>, it
              asks before it changes anything.
            </li>
          </ol>
          <p>
            The example <em>Six German cities</em> is made up. It has 24 hours with wind, solar, lignite and gas, a battery
            and a hydrogen storage. Its numbers are plausible, but no data about Germany.
          </p>
          <p>
            <a data-agent="page" href={GUIDE} target="_blank" rel="noreferrer">
              Read the whole guide <ExternalLink />
            </a>
          </p>
          <h3>Keys</h3>
          <table>
            <tbody>
              {SECTIONS.flatMap((section) => commands.filter((command) => command.section === section)).map(({ title, keys }) => (
                <tr key={title}>
                  <td>
                    <kbd>{keyLabel(keys![0]!)}</kbd>
                  </td>
                  <td>{title}</td>
                </tr>
              ))}
              {OTHERS.map(([keys, text]) => (
                <tr key={keys}>
                  <td>
                    <kbd>{keys}</kbd>
                  </td>
                  <td>{text}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <button data-agent="page" ref={close} onClick={() => dialog.current?.close()}>
          Close
        </button>
      </dialog>
    </>
  );
}
