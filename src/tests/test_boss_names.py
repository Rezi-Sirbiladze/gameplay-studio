"""Nombres de jefe leídos de la pantalla: lógica pura, presenter y servicio (sin Qt).

El OCR de verdad solo se prueba si `rapidocr_onnxruntime` y OpenCV están instalados.
"""
from __future__ import annotations

import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from typing import Dict, List
from unittest import mock

from shorts.analysis import VideoSignals
from shorts_app.domain.boss_names import (BAND_MIN_HEIGHT, TextLine, apply_boss_names,
                                          clean_name, fight_samples, fight_seconds, is_default_boss_title,
                                          name_band, pick_line, unnamed_fights, vote)
from shorts_app.domain.chapters import Chapter, ChapterKind, VideoChapters
from shorts_app.presenters import ChaptersPresenter
from shorts_app.services import boss_name_reader
from shorts_app.services.boss_name_reader import OcrBossNameReader, png_height
from shorts_app.services.frame_grabber import FrameGrabber
from shorts_app.services.contracts import BackgroundTasks, BossNameReader, ChapterDetector, ChapterStore, TextRecognizer
from shorts_app.services.text_reader import RapidOcrRecognizer

J, E, C = ChapterKind.BOSS, ChapterKind.EXPLORE, ChapterKind.CINEMATIC


def _chapters() -> VideoChapters:
    return VideoChapters(1000, (
        Chapter(0, "🗺️", "Explorando", E),
        Chapter(100, "", "Jefe 1", J, 1),
        Chapter(200, "🎬", "Cinemática", C),
        Chapter(230, "❌", "Jefe 1", J, 1),
        Chapter(300, "🗺️", "Explorando", E),
        Chapter(500, "", "Jefe 2", J, 2),
        Chapter(600, "🗺️", "Explorando", E),
    ))


class CleanAndVoteTest(unittest.TestCase):
    def test_level_prefixes_are_removed_whatever_the_language(self):
        cases = {"Nv.9Marco de cuadro": "Marco de cuadro", "NV.18 MANISHFilm": "MANISHFilm",
                 "Nv.22 Jinete sin Cabeza": "Jinete sin Cabeza", "Lv 40 Margit": "Margit",
                 "Level 3: Old Knight": "Old Knight", "Nivel 12 Golem": "Golem", "Malenia": "Malenia",
                 "  Taygedo  ": "Taygedo"}
        for text, name in cases.items():
            self.assertEqual(clean_name(text), name, text)

    def test_vote_takes_the_most_repeated_and_the_best_spaced_version(self):
        self.assertEqual(vote(["Marcode cuadro", "Marco de cuadro", "Marco de cuadro", "Otra"]), "Marco de cuadro")
        self.assertEqual(vote(["MARCO DE CUADRO", "marco de cuadro", None]), "MARCO DE CUADRO")

    def test_vote_needs_agreement_when_there_are_several_readings(self):
        self.assertIsNone(vote(["Uno", "Dos", "Tres"]))
        self.assertEqual(vote(["Solo"]), "Solo")     # con una única lectura basta
        self.assertIsNone(vote([None, None]))

    def test_pick_line_prefers_the_text_next_to_the_bar(self):
        lines = [TextLine("Nv.22 Jinete sin Cabeza", 0.9, 20, 40),
                 TextLine("para infligir daño adicional", 0.95, 110, 130),
                 TextLine("x", 0.99, 45, 50),                       # muy corto: no es un nombre
                 TextLine("Borroso", 0.3, 40, 50)]                  # poca confianza
        self.assertEqual(pick_line(lines, bar_y=50), "Jinete sin Cabeza")
        self.assertIsNone(pick_line([TextLine("12345", 0.9, 0, 10)], 5))   # números, no un nombre

    def test_words_read_apart_on_the_same_line_are_joined_in_order(self):
        lines = [TextLine("Golem", 0.9, 21, 41, 300), TextLine("Lv.5", 0.9, 20, 40, 100),
                 TextLine("Stone", 0.8, 19, 39, 180), TextLine("Mantener", 0.9, 120, 140, 10)]
        self.assertEqual(pick_line(lines, bar_y=50), "Stone Golem")

    def test_default_titles(self):
        self.assertTrue(is_default_boss_title("Jefe 12"))
        self.assertFalse(is_default_boss_title("Jefe 1 | Taygedo"))
        self.assertFalse(is_default_boss_title("Taygedo"))


class SamplingTest(unittest.TestCase):
    def test_band_surrounds_the_bar_and_is_never_too_thin(self):
        top = name_band(1, 30)                 # barra arriba (como en nte 1)
        self.assertEqual(top.top, 0.0)
        self.assertGreaterEqual(top.bottom - top.top, BAND_MIN_HEIGHT - 1e-9)
        bottom = name_band(27, 30)             # barra abajo (como en otros juegos)
        self.assertLess(bottom.top, 27.5 / 30)
        self.assertGreater(bottom.bottom, 27.5 / 30)
        for band in (top, bottom):
            bar_y = band.top + band.bar * (band.bottom - band.top)
            self.assertTrue(band.top <= bar_y <= band.bottom)

    def test_fight_seconds_join_every_chapter_of_the_same_fight(self):
        seconds = fight_seconds(_chapters().chapters, 1000)
        self.assertEqual(seconds[1], list(range(100, 200)) + list(range(230, 300)))
        self.assertEqual(seconds[2], list(range(500, 600)))

    def test_samples_only_where_the_bar_is_seen_and_spread(self):
        rows = [-1] * 1000
        for s in range(520, 580):
            rows[s] = 2
        samples = fight_samples(list(range(500, 600)), rows, 30, count=4)
        self.assertEqual(len(samples), 4)
        self.assertTrue(all(520 <= s.second < 580 for s in samples))
        self.assertEqual(len({s.second for s in samples}), 4)
        self.assertEqual(samples[0].band, name_band(2, 30))
        self.assertEqual(fight_samples(list(range(10)), [-1] * 10, 30), [])


class ApplyNamesTest(unittest.TestCase):
    def test_only_default_titles_change_and_every_chapter_of_the_fight(self):
        chapters = list(_chapters().chapters)
        chapters[5] = Chapter(500, "", "El que yo escribí", J, 2)
        result, renamed = apply_boss_names(chapters, {1: "Marco de cuadro", 2: "Taygedo"})
        self.assertEqual([c.title for c in result if c.kind == J],
                         ["Marco de cuadro", "Marco de cuadro", "El que yo escribí"])
        self.assertEqual(result[3].icon, "❌")
        self.assertEqual(renamed, [1])
        self.assertEqual(unnamed_fights(result), [])
        self.assertEqual(unnamed_fights(_chapters().chapters), [1, 2])


# --- presenter ------------------------------------------------------------------------------
class _View:
    def __init__(self):
        self.chapters, self.message, self.names = [], "", None
    def show_chapters(self, chapters, text, problems, message):
        self.chapters, self.message = chapters, message
    def show_names(self, available, busy, message): self.names = (available, busy, message)
    def copy_to_clipboard(self, text): pass
    def show_error(self, message): pass
    def confirm(self, question): return True


class _Detector(ChapterDetector):
    def detect(self, video, output_dir): return _chapters()


class _Store(ChapterStore):
    def __init__(self): self.saved: Dict[Path, VideoChapters] = {}
    def load(self, video): return self.saved.get(video)
    def save(self, video, chapters): self.saved[video] = chapters


class _Reader(BossNameReader):
    def __init__(self, names: Dict[int, str], available: bool = True):
        self.names, self._available, self.calls = names, available, 0
    @property
    def available(self): return self._available
    def read(self, video, output_dir, chapters, force=False):
        self.calls += 1
        self.forced = force
        return self.names


class _LaterTasks(BackgroundTasks):
    """Guarda el trabajo para terminarlo cuando el test quiera (como el hilo de fondo)."""
    def __init__(self): self.pending = []
    def run(self, work, on_done): self.pending.append((work, on_done))
    def finish(self, error: str = ""):
        work, on_done = self.pending.pop(0)
        on_done(None, error) if error else on_done(work(), "")


class ChaptersNamesPresenterTest(unittest.TestCase):
    def setUp(self):
        self.view, self.store, self.tasks = _View(), _Store(), _LaterTasks()
        self.reader = _Reader({1: "Marco de cuadro"})
        self.p = ChaptersPresenter(self.view, _Detector(), self.store, lambda: 0.0, names=self.reader, tasks=self.tasks)
        self.changes = 0
        self.p.add_change_listener(lambda: setattr(self, "changes", self.changes + 1))
        self.p.start()
        self.video = Path("nte 1.mkv")

    def test_reads_names_once_by_itself_and_keeps_unread_ones(self):
        self.p.on_context_changed(self.video, Path("out"))
        self.assertEqual(self.view.names[:2], (True, True))
        self.tasks.finish()
        titles = [c.title for c in self.view.chapters if c.kind == J]
        self.assertEqual(titles, ["Marco de cuadro", "Marco de cuadro", "Jefe 2"])
        self.assertIn("Marco de cuadro", self.view.names[2])
        self.assertIn("jefe 2", self.view.names[2])
        self.assertEqual(self.store.saved[self.video].chapters[1].title, "Marco de cuadro")
        self.assertEqual(self.changes, 1)               # la pestaña Publicar se entera
        self.p.on_context_changed(self.video, Path("otra"))
        self.assertEqual(self.tasks.pending, [])        # solo una vez por vídeo
        self.p.on_read_names()                          # el botón vuelve a intentarlo
        self.assertEqual(len(self.tasks.pending), 1)

    def test_names_typed_meanwhile_are_kept(self):
        self.p.on_context_changed(self.video, Path("out"))
        self.p.on_title_edited(1, "Mi nombre")
        self.tasks.finish()
        self.assertEqual([c.title for c in self.view.chapters if c.kind == J], ["Mi nombre", "Mi nombre", "Jefe 2"])

    def test_result_of_another_video_is_ignored(self):
        self.p.on_context_changed(self.video, Path("out"))
        self.p.on_context_changed(Path("otro.mkv"), Path("out"))
        self.tasks.finish()
        self.assertNotIn(self.video, self.store.saved)

    def test_errors_are_explained_and_nothing_to_read_is_said_only_when_asked(self):
        self.p.on_context_changed(self.video, Path("out"))
        self.tasks.finish(error="sin ffmpeg")
        self.assertIn("sin ffmpeg", self.view.names[2])
        self.p.on_title_edited(1, "A")
        self.p.on_title_edited(5, "B")
        self.p.on_read_names()
        self.assertEqual(self.tasks.pending, [])
        self.assertIn("tienen ya nombre", self.view.names[2])

    def test_without_reader_the_button_is_hidden_and_nothing_runs(self):
        view = _View()
        p = ChaptersPresenter(view, _Detector(), _Store(), lambda: 0.0, names=_Reader({}, available=False),
                              tasks=self.tasks)
        p.start()
        p.on_context_changed(self.video, Path("out"))
        p.on_read_names()
        self.assertFalse(view.names[0])
        self.assertEqual(self.tasks.pending, [])


# --- servicio --------------------------------------------------------------------------------
def _png(path: Path, width: int, height: int) -> Path:
    """PNG gris válido del tamaño pedido (sin librerías de imagen)."""
    raw = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return path


class _FakeFFmpeg:
    def __init__(self): self.calls: List[List[str]] = []
    def run(self, args):
        self.calls.append(list(args))
        for i, arg in enumerate(args):
            if arg == "-frames:v":
                _png(Path(args[i + 2]), 867, 142)


class _Recognizer(TextRecognizer):
    """Lee «Nv.N Taygedo» en todos los fotogramas menos en uno."""
    def __init__(self): self.calls = 0
    def read(self, image):
        self.calls += 1
        text = "Nv.11 Taygedo" if self.calls != 2 else "Nv.11 Tayged0"
        return [TextLine(text, 0.9, 30, 55), TextLine("Mantener", 0.9, 120, 140)]


class OcrBossNameReaderTest(unittest.TestCase):
    def test_crops_around_the_bar_and_votes(self):
        rows = [-1] * 1000
        for s in range(100, 300):
            rows[s] = 1
        signals = VideoSignals(duration=1000, loudness_db=[0.0] * 1000, boss_row=rows)
        ffmpeg, recognizer = _FakeFFmpeg(), _Recognizer()
        reader = OcrBossNameReader(recognizer, FrameGrabber(ffmpeg))
        with mock.patch.object(boss_name_reader, "find_signals", return_value=(signals, Path("out"))):
            names = reader.read(Path("nte 1.mkv"), Path("out"), _chapters())
        self.assertEqual(names, {1: "Taygedo"})          # el jefe 2 no tiene barra en las señales
        self.assertEqual(len(ffmpeg.calls), 1)                 # una sola llamada por combate
        call = " ".join(ffmpeg.calls[0])
        self.assertEqual(call.count("-ss "), 8)
        self.assertEqual(call.count("crop="), 8)
        self.assertEqual(call.count("pad="), 8)

    def test_without_analysis_or_recognizer_reads_nothing(self):
        self.assertFalse(OcrBossNameReader(None, FrameGrabber(_FakeFFmpeg())).available)
        with mock.patch.object(boss_name_reader, "find_signals", return_value=None):
            self.assertEqual(OcrBossNameReader(_Recognizer(), FrameGrabber(_FakeFFmpeg())).read(Path("v"), None, _chapters()), {})

    def test_png_height(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(png_height(_png(Path(tmp) / "a.png", 5, 7)), 7)


def _ocr_ready() -> bool:
    try:
        import cv2  # noqa: F401
    except ImportError:
        return False
    return RapidOcrRecognizer.installed()


@unittest.skipUnless(_ocr_ready(), "rapidocr_onnxruntime u OpenCV no instalados")
class RealOcrTest(unittest.TestCase):
    def test_reads_a_boss_name_drawn_over_a_bar(self):
        import cv2
        import numpy as np
        image = np.full((142, 867, 3), 40, np.uint8)
        cv2.putText(image, "Lv.5 Stone Golem", (230, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (240, 240, 240), 2)
        cv2.rectangle(image, (120, 80), (750, 88), (40, 40, 200), -1)          # la barra de vida
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f.png"
            cv2.imwrite(str(path), image)
            lines = RapidOcrRecognizer().read(path)
        self.assertEqual(pick_line(lines, bar_y=84), "Stone Golem")


if __name__ == "__main__":
    unittest.main()


class CachedBossNameReaderTest(unittest.TestCase):
    def test_unreadable_bosses_are_not_read_again_unless_forced(self):
        from shorts_app.services.boss_name_reader import CachedBossNameReader
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "nte 1.mkv"
            video.write_bytes(b"x")
            inner = _Reader({1: "Marco de cuadro"})          # el jefe 2 no se lee
            file = Path(tmp) / "nombres.json"
            self.assertEqual(CachedBossNameReader(inner, file).read(video, None, _chapters()), {1: "Marco de cuadro"})
            again = CachedBossNameReader(inner, file)          # app reabierta
            self.assertEqual(again.read(video, None, _chapters()), {1: "Marco de cuadro"})
            self.assertEqual(inner.calls, 1)
            again.read(video, None, _chapters(), force=True)   # el botón sí vuelve a leer
            self.assertEqual(inner.calls, 2)
