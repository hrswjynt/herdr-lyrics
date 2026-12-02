import http.client
import os
import re
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lyrics import (  # noqa: E402
    LyricsCache,
    PlayerState,
    Resizer,
    Track,
    choose_mode,
    fetch_synced,
    read_player,
    step,
    terminal_size,
)

TRACK = Track("Party Girl", "Kee Nola", "It's Not You, It's Me", 139.358)
LINES = [(10.0, "a"), (20.0, "b"), (30.0, "c")]


def cp(stdout="", code=0):
    return subprocess.CompletedProcess([], code, stdout=stdout, stderr="")


class Resp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body.encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener(body=None, exc=None, seen=None):
    def f(req, timeout=None):
        if seen is not None:
            seen.append((req, timeout))
        if exc is not None:
            raise exc
        return Resp(body)

    return f


def settle(cache, track, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        got = cache.get(track)
        if got is not None:
            return got
        time.sleep(0.01)
    return None


class ReadPlayer(unittest.TestCase):
    def test_read_player_parses_metadata_position(self):
        seen = []

        def run(args, **kw):
            seen.append(args)
            return cp("Playing\tParty Girl\tKee Nola\tIt's Not You, It's Me\t139358000\t12400000\n")

        got = read_player(run)
        self.assertEqual(got, PlayerState("Playing", TRACK, 12.4))
        self.assertEqual(seen[0][0], "playerctl")
        self.assertIn("spotify", seen[0])

    def test_read_player_absent_when_playerctl_fails(self):
        got = read_player(lambda args, **kw: cp("No players found\n", 1))
        self.assertEqual(got, PlayerState("Absent", None, 0.0))

    def test_read_player_absent_when_playerctl_missing_or_hangs(self):
        def missing(args, **kw):
            raise FileNotFoundError("playerctl")

        def hangs(args, **kw):
            raise subprocess.TimeoutExpired(args, 2)

        self.assertEqual(read_player(missing).status, "Absent")
        self.assertEqual(read_player(hangs).status, "Absent")

    def test_read_player_decodes_leniently(self):
        # A title with invalid UTF-8 must not crash the strip.
        seen = {}

        def run(args, **kw):
            seen.update(kw)
            return cp("Playing\tT\tA\tB\t1000000\t0\n")

        read_player(run)
        self.assertEqual(seen.get("errors"), "replace")

    def test_read_player_stopped_has_no_track(self):
        got = read_player(lambda args, **kw: cp("Stopped\t\t\t\t\t0\n"))
        self.assertEqual(got.status, "Stopped")
        self.assertIsNone(got.track)


class FetchSynced(unittest.TestCase):
    def test_fetch_synced_returns_synced_text(self):
        body = '{"syncedLyrics":"[00:01.00] x","instrumental":false}'
        self.assertEqual(fetch_synced(TRACK, opener(body)), "[00:01.00] x")

    def test_fetch_synced_none_cases(self):
        cases = {
            "404": opener(exc=urllib.error.HTTPError("u", 404, "nf", {}, None)),
            "null": opener('{"syncedLyrics":null,"instrumental":false}'),
            "empty": opener('{"syncedLyrics":"","instrumental":false}'),
            "instrumental": opener('{"syncedLyrics":"[00:01.00] x","instrumental":true}'),
            "bad json": opener("not json"),
            "not a dict": opener("[1,2]"),
            "network": opener(exc=urllib.error.URLError("down")),
            "truncated body": opener(exc=http.client.IncompleteRead(b"")),
            "bad status line": opener(exc=http.client.BadStatusLine("x")),
            "timeout": opener(exc=TimeoutError()),
        }
        for name, op in cases.items():
            with self.subTest(name):
                self.assertIsNone(fetch_synced(TRACK, op))

    def test_fetch_sends_generic_user_agent_and_encoded_query(self):
        seen = []
        track = Track("Rock & Roll", "AC/DC", "Back In Black", 255.4)
        fetch_synced(track, opener('{"syncedLyrics":null}', seen=seen), timeout=3.0)
        req, timeout = seen[0]
        self.assertEqual(req.get_header("User-agent"), "herdr-lyrics-mod")
        self.assertEqual(timeout, 3.0)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(req.full_url).query)
        self.assertEqual(q["track_name"], ["Rock & Roll"])
        self.assertEqual(q["artist_name"], ["AC/DC"])
        self.assertEqual(q["album_name"], ["Back In Black"])
        self.assertEqual(q["duration"], ["255"])


class Cache(unittest.TestCase):
    def test_cache_reuses_result_for_same_track(self):
        calls = []

        def fetch(track):
            calls.append(track)
            return "[00:01.00] x"

        cache = LyricsCache(fetch)
        self.assertEqual(settle(cache, TRACK), [(1.0, "x")])
        self.assertEqual(cache.get(TRACK), [(1.0, "x")])
        cache.wait_idle()
        self.assertEqual(len(calls), 1)

    def test_cache_does_not_leak_between_tracks(self):
        other = Track("Other", "Someone", "", 100.0)
        release = threading.Event()

        def fetch(track):
            if track == TRACK:
                release.wait(3)
                return "[00:01.00] a"
            return "[00:02.00] b"

        cache = LyricsCache(fetch)
        self.assertIsNone(cache.get(TRACK))  # slow, pending
        self.assertEqual(settle(cache, other), [(2.0, "b")])
        release.set()
        self.assertEqual(settle(cache, TRACK), [(1.0, "a")])
        self.assertEqual(cache.get(other), [(2.0, "b")])

    def test_cache_retries_none_after_ttl(self):
        calls = []
        now = [0.0]

        def fetch(track):
            calls.append(1)
            return None

        cache = LyricsCache(fetch, retry_after=60.0, now=lambda: now[0])
        self.assertIsNone(cache.get(TRACK))
        cache.wait_idle()
        now[0] = 10.0
        self.assertIsNone(cache.get(TRACK))
        cache.wait_idle()
        self.assertEqual(len(calls), 1)
        now[0] = 61.0
        self.assertIsNone(cache.get(TRACK))
        cache.wait_idle()
        self.assertEqual(len(calls), 2)


class ChooseMode(unittest.TestCase):
    def test_choose_mode_cases(self):
        playing = PlayerState("Playing", TRACK, 1.0)
        cases = [
            (playing, LINES, "lyrics"),
            (PlayerState("Paused", TRACK, 1.0), LINES, "lyrics"),
            (playing, None, "no_lyrics"),
            (playing, [], "no_lyrics"),
            (PlayerState("Absent", None, 0.0), LINES, "stopped"),
            (PlayerState("Stopped", None, 0.0), None, "stopped"),
            (PlayerState("Playing", None, 0.0), LINES, "stopped"),
        ]
        for state, lines, want in cases:
            with self.subTest(state=state.status, lines=lines):
                self.assertEqual(choose_mode(state, lines), want)


class FakeCache:
    def __init__(self, lines):
        self.lines = lines

    def get(self, track):
        return self.lines


class Step(unittest.TestCase):
    def test_step_does_not_block_on_slow_fetch(self):
        release = threading.Event()
        cache = LyricsCache(lambda track: (release.wait(3), "[00:01.00] x")[1])
        t0 = time.monotonic()
        out, _ = step(None, PlayerState("Playing", TRACK, 5.0), cache, 120, 3)
        elapsed = time.monotonic() - t0
        release.set()
        self.assertLess(elapsed, 0.5)
        self.assertIn("Kee Nola - Party Girl", out)

    def test_step_redraws_only_on_change(self):
        cache = FakeCache(LINES)
        out1, key = step(None, PlayerState("Playing", TRACK, 12.0), cache, 120, 3)
        self.assertIsNotNone(out1)
        out2, key = step(key, PlayerState("Playing", TRACK, 12.5), cache, 120, 3)
        self.assertIsNone(out2)
        out3, key = step(key, PlayerState("Playing", TRACK, 21.0), cache, 120, 3)
        self.assertIsNotNone(out3)
        self.assertIn("b", out3)

    def test_step_redraws_on_force_and_on_resize(self):
        cache = FakeCache(LINES)
        state = PlayerState("Playing", TRACK, 12.0)
        _, key = step(None, state, cache, 40, 3)
        forced, _ = step(key, state, cache, 40, 3, force=True)
        resized, _ = step(key, state, cache, 30, 3)
        self.assertIsNotNone(forced)
        self.assertIsNotNone(resized)

    def test_step_handles_other_row_counts(self):
        out, _ = step(None, PlayerState("Playing", TRACK, 12.0), FakeCache(LINES), 40, 5)
        self.assertEqual(len(out.split("\r\n")), 5)

    def test_step_draws_info_when_playing(self):
        out, _ = step(None, PlayerState("Playing", TRACK, 12.0), FakeCache(LINES), 190, 3)
        self.assertIn("Kee Nola - Party Girl", out)
        self.assertIn("0:12", out)
        self.assertIn("2:19", out)
        self.assertIn("●", out)

    def test_step_no_info_when_stopped(self):
        out, _ = step(None, PlayerState("Stopped", None, 0.0), FakeCache(None), 190, 3)
        self.assertIn("Spotify tidak diputar", out)
        self.assertNotIn("●", out)
        self.assertNotIn("━", out)

    def test_step_redraws_when_bar_text_changes(self):
        cache = FakeCache(LINES)
        _, key = step(None, PlayerState("Playing", TRACK, 12.0), cache, 190, 3)
        same, key = step(key, PlayerState("Playing", TRACK, 12.2), cache, 190, 3)
        later, _ = step(key, PlayerState("Playing", TRACK, 13.0), cache, 190, 3)
        self.assertIsNone(same)
        self.assertIsNotNone(later)

    def test_step_narrow_bar_fills_the_width(self):
        out, _ = step(None, PlayerState("Playing", TRACK, 12.0), FakeCache(LINES), 80, 6)
        bar = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", out.split("\r\n")[1])
        self.assertEqual(len(bar), 80)

    def test_step_stopped_shows_message(self):
        out, _ = step(None, PlayerState("Absent", None, 0.0), FakeCache(None), 120, 3)
        self.assertIn("Spotify tidak diputar", out)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class TestResizer(unittest.TestCase):
    def make(self, run=None):
        calls = []

        def default_run(argv, **kwargs):
            calls.append(argv)
            return cp()

        clock = Clock()
        return Resizer(run=run or default_run, now=clock), calls, clock

    def test_no_call_when_rows_match(self):
        resizer, calls, _ = self.make()
        self.assertFalse(resizer.poke(190, 3))
        self.assertFalse(resizer.poke(80, 6))
        resizer.wait_idle()
        self.assertEqual(calls, [])

    def test_calls_resize_when_rows_differ(self):
        resizer, calls, clock = self.make()
        self.assertTrue(resizer.poke(80, 3))
        resizer.wait_idle()
        self.assertEqual(
            calls,
            [["herdr-app", "do", "layout.resize", "--id", "lyrics-wrap", "--px", "146"]],
        )
        clock.t += 10
        self.assertTrue(resizer.poke(190, 6))
        resizer.wait_idle()
        self.assertEqual(calls[-1][-2:], ["--px", "92"])

    def test_throttled(self):
        resizer, calls, clock = self.make()
        self.assertTrue(resizer.poke(80, 3))
        self.assertFalse(resizer.poke(80, 3))
        clock.t += 4.9
        self.assertFalse(resizer.poke(80, 3))
        clock.t += 0.2
        self.assertTrue(resizer.poke(80, 3))
        resizer.wait_idle()
        self.assertEqual(len(calls), 2)

    def test_failures_are_swallowed(self):
        failures = [
            FileNotFoundError("herdr-app"),
            subprocess.TimeoutExpired("herdr-app", 5),
            None,  # non-zero exit code
        ]
        for failure in failures:
            def run(argv, **kwargs):
                if failure is None:
                    return cp(code=1)
                raise failure

            resizer, _, clock = self.make(run)
            with self.subTest(failure=repr(failure)):
                self.assertTrue(resizer.poke(80, 3))
                resizer.wait_idle()
                clock.t += 10
                self.assertTrue(resizer.poke(80, 3))
                resizer.wait_idle()

    def test_poke_does_not_block(self):
        release = threading.Event()
        resizer, _, _ = self.make(lambda argv, **kwargs: (release.wait(3), cp())[1])
        t0 = time.monotonic()
        self.assertTrue(resizer.poke(80, 3))
        elapsed = time.monotonic() - t0
        release.set()
        resizer.wait_idle()
        self.assertLess(elapsed, 0.5)


class TerminalSize(unittest.TestCase):
    def test_terminal_size_returns_cols_rows(self):
        with mock.patch("shutil.get_terminal_size", return_value=os.terminal_size((100, 3))):
            self.assertEqual(terminal_size(), (100, 3))


if __name__ == "__main__":
    unittest.main()
