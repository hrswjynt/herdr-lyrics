# herdr-lyrics

Synced Spotify lyrics, the song title and a seek bar in a strip at the bottom of the [Herdr](https://herdr.dev) desktop app.

![The lyrics strip: lyrics on the left, artist, title and seek bar on the right](preview.png)

*The strip as it looks in Herdr: the previous and next lyric lines dimmed, the current one highlighted, and the song with its seek bar on the right.*

The strip sits above Herdr's status bar and follows the song as it plays. Wide, it is three rows in two columns. When the window is narrow it stacks into six rows by itself. It is a real Herdr terminal, so the font, size, line height and colours come from your own terminal settings and theme, and it sits in the same kind of rounded card as your panes.

## Features

- **Synced lyrics**, three lines: previous, current (highlighted) and next. Seeking in Spotify moves it with you.
- **Song and seek bar.** `artist - title` and a `1:23 ━━━●─── 3:48` bar that follows playback.
- **Two layouts.** Wide: lyrics on the left, song and seek bar on the right. Narrow (under 100 columns): the song, the seek bar and a separator on top, the three lyric rows below. The card changes height by itself.
- **Looks like your terminal.** Font, size, theme and ANSI colours are Herdr's own. Nothing is hard-coded.
- **Survives restarts.** A small mod keeps the lyrics terminal alive and re-attaches the layout to it after a Herdr or core restart. You never start anything by hand.
- **Quiet.** It redraws only when the visible lines change, and it stays out of your tabs and sidebar.
- **Sensible fallbacks.** Instrumental breaks show `♪`. Tracks without synced lyrics show `artist - title`. With Spotify closed or stopped it says so.
- **No dependencies.** Python 3 standard library only.

## Requirements

|  |  |
|---|---|
| OS | Linux (it reads playback through `playerctl`) |
| Player | Spotify, exposed over MPRIS as `spotify` (check with `playerctl -l`) |
| Herdr | The desktop app, tested on 0.1.18 |
| Runtime | `python3` and `playerctl` on your `PATH` |
| Network | Access to `lrclib.net` |

## Install

```sh
git clone https://github.com/hrswjynt/herdr-lyrics
cd herdr-lyrics

cp layouts/main-lyrics.json ~/.config/herdr-app/layouts/
cp -r mods/lyrics ~/.config/herdr-app/mods/

herdr-app check ~/.config/herdr-app/mods/lyrics     # should print "check passed"
herdr-app do layout.switch --name main-lyrics
```

Play a song. Within about 10 seconds a terminal named `lyrics` starts and the strip fills in.

`main-lyrics` is a copy of Herdr's own `main` layout (0.1.18) with two extra blocks in the `work` column, just above `status`. Because it is a copy, it does not follow later changes to `main`. If you use your own layout, copy those two blocks into it instead (see [How it works](#how-it-works)) and keep the mod as it is.

## Using it

There is nothing to operate. The strip follows whatever Spotify is playing.

| Situation | What you see |
|---|---|
| Synced lyrics found | Previous, current and next line, plus `artist - title` and the seek bar |
| Before the first timed line | `artist - title` in the middle row |
| Empty lyric line (instrumental break) | `♪` |
| No synced lyrics for the track | `artist - title` |
| Spotify closed or stopped | `Spotify tidak diputar` ("Spotify is not playing") |

Wide (100 columns or more), 92 px tall:

```
previous lyric (dim)            │               artist - title
CURRENT LYRIC (highlighted)     │  1:23 ━━━━●────────── 3:48
next lyric (dim)                │
```

Narrow (fewer than 100 columns), 146 px tall:

```
artist - title
1:23 ━━━━━━━━●──────────── 3:48
────────────────────────────────
previous lyric (dim)
CURRENT LYRIC (highlighted)
next lyric (dim)
```

Clicking the strip focuses it, and then what you type goes to the lyrics script rather than your shell. Click back on a pane to leave.

## Privacy and what it runs

Read this before installing. Herdr mods are trusted code.

- `lyrics.py` also runs `herdr-app do layout.resize --id lyrics-wrap --px <height>` when the strip needs a different card height (at most once every 5 seconds, and only when the height is off).
- The mod runs `hc` (herdr-core) every 5 seconds, only while the window is visible. It keeps one terminal named `lyrics` alive and calls `layout.set` on your `main-lyrics` layout when that terminal's address changes.
- `lyrics.py` calls `playerctl` about twice a second, and sends the **title, artist, album and duration** of the current track to `https://lrclib.net` to fetch lyrics. Results are cached per track while it runs.
- Nothing else is read or sent. There is no account, no API key and no telemetry.

## How it works

```
 Spotify ──MPRIS──▶ playerctl ──▶ lyrics.py ◀── LRCLIB (lrclib.net)
                                     │
                                     ▼ ANSI, 3 rows
                         terminal "lyrics" (hc --keep)
                                     ▲
                                     │ shown by
      layouts/main-lyrics.json  ──  lyrics-wrap ▸ lyrics   (the card)
                                     ▲
                                     │ keeps alive / re-points
                         mods/lyrics/main.js   in lyrics-watch (0 px block)
```

- **`mods/lyrics/lyrics.py`** is the strip. It reads `playerctl -p spotify metadata` once per cycle (about every 500 ms), fetches synced lyrics from LRCLIB on a background thread so the loop never waits on the network, finds the active line by playback position and draws the strip on the alternate screen: three rows in two columns when wide, six stacked rows when narrow, with a seek bar built from the playback position. Active row `\e[1;7m`, others `\e[2m`. Text is cut to the terminal width by display cells, so wide characters are measured correctly, and it redraws on resize.
- **`mods/lyrics/main.js`** is a supervisor mod. A layout can only point a block at a terminal that already exists, and a terminal that dies or returns as an empty shell after a restart is not re-run. So every 5 seconds the mod looks at `hc ls --json`, starts `lyrics.py` if there is no live `lyrics` terminal, and points the `lyrics` block at it. It decides from `hc` and the layout file, never from its own memory, so reloading the mod can never start a second terminal.
- **`mods/lyrics/layout-patch.js`** is the pure function the supervisor uses to edit the layout. Herdr removes a terminal block when its terminal ends, so it also puts the block back.
- **`layouts/main-lyrics.json`** adds, in the `work` column before `status`:
  - `lyrics-wrap`, a column 92 px tall with padding `[4, 8]`, holding the `lyrics` terminal block with the same frame as a pane card (`background`, 1 px `border`, radius 10);
  - `lyrics-watch`, a 0 px block that shows the `lyrics` mod. A mod only runs while its block is in the layout, hence the empty block.

- **Card height.** A terminal block cannot change its own height, so the script compares its row count with the layout it wants (3 or 6) and asks Herdr with `herdr-app do layout.resize`. This also repairs the height after the supervisor re-applies the layout, which resets it to 92 px.

The terminal is started with `hc run --bg --keep --no-parent`. Without `--bg`, `hc run` blocks until the program ends. Without `--no-parent`, the terminal dies with its parent and shows up as a sub-agent in your sidebar.

## Customising

- **Height.** The strip sizes its own card: rows × 18 px + 38 px, so 92 px wide and 146 px narrow (18 px is one JetBrains Mono 14 row; 38 px is the layout's terminal padding, the border and the wrapper's padding). If you change the font size or `terminal_line_height`, change `ROW_PX` in `lyrics.py` to match, and `size.px` of `lyrics-wrap` in the layout for the 3-row height.
- **Breakpoint.** `NARROW_COLS = 100` in `lyrics.py` is the width, in terminal columns, below which the strip stacks.
- **Hide it temporarily.** `herdr-app do layout.hide --id lyrics-wrap`, and `layout.show` to bring it back.
- **Another look.** The card uses `background` and `border` from your theme. Change them on the `lyrics` block in `layouts/main-lyrics.json`.

## Troubleshooting

| Problem | Check |
|---|---|
| Strip stays empty | `herdr-app status` for errors; `hc ls --json` should list a `python3` terminal named `lyrics` |
| Always shows `Spotify tidak diputar` | `playerctl -p spotify status` must print `Playing` or `Paused`; `playerctl -l` should list `spotify` |
| Shows only `artist - title` | LRCLIB has no synced lyrics for that track |
| Lyrics are off by a moment or wrong | LRCLIB matched another version of the song; the timing comes from there |
| Mod fails `herdr-app check` | Run it again and read the exact error it prints |

## Uninstall

```sh
herdr-app do layout.switch --name main
hc kill lyrics
rm ~/.config/herdr-app/layouts/main-lyrics.json
rm -r ~/.config/herdr-app/mods/lyrics
```

## Development

```sh
python3 -B -m unittest discover -s mods/lyrics/tests
cd mods/lyrics && node --test tests/layout_patch.test.mjs
```

63 Python tests cover the LRC parser, active-line lookup, row building, both layouts and the seek bar, width-aware truncation, `playerctl` and LRCLIB handling (every failure mode returns "no lyrics" instead of raising), the per-track cache, the card resizer and the redraw loop. 8 Node tests cover the layout patching.

`RECIPE.md` is a short brief from which the layout and mod can be rebuilt from scratch.

## Limitations

- Linux and Spotify only.
- Line-level sync only, not word by word.
- No next-song line: Spotify does not expose its queue over MPRIS.
- The card heights assume 18 px rows (JetBrains Mono 14, line height 1).
- Lyrics and timing depend on what LRCLIB has.
- The layout is a snapshot of Herdr's `main` layout and is not updated with it.

## License

[MIT](LICENSE). Modify it, fork it, ship it.

## Credits

Lyrics come from [LRCLIB](https://lrclib.net), a free and open lyrics service. Please be kind to it: this project caches every track and sends one request per track.
