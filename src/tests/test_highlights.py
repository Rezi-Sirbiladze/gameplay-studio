"""Montajes de cortes cortos centrados en los golpes (`domain/highlights.py`)."""
from __future__ import annotations

import unittest

from shorts_app.domain.highlights import (CUT_BEFORE, LONG_CUT, PLAY_MAX, PLAY_MIN, SHORT_CUT, cuts_around, fight_cuts,
                                          intro_shots, play_around,
                                          hit_seconds, story_cuts)
from shorts_app.domain.montage import dead_ranges


def _scores(n=600, hits=()):
    """Todo normal (0) salvo los golpes: {segundo: puntuación}."""
    scores = [0.0] * n
    for second, value in dict(hits).items():
        scores[second] = value
    return scores


class HitSecondsTest(unittest.TestCase):
    def test_best_peaks_spaced_and_in_video_order(self):
        scores = _scores(hits={50: 9, 52: 8, 120: 5, 300: 7})
        self.assertEqual(hit_seconds(scores, [(0, 600)], 3, gap=8), [50, 120, 300])   # 52 está pegado a 50

    def test_only_inside_allowed_with_room_for_the_whole_cut(self):
        scores = _scores(hits={50: 9, 101: 9, 200: 9})
        self.assertEqual(hit_seconds(scores, [(100, 210)], 5, gap=1), [101, 200])
        self.assertEqual(hit_seconds(scores, [(101, 210)], 5, gap=1), [200])      # sin segundo de antes

    def test_flat_noise_is_not_a_hit(self):
        self.assertEqual(hit_seconds(_scores(hits={10: 0.2}), [(0, 600)], 5, gap=1), [])


class CutsTest(unittest.TestCase):
    def test_cuts_are_short_and_centred_on_the_hit(self):
        scores = _scores(hits={100: 9, 200: 3, 300: 5, 400: 1, 500: 2})
        cuts = cuts_around([100, 200, 300, 400, 500], scores, "accion")
        self.assertTrue(all(c.duration in (SHORT_CUT, LONG_CUT) for c in cuts))
        self.assertEqual([c.duration for c in cuts], [3, 2, 3, 2, 2])          # los mejores, largos
        self.assertTrue(all(c.start == c.peak - CUT_BEFORE for c in cuts))
        self.assertEqual([c.duration for c in cuts_around([100, 300], scores, "accion", max_cut=2)], [2, 2])

    def test_fights_take_the_best_hit_of_the_best_fight_zones(self):
        hits = {t: 5.0 + (t % 7) for t in range(25, 580, 10)}
        hits[418] = 50.0                                # un pico enorme fuera de cualquier pelea (un menú)
        scores = _scores(hits=hits)
        zones = [(z, z + 12, float(z % 50)) for z in range(30, 560, 15)]
        cuts = fight_cuts(scores, zones, blocked=[(200, 300)], target_seconds=30)
        self.assertGreaterEqual(len(cuts), 10)
        self.assertLessEqual(sum(c.duration for c in cuts), 40)
        self.assertFalse(any(c.start < 300 and c.end > 200 for c in cuts))
        self.assertTrue(all(any(z[0] <= c.peak < z[1] for z in zones) for c in cuts))
        self.assertNotIn(418, [c.peak for c in cuts])   # el menú no entra
        self.assertTrue(all(PLAY_MIN <= c.duration <= PLAY_MAX for c in cuts))
        self.assertEqual([c.peak for c in cuts], sorted(c.peak for c in cuts))

    def test_a_play_runs_from_the_first_hit_to_the_last(self):
        scores = _scores(hits={100: 9, 102: 6, 104: 5, 109: 8})            # 109: otra racha (y lejos)
        self.assertEqual(play_around(scores, 100, (90, 130)), (99, 105))   # 99-106 pasa de 6 s: se recorta
        self.assertEqual(play_around(scores, 100, (90, 130), longest=4), (99, 103))
        lone = play_around(_scores(hits={100: 9}), 100, (90, 130))
        self.assertEqual(lone[1] - lone[0], PLAY_MIN)
        self.assertEqual(play_around(_scores(hits={100: 9}), 100, (99, 101)), (99, 101))   # dentro del límite

    def test_intro_takes_the_most_intense_cinematics(self):
        scores = _scores(hits={110: 6, 210: 9, 310: 3, 410: 8, 510: 9})
        scenes = [(100, 130, "cine"), (200, 230, "cine"), (300, 330, "cine"), (400, 430, "cine"),
                  (500, 530, "dialogo")]
        shots = intro_shots(scores, scenes)
        self.assertEqual([(s.start, s.end, s.kind) for s in shots], [(109, 111, "cine"), (209, 211, "cine"),
                                                                     (409, 411, "cine")])

    def test_story_takes_a_moment_of_every_scene(self):
        scores = _scores(hits={110: 6, 130: 9})
        cuts = story_cuts(scores, [(100, 140, "cine"), (300, 320, "dialogo"), (400, 403, "cine")])
        self.assertEqual([(c.peak, c.kind) for c in cuts], [(110, "cine"), (130, "cine"), (310, "dialogo")])

    def test_dead_ranges(self):
        dead = [False] * 3 + [True] * 4 + [False] + [True] * 2
        self.assertEqual(dead_ranges(dead, min_run=3), [(3, 7)])


if __name__ == "__main__":
    unittest.main()
