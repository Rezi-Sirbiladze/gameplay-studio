"""Montaje «Resumen»: el vídeo entero a cortes, en orden (Rezi, 13 dic)."""
from __future__ import annotations

import unittest

from shorts_app.domain.highlights import (SCENE_CUT_MAX, SUMMARY_CINE_CUTS, SUMMARY_PLAY_MAX, SUMMARY_TALK_CUT, BossFight,
                                          boss_plays, encounter_plays, fight_encounters, speech_cut, summary_cuts,
                                          summary_story, trim_dark)
from shorts_app.domain.montage import AUTO_KINDS, MontageKind, MontagePiece
from shorts_app.domain.montage_style import plan_effects, style_for
from shorts_app.domain.publishing import montage_title


def _scores(n, peaks):
    scores = [0.0] * n
    for t, v in peaks.items():
        scores[t] = v
    return scores


class EncountersTest(unittest.TestCase):
    def test_joins_close_zones_and_drops_weak_or_blocked_ones(self):
        zones = [(100, 112, 0.9), (115, 127, 0.9), (300, 312, 0.1), (320, 332, 0.1), (500, 512, 0.9)]
        self.assertEqual(fight_encounters(zones, blocked=[(495, 520)]), [(100, 127)])

    def test_long_fight_gives_more_than_one_play(self):
        scores = _scores(400, {110: 3.0, 160: 2.5, 210: 2.0})
        plays = encounter_plays(scores, [(100, 220)])
        self.assertEqual(len(plays), 3)                  # 120 s: 1 + 120 // 45
        self.assertTrue(all(3 <= p.duration <= SUMMARY_PLAY_MAX for p in plays))


class BossAndStoryTest(unittest.TestCase):
    def test_final_blow_ends_where_the_boss_short_ends(self):
        scores = _scores(1000, {300: 2.0, 395: 3.0})
        loud = [-30.0] * 1000
        loud[396] = -5.0
        fight = BossFight(runs=((250, 330), (360, 398)), finish_end=404)
        plays = boss_plays(scores, loud, fight)
        self.assertEqual(len(plays), 2)
        self.assertEqual(plays[-1].end, 404)            # el fin del golpe de gracia del Short
        self.assertEqual(plays[-1].peak, 396)           # cámara lenta en el golpe, no en otro sitio
        self.assertTrue(250 <= plays[0].start and plays[0].end <= 330)   # la otra, dentro de un trozo de pelea
        self.assertTrue(all(p.kind == "jefe" for p in plays))

    def test_final_blow_leaves_out_the_dark_ending(self):
        scores = _scores(1000, {395: 3.0})
        dark = [False] * 1000
        dark[402] = dark[403] = True                    # el Short acaba tras oscurecerse
        plays = boss_plays(scores, [-30.0] * 1000, BossFight(((360, 398),), 404), dark=dark)
        self.assertEqual(plays[-1].end, 402)

    def test_boss_without_fight_runs_gives_nothing(self):
        self.assertEqual(boss_plays(_scores(100, {}), [0.0] * 100, BossFight((), 50)), [])

    def test_cinematics_are_longer_than_conversations(self):
        scores = _scores(1000, {120: 2.0, 150: 1.5, 520: 2.0})
        pieces = summary_story(scores, [-20.0] * 1000, [(100, 160, "cine"), (500, 540, "dialogo")])
        self.assertEqual([p.duration for p in pieces], [SUMMARY_CINE_CUTS[0], SUMMARY_CINE_CUTS[1], SUMMARY_TALK_CUT])


class SpeechCutTest(unittest.TestCase):
    """Rezi: «el clip se corta mientras están terminando la frase»."""

    def test_ends_after_the_next_pause(self):
        loud = [-20.0] * 100
        loud[45] = loud[50] = -40.0                     # pausas entre frases
        self.assertEqual(speech_cut(loud, (30, 80), 47, 49), (45, 51))

    def test_never_stretches_into_a_fade_to_black(self):
        loud = [-20.0] * 100
        loud[45] = loud[50] = -40.0
        dark = [False] * 100
        dark[45] = dark[50] = True                      # las pausas son fundidos a negro
        a, b = speech_cut(loud, (30, 80), 47, 49, dark=dark)
        self.assertTrue(all(not dark[s] for s in range(a, b)))

    def test_never_longer_than_the_limit_nor_outside_the_scene(self):
        loud = [-20.0] * 100                            # hablan sin parar
        a, b = speech_cut(loud, (30, 52), 47, 50)
        self.assertEqual((a, b), (47, 50))
        loud[60] = -40.0
        a, b = speech_cut(loud, (30, 100), 50, 53)
        self.assertLessEqual(b - a, SCENE_CUT_MAX)


class SummaryTest(unittest.TestCase):
    def test_everything_in_video_order_including_shorts(self):
        scores = _scores(2000, {120: 2.0, 540: 2.5, 595: 3.0, 900: 2.0})
        pieces = summary_cuts(scores, [-20.0] * 2000, zones=[(890, 902, 0.9)],
                              bosses=[BossFight(((500, 597),), 600)], boss_spans=[(500, 600)],
                              scenes=[(100, 140, "cine")], blocked=[])
        self.assertEqual([p.kind for p in pieces], ["cine", "jefe", "jefe", "accion"])
        self.assertEqual(pieces, sorted(pieces, key=lambda p: p.start))

    def test_a_scene_inside_a_boss_fight_is_not_repeated(self):
        scores = _scores(2000, {540: 2.5, 595: 3.0})
        pieces = summary_cuts(scores, [-20.0] * 2000, zones=[], bosses=[BossFight(((500, 597),), 600)],
                              boss_spans=[(500, 600)], scenes=[(590, 600, "cine")], blocked=[])
        self.assertEqual([p.kind for p in pieces], ["jefe", "jefe"])

    def test_black_seconds_at_the_edges_are_trimmed(self):
        dark = [False] * 20
        dark[2] = dark[7] = True
        piece = trim_dark(MontagePiece(2, 8, "accion"), dark)
        self.assertEqual((piece.start, piece.end), (3, 7))
        self.assertEqual(trim_dark(MontagePiece(2, 4, "cine"), [True] * 20).duration, 2)

    def test_is_created_automatically_and_published_as_summary(self):
        self.assertIn(MontageKind.SUMMARY, AUTO_KINDS)
        self.assertEqual(montage_title("NTE #1", "resumen"), "Resumen · NTE #1")

    def test_boss_gets_its_name_and_an_impact_on_the_final_blow(self):
        pieces = [MontagePiece(10, 14, "accion", 2.0, peak=11),
                  MontagePiece(100, 104, "jefe", 2.0, title="Taygedo", peak=101),
                  MontagePiece(200, 204, "jefe", 3.0, title="Taygedo", peak=202)]
        fx = plan_effects(pieces, MontageKind.SUMMARY, with_intro=False)
        self.assertEqual((fx[1].title, fx[2].title), ("Taygedo", ""))
        self.assertFalse(fx[1].punch)
        self.assertTrue(fx[2].punch and fx[2].flash)
        self.assertEqual(style_for(MontageKind.SUMMARY).grade, "")       # el color del vídeo, sin quemar claros


if __name__ == "__main__":
    unittest.main()
