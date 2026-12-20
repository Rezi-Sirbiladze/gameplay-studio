import unittest
from pathlib import Path

import numpy as np

from shorts.analysis import VideoSignals
from shorts.analysis.frame_analyzers import BossBarAnalyzer, LetterboxAnalyzer
from shorts.config import DetectionSettings, ScoringSettings
from shorts.detection import Interval, find_intervals
from shorts.planning import ActionScorer, ClipKind, ClipPlanner
from shorts.planning.models import Clip
from shorts.planning.planner import free_parts
from shorts.sources import chapter_of, clip_name

W, H = 640, 360


def gameplay_frame(boss_bar: bool = False, player_bar: bool = True) -> np.ndarray:
    frame = np.full((H, W), 90, np.uint8)
    if player_bar:  # HUD permanente abajo
        frame[330:334, 240:400] = 230
    if boss_bar:    # barra de jefe arriba, centrada y larga
        frame[20:26, 200:440] = 200
    return frame


class ActionScorerTest(unittest.TestCase):
    def setUp(self):
        self.settings = ScoringSettings(clip_duration=10, min_gap=5, skip_start=0, skip_end=0)
        self.scorer = ActionScorer(self.settings)

    def test_prefers_sustained_loud_section(self):
        audio = [-40.0] * 100
        for i in range(60, 75):
            audio[i] = -10.0
        audio[20] = -5.0
        best = self.scorer.best(audio, [], 1)
        self.assertTrue(60 <= best[0].start <= 65)

    def test_respects_gap_and_taken_clips(self):
        audio = [-10.0 if 30 <= i < 80 else -40.0 for i in range(120)]
        taken = self.scorer.best(audio, [], 1)
        more = self.scorer.best(audio, [], 2, taken)
        for clip in more:
            self.assertFalse(clip.overlaps(taken[0], self.settings.min_gap))

    def test_skips_windows_with_menus(self):
        audio = [-10.0 if 60 <= i < 75 else -40.0 for i in range(100)]
        dead = [62 <= i < 67 for i in range(100)]  # menú de 5 s en mitad de lo más ruidoso
        best = self.scorer.best(audio, [], 1, dead=dead)
        self.assertLessEqual(sum(dead[best[0].start:best[0].end]), self.settings.action_max_dead)

    def test_short_video_returns_nothing(self):
        self.assertEqual(self.scorer.best([-20.0] * 5, [], 3), [])


class IntervalTest(unittest.TestCase):
    def test_merges_small_gaps_and_drops_short(self):
        active = [False] * 5 + [True] * 10 + [False] * 2 + [True] * 10 + [False] * 10 + [True] * 3
        self.assertEqual([(i.start, i.end) for i in find_intervals(active, 3, 5)], [(5, 27)])


class FrameAnalyzerTest(unittest.TestCase):
    def test_letterbox(self):
        frame = np.full((H, W), 120, np.uint8)
        frame[:40] = 0
        frame[-40:] = 0
        frame[-30:-25, 10:40] = 255   # marca de agua dentro de la banda
        lb = LetterboxAnalyzer()
        lb.feed(frame, 0)
        lb.feed(np.full((H, W), 120, np.uint8), 1)
        self.assertEqual(lb.per_second(2), [1.0, 0.0])

    def test_boss_bar_ignores_permanent_hud(self):
        analyzer = BossBarAnalyzer()
        timeline = [False] * 60 + [True] * 20 + [False] * 20
        for second, boss in enumerate(timeline):
            analyzer.feed(gameplay_frame(boss_bar=boss), second)
        signal = analyzer.per_second(len(timeline))
        self.assertEqual(sum(signal[:60]), 0)       # la barra del jugador no cuenta
        self.assertEqual(sum(signal[60:80]), 20)    # la del jefe sí


    def test_boss_bar_ignores_subtitles(self):
        analyzer = BossBarAnalyzer()
        rng = np.random.default_rng(0)
        for second in range(40):
            frame = gameplay_frame(player_bar=False)
            if second >= 30:  # diálogo: "letras" (trazos con huecos) centradas abajo
                for x in range(170, 470, 8):
                    frame[318:328, x:x + int(rng.integers(4, 7))] = 250
            analyzer.feed(frame, second)
        self.assertEqual(sum(analyzer.per_second(40)), 0)


class PlannerTest(unittest.TestCase):
    def test_plans_boss_cinematic_and_action(self):
        n = 300
        boss = [1.0 if 100 <= s < 160 else 0.0 for s in range(n)]
        letterbox = [1.0 if 200 <= s < 220 else 0.0 for s in range(n)]
        loud = [-10.0 if 250 <= s < 280 else -40.0 for s in range(n)]
        scene = [0.0 if 160 <= s < 170 else 0.5 for s in range(n)]
        signals = VideoSignals(n, loud, scene, letterbox, boss)
        planner = ClipPlanner(DetectionSettings(), ScoringSettings(clip_duration=30, action_clips=1),
                              frozenset({"jefe", "cine", "accion"}))
        clips = {c.kind: c for c in planner.plan(signals)}
        # imagen quieta tras el combate (scene = 0): el remate no se alarga
        self.assertEqual((clips[ClipKind.BOSS].start, clips[ClipKind.BOSS].end), (130, 160))
        self.assertEqual((clips[ClipKind.CINEMATIC].start, clips[ClipKind.CINEMATIC].end), (200, 220))
        self.assertTrue(240 <= clips[ClipKind.ACTION].start <= 260)

    def test_cinematic_that_starts_with_the_boss_finisher_keeps_the_rest(self):
        # La cinemática de la muerte del jefe empieza con el remate (150-160): el remate va en
        # el clip del jefe y el resto de la cinemática (160-200) sale aparte, no se pierde.
        n = 300
        boss = [1.0 if 100 <= s < 160 else 0.0 for s in range(n)]
        letterbox = [1.0 if 150 <= s < 200 else 0.0 for s in range(n)]
        signals = VideoSignals(n, [-40.0] * n, [0.5] * n, letterbox, boss)
        planner = ClipPlanner(DetectionSettings(), ScoringSettings(clip_duration=30, action_clips=0),
                              frozenset({"jefe", "cine"}))
        clips = {c.kind: c for c in planner.plan(signals)}
        boss_end = clips[ClipKind.BOSS].end
        self.assertEqual((clips[ClipKind.CINEMATIC].start, clips[ClipKind.CINEMATIC].end), (boss_end, 200))


class DialoguePlanTest(unittest.TestCase):
    def plan(self, corner_ui, kinds=frozenset({"cine", "dialogo"})):
        # Escena con bandas (0-200: siempre cinemática) y escena sin bandas y muy montada
        # (200-290), con o sin botones de diálogo en una esquina.
        n = 300
        letterbox = [1.0 if 100 <= s < 130 else 0.0 for s in range(n)]
        fixed = [0.45 if s < 200 or s >= 290 else 0.1 for s in range(n)]
        cuts = [1.0 if 200 <= s < 290 and s % 2 == 0 else 0.0 for s in range(n)]
        signals = VideoSignals(n, [-30.0] * n, [0.5] * n, letterbox, [0.0] * n, [-1] * n, [-1] * n,
                               [0.4] * n, fixed, cuts, corner_ui)
        planner = ClipPlanner(DetectionSettings(), ScoringSettings(clip_duration=30, action_clips=0), kinds)
        return planner.plan(signals)

    def test_conversation_is_its_own_kind(self):
        corner = [0.15 if 200 <= s < 290 else 0.0 for s in range(300)]
        clips = self.plan(corner)
        kinds = {c.kind for c in clips if c.start >= 195}
        self.assertEqual(kinds, {ClipKind.DIALOGUE})
        self.assertIn(ClipKind.CINEMATIC, {c.kind for c in clips if c.start < 150})

    def test_without_corner_ui_everything_is_cinematic(self):
        self.assertEqual({c.kind for c in self.plan([])}, {ClipKind.CINEMATIC})

    def test_dialogue_can_be_left_out(self):
        corner = [0.15 if 200 <= s < 290 else 0.0 for s in range(300)]
        clips = self.plan(corner, frozenset({"cine"}))
        self.assertTrue(clips)
        self.assertTrue(all(c.kind == ClipKind.CINEMATIC and c.end <= 200 for c in clips))


class ActionCutsTest(unittest.TestCase):
    def test_edited_scene_is_not_action(self):
        # El tramo más ruidoso (100-130) está montado (un corte cada 3 s): es una cinemática.
        n = 400
        loud = [-10.0 if 100 <= s < 130 else (-20.0 if 250 <= s < 280 else -40.0) for s in range(n)]
        cuts = [1.0 if 100 <= s < 130 and s % 3 == 0 else 0.0 for s in range(n)]
        scorer = ActionScorer(ScoringSettings(clip_duration=30))
        best = scorer.best(loud, [0.5] * n, 1, cuts=cuts)
        self.assertFalse(best[0].overlaps(Clip(ClipKind.ACTION, 100, 130)))
        self.assertTrue(240 <= best[0].start <= 260)


class ActionCalmTest(unittest.TestCase):
    def test_window_with_the_character_standing_still_is_not_action(self):
        # El tramo más ruidoso (100-130) tiene 5 s con la imagen casi quieta (115-120).
        n = 400
        loud = [-10.0 if 100 <= s < 130 else (-20.0 if 250 <= s < 280 else -40.0) for s in range(n)]
        scene = [0.05 if 115 <= s < 120 else 0.5 for s in range(n)]
        best = ActionScorer(ScoringSettings(clip_duration=30)).best(loud, scene, 1)
        self.assertFalse(best[0].overlaps(Clip(ClipKind.ACTION, 115, 120)))

    def test_short_pause_is_fine(self):
        n = 400
        loud = [-10.0 if 100 <= s < 130 else -40.0 for s in range(n)]
        scene = [0.05 if 115 <= s < 117 else 0.5 for s in range(n)]  # 2 s: un respiro, vale
        best = ActionScorer(ScoringSettings(clip_duration=30)).best(loud, scene, 1)
        self.assertTrue(best[0].overlaps(Clip(ClipKind.ACTION, 115, 117)))


class FreePartsTest(unittest.TestCase):
    def test_removes_taken_clips(self):
        taken = [Clip(ClipKind.BOSS, 10, 20), Clip(ClipKind.ACTION, 40, 50)]
        parts = free_parts(Interval(0, 60), taken)
        self.assertEqual([(p.start, p.end) for p in parts], [(0, 10), (20, 40), (50, 60)])


class NamingTest(unittest.TestCase):
    def test_chapter_extraction(self):
        self.assertEqual(chapter_of(Path("LOTF 13-2.mp4")), "13-2")
        self.assertEqual(chapter_of(Path("capitulo_7.mkv")), "7")

    def test_number_glued_to_the_game_name_is_not_the_chapter(self):
        self.assertEqual(chapter_of(Path("gta3 9.mkv")), "9")
        self.assertEqual(chapter_of(Path("nte 1.mkv")), "1")
        self.assertEqual(chapter_of(Path("Witcher1 4-2.mkv")), "4-2")

    def test_clip_name(self):
        self.assertEqual(clip_name("LOTF", Path("LOTF 13-2.mp4"), "jefe", 1, 750),
                         "LOTF_13-2_jefe01_00h12m30s.mp4")


if __name__ == "__main__":
    unittest.main()
