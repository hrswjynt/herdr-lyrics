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


def render(rows: list[Row], cols: int, nrows: int) -> str:
    """Paint rows (3, middle = active) into nrows screen rows, centred."""
    screen = [CLEAR_EOL] * nrows
    centre = nrows // 2
    for offset in (-1, 0, 1):
        pos = centre + offset
        if not 0 <= pos < nrows:
            continue
        text, style = rows[1 + offset]
        text = fit(text, cols)
        if style == "active":
            text += " " * (cols - display_width(text))
            screen[pos] = f"{ACTIVE}{text}{RESET}{CLEAR_EOL}"
        else:
            screen[pos] = f"{DIM}{text}{RESET}{CLEAR_EOL}"
    return HOME + "\r\n".join(screen)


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
    key = (cols, nrows, tuple(rows))
    if key == prev_key and not force:
        return None, key
    return render(rows, cols, nrows), key


def main() -> None:
    cache = LyricsCache()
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
