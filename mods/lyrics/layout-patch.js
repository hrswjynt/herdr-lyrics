// Pure layout edit used by the supervisor (main.js); no Herdr imports so node can test it.
const BLOCK_ID = "lyrics";
const WATCH_ID = "lyrics-watch";
const WRAP_ID = "lyrics-wrap";

// Same frame as the pane cards of the main layout (see its `pane` block).
export const STRIP_STYLE = {
  background: "background",
  border: { width: 1, color: "border" },
  radius: 10,
};

function locate(node, id) {
  for (const [index, child] of (node.children ?? []).entries()) {
    if (child.id === id) return { parent: node, index, node: child };
    const hit = locate(child, id);
    if (hit) return hit;
  }
  return null;
}

// Herdr drops a terminal block from the layout when its terminal ends, so the
// block may be missing: add it back just before the supervisor's own block.
export function patchLayout(tree, address, height) {
  const copy = JSON.parse(JSON.stringify(tree));
  const block = locate(copy, BLOCK_ID);
  if (block) {
    if (block.node.content?.terminal === address) return { tree: copy, changed: false };
    block.node.content = { terminal: address };
    return { tree: copy, changed: true };
  }
  const wrap = locate(copy, WRAP_ID);
  if (wrap) {
    wrap.node.children = [
      ...(wrap.node.children ?? []),
      { id: BLOCK_ID, type: "block", content: { terminal: address }, ...STRIP_STYLE },
    ];
    return { tree: copy, changed: true };
  }
  const watch = locate(copy, WATCH_ID);
  if (!watch) return { tree: copy, changed: false };
  watch.parent.children.splice(watch.index, 0, {
    id: BLOCK_ID,
    type: "block",
    size: { px: height },
    content: { terminal: address },
  });
  return { tree: copy, changed: true };
}
