import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { type Rgb, branchColor, choosePalette, css, palette, scaleColor, visible } from "../src/core/colors.ts";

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
  assert.deepEqual(branchColor("Line", null), palette().types.Line);
});

test("in the dark, a branch gets brighter with its loading", () => {
  choosePalette(true);
  const steps = Array.from({ length: 21 }, (_, i) => luminance(branchColor("Line", i / 20)));
  for (const [i, step] of steps.slice(1).entries()) assert.ok(step > steps[i]!);
  choosePalette(false);
});

const theme = readFileSync(new URL("../src/shell/theme.css", import.meta.url), "utf8");
const [light, dark] = theme.split(':root[data-theme="dark"]') as [string, string];
const fromHex = (hex: string) => [0, 2, 4].map((at) => Number.parseInt(hex.slice(at, at + 2), 16)) as Rgb;
const read = (css: string, name: string) => fromHex(new RegExp(`--${name}: #(\\w{6});`).exec(css)![1]!);
const contrast = (a: Rgb, b: Rgb) => {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y) as [number, number];
  return (high + 0.05) / (low + 0.05);
};

for (const [isDark, page] of [[false, light], [true, dark]] as const) {
  const look = isDark ? "dark" : "light";

  test(`the drawings have the same colours as the ${look} page`, () => {
    choosePalette(isDark);
    const { types, kinds, accent, ink, paper } = palette();
    assert.equal(css(read(page, "bus")), css(types.Bus));
    assert.equal(css(read(page, "composite")), css(types.Composite));
    assert.equal(css(read(page, "accent")), css(accent));
    assert.equal(css(read(page, "added")), css(kinds.added));
    assert.equal(css(read(page, "changed")), css(kinds.changed));
    assert.equal(css(read(page, "danger")), css(kinds.removed));
    assert.equal(css(read(page, "ink")), css(ink));
    assert.equal(css(read(page, "surface")), css(paper));
    choosePalette(false);
  });

  test(`text can be read on the ${look} page`, () => {
    const pairs = [
      ["ink", "surface"], ["ink", "soft"], ["ink", "page"], ["ink", "notice"], ["ink", "danger-soft"],
      ["muted", "surface"], ["muted", "soft"], ["muted", "page"],
      ["accent-hover", "surface"], ["accent-hover", "accent-soft"], ["on-accent", "accent"], ["on-accent", "danger"],
      ["warning", "surface"], ["warning", "notice"], ["danger", "surface"], ["added", "surface"],
    ];
    for (const [text, behind] of pairs) {
      const found = contrast(read(page, text!), read(page, behind!));
      assert.ok(found >= 4.5, `${text} on ${behind} has only ${found.toFixed(2)}`);
    }
    assert.ok(contrast(read(page, "field"), read(page, "surface")) >= 3);
  });
}

test("in the dark, one can see what the network draws in black", () => {
  assert.equal(visible("#1f1a17"), "#1f1a17");
  choosePalette(true);
  const seen = visible("#1f1a17").match(/\d+/g)!.map(Number) as Rgb;
  assert.ok(contrast(seen, palette().paper) >= 2.5);
  assert.equal(visible("#f2b632"), css(fromHex("f2b632")));
  assert.notDeepEqual(scaleColor(0), scaleColor(1));
  choosePalette(false);
});

test("in the dark, no grey looks brown", () => {
  const warmth = ([r, , b]: Rgb) => r! - b!;
  for (const name of ["page", "surface", "soft", "line", "field", "canvas", "edge", "muted", "thread"])
    assert.ok(warmth(read(dark, name)) <= 0, name);
  choosePalette(true);
  const rgb = (color: string) => visible(color).match(/\d+/g)!.map(Number) as Rgb;
  // The demand, and a link.
  for (const grey of ["#7a6f66", "#6f665e"]) assert.equal(warmth(rgb(grey)), 0);
  // Lignite is brown, and a dark red is red.
  for (const color of ["#8a5a3c", "#220000"]) assert.ok(warmth(rgb(color)) > 20, color);
  choosePalette(false);
});
