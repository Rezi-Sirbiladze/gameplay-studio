"""Shorts de bajas y fails: nada pasa de 3 min y no se pierde ni un segundo (Rezi: peleas enteras)."""
from __future__ import annotations

import unittest

from shorts.config import KillSettings
from shorts_app.domain.montage import SHORT_LIMIT, MontagePiece, split_shorts, total_seconds


class LongPieceTest(unittest.TestCase):
    def test_a_fight_longer_than_a_short_is_cut_in_a_row(self):
        fight = MontagePiece(1000, 1200, "accion", peak=1150)          # 200 s: no cabe en un Short
        shorts = split_shorts([MontagePiece(10, 40, "accion"), fight])
        self.assertTrue(all(total_seconds(short) <= SHORT_LIMIT for short in shorts))
        parts = [p for short in shorts for p in short if p.start >= 1000]
        self.assertEqual([(p.start, p.end) for p in parts], [(1000, 1100), (1100, 1200)])   # parecidos y seguidos
        self.assertEqual([p.peak for p in parts], [-1, 1150])                              # el golpe, en su tramo
        self.assertEqual(sum(p.duration for short in shorts for p in short), 230)           # nada se pierde

    def test_pieces_that_fit_are_not_touched(self):
        pieces = [MontagePiece(0, 60, "accion"), MontagePiece(100, 160, "accion")]
        self.assertEqual(split_shorts(pieces), [pieces])

    def test_excluded_long_piece_stays_out(self):
        self.assertEqual(split_shorts([MontagePiece(0, 400, "accion", include=False)]), [])


class KillZonesTest(unittest.TestCase):
    def test_corner_row_matches_the_centre_strip(self):
        """crop_filter pega registro y munición en una fila bajo la franja central: hstack pide la
        misma altura y vstack el mismo ancho, o ffmpeg falla."""
        s = KillSettings()
        width, height = s.width, s.width * 9 // 16
        px = lambda fraction, size: int(fraction * size)       # noqa: E731 (ffmpeg redondea hacia abajo)
        self.assertEqual(px(s.feed.height, height), px(s.ammo.height, height))
        self.assertEqual(px(s.feed.width, width) + px(s.ammo.width, width), px(s.center.width, width))


if __name__ == "__main__":
    unittest.main()
