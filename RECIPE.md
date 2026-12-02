# Lyrics strip

A three-line strip above Herdr's status bar that shows the synced lyrics of the song playing in Spotify. It is a real terminal inside a pane-like card, so it follows the terminal font and theme.

![Lyrics strip](preview.png)

## What you see

- Below the work area and above the 28 px status bar, a card 92 px tall including an 8 px side margin and a 4 px vertical margin: a `lyrics-wrap` column with padding `[4, 8]`.
- Inside it, one terminal block with the same frame as a pane card: background `background`, 1 px `border` colour, radius 10. Its terminal padding comes from the layout (`[14, 12]`), so three 18 px rows fit in 84 px.
- Three rows of text: the previous lyric line dimmed, the current line in reverse video across the full width, the next line dimmed.

## How it behaves

- The current line follows the Spotify playback position. Seeking backwards moves it back.
- Before the first timed line, and for tracks without synced lyrics, the middle row shows `<artist> - <title>`.
- When Spotify is closed or stopped, the middle row shows "Spotify tidak diputar" dimmed.
- An empty lyric line inside a song shows as `♪`. Rows before the first line and after the last stay blank.
- Text wider than the terminal is cut with an ellipsis, measured in display cells (wide CJK characters count as two).
- It redraws only when the visible rows change or the terminal is resized.
- If the lyrics terminal ends or comes back as an empty shell after a core restart, a supervisor starts it again within 5 seconds and points the layout block at it.

## Built from

- `layouts/main-lyrics.json`: a clone of Herdr's `main` layout. In the `work` column, before `status`, two blocks: `lyrics-wrap` (column, 92 px, padding `[4, 8]`) holding the `lyrics` terminal block, and `lyrics-watch` (block, 0 px) showing the `lyrics` mod.
- `mods/lyrics/main.js`, `mod.json` (`{"place": "none"}`): the supervisor. Every 5 seconds, while `window()?.visible`, it lists terminals with `hc ls --json`, finds the live one named `lyrics`, replaces it if it is not running `python3`, starts one with `hc run --json --bg --keep --no-parent --name lyrics -- python3 -B <path>/lyrics.py` if missing, and calls `layout.set` when the `lyrics` block does not point at its address.
- `mods/lyrics/layout-patch.js`: the pure function `patchLayout(tree, address, height)` the supervisor uses. Herdr removes a terminal block from the layout when its terminal ends, so it re-adds the block inside `lyrics-wrap` (or before `lyrics-watch` when there is no wrapper).
- `mods/lyrics/lyrics.py`: reads `playerctl -p spotify metadata --format` once per cycle (about every 500 ms), fetches `https://lrclib.net/api/get` with `track_name`, `artist_name`, `album_name`, `duration` on a background thread, caches per track, and draws three rows with ANSI (`\e[2m` dim, `\e[1;7m` active) on the alternate screen.

## Watch out

- `hc run` without `--bg` blocks until the program ends, and without `--no-parent` the terminal dies with its parent and shows up as a sub-agent in the sidebar.
- `layout.set` replaces the whole tree and rejects a four-value `padding` (only a number or `[vertical, horizontal]`).
- A mod only runs while its block is in the layout, hence the 0 px `lyrics-watch` block.
- Decisions must come from `hc ls` and the layout file, never from mod memory: a mod reload clears memory and would start a second terminal.
- LRCLIB returns 404, `instrumental: true`, or `syncedLyrics: null` for many tracks. Treat all of them, and any network error, as "no lyrics" and retry after 60 seconds.
- Linux only (`playerctl`). The strip height assumes JetBrains Mono 14 and the layout's terminal padding.

## Done when

- `herdr-app check mods/lyrics` passes and `herdr-app status` shows no errors.
- With a synced track playing, the strip shows three rows and the middle row changes as the song advances.
- After `hc kill lyrics`, exactly one terminal named `lyrics` is running again within 15 seconds and the strip fills in.
- The `lyrics` terminal does not appear in `herdr-app ls` or the sidebar.
- `python3 -B -m unittest discover -s mods/lyrics/tests` and `node --test mods/lyrics/tests/layout_patch.test.mjs` pass.
