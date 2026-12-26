import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { type Rgb, TYPE_COLORS, branchColor, css } from "../src/core/colors.ts";

/** Relative luminance, as in WCAG. */
const luminance = (color: Rgb) =>
  color
    .map((value) => value / 255)
    .map((value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4))
    .reduce((sum, value, i) => sum + value * [0.2126, 0.7152, 0.0722][i]!, 0);

test("a branch gets darker with its loading", () => {
  const steps = Array.from({ length: 21 }, (_, i) => luminance(branchColor("Line", i / 20)));
  for (const [i, step] of steps.slice(1).entries()) assert.ok(step < steps[i]!);
});

test("a loading outside of 0 to 1 has the colour of the nearest end", () => {
  assert.deepEqual(branchColor("Line", 1.2), branchColor("Line", 1));
  assert.deepEqual(branchColor("Line", -0.1), branchColor("Line", 0));
  assert.deepEqual(branchColor("Line", null), TYPE_COLORS.Line);
});

test("a bus has the same colour in the schematic and on the map", () => {
  const theme = readFileSync(new URL("../src/shell/theme.css", import.meta.url), "utf8");
  const hex = /--bus: #(\w{6});/.exec(theme)![1]!;
  const bus = [0, 2, 4].map((at) => Number.parseInt(hex.slice(at, at + 2), 16)) as Rgb;
  assert.equal(css(bus), css(TYPE_COLORS.Bus));
});
