import assert from "node:assert/strict";
import { test } from "node:test";
import { isPressed, keyLabel } from "../src/core/keys.ts";

const press = (key: string, held: Partial<Record<"ctrlKey" | "metaKey" | "shiftKey" | "altKey", true>> = {}, code = "") => ({
  key,
  code,
  ctrlKey: false,
  metaKey: false,
  shiftKey: false,
  altKey: false,
  ...held,
});

test("Mod is Ctrl, and the command key on a Mac", () => {
  assert.ok(isPressed("Mod+K", press("k", { ctrlKey: true }), false));
  assert.ok(!isPressed("Mod+K", press("k", { metaKey: true }), false));
  assert.ok(isPressed("Mod+K", press("k", { metaKey: true }), true));
  // It deletes the rest of the line there.
  assert.ok(!isPressed("Mod+K", press("k", { ctrlKey: true }), true));
});

test("no other key may be held", () => {
  assert.ok(!isPressed("Mod+Z", press("Z", { ctrlKey: true, shiftKey: true }), false));
  assert.ok(isPressed("Mod+Shift+Z", press("Z", { ctrlKey: true, shiftKey: true }), false));
  // AltGr is Ctrl and Alt on some systems.
  assert.ok(!isPressed("Mod+E", press("e", { ctrlKey: true, altKey: true }), false));
  assert.ok(isPressed("F", press("f"), false));
  assert.ok(!isPressed("F", press("f", { ctrlKey: true }), false));
});

test("digits work on a French keyboard", () => {
  assert.ok(isPressed("Mod+1", press("&", { ctrlKey: true }, "Digit1"), false));
  assert.ok(!isPressed("Mod+2", press("&", { ctrlKey: true }, "Digit1"), false));
});

test("keys are shown as on the keyboard", () => {
  assert.equal(keyLabel("Mod+Shift+Z", false), "Ctrl+Shift+Z");
  assert.equal(keyLabel("Mod+Shift+Z", true), "⇧⌘Z");
  assert.equal(keyLabel("Mod+Enter", true), "⌘↩");
});
