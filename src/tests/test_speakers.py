"""Quién habla en los Shorts de conversación/cinemática: patrón, títulos, servicio y presenter."""
from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import List

from shorts_app.domain.boss_names import TextLine
from shorts_app.domain.publishing import PublishDraft, build_plan, propose_short_titles
from shorts_app.domain.speakers import (description_line, rank_speakers, sample_seconds, speaker_pairs,
                                        title_names)
from shorts_app.presenters import PublishPresenter
from shorts_app.services.contracts import SpeakerReader, TextRecognizer
from shorts_app.services.frame_grabber import FrameGrabber
from shorts_app.services.speaker_reader import CachedSpeakerReader, OcrSpeakerReader
from tests.test_boss_names import _FakeFFmpeg
from tests.test_publishing import (CHAPTERS, NOW, SCHEDULE, _FakeAccount, _FakeJobs, _FakeRunner, _FakeShell,
                                   _FakeThumbnails, _FakeView, _MemoryDrafts, _MemoryRegistry, _short, _SyncTasks)
from shorts_app.domain.chapters import VideoChapters


def _line(text, top, left, right, conf=0.9, height=24):
    return TextLine(text, conf, top, top + height, left, right)


# Lo que leyó el OCR en fotogramas reales de nte 1 (coordenadas a 1280 px de ancho).
MINT_ABOVE = [_line("Mint", 542, 616, 665), _line("Bueno, vamos a ver si reacciona al", 581, 446, 729),
              _line("UID:215251341381", 704, 2, 112, height=15)]
MINT_TYPING = [_line("Mint", 543, 618, 662), _line("Oh, hasta podria ser cazanomalias y ganar", 581, 266, 608)]


class PatternTest(unittest.TestCase):
    def test_name_above_the_subtitle_even_while_it_is_still_typing(self):
        self.assertEqual(speaker_pairs(MINT_ABOVE), [("Mint", "Bueno, vamos a ver si reacciona al")])
        self.assertEqual(speaker_pairs(MINT_TYPING)[0][0], "Mint")

    def test_end_of_a_long_subtitle_is_not_a_name(self):
        # cine01 de nte 1: «… la noticia» / «de última hora» / siguiente frase
        lines = [_line("Os traemos ahora la noticia", 600, 400, 880), _line("De última hora", 626, 560, 720),
                 _line("Las lluvias llegarán esta noche a la ciudad", 652, 380, 900)]
        self.assertEqual(speaker_pairs(lines), [])
        self.assertEqual(speaker_pairs([_line("de ultima hora", 500, 560, 720),
                                        _line("Las lluvias llegarán esta noche", 530, 400, 880)]), [])

    def test_name_with_colon_anywhere_on_screen(self):
        pairs = speaker_pairs([_line("Old Knight: You should not have come here.", 40, 100, 700)])
        self.assertEqual(pairs, [("Old Knight", "You should not have come here.")])

    def test_short_texts_that_are_not_names(self):
        lines = [_line("Mantener", 68, 1235, 1279),                                       # botón suelto
                 _line("Bueno.", 500, 600, 660), _line("Una frase larga que sigue aquí", 540, 400, 800),
                 _line("Mint", 300, 600, 650)]                     # lejos de cualquier frase
        self.assertEqual(speaker_pairs(lines), [])

    def test_one_long_line_seen_in_two_frames_counts(self):
        frames = [[("Rezi", "No detecto ninguna anomalía por aquí")]] * 2 + [[]] * 8
        self.assertEqual(rank_speakers(frames), ["Rezi"])

    def test_ranking_needs_two_frames_and_ignores_static_text(self):
        hud = [("Menú", "Pulsa cualquier botón para seguir")]          # igual en todos: es el HUD
        frames = [[("Mint", "Hola, ¿qué tal estás hoy?"), *hud], [("Mint", "Vamos a ver si reacciona"), *hud],
                  [("Sakiri", "Cof, cof... ¿Qué estás rociando?"), *hud],
                  [("Sakiri", "¡Nanally! ¿Otra vez con eso?"), *hud], [("SAKIRI", "Qué peste, de verdad"), *hud], [("Nanally", "¡Tachán! El truco"), *hud],
                  [("Mint", "Esto debe de ser el nexo")]]
        self.assertEqual(rank_speakers(frames), ["Mint", "Sakiri"])     # Nanally: solo una vez
        self.assertEqual(rank_speakers([]), [])

    def test_titles_and_description(self):
        self.assertEqual(title_names(["Mint", "Sakiri", "Nanally"]), "Mint y Sakiri")
        self.assertEqual(title_names([]), "")
        self.assertEqual(description_line(["Mint", "Sakiri"]), "Personajes: Mint, Sakiri")
        self.assertEqual(sample_seconds(100, 130, 3), [105.0, 115.0, 125.0])
        self.assertEqual(sample_seconds(10, 10), [])


class PublishingTest(unittest.TestCase):
    def test_speakers_in_title_and_description_only_where_found(self):
        shorts = [_short("d1.mp4", "dialogo", 100), _short("d2.mp4", "dialogo", 300), _short("j.mp4", "jefe", 700)]
        speakers = {"d1.mp4": ["Mint", "Sakiri"]}
        titles = propose_short_titles("LOTF #13", shorts, CHAPTERS, speakers)
        self.assertEqual(titles, {"d1.mp4": "Mint y Sakiri · LOTF #13", "d2.mp4": "LOTF #13 2",
                                  "j.mp4": "Congregador de Carroña · LOTF #13"})
        items = build_plan(PublishDraft(long_title="LOTF #13"), Path("nte 13.mkv"), "", shorts, CHAPTERS,
                           date(2026, 12, 22), SCHEDULE, speakers=speakers)
        by_file = {i.file.name: i for i in items}
        self.assertTrue(by_file["d1.mp4"].description.endswith("\nPersonajes: Mint, Sakiri"))
        self.assertNotIn("Personajes", by_file["d2.mp4"].description)


# --- servicios ---------------------------------------------------------------------------------
class _Recognizer(TextRecognizer):
    def __init__(self, frames: List[List[TextLine]]): self.frames, self.calls = frames, 0
    def read(self, image):
        self.calls += 1
        return self.frames[(self.calls - 1) % len(self.frames)]


class _CountingReader(SpeakerReader):
    def __init__(self, names): self.names, self.calls = names, []
    @property
    def available(self): return True
    def read(self, video, start, end):
        self.calls.append((video, start, end))
        return list(self.names)


class ServiceTest(unittest.TestCase):
    def test_one_ffmpeg_call_per_short_reading_the_whole_frame(self):
        ffmpeg = _FakeFFmpeg()
        reader = OcrSpeakerReader(_Recognizer([MINT_ABOVE, MINT_TYPING]), FrameGrabber(ffmpeg))
        self.assertEqual(reader.read(Path("nte 1.mkv"), 2040, 2070), ["Mint"])
        self.assertEqual(len(ffmpeg.calls), 1)
        call = " ".join(ffmpeg.calls[0])
        self.assertEqual(call.count("-ss "), 10)
        self.assertNotIn("crop=", call)                 # sin zona fija: cada juego lo pone en un sitio
        self.assertEqual(OcrSpeakerReader(None).read(Path("v"), 0, 30), [])

    def test_cache_on_disk_avoids_reading_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "nte 1.mkv"
            video.write_bytes(b"x")
            inner = _CountingReader(["Mint"])
            file = Path(tmp) / "personajes" / "leidos.json"
            self.assertEqual(CachedSpeakerReader(inner, file).read(video, 10, 40), ["Mint"])
            self.assertEqual(CachedSpeakerReader(inner, file).read(video, 10, 40), ["Mint"])   # app reabierta
            self.assertEqual(len(inner.calls), 1)
            CachedSpeakerReader(inner, file).read(video, 50, 80)
            self.assertEqual(len(inner.calls), 2)


class PresenterTest(unittest.TestCase):
    def test_reads_dialogue_shorts_once_in_background_and_titles_change(self):
        view, reader = _FakeView(), _CountingReader(["Mint"])
        shorts = [_short("d1.mp4", "dialogo", 100), _short("a1.mp4", "accion", 300)]
        presenter = PublishPresenter(
            view, _FakeAccount(), _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(), _FakeJobs(),
            shorts_reader=lambda output, video: list(shorts), chapters=lambda: VideoChapters(2000, CHAPTERS),
            schedule=SCHEDULE, clock=lambda: NOW, shell=_FakeShell(), thumbnails=_FakeThumbnails(),
            speakers=reader)
        presenter.start()
        presenter.on_context_changed(Path("nte 13.mkv"), Path("salida"))
        presenter.on_long_title_changed("LOTF #13")
        self.assertEqual(reader.calls, [])                  # sin abrir la pestaña no se lee nada
        presenter.on_shown()
        presenter.refresh()
        self.assertEqual(reader.calls, [(Path("nte 13.mkv"), 100, 130)])     # solo el de conversación, una vez
        self.assertEqual([r.title for r in view.rows[1:]], ["Mint · LOTF #13", "LOTF #13 2"])
        # Otra salida con un Short que se llama igual: no hereda el nombre, se lee el suyo.
        reader.names = []
        shorts[:] = [_short("otra/d1.mp4", "dialogo", 500)]
        presenter.refresh()
        self.assertEqual(reader.calls[-1], (Path("nte 13.mkv"), 500, 530))
        self.assertEqual(view.rows[1].title, "LOTF #13 1")


if __name__ == "__main__":
    unittest.main()
