import assert from "node:assert/strict";
import { test } from "node:test";

import { countCompare, diffSides, filterCompare, type CompareClass } from "./compare.ts";

test("a word diff becomes old and new pieces with the changed words marked", () => {
  const sides = diffSides([
    { op: "equal", old: "Operating junction temperature, TJ -55", new: "Operating junction temperature, TJ -55" },
    { op: "replace", old: "150", new: "155" },
    { op: "equal", old: "°C", new: "°C" },
  ]);
  assert.deepEqual(sides.old, [
    { text: "Operating junction temperature, TJ -55", changed: false },
    { text: " 150", changed: true },
    { text: " °C", changed: false },
  ]);
  assert.deepEqual(sides.new[1], { text: " 155", changed: true });
});

test("inserted and deleted words appear only on their own side", () => {
  const sides = diffSides([
    { op: "equal", old: "Use", new: "Use" },
    { op: "insert", old: "", new: "a ceramic" },
    { op: "equal", old: "capacitor.", new: "capacitor." },
    { op: "delete", old: "Do it now.", new: "" },
  ]);
  assert.equal(sides.old.map((p) => p.text).join(""), "Use capacitor. Do it now.");
  assert.equal(sides.new.map((p) => p.text).join(""), "Use a ceramic capacitor.");
  assert.deepEqual(
    sides.new.filter((p) => p.changed).map((p) => p.text.trim()),
    ["a ceramic"],
  );
});

const ROWS: { class: CompareClass }[] = [
  { class: "changed" },
  { class: "added" },
  { class: "added" },
  { class: "unchanged" },
  { class: "removed" },
];

test("comparison rows are filtered and counted per class", () => {
  assert.deepEqual(countCompare(ROWS), { all: 5, unchanged: 1, changed: 1, added: 2, removed: 1 });
  assert.equal(filterCompare(ROWS, "added").length, 2);
  assert.equal(filterCompare(ROWS, "all").length, 5);
});
