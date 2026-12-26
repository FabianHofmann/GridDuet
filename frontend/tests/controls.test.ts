import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

function check(code: string) {
  const folder = mkdtempSync(join(tmpdir(), "controls-"));
  writeFileSync(join(folder, "Panel.tsx"), code);
  const { status, stderr } = spawnSync("node", ["check-controls.mjs", folder], { encoding: "utf8" });
  return { status, stderr };
}
const button = (mark: string) => `export const Panel = () => <button ${mark} onClick={run}>Go</button>;`;

test("a control names what the agent does instead", () => {
  assert.equal(check(button('data-agent="select show_table.sort_by"')).status, 0);
  assert.equal(check(button('data-agent="step"')).status, 0);
  assert.equal(check("export const Panel = () => <p>No control</p>;").status, 0);
});

test("a control without an equivalent fails", () => {
  for (const [mark, reason] of [
    ["", /does not say/],
    ['data-agent=""', /is empty/],
    ['data-agent="open_sesame"', /no action 'open_sesame'/],
    ['data-agent="show_table.colour"', /no argument 'colour'/],
    ["data-agent={mark}", /plain text/],
  ] as const) {
    const { status, stderr } = check(button(mark));
    assert.equal(status, 1);
    assert.match(stderr, reason);
  }
});

test("a control can also come from a package, or hide its handlers", () => {
  for (const code of [
    'import { Trash } from "lucide-react";\nexport const Panel = () => <Trash onClick={run} />;',
    'import * as X from "@xyflow/react";\nexport const Panel = () => <X.ReactFlow />;',
    "export const Panel = () => <button {...props}>Go</button>;",
    "export const Panel = () => <p onClickCapture={run} />;",
    "export const Panel = () => <a href={file}>Save</a>;",
    'window.addEventListener("wheel", run);',
  ])
    assert.equal(check(code).status, 1, code);
  const own = 'import { Own } from "./Own";\nexport const Panel = () => <Own onPick={run} />;';
  assert.equal(check(own).status, 0);
  assert.equal(check("export const Panel = () => <p onPointerMove={run} />;").status, 0);
});

test("what is no JSX needs a comment", () => {
  assert.equal(check("useShortcut(run);").status, 1);
  assert.equal(check("// data-agent: undo\nuseShortcut(run);").status, 0);
  assert.equal(check("useCommands([{ title, run }]);").status, 1);
  assert.equal(check("// data-agent: undo\nuseCommands([{ title, run }]);").status, 0);
  const flow = 'import { ReactFlow } from "@xyflow/react";\nexport const Panel = () => <ReactFlow />;';
  assert.equal(check(flow).status, 1);
});
