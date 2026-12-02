import test from "node:test";
import assert from "node:assert/strict";
import { patchLayout, STRIP_STYLE } from "../layout-patch.js";

const tree = (extra = []) => ({
  id: "root",
  type: "row",
  children: [
    {
      id: "work",
      type: "column",
      children: [
        { id: "body", type: "block", content: { tab: "active" } },
        ...extra,
        { id: "lyrics-watch", type: "block", size: { px: 0 }, content: { mod: "lyrics" } },
        { id: "status", type: "block", size: { px: 28 }, content: { mod: "workspace-status" } },
      ],
    },
  ],
});
const strip = (terminal) => ({ id: "lyrics", type: "block", size: { px: 82 }, content: { terminal } });
const ids = (t) => t.children[0].children.map((c) => c.id);

test("patchLayout leaves a layout alone when the block already points at the address", () => {
  const out = patchLayout(tree([strip("t5")]), "t5", 82);
  assert.equal(out.changed, false);
});

test("patchLayout re-points an existing block and keeps its size", () => {
  const out = patchLayout(tree([{ ...strip("t5"), size: { px: 99 } }]), "t7", 82);
  assert.equal(out.changed, true);
  const block = out.tree.children[0].children.find((c) => c.id === "lyrics");
  assert.deepEqual(block.content, { terminal: "t7" });
  assert.deepEqual(block.size, { px: 99 });
});

test("patchLayout re-adds a pruned block right before lyrics-watch", () => {
  const out = patchLayout(tree(), "t7", 82);
  assert.equal(out.changed, true);
  assert.deepEqual(ids(out.tree), ["body", "lyrics", "lyrics-watch", "status"]);
  assert.deepEqual(out.tree.children[0].children[1], strip("t7"));
});

test("patchLayout does nothing when neither block is in the layout", () => {
  const bare = { id: "root", type: "row", children: [{ id: "status", type: "block" }] };
  const out = patchLayout(bare, "t7", 82);
  assert.equal(out.changed, false);
  assert.deepEqual(out.tree, bare);
});

test("patchLayout re-points a block even when lyrics-watch is absent", () => {
  const t = tree([strip("t5")]);
  t.children[0].children = t.children[0].children.filter((c) => c.id !== "lyrics-watch");
  const out = patchLayout(t, "t9", 82);
  assert.equal(out.changed, true);
  assert.deepEqual(out.tree.children[0].children.find((c) => c.id === "lyrics").content, { terminal: "t9" });
});

test("patchLayout does not mutate its input", () => {
  const input = tree();
  const before = JSON.stringify(input);
  patchLayout(input, "t7", 82);
  assert.equal(JSON.stringify(input), before);
});

const wrapped = (children) => ({
  id: "root",
  type: "row",
  children: [
    {
      id: "work",
      type: "column",
      children: [
        { id: "body", type: "block" },
        { id: "lyrics-wrap", type: "column", size: { px: 92 }, padding: [4, 8], children },
        { id: "lyrics-watch", type: "block", size: { px: 0 }, content: { mod: "lyrics" } },
        { id: "status", type: "block", size: { px: 28 } },
      ],
    },
  ],
});
const wrapChildren = (t) => t.children[0].children.find((c) => c.id === "lyrics-wrap").children;

test("patchLayout re-adds a pruned block inside lyrics-wrap with the pane-like frame", () => {
  const out = patchLayout(wrapped([]), "t7", 84);
  assert.equal(out.changed, true);
  assert.deepEqual(ids(out.tree), ["body", "lyrics-wrap", "lyrics-watch", "status"]);
  const [block] = wrapChildren(out.tree);
  assert.deepEqual(block, { id: "lyrics", type: "block", content: { terminal: "t7" }, ...STRIP_STYLE });
  assert.deepEqual(STRIP_STYLE.border, { width: 1, color: "border" });
  assert.equal(STRIP_STYLE.radius, 10);
});

test("patchLayout re-points a wrapped block without touching its frame", () => {
  const input = wrapped([{ id: "lyrics", type: "block", content: { terminal: "t5" }, ...STRIP_STYLE }]);
  const out = patchLayout(input, "t8", 84);
  assert.equal(out.changed, true);
  assert.deepEqual(wrapChildren(out.tree)[0], { id: "lyrics", type: "block", content: { terminal: "t8" }, ...STRIP_STYLE });
});
