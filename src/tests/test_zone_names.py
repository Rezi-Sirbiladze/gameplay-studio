"""Nombres de zona en los capítulos «Explorando»: lógica pura, presenter y servicio (sin Qt).

El OCR de verdad solo se prueba si `rapidocr_onnxruntime`, OpenCV y ffmpeg están instalados.
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Dict
from unittest import mock

from shorts_app.domain.boss_names import TextLine
from shorts_app.domain.chapters import Chapter, ChapterKind, VideoChapters
from shorts_app.domain.zone_names import (MISSION, TITLE, BoxMemory, Sighting, ZoneEvent, apply_place_names, clean_title,
                                          apply_zone_names, classify_events, explore_ranges, has_unnamed_explore,
                                          looks_like_place, scan_ranges, title_lines, zone_events)
from shorts_app.presenters import ChaptersPresenter
from shorts_app.services import zone_name_reader
from shorts_app.services.contracts import (BackgroundTasks, BossNameReader, ChapterDetector, ChapterStore,
                                           TextRecognizer, ZoneNameReader)
from shorts_app.services.text_reader import RapidOcrRecognizer
from shorts_app.services.zone_name_reader import CachedZoneNameReader, OcrZoneNameReader, png_size

from tests.test_boss_names import _png

E, J, C = ChapterKind.EXPLORE, ChapterKind.BOSS, ChapterKind.CINEMATIC
W, H = 960, 540


def _line(text: str, top: float, height: float = 40, left: float = 300, width: float = 360,
          confidence: float = 0.95) -> TextLine:
    return TextLine(text, confidence, top, top + height, left, left + width)


def _chapters() -> VideoChapters:
    return VideoChapters(1000, (
        Chapter(0, "🗺️", "Explorando", E),
        Chapter(300, "", "Jefe 1", J, 1),
        Chapter(400, "🎬", "Cinemática", C),
        Chapter(450, "🗺️", "Explorando", E),
        Chapter(800, "🗺️", "Mi sitio", E),
    ))


# --- un fotograma -----------------------------------------------------------------------------
class TitleLinesTest(unittest.TestCase):
    def test_big_short_text_is_a_title_wherever_it_is(self):
        center = _line("Necrópolis de Limgrave", 230)
        corner = _line("Portland Harbor", 470, left=700, width=230)       # GTA: abajo a la derecha
        self.assertEqual([l.text for l in title_lines([center], W, H)], ["Necrópolis de Limgrave"])
        self.assertEqual([l.text for l in title_lines([corner], W, H)], ["Portland Harbor"])

    def test_small_text_sentences_and_menus_are_not_titles(self):
        self.assertEqual(title_lines([_line("Bosque", 230, height=14)], W, H), [])          # subtítulo
        self.assertEqual(title_lines([_line("Ve al bosque ahora.", 230)], W, H), [])        # frase
        menu = [_line(f"Opción {i}", 40 + 60 * i, left=100) for i in range(8)]
        self.assertEqual(title_lines(menu, W, H), [])

    def test_a_speaker_over_a_subtitle_is_not_a_place(self):
        lines = [_line("Mint", 400, height=24, left=440, width=80),
                 _line("Esto debe de ser el nexo del que hablaban", 430, height=24, left=200, width=560)]
        self.assertEqual(title_lines(lines, W, H), [])

    def test_place_shape(self):
        self.assertTrue(looks_like_place("Castillo de Velo Tormentoso"))
        for text in ("castillo", "$00000450", "Pulsa A para continuar con la partida ahora", "¿Dónde?"):
            self.assertFalse(looks_like_place(text), text)


class BoxMemoryTest(unittest.TestCase):
    def test_fixed_hud_stops_being_read_and_new_text_is(self):
        memory = BoxMemory()
        hud = _line("", 20, left=700, width=200)
        seen = [memory.worth_reading([hud], W, H) for _ in range(6)]
        self.assertEqual(seen[:3], [True, True, True])      # al principio no se sabe que es HUD
        self.assertEqual(seen[3:], [False, False, False])
        self.assertTrue(memory.worth_reading([hud, _line("", 470, left=700, width=230)], W, H))

    def test_small_boxes_are_never_read(self):
        self.assertFalse(BoxMemory().worth_reading([_line("", 500, height=12)], W, H))


# --- todo el vídeo ----------------------------------------------------------------------------
class ZoneEventsTest(unittest.TestCase):
    def test_sightings_of_one_title_join_and_keep_the_best_spelling(self):
        found = zone_events([Sighting(100, "Bosque de Niebla", 0.8), Sighting(102, "Bosquede Niebla", 0.8),
                             Sighting(104, "Bosque de Niebla", 0.85)], frames_read=500)
        self.assertEqual(found, [ZoneEvent(100, "Bosque de Niebla")])

    def test_one_doubtful_frame_is_not_enough_but_a_clear_one_is(self):
        self.assertEqual(zone_events([Sighting(10, "Puerto", 0.7)], 500), [])
        self.assertEqual(zone_events([Sighting(10, "Puerto", 0.97)], 500), [ZoneEvent(10, "Puerto")])

    def test_text_seen_all_the_time_is_hud(self):
        sightings = [Sighting(s, "Mapa", 0.95) for s in range(0, 1000, 2)]
        self.assertEqual(zone_events(sightings, frames_read=500), [])

    def test_text_before_a_black_screen_is_a_death_message(self):
        brightness = [0.4] * 200
        brightness[54:58] = [0.01] * 4
        sightings = [Sighting(50, "Has Muerto", 0.95), Sighting(52, "Has Muerto", 0.95),
                     Sighting(120, "Torre Alta", 0.95), Sighting(122, "Torre Alta", 0.95)]
        self.assertEqual(zone_events(sightings, 500, brightness), [ZoneEvent(120, "Torre Alta")])

    def test_coming_back_to_a_zone_counts_again(self):
        sightings = [Sighting(s, name, 0.95) for s, name in ((10, "A Zona"), (12, "A Zona"), (200, "B Zona"),
                                                              (202, "B Zona"), (400, "A Zona"), (402, "A Zona"))]
        self.assertEqual([e.second for e in zone_events(sightings, 500)], [10, 200, 400])


class ApplyZoneNamesTest(unittest.TestCase):
    def test_title_near_the_start_names_the_chapter_and_later_chapters_inherit_it(self):
        chapters, used = apply_zone_names(_chapters().chapters, [ZoneEvent(10, "Limgrave")], 1000)
        self.assertEqual([c.title for c in chapters], ["Limgrave", "Jefe 1", "Cinemática", "Limgrave", "Mi sitio"])
        self.assertEqual(used, ["Limgrave"])

    def test_title_in_the_middle_splits_the_chapter(self):
        chapters, _ = apply_zone_names(_chapters().chapters, [ZoneEvent(600, "Caelid")], 1000)
        explore = [(c.start, c.title, c.icon) for c in chapters if c.kind == E]
        self.assertEqual(explore, [(0, "Explorando", "🗺️"), (450, "Explorando", "🗺️"), (600, "Caelid", "🗺️"),
                                   (800, "Mi sitio", "🗺️")])

    def test_title_right_before_the_end_only_names_what_comes_next(self):
        chapters, _ = apply_zone_names(_chapters().chapters, [ZoneEvent(290, "Liurnia")], 1000)
        self.assertEqual([c.title for c in chapters if c.kind == E], ["Explorando", "Liurnia", "Mi sitio"])

    def test_typed_titles_are_kept(self):
        chapters, _ = apply_zone_names(_chapters().chapters, [ZoneEvent(810, "Caelid")], 1000)
        self.assertEqual(chapters[-1].title, "Mi sitio")

    def test_explore_ranges_and_pending(self):
        self.assertEqual(explore_ranges(_chapters().chapters, 1000), [(0, 300), (450, 1000)])
        self.assertTrue(has_unnamed_explore(_chapters().chapters))
        named, _ = apply_zone_names(_chapters().chapters, [ZoneEvent(5, "A"), ZoneEvent(455, "B")], 1000)
        self.assertTrue(has_unnamed_explore(named))        # la cinemática aún puede tener título
        self.assertFalse(has_unnamed_explore([c for c in named if c.kind != C]))


class MissionTitlesTest(unittest.TestCase):
    """GTA 3: el nombre de la misión sale al empezar su cinemática (regla genérica)."""

    def _gta(self) -> VideoChapters:
        return VideoChapters(3000, (
            Chapter(0, "🗺️", "Explorando", E),
            Chapter(200, "🎬", "Cinemática", C),
            Chapter(260, "🗺️", "Explorando", E),
            Chapter(600, "💬", "Conversación", ChapterKind.DIALOGUE),
            Chapter(650, "🗺️", "Explorando", E),
            Chapter(1500, "🎬", "Cinemática", C),
            Chapter(1560, "🗺️", "Explorando", E),
            Chapter(2500, "", "Jefe 1", J, 1),
        ))

    def test_title_at_the_start_of_a_cinematic_is_a_mission_and_joins_what_follows(self):
        chapters = self._gta().chapters
        events = classify_events([ZoneEvent(204, "Give Me Liberty"), ZoneEvent(1503, "Luigi's Girls")], chapters)
        self.assertEqual([e.kind for e in events], [TITLE, TITLE])
        named, used = apply_place_names(chapters, events, 3000)
        self.assertEqual([(c.start, c.title) for c in named],
                         [(0, "Explorando"), (200, "Give Me Liberty"), (1500, "Luigi's Girls"), (2500, "Jefe 1")])
        self.assertEqual(used, ["Give Me Liberty", "Luigi's Girls"])

    def test_a_title_opens_a_mission_even_if_its_cinematic_was_too_short_to_be_a_chapter(self):
        """GTA 3: cinemáticas de 20-28 s se quedan dentro de «Explorando» (un capítulo dura ≥ 30 s),
        pero su título sí se lee: abre el capítulo de la misión donde empezó la cinemática."""
        chapters = self._gta().chapters
        events = classify_events([ZoneEvent(904, "Plaster Blaster")], chapters, openings=[900])
        self.assertEqual([(e.kind, e.opening) for e in events], [(TITLE, 900)])
        named, used = apply_place_names(chapters, events, 3000)
        self.assertIn((900, "Plaster Blaster"), [(c.start, c.title) for c in named])
        self.assertEqual(used, ["Plaster Blaster"])
        self.assertEqual(scan_ranges(chapters, 3000, [900]), scan_ranges(chapters, 3000))   # ya dentro de explorar

    def test_an_anchored_title_never_splits_a_boss_or_a_hand_written_chapter(self):
        chapters = (Chapter(0, "🗺️", "Mi paseo", E), Chapter(2500, "", "Jefe 1", J, 1))
        events = classify_events([ZoneEvent(904, "Plaster Blaster"), ZoneEvent(2604, "Otra")], chapters,
                                 openings=[900, 2600])
        named, _ = apply_place_names(chapters, events, 3000)
        self.assertEqual([(c.start, c.title) for c in named], [(0, "Mi paseo"), (2500, "Jefe 1")])

    def test_titles_in_quotes_may_start_in_lowercase_and_are_tidied(self):
        """GTA 3 escribe el título entre comillas y con letras de adorno que el lector lee en
        minúsculas y con mayúsculas al azar."""
        self.assertTrue(looks_like_place("'grand theFt aeRo'"))
        self.assertTrue(looks_like_place("*Waka- gashira wipeout!\""))
        self.assertFalse(looks_like_place("hola amigo"))
        self.assertEqual(clean_title("'grand theFt aeRo'"), "Grand Theft Aero")
        self.assertEqual(clean_title("*Waka- gashira wipeout!\""), "Waka-gashira Wipeout!")
        self.assertEqual(clean_title("Puerto Viejo"), "Puerto Viejo")

    def test_the_most_read_text_names_the_mission(self):
        """Al empezar la escena también se leen un subtítulo o un trozo de HUD sueltos."""
        chapters = self._gta().chapters
        events = classify_events([ZoneEvent(198, "DOTA DTOA", seen=1), ZoneEvent(201, "Plaster Blaster", seen=9),
                                  ZoneEvent(203, "You useless bastard", seen=2)], chapters)
        named, _ = apply_place_names(chapters, events, 3000)
        self.assertIn((200, "Plaster Blaster"), [(c.start, c.title) for c in named])

    def test_zones_that_change_all_the_time_are_ignored(self):
        chapters = self._gta().chapters
        zones = [ZoneEvent(s, f"Barrio {s}") for s in range(300, 1400, 60)]       # 19 en ~20 min
        named, used = apply_place_names(chapters, zones, 3000)
        self.assertEqual(used, [])
        self.assertTrue(all(c.title in ("Explorando", "Cinemática", "Conversación", "Jefe 1") for c in named))

    def test_a_few_zones_still_name_chapters(self):
        named, used = apply_place_names(_chapters().chapters, [ZoneEvent(10, "Limgrave")], 1000)
        self.assertEqual(used, ["Limgrave"])

    def test_openings_of_cinematics_are_scanned_too(self):
        self.assertEqual(scan_ranges(_chapters().chapters, 1000), [(0, 300), (395, 420), (450, 1000)])


# --- presenter --------------------------------------------------------------------------------
class _View:
    def __init__(self): self.chapters, self.names = [], None
    def show_chapters(self, chapters, text, problems, message): self.chapters = chapters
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


class _Bosses(BossNameReader):
    available = True
    def read(self, video, output_dir, chapters, force=False): return {1: "Margit"}


class _Zones(ZoneNameReader):
    def __init__(self, events): self.events, self.calls = events, 0
    available = True
    def read(self, video, output_dir, chapters, force=False):
        self.calls += 1
        return self.events


class _LaterTasks(BackgroundTasks):
    def __init__(self): self.pending = []
    def run(self, work, on_done): self.pending.append((work, on_done))
    def finish(self, error: str = ""):
        work, on_done = self.pending.pop(0)
        on_done(None, error) if error else on_done(work(), "")


class PresenterTest(unittest.TestCase):
    def setUp(self):
        self.view, self.tasks = _View(), _LaterTasks()
        self.zones = _Zones([ZoneEvent(5, "Limgrave")])
        self.p = ChaptersPresenter(self.view, _Detector(), _Store(), lambda: 0.0, names=_Bosses(),
                                   tasks=self.tasks, zones=self.zones)
        self.p.start()

    def test_zones_are_read_after_the_bosses_and_both_messages_stay(self):
        self.p.on_context_changed(Path("v.mkv"), Path("out"))
        self.tasks.finish()                                   # jefes
        self.assertEqual(len(self.tasks.pending), 1)          # y ahora las zonas
        self.assertTrue(self.view.names[1])
        self.tasks.finish()
        self.assertEqual([c.title for c in self.view.chapters][:2], ["Limgrave", "Margit"])
        self.assertIn("Margit", self.view.names[2])
        self.assertIn("Limgrave", self.view.names[2])
        self.assertFalse(self.view.names[1])

    def test_only_zones_without_a_boss_reader(self):
        view = _View()
        p = ChaptersPresenter(view, _Detector(), _Store(), lambda: 0.0, tasks=self.tasks, zones=self.zones)
        p.start()
        self.assertTrue(view.names[0])                        # el botón se ve
        p.on_context_changed(Path("v.mkv"), Path("out"))
        self.tasks.finish()
        self.assertEqual(view.chapters[0].title, "Limgrave")
        self.assertNotIn("jefes", view.names[2])

    def test_nothing_seen_is_said(self):
        self.zones.events = []
        self.p.on_context_changed(Path("v.mkv"), Path("out"))
        self.tasks.finish()
        self.tasks.finish()
        self.assertIn("ningún cartel", self.view.names[2])
        self.assertEqual(self.view.chapters[0].title, "Explorando")


# --- servicio ---------------------------------------------------------------------------------
class _FakeFFmpeg:
    def __init__(self, gap=2.0): self.gap, self.calls = gap, []
    def keyframe_gap(self, video): return self.gap
    def sample_frames(self, video, directory, start, length, width, keyframes_only, every=1.0, decoder=()):
        self.calls.append((start, length, keyframes_only))
        directory.mkdir(parents=True, exist_ok=True)
        return [(float(s), _png(directory / f"{s}.png", W, H)) for s in range(int(start), int(start + length), 50)]


class _Recognizer(TextRecognizer):
    """Un cartel «Monte Gelmir» en los segundos 50 y 100; el resto, sin texto."""
    def __init__(self): self.reads = 0
    def read(self, image):
        self.reads += 1
        return [_line("Monte Gelmir", 230)] if image.stem in ("50", "100") else []


class _Notices(TextRecognizer):
    """Avisos pequeños, uno tras otro y siempre en el mismo sitio (Witcher 1, 36:36)."""
    def read(self, image):
        texts = {0: "New Quest: Wanted", 50: "New Quest: Ramsmeat", 100: "Quest Updated: Ramsmeat",
                 150: "Quest Updated: Wanted", 200: "Quest Updated: Crown", 250: "New Quest: Crown"}
        text = texts.get(int(image.stem))
        return [_line(text, 440, height=16, left=380, width=200)] if text else []


class OcrZoneNameReaderTest(unittest.TestCase):
    def test_only_frames_with_big_new_text_are_read(self):
        ffmpeg, recognizer = _FakeFFmpeg(), _Recognizer()
        with mock.patch.object(zone_name_reader, "find_signals", return_value=None):
            events = OcrZoneNameReader(recognizer, ffmpeg).read(Path("v.mkv"), None, _chapters())
        self.assertEqual(events, [ZoneEvent(50, "Monte Gelmir"), ZoneEvent(100, "Monte Gelmir")])
        titles = [c for c in ffmpeg.calls if not c[2]]
        scan = ffmpeg.calls[:ffmpeg.calls.index(titles[0])]
        rest = ffmpeg.calls[ffmpeg.calls.index(titles[-1]) + 1:]
        self.assertLessEqual(max(length for _, length, _ in scan), zone_name_reader.CHUNK)
        # del jefe y la cinemática, solo los primeros segundos de la cinemática (su título)
        self.assertEqual([(s, l) for s, l, _ in scan if 300 <= s < 450], [(395, 25)])
        # y esos se miran otra vez decodificando a menudo: los títulos animados duran poco
        self.assertEqual(titles, [(395, 25, False)])
        # el resto (jefe, cinemática) solo para los avisos pequeños: «Quest Completed» al hablar
        self.assertEqual([(s, l) for s, l, _ in rest], [(300, 95), (420, 30)])
        # `locate` por defecto lee; aun así solo se leen DOS veces más los fotogramas con cartel,
        # y otras dos sus cajas nuevas (avisos y pantallas de carga; el lector real lee solo el recorte)
        self.assertEqual(recognizer.reads, len([1 for s, l, _ in ffmpeg.calls for _ in range(0, int(l), 50)]) + 4)

    def test_a_notice_during_a_scene_or_a_fight_is_read(self):
        class InScene(TextRecognizer):
            def read(self, image):
                texts = {0: "New Quest: Wanted", 50: "Quest Updated: Wanted", 350: "Quest Completed: Wanted"}
                text = texts.get(int(image.stem))
                return [_line(text, 440, height=16, left=380, width=200)] if text else []
        with mock.patch.object(zone_name_reader, "find_signals", return_value=None):
            events = OcrZoneNameReader(InScene(), _FakeFFmpeg()).read(Path("v.mkv"), None, _chapters())
        self.assertIn(350, [e.second for e in events if e.kind == MISSION])     # 350: en el jefe

    def test_far_apart_keyframes_sample_by_decoding(self):
        ffmpeg = _FakeFFmpeg(gap=8.0)
        with mock.patch.object(zone_name_reader, "find_signals", return_value=None):
            OcrZoneNameReader(_Recognizer(), ffmpeg).read(Path("v.mkv"), None, _chapters())
        self.assertFalse(any(keyframes for _, _, keyframes in ffmpeg.calls))

    def test_png_size_and_no_recognizer(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(png_size(_png(Path(tmp) / "a.png", 5, 7)), (5, 7))
        self.assertFalse(OcrZoneNameReader(None, _FakeFFmpeg()).available)

    def test_a_notice_replacing_another_in_the_same_place_is_read(self):
        with mock.patch.object(zone_name_reader, "find_signals", return_value=None):
            events = OcrZoneNameReader(_Notices(), _FakeFFmpeg()).read(Path("v.mkv"), None, _chapters())
        missions = [e.second for e in events if e.kind == MISSION]
        self.assertEqual(missions, [0, 50, 100, 150, 200, 250])   # también los que no movieron la caja

    def test_cache_reads_once_unless_forced(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            inner = _Zones([ZoneEvent(5, "Limgrave")])
            file = Path(tmp) / "zonas.json"
            self.assertEqual(CachedZoneNameReader(inner, file).read(video, None, _chapters()), [ZoneEvent(5, "Limgrave")])
            again = CachedZoneNameReader(inner, file)
            self.assertEqual(again.read(video, None, _chapters()), [ZoneEvent(5, "Limgrave")])
            self.assertEqual(inner.calls, 1)
            again.read(video, None, _chapters(), force=True)
            self.assertEqual(inner.calls, 2)


def _real_ready() -> bool:
    try:
        import cv2  # noqa: F401
    except ImportError:
        return False
    return RapidOcrRecognizer.installed() and shutil.which("ffmpeg") is not None


_FONT = Path(__file__).resolve().parents[1] / "shorts_app" / "ui" / "resources" / "fonts" / "BarlowCondensed-ExtraBold.ttf"


@unittest.skipUnless(_real_ready(), "rapidocr_onnxruntime, OpenCV o ffmpeg no instalados")
class RealVideoTest(unittest.TestCase):
    def test_finds_a_zone_title_and_skips_the_hud(self):
        """Vídeo de 40 s con un HUD grande fijo arriba y un cartel abajo a la derecha (como en GTA)."""
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mp4"
            # Con la fuente de la app copiada al lado (ruta relativa: en Windows «C:» rompe el
            # filtro). Sin `fontfile`, el ffmpeg de Windows sin fontconfig se cae.
            shutil.copy(_FONT, Path(tmp) / "fuente.ttf")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "testsrc2=s=1280x720:rate=30,format=yuv420p", "-t", "40", "-vf",
                            "drawtext=fontfile=fuente.ttf:text='$00000450':x=w-tw-40:y=30:fontsize=44:"
                            "fontcolor=green:borderw=2,"
                            "drawtext=fontfile=fuente.ttf:text='Puerto Viejo':x=w-tw-40:y=h*0.86:fontsize=44:"
                            "fontcolor=white:borderw=3:enable='between(t,20,24)'", "-c:v", "libx264", "-g", "60",
                            "-preset", "veryfast", "v.mp4"], check=True, cwd=tmp)
            chapters = VideoChapters(40, (Chapter(0, "🗺️", "Explorando", E),))
            with mock.patch.object(zone_name_reader, "find_signals", return_value=None):
                events = OcrZoneNameReader(RapidOcrRecognizer()).read(video, None, chapters)
        self.assertEqual([e.name for e in events], ["Puerto Viejo"])
        self.assertAlmostEqual(events[0].second, 20, delta=2)


if __name__ == "__main__":
    unittest.main()
