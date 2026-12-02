import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lyrics  # noqa: E402
from lyrics import (  # noqa: E402
    ACTIVE,
    CLEAR_EOL,
    RESET,
    Track,
    active_index,
    build_info,
    build_rows,
    card_px,
    display_width,
    fit,
    fmt_time,
    info_width,
    is_narrow,
    parse_lrc,
    render,
    right_width,
    seek_bar,
    wanted_rows,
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


class LayoutHelpers(unittest.TestCase):
    def test_wanted_rows_boundary(self):
        self.assertEqual(wanted_rows(100), 3)
        self.assertEqual(wanted_rows(99), 6)
        self.assertTrue(is_narrow(99))
        self.assertFalse(is_narrow(100))

    def test_card_px(self):
        self.assertEqual(card_px(3), 92)
        self.assertEqual(card_px(6), 146)

    def test_right_width(self):
        self.assertEqual(right_width(190), 76)
        self.assertEqual(right_width(100), 40)
        self.assertEqual(right_width(40), 24)

    def test_fmt_time(self):
        self.assertEqual(fmt_time(83.9), "1:23")
        self.assertEqual(fmt_time(0), "0:00")
        self.assertEqual(fmt_time(3600), "60:00")
        self.assertEqual(fmt_time(-5), "0:00")

    def test_seek_bar_middle(self):
        self.assertEqual(seek_bar(83, 228, 29), "1:23 " + "━" * 6 + "●" + "─" * 12 + " 3:48")

    def test_seek_bar_start_and_end(self):
        self.assertEqual(seek_bar(0, 228, 29), "0:00 ●" + "─" * 18 + " 3:48")
        end = "3:48 " + "━" * 18 + "● 3:48"
        self.assertEqual(seek_bar(228, 228, 29), end)
        self.assertEqual(seek_bar(999, 228, 29), end)

    def test_seek_bar_zero_duration(self):
        self.assertEqual(seek_bar(5, 0, 29), "0:05 ●" + "─" * 18 + " 0:00")

    def test_seek_bar_always_exact_width(self):
        for w in range(13, 61):  # 13 = two 4-cell times, two spaces, 3-cell bar
            with self.subTest(width=w):
                self.assertEqual(display_width(seek_bar(10, 100, w)), w)

    def test_seek_bar_too_narrow(self):
        for w in range(0, 10):
            with self.subTest(width=w):
                self.assertLessEqual(display_width(seek_bar(10, 100, w)), w)


def plain(s):
    return ANSI.sub("", s)


def screen(out):
    return out.split("\r\n")


class InfoAndRender(unittest.TestCase):
    ROWS = [("prev", "dim"), ("now", "active"), ("next", "dim")]
    PLAYING = Track("Empat Mata", "D'Bagindas", "C.I.N.T.A", 228)

    def info(self, cols, position=83):
        return build_info(self.PLAYING, position, info_width(cols))

    def test_build_info_none_without_track(self):
        self.assertIsNone(build_info(None, 0, 30))

    def test_build_info_lines(self):
        self.assertEqual(
            build_info(self.PLAYING, 83, 29),
            ("D'Bagindas - Empat Mata", seek_bar(83, 228, 29)),
        )

    def test_info_width(self):
        self.assertEqual(info_width(150), right_width(150))
        self.assertEqual(info_width(80), 80)

    def test_render_wide_three_rows(self):
        rows = [plain(r) for r in screen(render(self.ROWS, 120, 3, self.info(120)))]
        self.assertEqual(len(rows), 3)
        title, bar = self.info(120)
        self.assertTrue(rows[0].startswith("prev"))
        self.assertIn("│", rows[0])
        self.assertTrue(rows[0].endswith(title))
        self.assertEqual(display_width(rows[0]), 120)
        self.assertTrue(rows[1].startswith("now"))
        self.assertIn("│", rows[1])
        self.assertTrue(rows[1].endswith(bar))
        self.assertEqual(display_width(rows[1]), 120)
        self.assertTrue(rows[2].startswith("next"))
        self.assertTrue(rows[2].rstrip().endswith("│"))

    def test_render_wide_highlight_only_left(self):
        row = screen(render(self.ROWS, 120, 3, self.info(120)))[1]
        self.assertEqual(row.count(ACTIVE), 1)
        self.assertLess(row.index(ACTIVE), row.index("now"))
        self.assertLess(row.index(RESET), row.index("│"))
        self.assertNotIn(ACTIVE, row[row.index("│"):])

    def test_render_narrow_six_rows(self):
        out = screen(render(self.ROWS, 80, 6, self.info(80)))
        rows = [plain(r) for r in out]
        title, bar = self.info(80)
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0], title)
        self.assertEqual(rows[1], bar)
        self.assertEqual(rows[2], "─" * 80)
        self.assertEqual(rows[3].rstrip(), "prev")
        self.assertEqual(rows[4].rstrip(), "now")
        self.assertEqual(rows[5].rstrip(), "next")
        self.assertTrue(out[4].startswith(ACTIVE))
        self.assertEqual(display_width(rows[4]), 80)

    def test_render_active_row_padded_to_full_width(self):
        # An empty active line must still show as a highlighted bar.
        rows = [("a", "dim"), ("", "active"), ("c", "dim")]
        wide = screen(render(rows, 120, 3, self.info(120)))[1]
        left = plain(wide).split("│")[0]
        self.assertEqual(display_width(left), 120 - right_width(120) - 2)
        narrow = screen(render(rows, 80, 6, self.info(80)))[4]
        self.assertEqual(display_width(plain(narrow)), 80)

    def test_full_width_rows_do_not_end_with_clear_eol(self):
        # Erase-to-end-of-line after writing the last column wipes that column.
        for cols, nrows in ((120, 3), (80, 6)):
            rows = screen(render(self.ROWS, cols, nrows, self.info(cols)))
            for row in rows:
                if display_width(plain(row)) == cols:
                    with self.subTest(cols=cols, row=plain(row)[:20]):
                        self.assertFalse(row.endswith(CLEAR_EOL))
            shorter = [r for r in rows if display_width(plain(r)) < cols]
            for row in shorter:
                self.assertTrue(row.endswith(CLEAR_EOL))

    def test_render_without_info(self):
        wide = [plain(r) for r in screen(render(self.ROWS, 120, 3, None))]
        self.assertTrue(wide[0].startswith("prev"))
        for row in wide:
            self.assertTrue(row.rstrip().endswith("│"))
        narrow = [plain(r) for r in screen(render(self.ROWS, 80, 6, None))]
        self.assertEqual(narrow[0], "")
        self.assertEqual(narrow[1], "")
        self.assertEqual(narrow[2], "─" * 80)

    def test_render_wide_extra_rows_keep_lyrics_centred(self):
        rows = [plain(r) for r in screen(render(self.ROWS, 120, 5, self.info(120)))]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0], "")
        self.assertEqual(rows[4], "")
        self.assertTrue(rows[1].startswith("prev"))
        self.assertTrue(rows[2].startswith("now"))
        self.assertTrue(rows[3].startswith("next"))

    def test_render_narrow_clips_and_pads(self):
        short = screen(render(self.ROWS, 80, 4, self.info(80)))
        self.assertEqual(len(short), 4)
        self.assertEqual(plain(short[2]), "─" * 80)
        tall = [plain(r) for r in screen(render(self.ROWS, 80, 8, self.info(80)))]
        self.assertEqual(len(tall), 8)
        self.assertEqual(tall[6], "")
        self.assertEqual(tall[7], "")

    def test_render_truncates_by_display_width(self):
        cjk = [("你好" * 60, "dim"), ("你好" * 60, "active"), ("x", "dim")]
        long_info = build_info(Track("t" * 80, "a" * 80, "", 100), 5, 48)
        for cols, nrows in ((120, 3), (80, 6)):
            info = long_info if cols == 120 else build_info(Track("t" * 80, "a" * 80, "", 100), 5, 80)
            rows = [plain(r) for r in screen(render(cjk, cols, nrows, info))]
            with self.subTest(cols=cols):
                for row in rows:
                    self.assertLessEqual(display_width(row), cols)
                self.assertIn("…", rows[0] if cols == 120 else rows[3])
                self.assertIn("…", rows[0])

    def test_render_tiny_cols(self):
        for cols in (12, 1, 0):
            info = build_info(self.PLAYING, 83, info_width(cols))
            rows = [plain(r) for r in screen(render(self.ROWS, cols, 6, info))]
            with self.subTest(cols=cols):
                self.assertEqual(len(rows), 6)
                for row in rows:
                    self.assertLessEqual(display_width(row), max(cols, 0))


if __name__ == "__main__":
    unittest.main()
