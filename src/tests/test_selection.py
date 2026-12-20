import unittest

from shorts.cli import build_parser, settings_from_args
from shorts.config import ScoringSettings, SelectionSettings
from shorts.detection import Interval
from shorts.planning.models import Clip, ClipKind
from shorts.planning.planner import scene_context
from shorts.planning.scenes import SceneContext, SceneScorer
from shorts.planning.selection import ClipSelector

BOSS, CINE, DIALOGUE, ACTION = ClipKind.BOSS, ClipKind.CINEMATIC, ClipKind.DIALOGUE, ClipKind.ACTION


def clip(kind, start, score=0.0, length=30):
    return Clip(kind, start, start + length, score)


class SceneScorerTest(unittest.TestCase):
    def setUp(self):
        self.scorer = SceneScorer(ScoringSettings())
        self.flat = [0.5] * 1000

    def test_whole_scene_beats_a_piece_from_the_middle(self):
        whole = self.scorer.rate(clip(CINE, 0), SceneContext.WHOLE, self.flat, self.flat)
        middle = self.scorer.rate(clip(CINE, 100), SceneContext.MIDDLE, self.flat, self.flat)
        self.assertGreater(whole.score, middle.score)

    def test_louder_scene_scores_higher(self):
        loud = [0.9 if s < 30 else 0.2 for s in range(1000)]
        first = self.scorer.rate(clip(CINE, 0), SceneContext.WHOLE, loud, self.flat)
        second = self.scorer.rate(clip(CINE, 100), SceneContext.WHOLE, loud, self.flat)
        self.assertGreater(first.score, second.score)

    def test_too_short_or_too_long_is_less_comfortable(self):
        self.assertEqual(self.scorer.length_fit(30), 1.0)
        self.assertLess(self.scorer.length_fit(10), 1.0)
        self.assertLess(self.scorer.length_fit(100), 1.0)

    def test_context_of_a_piece(self):
        scene = Interval(100, 200)
        self.assertIs(scene_context(Clip(CINE, 100, 200), scene), SceneContext.WHOLE)
        self.assertIs(scene_context(Clip(CINE, 101, 150), scene), SceneContext.OPENING)
        self.assertIs(scene_context(Clip(CINE, 150, 200), scene), SceneContext.MIDDLE)


class SceneContextInPlanTest(unittest.TestCase):
    def test_a_piece_of_a_longer_scene_is_not_whole(self):
        # Escena 100-200: cinemática (bandas) y luego conversación (botones en la esquina).
        # Cada tramo por separado parece entero, pero es parte de una escena más larga: la
        # cinemática es su PRINCIPIO y la conversación empieza a mitad (sin contexto).
        from shorts.analysis import VideoSignals
        from shorts.config import DetectionSettings
        from shorts.planning import ClipPlanner
        n = 300
        letterbox = [1.0 if 100 <= s < 140 else 0.0 for s in range(n)]
        fixed = [0.45 if s < 140 or s >= 200 else 0.1 for s in range(n)]
        cuts = [1.0 if 140 <= s < 200 and s % 2 == 0 else 0.0 for s in range(n)]
        corner = [0.15 if 140 <= s < 200 else 0.0 for s in range(n)]
        signals = VideoSignals(n, [-30.0] * n, [0.5] * n, letterbox, [0.0] * n, [-1] * n, [-1] * n,
                               [0.4] * n, fixed, cuts, corner)
        settings = ScoringSettings(clip_duration=30, action_clips=0)
        clips = {c.kind: c for c in ClipPlanner(DetectionSettings(), settings,
                                                 frozenset({"cine", "dialogo"})).plan(signals)}
        from shorts.planning.action import percentile_ranks
        loud, motion = percentile_ranks(signals.loudness_db), percentile_ranks(signals.scene)
        scorer = SceneScorer(settings)
        self.assertEqual(clips[CINE].score, scorer.rate(clips[CINE], SceneContext.OPENING, loud, motion).score)
        self.assertEqual(clips[DIALOGUE].score,
                         scorer.rate(clips[DIALOGUE], SceneContext.MIDDLE, loud, motion).score)


class ClipSelectorTest(unittest.TestCase):
    def select(self, clips, **kw):
        return ClipSelector(SelectionSettings(**kw)).select(clips)

    def test_without_maximum_keeps_everything(self):
        clips = [clip(CINE, i * 100, 0.5) for i in range(10)]
        self.assertEqual(self.select(clips, max_shorts=0), clips)

    def test_bosses_always_stay_even_over_the_maximum(self):
        bosses = [clip(BOSS, i * 500) for i in range(4)]
        chosen = self.select(bosses + [clip(CINE, 3000, 0.9)], max_shorts=2)
        self.assertEqual(chosen, bosses)

    def test_best_scenes_up_to_each_cap(self):
        cines = [clip(CINE, i * 1000, score) for i, score in enumerate((0.2, 0.9, 0.5, 0.8))]
        talks = [clip(DIALOGUE, 500 + i * 1000, score) for i, score in enumerate((0.7, 0.1))]
        chosen = self.select(cines + talks, max_shorts=10, max_cinematics=2, max_dialogues=1)
        self.assertEqual(sorted(c.score for c in chosen if c.kind is CINE), [0.8, 0.9])
        self.assertEqual([c.score for c in chosen if c.kind is DIALOGUE], [0.7])

    def test_scenes_of_the_same_moment_are_not_repeated(self):
        near = [clip(CINE, 0, 0.9), clip(CINE, 40, 0.8), clip(CINE, 1000, 0.1)]
        chosen = self.select(near, max_shorts=10, max_cinematics=2, scene_spacing=120)
        self.assertEqual([c.start for c in chosen], [0, 1000])

    def test_action_only_fills_the_room_left(self):
        clips = [clip(BOSS, 0), clip(CINE, 500, 0.9), clip(ACTION, 1000, 0.4), clip(ACTION, 2000, 0.8)]
        chosen = self.select(clips, max_shorts=3, max_cinematics=2)
        self.assertEqual([(c.kind, c.start) for c in chosen], [(BOSS, 0), (CINE, 500), (ACTION, 2000)])
        self.assertNotIn(ACTION, {c.kind for c in self.select(clips, max_shorts=2)})


class SelectionCliTest(unittest.TestCase):
    def test_flags_reach_the_settings(self):
        args = build_parser().parse_args(["v.mkv", "--mejores", "8", "--max-cinematicas", "1",
                                          "--max-dialogos", "4"])
        self.assertEqual(settings_from_args(args).selection, SelectionSettings(8, 1, 4))

    def test_default_keeps_everything(self):
        self.assertEqual(settings_from_args(build_parser().parse_args(["v.mkv"])).selection.max_shorts, 0)


if __name__ == "__main__":
    unittest.main()
