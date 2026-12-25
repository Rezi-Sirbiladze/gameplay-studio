"""Miniatura automática del vídeo largo: qué momento y texto, cómo llega a la subida."""
from __future__ import annotations

import importlib.util
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

from shorts_app.domain.long_thumbnail import ThumbnailPlan, caption_lines, plan_thumbnail, thumbnail_file_name
from shorts_app.domain.publishing import borrowed_title, next_long_title, PublishDraft, ShortCandidate, UploadItem, UploadKind
from shorts_app.presenters import PublishPresenter
from shorts_app.services.contracts import LongThumbnailMaker, PublishError
from shorts_app.services.preferences import JsonPublishDraftStore
from shorts_app.services.upload_plan import load_plan, save_plan
from shorts_app.services.upload_registry import JsonUploadRegistry
from shorts_app.uploader import upload_all
from shorts_app.domain.chapters import VideoChapters
from tests.test_app import MemoryPrefs
from tests.test_publishing import (CHAPTERS, NOW, SCHEDULE, _FakeAccount, _FakeJobs, _FakeRunner, _FakeShell,
                                   _FakeThumbnails, _FakeUploader, _FakeView, _MemoryDrafts, _MemoryRegistry,
                                   _short, _SyncTasks)


class ThumbnailPlanTest(unittest.TestCase):
    def test_last_named_boss_just_before_the_final_blow(self):
        shorts = [_short("a.mp4", "cine", 50), _short("b.mp4", "jefe", 700, 730), _short("c.mp4", "jefe", 1250)]
        plan = plan_thumbnail(shorts, CHAPTERS)        # el de 1250 es «Jefe 2»: sin nombre
        self.assertEqual(plan, ThumbnailPlan(727, "Congregador de Carroña"))
        self.assertEqual(plan.lines, ["CONGREGADOR", "DE CARROÑA"])

    def test_unnamed_boss_has_no_text_and_without_bosses_pins_go_first(self):
        self.assertEqual(plan_thumbnail([_short("c.mp4", "jefe", 1250, 1280)], CHAPTERS), ThumbnailPlan(1277))
        shorts = [_short("a.mp4", "cine", 50), _short("p.mp4", "pin", 300)]
        self.assertEqual(plan_thumbnail(shorts, CHAPTERS), ThumbnailPlan(315))
        self.assertIsNone(plan_thumbnail([], CHAPTERS))

    def test_without_bosses_the_best_action_short_and_a_sharp_frame(self):
        """GTA 3 (19 dic): sin jefes salía una cinemática movida y con subtítulos del juego."""
        shorts = [ShortCandidate(Path("c.mp4"), "cine", 62, 88, 0.7),
                  ShortCandidate(Path("a1.mp4"), "accion", 242, 272, 1.7),
                  ShortCandidate(Path("a2.mp4"), "accion", 1597, 1624, 2.4)]
        self.assertEqual(plan_thumbnail(shorts, CHAPTERS), ThumbnailPlan(1610, around=4))

    def test_a_short_of_pieces_uses_one_of_its_pieces(self):
        """Apex 75 (22 dic): sin más Shorts que los de bajas y fails, la mitad de 3:00-78:00 caía en
        el menú del lobby entre partidas."""
        fails = ShortCandidate(Path("f.mp4"), "fails", 180, 4680, parts=((180, 186), (2000, 2006), (4674, 4680)))
        kills = ShortCandidate(Path("k.mp4"), "bajas", 800, 5480, parts=((800, 806), (1455, 1462), (5474, 5480)))
        plan = plan_thumbnail([fails, kills], [])
        self.assertEqual(plan.second, 1458)                  # las bajas antes que los fails, dentro de un trozo
        self.assertEqual(plan_thumbnail([fails], []).second, 2003)
        self.assertLessEqual(plan.around, 2)

    def test_caption_lines(self):
        self.assertEqual(caption_lines("Mint"), ["MINT"])
        self.assertEqual(caption_lines("Jinete sin Cabeza"), ["JINETE", "SIN CABEZA"])
        self.assertEqual(caption_lines("Supercalifragilístico"), ["SUPERCALIFRAGILÍSTICO"])
        self.assertEqual(caption_lines("  "), [])
        self.assertEqual(thumbnail_file_name("nte 1"), "miniatura_nte 1.jpg")


class NextTitleTest(unittest.TestCase):
    def test_uses_the_number_of_the_file_or_the_next_one(self):
        self.assertEqual(next_long_title("LOTF #13", "LOTF 14"), "LOTF #14")
        self.assertEqual(next_long_title("LOTF #13", "partida"), "LOTF #14")
        self.assertEqual(next_long_title("Neverness to Everness - Parte 1", "nte 2"),
                         "Neverness to Everness - Parte 2")
        self.assertEqual(next_long_title("NTE #9", "nte 010"), "NTE #10")
        self.assertEqual(next_long_title("", "nte 1"), "nte 1")
        self.assertEqual(next_long_title("Sin número", "nte 3"), "nte 3")

    def test_the_presenter_proposes_it_for_a_new_video(self):
        prefs = MemoryPrefs()
        view = _FakeView()
        presenter = PublishPresenter(
            view, _FakeAccount(), _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(), _FakeJobs(),
            shorts_reader=lambda output, video: [], chapters=lambda: None, schedule=SCHEDULE, clock=lambda: NOW,
            shell=_FakeShell(), thumbnails=_FakeThumbnails(), preferences=prefs)
        presenter.start()
        presenter.on_context_changed(Path("nte 1.mkv"), Path("salida"))
        self.assertEqual(view.settings.long_title, "nte 1")
        presenter.on_long_title_changed("Neverness to Everness #1")
        presenter.on_context_changed(Path("nte 2.mkv"), Path("salida"))
        self.assertEqual(view.settings.long_title, "Neverness to Everness #2")
        presenter.on_context_changed(Path("nte 1.mkv"), Path("salida"))   # el suyo se queda
        self.assertEqual(view.settings.long_title, "Neverness to Everness #1")
        presenter.on_context_changed(Path("apex 75.mkv"), Path("salida"))    # otro juego: no hereda la serie
        self.assertEqual(view.settings.long_title, "apex 75")

    def test_a_title_already_borrowed_from_another_game_is_fixed(self):
        """Rezi, 23 dic: «apex 75.mkv» salía como «gta3 75»."""
        self.assertTrue(borrowed_title("gta3 75", "gta3 9", "apex 75"))
        self.assertFalse(borrowed_title("Mint · GTA III #75", "gta3 9", "apex 75"))       # escrito a mano
        self.assertFalse(borrowed_title("gta3 10", "gta3 9", "gta3 10"))                  # la misma serie
        prefs, drafts, view = MemoryPrefs(), _MemoryDrafts(), _FakeView()
        prefs.save_section("publicar", {"ultimo_titulo": "gta3 9"})
        drafts.save(Path("apex 75.mkv"), PublishDraft(long_title="gta3 75"))
        presenter = PublishPresenter(
            view, _FakeAccount(), _SyncTasks(), drafts, _MemoryRegistry(), _FakeRunner(), _FakeJobs(),
            shorts_reader=lambda output, video: [], chapters=lambda: None, schedule=SCHEDULE, clock=lambda: NOW,
            shell=_FakeShell(), thumbnails=_FakeThumbnails(), preferences=prefs)
        presenter.start()
        presenter.on_context_changed(Path("apex 75.mkv"), Path("salida"))
        self.assertEqual(view.settings.long_title, "apex 75")


class _FakeCovers(LongThumbnailMaker):
    def __init__(self):
        self.made = []
        self.fail = False

    def make(self, video, plan, destination):
        if self.fail:
            raise PublishError("OSError: ffmpeg no pudo")
        self.made.append((plan, destination))
        return destination


class PublishCoverTest(unittest.TestCase):
    def setUp(self):
        self.view, self.runner, self.jobs = _FakeView(), _FakeRunner(), _FakeJobs()
        self.covers = _FakeCovers()
        self.chapters = VideoChapters(2000, CHAPTERS)
        self.shorts = [_short("s1.mp4", start=100), _short("s2.mp4", "jefe", 700)]
        self.presenter = PublishPresenter(
            self.view, _FakeAccount(), _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), self.runner, self.jobs,
            shorts_reader=lambda output, video: list(self.shorts), chapters=lambda: self.chapters,
            schedule=SCHEDULE, clock=lambda: NOW, shell=_FakeShell(), thumbnails=_FakeThumbnails(),
            covers=self.covers)
        self.presenter.start()
        self.presenter.on_context_changed(Path("nte 13.mkv"), Path("salida"))
        self.assertEqual(self.covers.made, [])     # hasta abrir Publicar no se escribe nada en la salida
        self.presenter.on_shown()

    def test_made_once_shown_and_sent_with_the_long_video(self):
        self.presenter.refresh()                                   # nada cambió: no se repite
        self.assertEqual(self.covers.made, [(ThumbnailPlan(727, "Congregador de Carroña"),
                                             Path("salida") / "miniatura_nte 13.jpg")])
        cover = Path("salida") / "miniatura_nte 13.jpg"
        self.assertEqual(self.view.settings.thumbnail, cover)
        self.assertIn("Congregador de Carroña", self.view.settings.thumbnail_note)
        self.assertEqual(self.view.rows[0].thumbnail, cover)
        self.presenter.on_upload()
        long_item = self.jobs.plans[0][0]
        self.assertEqual((long_item.kind, long_item.thumbnail), (UploadKind.LONG, cover))
        self.assertTrue(all(i.thumbnail is None for i in self.jobs.plans[0][1:]))
        self.assertIn("Con miniatura: vídeo completo, Shorts", self.view.questions[-1])

    def test_a_new_boss_name_makes_it_again_and_it_can_be_left_out(self):
        self.chapters = VideoChapters(2000, CHAPTERS[:1])           # sin el capítulo del jefe
        self.presenter.refresh()
        self.assertEqual(self.covers.made[-1][0], ThumbnailPlan(727))
        self.presenter.on_set_thumbnail_toggled(False)
        self.presenter.on_upload()
        self.assertIsNone(self.jobs.plans[0][0].thumbnail)

    def test_failure_is_explained(self):
        self.covers.fail = True
        self.chapters = VideoChapters(2000, ())
        self.presenter.refresh()
        self.assertIsNone(self.view.settings.thumbnail)
        self.assertEqual(self.view.settings.thumbnail_note, "No se pudo hacer la miniatura: ffmpeg no pudo")


class CoverUploadTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.long = self.dir / "largo.mkv"
        self.long.write_bytes(b"x" * 10)
        self.cover = self.dir / "miniatura.jpg"
        self.cover.write_bytes(b"jpg")
        self.item = UploadItem(self.long, UploadKind.LONG, "LOTF #1", "caps", SCHEDULE.at(date(2026, 12, 22)),
                               thumbnail=self.cover)

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, uploader):
        out = io.StringIO()
        code = upload_all([self.item], self.long, uploader, JsonUploadRegistry(self.dir / "r.json"), out)
        return code, out.getvalue()

    def test_puts_the_thumbnail_after_uploading(self):
        uploader = _FakeUploader()
        code, log = self._run(uploader)
        self.assertEqual((code, uploader.thumbnails), (0, [("id1", "miniatura.jpg")]))
        self.assertIn("Miniatura puesta", log)

    def test_a_refused_thumbnail_does_not_fail_the_upload(self):
        uploader = _FakeUploader({"miniatura": PublishError("canal sin verificar")})
        code, log = self._run(uploader)
        self.assertEqual(code, 0)
        self.assertIn("Miniatura no puesta: canal sin verificar", log)

    def test_plan_and_draft_keep_it(self):
        save_plan(self.dir / "plan.json", [self.item], self.long)
        items = load_plan(self.dir / "plan.json").items
        self.assertEqual(items[0].thumbnail, self.cover)
        store = JsonPublishDraftStore(self.dir / "borradores")
        store.save(self.long, PublishDraft(set_thumbnail=False))
        self.assertFalse(store.load(self.long).set_thumbnail)


if __name__ == "__main__":
    unittest.main()


class MissionTitleAndSharpnessTest(unittest.TestCase):
    def test_short_titles_carry_the_mission(self):
        from shorts_app.domain.chapters import Chapter, ChapterKind
        from shorts_app.domain.publishing import propose_short_titles
        chapters = [Chapter(0, "🗺️", "Explorando"), Chapter(62, "🎬", "Plaster Blaster", ChapterKind.CINEMATIC),
                    Chapter(508, "🎬", "Cinemática", ChapterKind.CINEMATIC)]
        shorts = [ShortCandidate(Path("a.mp4"), "accion", 10, 40), ShortCandidate(Path("b.mp4"), "accion", 242, 272),
                  ShortCandidate(Path("c.mp4"), "accion", 600, 630)]
        self.assertEqual(propose_short_titles("GTA 3 #9", shorts, chapters),
                         {"a.mp4": "GTA 3 #9 1", "b.mp4": "Plaster Blaster · GTA 3 #9", "c.mp4": "GTA 3 #9 3"})
        twice = shorts + [ShortCandidate(Path("d.mp4"), "accion", 300, 330)]
        titles = propose_short_titles("GTA 3 #9", twice, chapters)
        self.assertEqual((titles["b.mp4"], titles["d.mp4"]),
                         ("Plaster Blaster (1) · GTA 3 #9", "Plaster Blaster (2) · GTA 3 #9"))

    def test_a_stray_word_is_not_a_mission(self):
        """NTE (20 dic): «Grandiosa (1) · Neverness To Everness», «TAYGEDO | …», «UITOP | …»."""
        from shorts_app.domain.chapters import Chapter, ChapterKind
        from shorts_app.domain.publishing import mission_name
        for title in ("Grandiosa", "TAYGEDO", "UITOP", "Hotori (Chuppa)"):
            self.assertEqual(mission_name([Chapter(100, "🎬", title, ChapterKind.CINEMATIC)], 200), "")
        self.assertEqual(mission_name([Chapter(100, "🎬", "Grand Theft Aero", ChapterKind.CINEMATIC)], 200),
                         "Grand Theft Aero")

    def test_a_one_word_mission_counts_if_it_was_read_on_its_sign(self):
        """GTA 3 #10 (25 dic): los Shorts de «Decoy» salieron «GTA III #10 5», «… 6»…"""
        from shorts_app.domain.chapters import Chapter, ChapterKind
        from shorts_app.domain.publishing import propose_short_titles
        chapters = [Chapter(0, "🎬", "Decoy", ChapterKind.CINEMATIC)]
        shorts = [ShortCandidate(Path("a.mp4"), "accion", 10, 40), ShortCandidate(Path("b.mp4"), "accion", 60, 90)]
        self.assertEqual(propose_short_titles("GTA III #10", shorts, chapters, missions=["Decoy"]),
                         {"a.mp4": "Decoy (1) · GTA III #10", "b.mp4": "Decoy (2) · GTA III #10"})
        self.assertEqual(propose_short_titles("GTA III #10", shorts, chapters)["a.mp4"], "GTA III #10 1")

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "sin PySide6")
    def test_a_moved_frame_is_less_sharp(self):
        from PySide6.QtGui import QImage
        from shorts_app.services.long_thumbnail_maker import sharpness
        sharp, soft = QImage(40, 40, QImage.Format.Format_Grayscale8), QImage(40, 40, QImage.Format.Format_Grayscale8)
        for y in range(40):
            for x in range(40):
                sharp.setPixel(x, y, 0xFFFFFF if (x // 2 + y // 2) % 2 else 0)
                soft.setPixel(x, y, 0x808080 + (x % 2))
        self.assertGreater(sharpness(sharp), sharpness(soft))
        self.assertEqual(sharpness(QImage()), 0.0)


class RepeatedMomentTest(unittest.TestCase):
    """gta3 9 (19 dic): un pin en el backflip, que ya tenía su Short."""

    def test_pin_on_an_existing_short_is_flagged(self):
        from shorts_app.domain.plan_overview import PlanContext, plan_overview
        from shorts_app.domain.publishing import repeated_moments
        shorts = [ShortCandidate(Path("accion03.mp4"), "accion", 1597, 1624),
                  ShortCandidate(Path("pin02.mp4"), "pin", 1592, 1625),
                  ShortCandidate(Path("pin01.mp4"), "pin", 1027, 1066)]
        self.assertEqual(repeated_moments(shorts), [("accion03.mp4", "pin02.mp4")])
        self.assertEqual(repeated_moments(shorts[::2]), [])
        plan = plan_overview([UploadItem(Path("a.mp4"), UploadKind.SHORT, "t")], SCHEDULE,
                             PlanContext(repeated=(("accion03.mp4", "pin02.mp4"),)))
        self.assertTrue(any("mismo momento" in line for line in plan.warnings))
