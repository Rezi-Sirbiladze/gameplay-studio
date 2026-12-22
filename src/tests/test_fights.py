"""Peleas por el sonido y avisos de misión en el resumen (Witcher 1, 20 dic).

Rezi: «¿están todas las peleas en el resumen y todos los momentos de adquirir/actualizar/
terminar las misiones?». Witcher 1 no tiene barra de jefe ni cinemáticas: las peleas solo se
notan en lo agudo del audio, y los avisos de misión solo por el texto.
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from shorts.analysis.audio import sharpness_per_second
from shorts.analysis.video_analyzer import merge_tracks
from shorts.config import DetectionSettings
from shorts.planning.fights import playing_seconds, sharp_fights


def _pcm(file: Path, tones, rate: int = 8000) -> Path:
    """Un segundo por frecuencia (Hz) de `tones`; 0 = silencio."""
    t = np.arange(rate) / rate
    chunks = [(np.sin(2 * np.pi * f * t) * 8000 if f else np.zeros(rate)) for f in tones]
    file.write_bytes(np.concatenate(chunks).astype("<i2").tobytes())
    return file


class SharpnessTest(unittest.TestCase):
    def test_high_sounds_are_sharp_low_and_silence_are_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            sharp = sharpness_per_second(_pcm(Path(tmp) / "a.raw", [300, 3500, 0]), 8000)
        self.assertLess(sharp[0], 0.05)          # grave (andar, música): nada agudo
        self.assertGreater(sharp[1], 0.95)       # choque de espadas: casi todo agudo
        self.assertEqual(sharp[2], 0.0)          # silencio: 0, no un error

    def test_missing_sharp_audio_is_filled_with_zero_not_silence_db(self):
        tracks, short = merge_tracks([[[0.5]], [[]]], [1, 1], 1, fill=0.0)
        self.assertEqual(tracks, [[0.5, 0.0]])
        self.assertEqual(short, 1)


class SharpFightsTest(unittest.TestCase):
    def setUp(self):
        self.s = DetectionSettings()

    def _video(self):
        n = 600
        sharp = [0.01] * n
        for t in range(200, 240):            # pelea de 40 s
            sharp[t] = 0.05
        for t in range(400, 407):            # 7 s agudos sueltos (andar por la ciudad)
            sharp[t] = 0.05
        return sharp

    def test_sustained_sharp_play_is_a_fight_a_short_burst_is_not(self):
        fights = sharp_fights(self._video(), [True] * 600, self.s)
        self.assertEqual(len(fights), 1)
        a, b = fights[0]
        self.assertTrue(195 <= a <= 205 and 235 <= b <= 245, fights)

    def test_inside_a_fight_only_the_seconds_that_sound_like_one(self):
        from shorts.planning.fights import fighting_seconds
        sharp = self._video()
        for t in range(255, 280):
            sharp[t] = 0.05
        inside = fighting_seconds(sharp, [True] * 600, self.s)
        self.assertEqual(len(inside), 2)                       # la pausa de 240 a 255 no cuenta
        self.assertTrue(all(b <= 250 or a >= 250 for a, b in inside))

    def test_close_runs_join_into_one_fight(self):
        sharp = self._video()
        for t in range(255, 280):            # vuelve a pelear a los 15 s: la misma pelea
            sharp[t] = 0.05
        self.assertEqual(len(sharp_fights(sharp, [True] * 600, self.s)), 1)

    def test_menus_and_loads_do_not_count(self):
        playing = [not 190 <= t < 250 for t in range(600)]     # esos segundos, un menú con música
        self.assertEqual(sharp_fights(self._video(), playing, self.s), [])

    def test_compared_with_the_video_itself_not_a_fixed_level(self):
        louder = [v * 4 for v in self._video()]                 # otro juego, todo más agudo
        self.assertEqual(len(sharp_fights(louder, [True] * 600, self.s)), 1)
        flat = [0.05] * 600                                     # siempre igual: nada destaca
        self.assertEqual(sharp_fights(flat, [True] * 600, self.s), [])

    def test_a_fight_sounds_with_hits_an_engine_does_not(self):
        """GTA 3 (22 dic): el motor de la avioneta y la lluvia suenan agudos pero sin golpes; las
        peleas de Witcher 1 y los tiroteos de Apex tienen golpes en el 18-60 % de sus segundos."""
        quiet = [0] * 600
        self.assertEqual(sharp_fights(self._video(), [True] * 600, self.s, quiet), [])
        hits = list(quiet)
        for t in range(200, 240, 4):                          # un golpe cada 4 s: 25 %
            hits[t] = 2
        self.assertEqual(len(sharp_fights(self._video(), [True] * 600, self.s, hits)), 1)
        self.assertEqual(len(sharp_fights(self._video(), [True] * 600, self.s, ())), 1)   # sin la señal: como antes

    def test_old_caches_without_sharp_give_nothing(self):
        self.assertEqual(sharp_fights([], [True] * 600, self.s), [])

    def test_playing_needs_the_hud_when_the_video_has_one(self):
        hud = [0.9] * 10 + [0.0] * 2                     # pantalla de carga sin HUD
        playing = playing_seconds([False] * 12, hud, self.s, 12)
        self.assertEqual(playing, [True] * 10 + [False] * 2)
        self.assertEqual(playing_seconds([False] * 12, [0.0] * 12, self.s, 12), [True] * 12)   # sin HUD
        self.assertEqual(playing_seconds([True] + [False] * 11, [], self.s, 12)[0], False)       # muerto


class SummaryFightsAndNoticesTest(unittest.TestCase):
    def _video(self):
        n = 600
        loud, scene = [-40.0] * n, [0.3] * n
        for t in range(150, 260, 9):
            loud[t] = -5.0
            scene[t] = 0.9
        from shorts_app.domain.suggestions import moment_scores
        return moment_scores(loud, scene), loud

    def test_every_fight_shows_up_even_without_loud_hits(self):
        from shorts_app.domain.highlights import scripted_summary
        scores, loud = self._video()
        quiet_fight = (400, 440)                 # pelea sin picos de volumen (Witcher: golpes bajitos)
        alone = scripted_summary(scores, loud, [(140, 270, 1.0)], [], [], [], [], [0, 300])
        self.assertFalse(any(p.start < 440 and 400 < p.end for p in alone))
        pieces = scripted_summary(scores, loud, [(140, 270, 1.0)], [], [], [], [], [0, 300],
                                  fights=[quiet_fight])
        self.assertTrue(any(400 <= p.start and p.end <= 440 for p in pieces))

    def test_long_fights_get_more_than_one_play(self):
        from shorts_app.domain.highlights import scripted_summary
        scores, loud = self._video()
        pieces = scripted_summary(scores, loud, [], [], [], [], [], [0, 300], fights=[(140, 270)])
        self.assertGreaterEqual(sum(1 for p in pieces if 140 <= p.start < 270), 2)

    def test_every_notice_is_on_screen_and_opens_its_act(self):
        from shorts_app.domain.highlights import NOTICE_SECONDS, scripted_summary
        scores, loud = self._video()
        notices = [300, 480]                    # abre el acto de 300; otro aviso a mitad del acto
        pieces = scripted_summary(scores, loud, [(140, 270, 1.0)], [], [], [], [], [0, 300], notices=notices)
        for n in notices:
            self.assertTrue(any(p.start <= n and n + NOTICE_SECONDS - 1 <= p.end for p in pieces), n)
        second_act = [p for p in pieces if p.start >= 299]
        self.assertLessEqual(second_act[0].start, 300)          # el acto empieza con su aviso
        starts = [p.start for p in pieces]
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(all(a.end <= b.start for a, b in zip(pieces, pieces[1:])))   # sin solaparse

    def test_a_notice_never_overlaps_the_act_before(self):
        from shorts_app.domain.highlights import _with_notices
        from shorts_app.domain.montage import MontagePiece
        before = [MontagePiece(2183, 2196, "accion")]        # acto anterior, acaba en 36:36
        act = [MontagePiece(2197, 2226, "short")]
        pieces = _with_notices(act, [2195], before, [1.0] * 3000, 3000)   # aviso a 36:35, abre el acto
        self.assertGreaterEqual(min(p.start for p in pieces), 2196)

    def test_a_notice_next_to_a_play_stretches_it(self):
        from shorts_app.domain.highlights import NOTICE_SECONDS, scripted_summary
        scores, loud = self._video()
        base = scripted_summary(scores, loud, [(140, 270, 1.0)], [], [], [], [], [0, 300])
        play = next(p for p in base if p.kind == "accion")
        notice = play.end - 1
        pieces = scripted_summary(scores, loud, [(140, 270, 1.0)], [], [], [], [], [0, 300], notices=[notice])
        self.assertTrue(any(p.start <= play.start and notice + NOTICE_SECONDS <= p.end for p in pieces))
        self.assertEqual(len(pieces), len(base))


class DarkFightsAreNotBlackTest(unittest.TestCase):
    def test_a_dark_place_that_moves_is_not_a_fade_to_black(self):
        from shorts.analysis import VideoSignals
        from shorts.config import DetectionSettings
        from shorts_app.services.montage_source import _Analysis
        n = 30
        brightness = [0.05] * 10 + [0.05] * 10 + [0.01] * 10      # pelea en penumbra, fundido, negro
        scene = [0.08] * 10 + [0.0] * 10 + [0.08] * 10
        signals = VideoSignals(duration=n, loudness_db=[-30.0] * n, scene=scene, brightness=brightness)
        black = _Analysis.build(signals, DetectionSettings()).black(DetectionSettings())
        self.assertEqual(black, [False] * 10 + [True] * 10 + [True] * 10)


class CachedNoticesTest(unittest.TestCase):
    def test_notices_of_the_last_reading_without_reading_again(self):
        from shorts_app.domain.chapters import VideoChapters
        from shorts_app.domain.zone_names import MISSION, ZoneEvent
        from shorts_app.services import zone_name_reader
        from shorts_app.services.zone_name_reader import CachedZoneNameReader

        class Inner:
            available = True
            calls = 0

            def read(self, video, output_dir, chapters, force=False):
                self.calls += 1
                return [ZoneEvent(5, "Dike"), ZoneEvent(160, "Wanted", MISSION), ZoneEvent(40, "Wanted", MISSION)]

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(zone_name_reader, "find_signals", return_value=None):
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            file = Path(tmp) / "zonas.json"
            inner = Inner()
            self.assertEqual(CachedZoneNameReader(inner, file).notices(video), [])
            CachedZoneNameReader(inner, file).read(video, None, VideoChapters(300, ()))
            self.assertEqual(CachedZoneNameReader(inner, file).notices(video), [40, 160])
            self.assertEqual(inner.calls, 1)


if __name__ == "__main__":
    unittest.main()


class ActionShortsNeedAFightTest(unittest.TestCase):
    """Rezi (22 dic, Witcher 1): cinco Shorts de acción «no tienen sentido, no hay acción»."""

    def _video(self):
        n = 400
        loud, scene = [-40.0] * n, [0.3] * n
        for t in range(100, 130):              # andar por la ciudad: ruidoso y con mucho movimiento
            loud[t], scene[t] = -5.0, 0.9
        for t in range(250, 290):              # la pelea: algo menos ruidosa
            loud[t], scene[t] = -12.0, 0.6
        return loud, scene

    def test_with_sound_fights_only_windows_in_a_fight(self):
        from shorts.config import ScoringSettings
        from shorts.planning.action import ActionScorer
        loud, scene = self._video()
        scorer = ActionScorer(ScoringSettings(skip_start=0, skip_end=0))
        alone = scorer.best(loud, scene, 1)
        self.assertTrue(alone[0].start < 140)                                  # sin peleas: el paseo
        picked = scorer.best(loud, scene, 2, fights=[(250, 290)])
        self.assertEqual(len(picked), 1)                                       # mejor uno que relleno
        self.assertTrue(250 - 20 <= picked[0].start < 290)

    def test_a_big_reaction_still_counts(self):
        from shorts.config import ScoringSettings
        from shorts.planning.action import ActionScorer
        loud, scene = self._video()
        said = [t in (105, 110, 115) for t in range(400)]                      # «ostras», «backflip»…
        scorer = ActionScorer(ScoringSettings(skip_start=0, skip_end=0))
        picked = scorer.best(loud, scene, 2, exclaimed=said, fights=[(250, 290)])
        self.assertTrue(any(c.start < 140 for c in picked))

    def test_every_fight_gets_its_short_even_if_quiet(self):
        from shorts.config import ScoringSettings
        from shorts.planning.action import ActionScorer
        loud, scene = self._video()
        for t in range(330, 370):              # otra pelea, bajita
            loud[t], scene[t] = -30.0, 0.4
        scorer = ActionScorer(ScoringSettings(skip_start=0, skip_end=0))
        picked = scorer.best(loud, scene, 1, extra=5, fights=[(250, 290), (330, 370)])
        self.assertEqual(len(picked), 2)
        self.assertTrue(any(c.start >= 300 for c in picked))

    def test_one_short_per_fight(self):
        from shorts.config import ScoringSettings
        from shorts.planning.action import ActionScorer
        n = 400
        loud, scene = [-40.0] * n, [0.3] * n
        for t in range(150, 260):              # una pelea larga y ruidosa: daría para dos Shorts
            loud[t], scene[t] = -5.0, 0.9
        scorer = ActionScorer(ScoringSettings(skip_start=0, skip_end=0))
        self.assertGreaterEqual(len(scorer.best(loud, scene, 3)), 2)
        self.assertEqual(len(scorer.best(loud, scene, 3, fights=[(150, 260)])), 1)

    def test_a_fight_with_still_moments_still_gets_its_short(self):
        from shorts.config import ScoringSettings
        from shorts.planning.action import ActionScorer
        n = 400
        loud, scene = [-40.0] * n, [0.3] * n
        for t in range(200, 240):
            loud[t], scene[t] = -10.0, (0.05 if t % 10 < 4 else 0.7)   # golpes y esperas de 4 s
        scorer = ActionScorer(ScoringSettings(skip_start=0, skip_end=0))
        self.assertFalse(any(185 <= c.start < 230 for c in scorer.best(loud, scene, 3)))
        picked = scorer.best(loud, scene, 3, fights=[(200, 240)])
        self.assertTrue(any(185 <= c.start < 230 for c in picked))
