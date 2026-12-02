import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lyrics  # noqa: E402
from lyrics import (  # noqa: E402
    Track,
    active_index,
    build_rows,
    display_width,
    fit,
    parse_lrc,
    render,
)

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
TRACK = Track("Party Girl", "Kee Nola", "It's Not You, It's Me", 139.0)
LINES = [(10.0, "a"), (20.0, "b"), (30.0, "c")]


class ParseLrc(unittest.TestCase):
    def test_parse_lrc_sorted_and_multiple_stamps(self):
        got = parse_lrc("[01:20.00] b\n[00:10.50][02:00.00] a")
        self.assertEqual(got, [(10.5, "a"), (80.0, "b"), (120.0, "a")])

    def test_parse_lrc_ignores_metadata_and_blank(self):
        self.assertEqual(parse_lrc("[ar:X]\n\n[00:01.00] hi"), [(1.0, "hi")])

    def test_parse_lrc_keeps_empty_text(self):
        self.assertEqual(parse_lrc("[00:05.00] "), [(5.0, "")])


class ActiveIndex(unittest.TestCase):
    def test_active_index_before_first_is_minus_one(self):
        self.assertEqual(active_index([(10.0, "a")], 9.99), -1)
        self.assertEqual(active_index([], 5.0), -1)

    def test_active_index_exact_and_after_last(self):
        self.assertEqual(active_index([(10.0, "a"), (20.0, "b")], 10.0), 0)
        self.assertEqual(active_index([(10.0, "a"), (20.0, "b")], 9999), 1)

    def test_active_index_seek_backwards(self):
        self.assertEqual(active_index(LINES, 25.0), 1)
        self.assertEqual(active_index(LINES, 12.0), 0)


class BuildRows(unittest.TestCase):
    def test_build_rows_lyrics_middle_active(self):
        self.assertEqual(
            build_rows(TRACK, LINES, 1, "lyrics"),
            [("a", "dim"), ("b", "active"), ("c", "dim")],
        )

    def test_build_rows_first_and_last_pad_empty(self):
        self.assertEqual(build_rows(TRACK, LINES, 0, "lyrics")[0], ("", "dim"))
        self.assertEqual(build_rows(TRACK, LINES, 2, "lyrics")[2], ("", "dim"))

    def test_build_rows_empty_active_line_shows_note(self):
        lines = [(1.0, "a"), (2.0, ""), (3.0, "c")]
        self.assertEqual(
            build_rows(TRACK, lines, 1, "lyrics"),
            [("a", "dim"), ("\u266a", "active"), ("c", "dim")],
        )

    def test_build_rows_empty_neighbour_line_shows_note_but_padding_stays_empty(self):
        lines = [(1.0, "a"), (2.0, ""), (3.0, "c")]
        self.assertEqual(
            build_rows(TRACK, lines, 0, "lyrics"),
            [("", "dim"), ("a", "active"), ("\u266a", "dim")],
        )
        self.assertEqual(
            build_rows(TRACK, lines, 2, "lyrics"),
            [("\u266a", "dim"), ("c", "active"), ("", "dim")],
        )

    def test_build_rows_intro_shows_title_artist(self):
        self.assertEqual(
            build_rows(TRACK, LINES, -1, "lyrics"),
            [("", "dim"), ("Kee Nola - Party Girl", "active"), ("", "dim")],
        )

    def test_build_rows_stopped_and_no_lyrics(self):
        self.assertEqual(
            build_rows(None, [], -1, "stopped"),
            [("", "dim"), ("Spotify tidak diputar", "dim"), ("", "dim")],
        )
        self.assertEqual(
            build_rows(TRACK, [], -1, "no_lyrics"),
            [("", "dim"), ("Kee Nola - Party Girl", "active"), ("", "dim")],
        )


class Fit(unittest.TestCase):
    def test_fit_truncates_by_display_width(self):
        got = fit("日本語日本語", 7)
        self.assertLessEqual(display_width(got), 7)
        self.assertTrue(got.endswith("…"))
        self.assertEqual(fit("abc", 10), "abc")
        self.assertEqual(fit("abcdef", 4), "abc…")

    def test_fit_degenerate_widths(self):
        self.assertEqual(fit("abc", 0), "")
        self.assertEqual(fit("abc", 1), "…")


class Render(unittest.TestCase):
    ROWS = [("a", "dim"), ("b", "active"), ("c", "dim")]

    def test_render_has_exact_row_count_and_styles(self):
        out = render(self.ROWS, 20, 3)
        self.assertEqual(len(out.split("\r\n")), 3)
        self.assertEqual(out.count("\x1b[1;7m"), 1)
        self.assertEqual(out.count("\x1b[2m"), 2)

    def test_render_extra_rows_center_stays_middle(self):
        lines = render(self.ROWS, 20, 5).split("\r\n")
        self.assertEqual(len(lines), 5)
        self.assertIn("\x1b[1;7m", lines[2])
        only = render(self.ROWS, 20, 1).split("\r\n")
        self.assertEqual(len(only), 1)
        self.assertIn("\x1b[1;7m", only[0])

    def test_render_active_row_padded_to_full_width(self):
        # An empty active line must still show as a highlighted bar.
        rows = [("a", "dim"), ("", "active"), ("c", "dim")]
        active = render(rows, 10, 3).split("\r\n")[1]
        self.assertEqual(len(ANSI.sub("", active)), 10)


if __name__ == "__main__":
    unittest.main()
