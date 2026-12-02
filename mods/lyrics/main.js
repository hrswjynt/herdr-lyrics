// Keeps the lyrics terminal alive and the layout's `lyrics` block pointing at it.
// Lives in a 0px block of the main-lyrics layout. The terminal is started with
// --bg --keep --no-parent: without --bg `hc run` blocks until the program ends,
// and without --no-parent the terminal dies with its parent and shows up as a
// sub-agent in the sidebar.
import { View, div } from "gpui-kit";
import { hc, run, appHome, readTextFile, shared, props, window, checking } from "herdr";
import { patchLayout } from "./layout-patch.js";

const NAME = "lyrics";
const POLL_MS = 5000;
const DEFAULT_HEIGHT = 84; // 3 rows of 18px + terminal_padding [14, 12] + 1px border

export default class Lyrics extends View {
  init(_props, cx) {
    if (checking()) return;
    this.busy = false;
    this.ensure(cx);
    cx.timer.every(POLL_MS, (cx) => {
      if (window()?.visible) this.ensure(cx);
    });
  }

  ensure(cx) {
    if (this.busy) return;
    this.busy = true;
    cx.spawn(async () => {
      try {
        await this.reconcile();
      } catch (e) {
        console.log("lyrics: " + e);
      } finally {
        this.busy = false;
      }
    });
  }

  // Decisions come from `hc ls` and the layout file, never from memory here:
  // a mod reload empties this object and must not spawn a second terminal.
  async reconcile() {
    const listed = await hc(["ls", "--json"]);
    const terminals = JSON.parse(listed.stdout).terminals ?? [];
    let term = terminals.find((t) => t.name === NAME && t.state === "live");
    // After a core restart a kept terminal comes back as an empty shell.
    if (term && !/^python/.test(term.agent ?? "")) {
      await hc(["kill", NAME]);
      await hc(["rm", NAME]);
      term = null;
    }
    const address = term ? term.address : await this.start();
    await this.point(address);
  }

  async start() {
    const script = `${appHome()}/mods/lyrics/lyrics.py`;
    const done = await hc([
      "run", "--json", "--bg", "--keep", "--no-parent",
      "--name", NAME, "--", "python3", "-B", script,
    ]);
    if (done.code !== 0) throw new Error("hc run failed: " + done.stderr);
    return JSON.parse(done.stdout).address;
  }

  async point(address) {
    const name = shared("layout") ?? "main-lyrics";
    const text = await readTextFile(`${appHome()}/layouts/${name}.json`);
    if (text == null) return;
    const height = props()?.height ?? DEFAULT_HEIGHT;
    const { tree, changed } = patchLayout(JSON.parse(text), address, height);
    if (changed) run("layout.set", { layout: tree });
  }

  render() {
    return div();
  }
}
