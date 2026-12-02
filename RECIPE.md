# Lyrics strip

A strip above Herdr's status bar that shows the synced lyrics of the song playing in Spotify, with the song's artist and title and a seek bar. It is a real terminal inside a pane-like card, so it follows the terminal font and theme.

![Lyrics strip](preview.png)

## What you see

- Below the work area and above the 28 px status bar, a card 92 px tall when wide and 146 px when narrow, including an 8 px side margin and a 4 px vertical margin: a `lyrics-wrap` column with padding `[4, 8]`.
- Inside it, one terminal block with the same frame as a pane card: background `background`, 1 px `border` colour, radius 10. Its terminal padding comes from the layout (`[14, 12]`), so three 18 px rows fit in 84 px.
- Wide (100 columns or more), three rows in two columns split by a dim ` │ ` at 60% / 40%. Left: the previous lyric line dimmed, the current line in reverse video, the next line dimmed. Right: `artist - title` right-aligned on the first row, the seek bar `m:ss ━━●── m:ss` on the second, nothing on the third.
- Narrow (fewer than 100 columns), six rows: `artist - title`, the seek bar, a dim `─` line, then the three lyric rows across the full width.

## How it behaves

- The current line follows the Spotify playback position. Seeking backwards moves it back.
- Before the first timed line, and for tracks without synced lyrics, the current lyric row shows `<artist> - <title>`.
- The seek bar follows the playback position (seeking moves it), clamps at both ends and shows `0:00` as the total when Spotify reports no length.
- The card height follows the layout: `lyrics.py` compares its row count with the rows it wants (3 wide, 6 narrow) and calls `herdr-app do layout.resize --id lyrics-wrap --px <rows × 18 + 38>`, at most once every 5 seconds.
- When Spotify is closed or stopped, the current lyric row shows "Spotify tidak diputar" and the song info is blank.
- An empty lyric line inside a song shows as `♪`. Rows before the first line and after the last stay blank.
- Text wider than the terminal is cut with an ellipsis, measured in display cells (wide CJK characters count as two).
- It redraws only when the visible text changes (the lyric rows, or the seek bar text, about every 1-2 seconds) or the terminal is resized.
- If the lyrics terminal ends or comes back as an empty shell after a core restart, a supervisor starts it again within 5 seconds and points the layout block at it.

## Built from

- `layouts/main-lyrics.json`: a clone of Herdr's `main` layout. In the `work` column, before `status`, two blocks: `lyrics-wrap` (column, 92 px, padding `[4, 8]`) holding the `lyrics` terminal block, and `lyrics-watch` (block, 0 px) showing the `lyrics` mod.
- `mods/lyrics/main.js`, `mod.json` (`{"place": "none"}`): the supervisor. Every 5 seconds, while `window()?.visible`, it lists terminals with `hc ls --json`, finds the live one named `lyrics`, replaces it if it is not running `python3`, starts one with `hc run --json --bg --keep --no-parent --name lyrics -- python3 -B <path>/lyrics.py` if missing, and calls `layout.set` when the `lyrics` block does not point at its address.
- `mods/lyrics/layout-patch.js`: the pure function `patchLayout(tree, address, height)` the supervisor uses. Herdr removes a terminal block from the layout when its terminal ends, so it re-adds the block inside `lyrics-wrap` (or before `lyrics-watch` when there is no wrapper).
- `mods/lyrics/lyrics.py`: reads `playerctl -p spotify metadata --format` once per cycle (about every 500 ms), fetches `https://lrclib.net/api/get` with `track_name`, `artist_name`, `album_name`, `duration` on a background thread, caches per track, and draws the strip with ANSI (`\e[2m` dim, `\e[1;7m` active) on the alternate screen.

## Watch out

- `hc run` without `--bg` blocks until the program ends, and without `--no-parent` the terminal dies with its parent and shows up as a sub-agent in the sidebar.
- `layout.set` replaces the whole tree and rejects a four-value `padding` (only a number or `[vertical, horizontal]`).
- A mod only runs while its block is in the layout, hence the 0 px `lyrics-watch` block.
- A terminal block cannot change its own height. `layout.resize` is a runtime change that is not written to the layout file, so the supervisor's `layout.set` resets the card to the file's 92 px; the script notices its row count is off and asks again.
- Never end a row that fills the whole width with erase-to-end-of-line (`\e[K`): after the last column is written the cursor still sits on it, and the erase wipes that last character.
- Decisions must come from `hc ls` and the layout file, never from mod memory: a mod reload clears memory and would start a second terminal.
- LRCLIB returns 404, `instrumental: true`, or `syncedLyrics: null` for many tracks. Treat all of them, and any network error, as "no lyrics" and retry after 60 seconds.
- Linux only (`playerctl`). The strip height assumes JetBrains Mono 14 and the layout's terminal padding.

## Done when

- `herdr-app check mods/lyrics` passes and `herdr-app status` shows no errors.
- With a synced track playing and a wide window, the strip shows three rows with the song and seek bar on the right, and the current lyric row changes as the song advances.
- With the window narrower than 100 columns, the card grows to 146 px and the strip stacks into six rows; widening it again returns to 92 px.
- After `hc kill lyrics`, exactly one terminal named `lyrics` is running again within 15 seconds and the strip fills in.
- The `lyrics` terminal does not appear in `herdr-app ls` or the sidebar.
- `python3 -B -m unittest discover -s mods/lyrics/tests` (63 tests) and `node --test mods/lyrics/tests/layout_patch.test.mjs` pass.
