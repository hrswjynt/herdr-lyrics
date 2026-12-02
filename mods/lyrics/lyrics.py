"""Three-line synced lyrics strip for a Herdr terminal block.

Pure core first (parse, pick the active line, build and render rows); the I/O
(playerctl, LRCLIB, main loop) is added below it.
"""
from __future__ import annotations

import http.client
import json
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
from bisect import bisect_right
from dataclasses import dataclass

Line = tuple[float, str]
Row = tuple[str, str]  # (text, style) with style "dim" or "active"

NOTE = "♪"
DIM = "\x1b[2m"
ACTIVE = "\x1b[1;7m"
RESET = "\x1b[0m"
CLEAR_EOL = "\x1b[K"
HOME = "\x1b[H"

_STAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
_LEADING_STAMPS = re.compile(r"^\s*(?:\[\d+:\d+(?:\.\d+)?\]\s*)+")


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    album: str
    duration: float


def parse_lrc(text: str) -> list[Line]:
    """Parse `[mm:ss.xx] text` lines; one line may carry several stamps."""
    out: list[Line] = []
    for raw in text.splitlines():
        lead = _LEADING_STAMPS.match(raw)
        if not lead:
            continue
        body = raw[lead.end():].strip()
        for m in _STAMP.finditer(lead.group(0)):
            out.append((int(m.group(1)) * 60 + float(m.group(2)), body))
    out.sort(key=lambda item: item[0])  # stable: equal times keep file order
    return out


def active_index(lines: list[Line], position: float) -> int:
    """Index of the last line whose time is <= position, or -1 before the first."""
    return bisect_right([t for t, _ in lines], position) - 1


def build_rows(track: Track | None, lines: list[Line], idx: int, mode: str) -> list[Row]:
    if mode == "stopped" or track is None:
        return [("", "dim"), ("Spotify tidak diputar", "dim"), ("", "dim")]
    if mode == "no_lyrics" or idx < 0:
        return [("", "dim"), (f"{track.artist} - {track.title}", "active"), ("", "dim")]

    def text(i: int) -> str:
        # An empty line inside the song (an instrumental break) shows a note;
        # positions outside the song stay blank padding.
        return (lines[i][1] or NOTE) if 0 <= i < len(lines) else ""

    return [(text(idx - 1), "dim"), (text(idx), "active"), (text(idx + 1), "dim")]


def display_width(s: str) -> int:
    width = 0
    for ch in s:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def fit(s: str, cols: int) -> str:
    """Cut s to at most cols display cells, ending in an ellipsis when cut."""
    if cols <= 0:
        return ""
    if display_width(s) <= cols:
        return s
    out, used = "", 0
    for ch in s:
        w = display_width(ch)
        if used + w > cols - 1:
            break
        out += ch
        used += w
    return out + "…"


NARROW_COLS = 100  # strictly fewer columns than this stacks the strip
RIGHT_MIN = 24
ROW_PX = 18
CHROME_PX = 38  # terminal padding 28 + border 2 + wrapper padding 8
SEPARATOR = " │ "


def is_narrow(cols: int) -> bool:
    return cols < NARROW_COLS


def wanted_rows(cols: int) -> int:
    return 6 if is_narrow(cols) else 3


def card_px(rows: int) -> int:
    return rows * ROW_PX + CHROME_PX


def right_width(cols: int) -> int:
    return max(RIGHT_MIN, cols * 4 // 10)


def fmt_time(seconds: float) -> str:
    whole = max(0, int(seconds))
    return f"{whole // 60}:{whole % 60:02d}"


def seek_bar(position: float, duration: float, width: int) -> str:
    """`m:ss ━━●── m:ss`, exactly width cells (or just the times when too narrow)."""
    if duration > 0:
        position = min(max(position, 0.0), duration)
    left, right = fmt_time(position), fmt_time(duration)
    bar_w = width - len(left) - len(right) - 2
    if bar_w < 3:
        return fit(f"{left} {right}", width)
    fraction = position / duration if duration > 0 else 0.0
    cursor = min(bar_w - 1, int(fraction * bar_w))
    return f"{left} {'━' * cursor}●{'─' * (bar_w - cursor - 1)} {right}"


Info = tuple[str, str]  # (artist - title, seek bar)


def info_width(cols: int) -> int:
    return cols if is_narrow(cols) else right_width(cols)


def build_info(track: Track | None, position: float, width: int) -> Info | None:
    if track is None:
        return None
    return f"{track.artist} - {track.title}", seek_bar(position, track.duration, width)


def _cell(text: str, style: str, width: int) -> str:
    """A lyric cell cut and padded to exactly width cells, dim or reverse video."""
    text = fit(text, width)
    text += " " * (width - display_width(text))
    return f"{ACTIVE if style == 'active' else DIM}{text}{RESET}"


def _eol(width: int, cols: int) -> str:
    """Erase to end of line, unless the row already fills it: after the last
    column is written the cursor still sits on it, and erasing would wipe it."""
    return CLEAR_EOL if width < cols else ""


def _render_wide(rows: list[Row], info: Info | None, cols: int, nrows: int) -> str:
    right = right_width(cols)
    left = cols - right - len(SEPARATOR)
    title, bar = info or ("", "")
    title = fit(title, right)
    right_cells = {-1: " " * (right - display_width(title)) + title, 0: bar, 1: ""}
    screen = [CLEAR_EOL] * nrows
    centre = nrows // 2
    for offset in (-1, 0, 1):
        pos = centre + offset
        if not 0 <= pos < nrows:
            continue
        text, style = rows[1 + offset]
        width = left + len(SEPARATOR) + display_width(right_cells[offset])
        screen[pos] = (
            _cell(text, style, left)
            + f"{DIM}{SEPARATOR}{RESET}"
            + right_cells[offset]
            + _eol(width, cols)
        )
    return HOME + "\r\n".join(screen)


def _render_narrow(rows: list[Row], info: Info | None, cols: int, nrows: int) -> str:
    title, bar = info or ("", "")
    title, bar = fit(title, cols), fit(bar, cols)
    stacked = [
        (title, display_width(title)),
        (bar, display_width(bar)),
        (f"{DIM}{'─' * max(cols, 0)}{RESET}", max(cols, 0)),
        *((_cell(text, style, cols), max(cols, 0)) for text, style in rows),
    ]
    screen = [line + _eol(width, cols) for line, width in stacked[:nrows]]
    screen += [CLEAR_EOL] * (nrows - len(screen))
    return HOME + "\r\n".join(screen)


def render(rows: list[Row], cols: int, nrows: int, info: Info | None = None) -> str:
    """Paint the strip into nrows screen rows: two columns when wide, stacked when narrow."""
    if is_narrow(cols):
        return _render_narrow(rows, info, cols, nrows)
    return _render_wide(rows, info, cols, nrows)


# --- I/O -------------------------------------------------------------------

LRCLIB_URL = "https://lrclib.net/api/get"
USER_AGENT = "herdr-lyrics-mod"
POLL_SECONDS = 0.5
_FORMAT = "{{status}}\t{{title}}\t{{artist}}\t{{album}}\t{{mpris:length}}\t{{position}}"


@dataclass(frozen=True)
class PlayerState:
    status: str  # "Playing", "Paused", "Stopped" or "Absent"
    track: Track | None
    position: float  # seconds


def _micro(value: str) -> float:
    try:
        return int(value) / 1e6
    except ValueError:
        return 0.0


def read_player(run=subprocess.run) -> PlayerState:
    absent = PlayerState("Absent", None, 0.0)
    try:
        done = run(
            ["playerctl", "-p", "spotify", "metadata", "--format", _FORMAT],
            capture_output=True, text=True, errors="replace", timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return absent
    if done.returncode != 0 or not done.stdout.strip():
        return absent
    parts = done.stdout.rstrip("\n").split("\t")
    if len(parts) != 6:
        return absent
    status, title, artist, album, length, position = parts
    track = Track(title, artist, album, _micro(length)) if title else None
    return PlayerState(status, track, _micro(position))


def fetch_synced(track: Track, urlopen=urllib.request.urlopen, timeout: float = 5.0) -> str | None:
    """Synced lyrics text from LRCLIB, or None for any kind of miss or failure."""
    query = urllib.parse.urlencode({
        "track_name": track.title,
        "artist_name": track.artist,
        "album_name": track.album,
        "duration": int(round(track.duration)),
    })
    req = urllib.request.Request(f"{LRCLIB_URL}?{query}", headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    if not isinstance(data, dict) or data.get("instrumental"):
        return None
    synced = data.get("syncedLyrics")
    return synced if isinstance(synced, str) and synced.strip() else None


class LyricsCache:
    """Per-track lyrics, fetched on a background thread so get() never blocks."""

    def __init__(self, fetch=fetch_synced, retry_after: float = 60.0, now=time.monotonic):
        self._fetch = fetch
        self._retry_after = retry_after
        self._now = now
        self._lock = threading.Lock()
        self._entries: dict[tuple, dict] = {}
        self._threads: list[threading.Thread] = []

    @staticmethod
    def _key(track: Track) -> tuple:
        return (track.title, track.artist, track.duration)

    def get(self, track: Track) -> list[Line] | None:
        key = self._key(track)
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and (
                entry["pending"]
                or entry["lines"] is not None
                or self._now() - entry["at"] < self._retry_after
            ):
                return entry["lines"]
            entry = {"pending": True, "lines": None, "at": self._now()}
            self._entries[key] = entry
            thread = threading.Thread(target=self._work, args=(track, entry), daemon=True)
            self._threads.append(thread)
        thread.start()
        return None

    def _work(self, track: Track, entry: dict) -> None:
        try:
            text = self._fetch(track)
            lines = parse_lrc(text) if text else []
        except Exception:  # a failed fetch must never kill the strip
            lines = []
        with self._lock:
            entry["lines"] = lines or None
            entry["at"] = self._now()
            entry["pending"] = False

    def wait_idle(self, timeout: float = 2.0) -> None:
        with self._lock:
            threads = list(self._threads)
        for thread in threads:
            thread.join(timeout)


def choose_mode(state: PlayerState, lyrics: list[Line] | None) -> str:
    if state.status not in ("Playing", "Paused") or state.track is None:
        return "stopped"
    return "lyrics" if lyrics else "no_lyrics"


def terminal_size() -> tuple[int, int]:
    size = shutil.get_terminal_size((80, 3))
    return size.columns, size.lines


def step(prev_key, state: PlayerState, cache, cols: int, nrows: int, force: bool = False):
    """One loop iteration: (text to write or None, key describing what was drawn)."""
    lines = cache.get(state.track) if state.track is not None else None
    mode = choose_mode(state, lines)
    idx = active_index(lines or [], state.position)
    rows = build_rows(state.track, lines or [], idx, mode)
    playing = state.status in ("Playing", "Paused")
    info = build_info(state.track, state.position, info_width(cols)) if playing else None
    # The key holds the built info text, so an unchanged bar never redraws.
    key = (cols, nrows, tuple(rows), info)
    if key == prev_key and not force:
        return None, key
    return render(rows, cols, nrows, info), key


WRAP_ID = "lyrics-wrap"


class Resizer:
    """Asks Herdr to size the card for the layout in use.

    A terminal block cannot change its own height; the layout owns it. The
    supervisor's layout.set also resets it to the layout file's height, so this
    checks the real row count every cycle and asks again whenever it is off.
    The call runs on a thread: the draw loop never waits on herdr-app.
    """

    def __init__(self, run=subprocess.run, now=time.monotonic, min_gap: float = 5.0):
        self._run = run
        self._now = now
        self._min_gap = min_gap
        self._last: float | None = None
        self._threads: list[threading.Thread] = []

    def poke(self, cols: int, nrows: int) -> bool:
        wanted = wanted_rows(cols)
        if nrows == wanted:
            return False
        now = self._now()
        if self._last is not None and now - self._last < self._min_gap:
            return False
        self._last = now
        thread = threading.Thread(target=self._call, args=(card_px(wanted),), daemon=True)
        self._threads.append(thread)
        thread.start()
        return True

    def _call(self, px: int) -> None:
        argv = ["herdr-app", "do", "layout.resize", "--id", WRAP_ID, "--px", str(px)]
        try:
            self._run(argv, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass

    def wait_idle(self, timeout: float = 2.0) -> None:
        for thread in list(self._threads):
            thread.join(timeout)
        self._threads = [t for t in self._threads if t.is_alive()]


def main() -> None:
    cache = LyricsCache()
    resizer = Resizer()
    resized = threading.Event()
    signal.signal(signal.SIGWINCH, lambda *_: resized.set())
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    out = sys.stdout
    out.write("\x1b[?1049h\x1b[?25l\x1b[2J")  # alt screen: no scrollback bar
    key = None
    try:
        while True:
            force = resized.is_set()
            resized.clear()
            cols, nrows = terminal_size()
            resizer.poke(cols, nrows)
            text, key = step(key, read_player(), cache, cols, nrows, force)
            if text is not None:
                out.write(("\x1b[2J" if force else "") + text)
                out.flush()
            time.sleep(POLL_SECONDS)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        out.write("\x1b[?25h\x1b[0m\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
