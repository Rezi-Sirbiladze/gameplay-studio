"""Misiones: títulos entre comillas de los carteles ya leídos, cómo se superan y reintentos (gta3 10)."""
from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from typing import Dict, List, Tuple
from unittest import mock

from shorts.analysis import VideoSignals
from shorts.config import DetectionSettings, ScoringSettings
from shorts.detection import EventDetector
from shorts.planning.action import ActionScorer
from shorts.planning.dead_time import away_ranges
from shorts_app.domain.boss_names import TextLine
from shorts_app.domain.chapters import Chapter, ChapterKind, VideoChapters
from shorts_app.domain.missions import (PASS_KIND, find_missions, passed_sign, passed_text, played, quoted_title, retry_fails,
                                        search_spans, skipped_ranges, with_passes, without)
from shorts_app.domain.montage import MontageKind, MontageOptions, MontagePiece, named_pieces, trim_away
from shorts_app.presenters.chapters_presenter import ChaptersPresenter
from shorts_app.services.contracts import DeathReader, ReadingStopped
from shorts_app.services.mission_reader import OcrMissionReader
from shorts_app.services.montage_source import SignalsMontageSource
from shorts_app.services.text_reader import RapidOcrRecognizer
from shorts_app.services.zone_name_reader import OcrZoneNameReader

# Lo que lee el buscador de carteles: títulos con letras al azar, fallos y ruido.
SIGNS = [(110.0, "'PLasteR bLasteR\""), (210.0, '"maRked man"'), (328.0, "金 \"maRked man'"), (520.0, "THELOTUS'"),
         (900.0, "'escoRt seRvice\""), (902.0, '"escoRt seRvice"'), (1500.0, '"uzi money"'), (1700.0, "發 money'"),
         (1760.0, "****华")]


class TitlesTest(unittest.TestCase):
    def test_only_a_text_between_two_quotes_is_a_title(self):
        self.assertEqual(quoted_title("金 \"maRked man'"), "Marked Man")
        self.assertEqual(quoted_title('"uzi money"'), "Uzi Money")
        for noise in ("THELOTUS'", '"KiLS B5 SUPPLIES', "****华", "*车", "13:26", "''", "", "mission failed!"):
            self.assertEqual(quoted_title(noise), "", noise)

    def test_a_retry_is_the_same_mission(self):
        missions = find_missions(SIGNS, 2000)
        self.assertEqual([(m.name, m.start, m.end) for m in missions],
                         [("Plaster Blaster", 110, 210), ("Marked Man", 210, 900), ("Escort Service", 900, 1500),
                          ("Uzi Money", 1500, 2000)])
        self.assertEqual(missions[1].shown, (210, 328))
        self.assertEqual(missions[2].shown, (900,))          # dos lecturas de la misma vez

    def test_a_half_read_title_counts_as_a_retry_of_the_current_mission(self):
        self.assertEqual(find_missions(SIGNS, 2000)[-1].shown, (1500, 1700))

    def test_the_title_again_without_a_fail_in_between_is_an_unread_fail(self):
        missions = find_missions(SIGNS, 2000)
        self.assertEqual(retry_fails(missions, [325]), [1696])          # el de 328 sí se leyó
        self.assertEqual(retry_fails(missions, [325, 1698]), [])

    def test_passed_and_failed_are_not_mixed_up(self):
        for text in ("mission passed!", "missionPassed!", "mission Passeu", "Misión superada", "MISIÓN CUMPLIDA"):
            self.assertTrue(passed_text(text), text)
        for text in ("mission Failed!", "missionFailed", "ission faiued", "Misión fallida", "passenger", "$20000", ""):
            self.assertFalse(passed_text(text), text)

    def test_the_sign_split_or_half_read(self):
        def sign(*words, tall=40):
            return passed_sign([TextLine(w, 0.9, 270, 270 + tall, 200 + 200 * k, 380 + 200 * k)
                                for k, w in enumerate(words)], 540)
        self.assertTrue(sign("mission", "Passed!"))
        self.assertTrue(sign("assed!"))
        self.assertFalse(sign("mission", "Failed!"))
        self.assertFalse(sign("Newport"))
        self.assertFalse(sign("passed", tall=15), "letra de subtítulo")

    def test_a_mission_left_at_once_is_neither_a_chapter_nor_in_the_summary(self):
        missions = find_missions(SIGNS, 2000)
        self.assertEqual([m.name for m in played(missions, [325], [])], ["Marked Man", "Escort Service", "Uzi Money"])
        self.assertEqual(skipped_ranges(missions, [325], []), [(110, 210)])
        self.assertEqual(skipped_ranges(missions, [325], [200]), [])      # corta, pero superada

    def test_the_passed_sign_is_looked_for_at_the_end_of_each_mission(self):
        missions = find_missions(SIGNS, 2000)
        self.assertEqual(search_spans(missions, [325, 1900]), [(110, 210), (600, 900), (1200, 1500), (1900, 2000)])


class SummaryPiecesTest(unittest.TestCase):
    def test_how_a_mission_is_passed_is_always_shown(self):
        filler = MontagePiece(495, 501, "accion")
        pieces = with_passes([MontagePiece(300, 306, "accion"), filler], [500], 1000)
        self.assertEqual([(p.start, p.end, p.kind) for p in pieces], [(300, 306, "accion"), (492, 504, PASS_KIND)])

    def test_it_does_not_repeat_what_a_short_already_shows(self):
        short = MontagePiece(480, 510, "short")
        self.assertEqual(with_passes([short], [500], 1000), [short])
        half = MontagePiece(470, 497, "short")
        self.assertEqual([(p.start, p.end) for p in with_passes([half], [500], 1000)], [(470, 497), (497, 504)])

    def test_it_takes_the_name_of_its_mission(self):
        piece = with_passes([], [500], 1000)
        chapters = [(0, "explorar", "Explorando", "A"), (210, "cine", "Marked Man", "B")]
        self.assertEqual([(p.title, p.icon) for p in named_pieces(piece, chapters, by_act=True)], [("Marked Man", "B")])
        self.assertEqual(named_pieces(piece, [])[0].label, "Misión superada")

    def test_nothing_from_a_skipped_stretch(self):
        kept = MontagePiece(210, 217, "cine")
        self.assertEqual(without([MontagePiece(111, 118, "cine"), kept], [(110, 210)]), [kept])


class _Signs(DeathReader):
    available = True

    def __init__(self, fails=(325,), signs=tuple(SIGNS)): self.fails, self.found = fails, signs
    def known(self, video): return None if self.fails is None else list(self.fails)
    def read(self, video): return self.known(video)
    def signs(self, video): return list(self.found)


class _FFmpeg:
    """Vídeo sintético de 2000 s: cada «fotograma» es un archivo cuyo nombre es su segundo."""
    def __init__(self): self.asked: List[Tuple[float, float]] = []
    def probe_duration(self, video): return 2000.0

    def sample_frames(self, video, directory, start, length, width, keyframes_only, every=1.0, decoder=()):
        self.asked.append((start, start + length))
        directory.mkdir(parents=True, exist_ok=True)
        shots = []
        for k in range(int(length / every)):
            image = directory / f"{start + k * every:.1f}.png"
            image.write_bytes(b"\0" * 16 + (960).to_bytes(4, "big") + (100).to_bytes(4, "big"))
            shots.append((start + k * every, image))
        return shots


class _Reader:
    def __init__(self, texts: Dict[Tuple[int, int], str]): self.texts = texts
    def read(self, image):
        t = float(image.name[:-4])
        return [TextLine(text, 0.9, 0, 10, 0, 100) for (a, b), text in self.texts.items() if a <= t < b]


class MissionReaderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir, self.video, self.ffmpeg = Path(folder.name), Path("v.mkv"), _FFmpeg()

    def reader(self, signs=None):
        texts = {(840, 844): "missionPassed!", (1440, 1444): "mission passed!", (1990, 1994): "mission Failed!"}
        return OcrMissionReader(_Reader(texts), signs or _Signs(), self.dir / "misiones.json", self.ffmpeg)

    def test_finds_where_each_mission_is_passed_and_remembers_it(self):
        reader = self.reader()
        self.assertFalse(reader.ready(self.video))
        self.assertEqual([m.name for m in reader.missions(self.video)][0], "Plaster Blaster")   # aún no se sabe
        reader.read(self.video)
        self.assertEqual([t // 10 for t in reader.passes(self.video)], [84, 144])
        self.assertEqual([m.name for m in reader.missions(self.video)], ["Marked Man", "Escort Service", "Uzi Money"])
        self.assertEqual((reader.skipped(self.video), reader.fails(self.video)), ([(110, 210)], [1696]))
        self.assertNotIn(True, [a < 780 and b > 220 for a, b in self.ffmpeg.asked])   # para al encontrarlo
        asked = len(self.ffmpeg.asked)
        again = self.reader()
        self.assertTrue(again.ready(self.video))
        again.read(self.video)
        self.assertEqual(len(self.ffmpeg.asked), asked)

    def test_a_game_without_titles_has_nothing_to_read(self):
        reader = self.reader(_Signs(signs=((10.0, "WASTED"), (30.0, "THELOTUS'"))))
        self.assertTrue(reader.ready(self.video))
        reader.read(self.video)
        self.assertEqual((self.ffmpeg.asked, reader.missions(self.video), reader.passes(self.video)), ([], [], []))

    def test_it_waits_for_the_signs(self):
        self.assertFalse(self.reader(_Signs(fails=None, signs=())).ready(self.video))


class ChaptersByMissionTest(unittest.TestCase):
    """gta3 10: leer las zonas tardaba más de una hora y la descripción se quedó en «Explorando»."""

    def setUp(self):
        self.pending: List[tuple] = []
        self.signs = _Signs(fails=None, signs=())
        tasks = mock.Mock(run=lambda work, done: self.pending.append((work, done)))
        chapters = VideoChapters(2000, (Chapter(0, "", "Explorando"),
                                        Chapter(1501, "", "Cinemática", ChapterKind.CINEMATIC),
                                        Chapter(1534, "", "Explorando")))
        self.zones = mock.Mock(available=True)
        self.missions = OcrMissionReader(None, self.signs, Path("no-existe.json"))
        self.p = ChaptersPresenter(mock.Mock(), mock.Mock(detect=lambda video, output: chapters),
                                   mock.Mock(load=lambda video: None), lambda: 0.0, tasks=tasks, zones=self.zones,
                                   matches=mock.Mock(read=lambda video, output: []), missions=self.missions)
        self.video = Path("v.mkv")

    def titles(self):
        return [(c.start, c.title) for c in self.p.current().chapters]

    def finish(self, error=""):
        work, done = self.pending.pop(0)
        done(None, error) if error else done(work(), "")

    def test_the_signs_name_the_chapters_without_waiting_for_the_zones(self):
        self.p.on_context_changed(self.video, Path("out"))
        self.finish()                                       # partidas: no hay
        self.assertEqual(len(self.pending), 1)               # las zonas, leyéndose (tardan mucho)
        self.signs.fails, self.signs.found = [325], SIGNS[1:]
        self.p.on_signs_found(self.video)
        ready = []
        self.p.when_matches_known(lambda: ready.append(self.titles()))
        self.pending.pop(1)[1]([], "")                       # partidas otra vez: el resumen espera a esto
        self.assertEqual([t for _, t in ready[0]], ["Explorando", "Marked Man", "Escort Service", "Uzi Money"])
        self.assertEqual([s for s, _ in ready[0]], [0, 210, 900, 1501])
        self.zones.stop.assert_called()
        self.finish(error="parado")                          # la lectura de zonas parada no estropea nada
        self.assertEqual(self.titles(), ready[0])

    def test_with_the_signs_already_saved_they_are_named_on_opening(self):
        self.signs.fails, self.signs.found = [325], SIGNS[1:]
        self.p.on_context_changed(self.video, Path("out"))
        self.assertEqual([t for _, t in self.titles()], ["Explorando", "Marked Man", "Escort Service", "Uzi Money"])
        self.finish()
        self.assertEqual(self.pending, [])                   # ni se empieza con las zonas

    def test_a_mission_left_at_once_disappears_when_it_is_known(self):
        self.signs.fails, self.signs.found = [325], SIGNS
        self.p.on_context_changed(self.video, Path("out"))
        self.assertIn((110, "Plaster Blaster"), self.titles())
        self.missions._store.put(self.missions._key(self.video), {"duracion": 2000, "superadas": [840]})
        self.finish()
        self.assertEqual(self.titles(), [(0, "Explorando"), (210, "Marked Man"), (900, "Escort Service"),
                                         (1501, "Uzi Money")])

    def test_what_you_wrote_stays(self):
        self.p.on_context_changed(self.video, Path("out"))
        self.p.on_title_edited(0, "Mi título")
        self.signs.fails, self.signs.found = [325], SIGNS[1:]
        self.p.on_signs_found(self.video)
        self.assertEqual(self.titles()[0], (0, "Mi título"))


class StopZonesTest(unittest.TestCase):
    def test_the_slow_reading_can_be_stopped(self):
        reader = OcrZoneNameReader(mock.Mock(), mock.Mock())
        reader.stop()
        with self.assertRaises(ReadingStopped):
            reader._sightings(0.0, Path("a.png"), None)


class RecognizerTest(unittest.TestCase):
    def test_decorative_letters_are_not_turned_upside_down(self):
        recognizer, asked = RapidOcrRecognizer(), []
        recognizer._engine = lambda image, **options: (asked.append(options), ([], 0))[1]
        recognizer.read(Path("a.png"))
        self.assertIs(asked[0].get("use_cls"), False)

    def test_an_old_version_still_reads(self):
        recognizer = RapidOcrRecognizer()
        recognizer._engine = lambda image: ([[[(0, 0), (9, 0), (9, 5), (0, 5)], "hola", 0.9]], 0)
        self.assertEqual([line.text for line in recognizer.read(Path("a.png"))], ["hola"])


def _game(seconds: int, gone: Tuple[int, int], **values) -> VideoSignals:
    """Juego con HUD siempre menos en `gone`, donde valen `values`."""
    base = {"loudness_db": -30.0, "scene": 0.3, "hud": 0.8, "fixed_edges": 0.6, "brightness": 0.5}
    lists = {key: [value] * seconds for key, value in base.items()}
    for key, value in {"hud": 0.05, "fixed_edges": 0.4, **values}.items():
        for t in range(*gone):
            lists[key][t] = value[t - gone[0]] if isinstance(value, list) else value
    return VideoSignals(duration=seconds, cuts=[0.0] * seconds, letterbox=[0.0] * seconds, **lists)


class PausedGameTest(unittest.TestCase):
    def found(self, **values):
        return EventDetector(DetectionSettings()).cinematics(_game(400, (100, 125), **values))

    def test_a_scene_without_hud_is_a_cinematic(self):
        self.assertEqual(len(self.found()), 1)

    def test_the_pause_map_is_silent(self):
        self.assertEqual(self.found(loudness_db=-90.0), [])

    def test_a_menu_has_the_whole_image_frozen_for_a_while(self):
        still = [0.3] * 10 + [0.01] * 5 + [0.3] * 10
        edges = [0.4] * 10 + [1.0] * 5 + [0.4] * 10
        self.assertEqual(self.found(scene=still, fixed_edges=edges), [])
        self.assertEqual(len(self.found(scene=still)), 1)       # un plano quieto de la escena, no


class AwayFromTheGameTest(unittest.TestCase):
    def away(self, **values):
        return away_ranges(_game(400, (100, 104), **values), DetectionSettings())

    def test_without_hud_and_with_the_sound_cut_you_are_not_playing(self):
        self.assertEqual(self.away(loudness_db=[-30.0, -90.0, -39.0, -39.0]), [(100, 104)])
        flicker = self.away(loudness_db=[-90.0, -39.0, -39.0, -39.0], hud=[0.1, 0.35, 0.1, 0.1])
        self.assertEqual(flicker, [(100, 104)], "un segundo que parece HUD no parte el menú")
        self.assertEqual(self.away(), [], "sin HUD pero sonando: una escena")
        self.assertEqual(self.away(loudness_db=-90.0, hud=0.8), [], "callado pero jugando")

    def test_a_game_without_hud_says_nothing(self):
        signals = _game(400, (100, 104), loudness_db=-90.0)
        signals.hud[:] = [0.1] * 400
        self.assertEqual(away_ranges(signals, DetectionSettings()), [])

    def test_the_edges_are_trimmed_and_the_sign_stays(self):
        def spans(*piece):
            return [(p.start, p.end) for p in trim_away([MontagePiece(piece[0], piece[1], "x", peak=piece[2])], [(100, 104)])]
        self.assertEqual(spans(95, 102, 98), [(95, 100)])
        self.assertEqual(spans(102, 109, 106), [(104, 109)])
        self.assertEqual(spans(95, 103, 100), [(95, 101)])       # el cartel sale ya sin HUD
        self.assertEqual(spans(101, 103, -1), [])
        self.assertEqual(spans(90, 95, 92), [(90, 95)])

    def test_the_fails_short_ends_before_the_loading_screen(self):
        signals = _game(1200, (301, 304), loudness_db=-90.0)
        source = SignalsMontageSource(lambda o, v: [], finder=lambda v, o: (signals, Path(".")))
        pieces = source.pieces(Path("v.mkv"), None, MontageOptions(kind=MontageKind.DEATHS), (0,),
                               [300, 500, 700, 900, 1100])
        self.assertEqual([p.end for p in pieces], [301, 502, 702, 902, 1102])


class RepeatedActionTest(unittest.TestCase):
    """gta3 10: 6 de los 7 Shorts de acción eran intentos de la misma misión."""

    def shorts(self, fights=(), exclaimed=()):
        total = 5400
        loud = [-40.0] * total
        for start in (600, *range(3000, 3601, 120)):          # un rato ruidoso y seis seguidos, más fuertes
            for t in range(start, start + 30):
                loud[t] = -20.0 if start == 600 else -10.0
        scorer = ActionScorer(ScoringSettings(clip_duration=30, action_clips=4, skip_start=0, skip_end=0))
        return sorted(c.start for c in scorer.best(loud, [0.3] * total, 4, fights=fights, exclaimed=exclaimed))

    def test_at_most_two_from_the_same_quarter_of_an_hour(self):
        starts = self.shorts()
        self.assertEqual(len(starts), 4)
        self.assertEqual(sum(2900 <= s <= 3700 for s in starts), 2)

    def test_real_fights_and_big_reactions_are_not_more_of_the_same(self):
        fights = [(s, s + 30) for s in range(3000, 3601, 120)]
        self.assertEqual(sum(2900 <= s <= 3700 for s in self.shorts(fights)), 4)
        shouting = [3000 <= t < 3630 for t in range(5400)]
        self.assertGreater(sum(2900 <= s <= 3700 for s in self.shorts(exclaimed=shouting)), 2)


if __name__ == "__main__":
    unittest.main()
