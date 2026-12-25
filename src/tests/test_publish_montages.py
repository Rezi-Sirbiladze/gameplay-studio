"""Los montajes se programan con los Shorts (Rezi, 13 dic: «sí»): repartidos entre sus días."""
from __future__ import annotations

import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

from shorts_app.domain.chapters import VideoChapters
from shorts_app.domain.montage import (CHAPTERS_HEADER, MontagePiece, chapters_from_description, montage_description,
                                       montage_kind_of)
from shorts_app.domain.publishing import (LONG_LINK_PLACEHOLDER, MontageCandidate, PublishDraft, UploadItem,
                                          UploadKind, build_plan, montage_days, montage_title)
from shorts_app.presenters import PublishPresenter
from shorts_app.presenters.publish_presenter import STALE_MONTAGE
from shorts_app.services.montage_reader import read_montages
from shorts_app.services.upload_registry import JsonUploadRegistry
from shorts_app.uploader import upload_all
from tests.test_publishing import (CHAPTERS, NOW, SCHEDULE, _FakeAccount, _FakeJobs, _FakeRunner, _FakeShell,
                                   _FakeThumbnails, _FakeUploader, _FakeView, _MemoryDrafts, _MemoryRegistry,
                                   _short, _SyncTasks)


def _day(moment):
    return moment.date()            # la hora es la de Madrid (20:00): mismo día


class MontagePlanTest(unittest.TestCase):
    def setUp(self):
        self.long = Path("nte 1.mkv")
        self.shorts = [_short(f"s{n}.mp4", start=n * 100) for n in range(10)]
        self.montages = [MontageCandidate(Path("S_1_montaje_historia.mp4"), "historia", "00:00 Mint\n02:00 Rey"),
                         MontageCandidate(Path("S_1_montaje_peleas.mp4"), "peleas")]

    def _plan(self, draft=PublishDraft(long_title="NTE #1"), uploaded=()):
        return build_plan(draft, self.long, "00:00 Inicio", self.shorts, CHAPTERS, date(2026, 12, 22), SCHEDULE,
                          uploaded=uploaded, montages=self.montages)

    def test_spread_between_the_shorts_with_title_chapters_and_link(self):
        items = self._plan()
        montages = [i for i in items if i.kind == UploadKind.MONTAGE]
        self.assertEqual([i.title for i in montages], ["La historia · NTE #1", "Peleas · NTE #1"])
        self.assertEqual([_day(i.publish_at) for i in montages], [date(2026, 12, 25), date(2026, 12, 28)])
        self.assertEqual(montages[0].description, f"00:00 Mint\n02:00 Rey\n\nVídeo completo: {LONG_LINK_PLACEHOLDER}")
        self.assertEqual(montages[1].description, f"Vídeo completo: {LONG_LINK_PLACEHOLDER}")
        self.assertEqual(items[-1].kind, UploadKind.MONTAGE)       # después del largo y los Shorts

    def test_can_be_left_out_renamed_and_never_twice(self):
        draft = PublishDraft(long_title="NTE #1").with_choice("S_1_montaje_peleas.mp4", include=False)
        draft = draft.with_choice("S_1_montaje_historia.mp4", title="Los 4 jefes")
        montages = [i for i in self._plan(draft) if i.kind == UploadKind.MONTAGE]
        self.assertEqual([i.title for i in montages], ["Los 4 jefes"])
        uploaded = {Path("S_1_montaje_historia.mp4")}
        self.assertEqual([i.title for i in self._plan(uploaded=uploaded) if i.kind == UploadKind.MONTAGE],
                         ["Peleas · NTE #1"])

    def test_days_never_repeat(self):
        start = date(2026, 12, 22)
        self.assertEqual([(d - start).days for d in montage_days(start, 10, 3)], [2, 5, 7])
        self.assertEqual([(d - start).days for d in montage_days(start, 2, 3)], [1, 2, 3])   # nunca el día del capítulo
        self.assertEqual([(d - start).days for d in montage_days(start, 0, 2)], [1, 2])   # sin Shorts: tampoco con el capítulo
        self.assertEqual(montage_days(start, 5, 0), [])
        self.assertEqual([(d - start).days for d in montage_days(start, 1, 1)], [1])   # NTE 20 dic: salía a la vez
        self.assertEqual(montage_title("", "historia"), "La historia")


class MontageFilesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_reads_this_video_montages_with_their_chapters(self):
        pieces = [MontagePiece(0, 60, "jefe", title="Mint"), MontagePiece(100, 160, "jefe", title="Rey"),
                  MontagePiece(200, 260, "jefe", title="Sakiri")]
        text = montage_description(pieces)
        for name in ("S_1_montaje_peleas.mp4", "S_1_montaje_historia.mp4", "S_11_montaje_historia.mp4", "S_1_montaje_jefes.mp4",
                     "S_1_montaje_historia.parcial.mp4", "S_1_jefe01_00h01m00s.mp4"):
            (self.dir / name).write_bytes(b"x")
        (self.dir / "S_1_montaje_historia.txt").write_text(text, encoding="utf-8")
        found = read_montages(self.dir, Path("nte 1.mkv"))
        self.assertEqual([(m.file.name, m.kind) for m in found],
                         [("S_1_montaje_peleas.mp4", "peleas"), ("S_1_montaje_historia.mp4", "historia")])
        self.assertEqual(found[1].chapters, "00:00 Mint\n01:00 Rey\n02:00 Sakiri")
        self.assertEqual(found[0].chapters, "")

    def test_a_montage_older_than_the_shorts_is_stale(self):
        """Rezi (16 dic) vio cámara lenta: era un montaje de otra versión que seguía en la salida."""
        import os
        old, new = self.dir / "S_1_montaje_peleas.mp4", self.dir / "S_1_montaje_resumen.mp4"
        report = self.dir / "informe_shorts.csv"
        for file, moment in ((old, 1000), (report, 2000), (new, 3000)):
            file.write_bytes(b"x")
            os.utime(file, (moment, moment))
        found = {m.kind: m.stale for m in read_montages(self.dir, Path("nte 1.mkv"))}
        self.assertEqual(found, {"peleas": True, "resumen": False})
        report.unlink()                              # sin informe no se sabe: se sube
        self.assertFalse(any(m.stale for m in read_montages(self.dir, Path("nte 1.mkv"))))

    def test_parsing_helpers(self):
        self.assertEqual(montage_kind_of("SHORT_1_montaje_historia.mp4"), "historia")
        self.assertEqual(montage_kind_of("SHORT_1_montaje_otra.mp4"), "")
        self.assertEqual(chapters_from_description("nada"), "")
        self.assertEqual(chapters_from_description(f"{CHAPTERS_HEADER}\n00:00 A\n\nresto"), "00:00 A")

    def test_uploader_puts_the_long_link_in_montages(self):
        long = self.dir / "largo.mkv"
        montage = self.dir / "S_1_montaje_historia.mp4"
        for file in (long, montage):
            file.write_bytes(b"x")
        items = [UploadItem(long, UploadKind.LONG, "NTE #1", "", SCHEDULE.at(date(2026, 12, 22))),
                 UploadItem(montage, UploadKind.MONTAGE, "La historia · NTE #1",
                            f"Vídeo completo: {LONG_LINK_PLACEHOLDER}", SCHEDULE.at(date(2026, 12, 25)))]
        uploader = _FakeUploader()
        upload_all(items, long, uploader, JsonUploadRegistry(self.dir / "r.json"), io.StringIO())
        self.assertEqual(uploader.uploaded[1].description, "Vídeo completo: https://youtu.be/id1")


class PublishMontagesTest(unittest.TestCase):
    def setUp(self):
        self.view, self.jobs = _FakeView(), _FakeJobs()
        self.montages = [MontageCandidate(Path("S_1_montaje_historia.mp4"), "historia")]
        self.presenter = PublishPresenter(
            self.view, _FakeAccount(), _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(), self.jobs,
            shorts_reader=lambda output, video: [_short("s1.mp4", start=100), _short("s2.mp4", "jefe", 700)],
            chapters=lambda: VideoChapters(2000, CHAPTERS), schedule=SCHEDULE, clock=lambda: NOW,
            shell=_FakeShell(), thumbnails=_FakeThumbnails(),
            montages_reader=lambda output, video: list(self.montages))
        self.presenter.start()
        self.presenter.on_context_changed(Path("nte 1.mkv"), Path("salida"))
        self.presenter.on_long_title_changed("NTE #1")

    def test_listed_editable_and_in_the_summary(self):
        row = self.view.rows[-1]
        self.assertEqual((row.key, row.kind, row.title), ("S_1_montaje_historia.mp4", "Montaje",
                                                         "La historia · NTE #1"))
        self.assertEqual(row.thumbnail, Path("S_1_montaje_historia.jpg"))
        self.presenter.on_title_edited("S_1_montaje_historia.mp4", "Los jefes de NTE")
        self.assertEqual(self.view.rows[-1].title, "Los jefes de NTE")
        self.presenter.on_upload()
        self.assertIn("La historia: mié 23 dic, 20:00", self.view.questions[-1])
        self.assertEqual(self.jobs.plans[0][-1].title, "Los jefes de NTE")
        self.presenter.on_include_toggled("S_1_montaje_historia.mp4", False)
        self.assertEqual(self.view.rows[-1].when, "No se sube")

    def test_a_stale_montage_is_not_uploaded_and_the_plan_says_why(self):
        self.montages = [MontageCandidate(Path("S_1_montaje_peleas.mp4"), "peleas", stale=True)]
        self.presenter.refresh()
        self.assertEqual(self.view.rows[-1].when, STALE_MONTAGE)
        self.presenter.on_upload()
        self.assertFalse(any(i.kind == UploadKind.MONTAGE for i in self.jobs.plans[0]))
        self.assertTrue(any("No se sube «Peleas»" in line for line in self.view.questions[-1].splitlines()))


if __name__ == "__main__":
    unittest.main()


class SummaryNumberTest(unittest.TestCase):
    def test_a_first_chapter_without_number_says_one(self):
        """Rezi (20 dic): «al resumen en el título ¿no le falta #1?» (su miniatura dice RESUMEN #1)."""
        from shorts_app.domain.publishing import chapter_number, montage_title
        self.assertEqual(montage_title("Neverness To Everness", "resumen"), "Resumen · Neverness To Everness #1")
        self.assertEqual(montage_title("NTE #2", "resumen"), "Resumen · NTE #2")
        self.assertIsNone(chapter_number("Resumen · Neverness To Everness #1"))   # no es un capítulo


class TitleBaseTest(unittest.TestCase):
    def test_titles_come_from_the_video_on_youtube(self):
        """GTA 3 (20 dic): «Resumen | gta3 9» (el archivo) en vez de «Resumen · GTA III #9»."""
        from shorts_app.domain.publishing import LongSource, PublishDraft, montage_title, title_base
        from shorts_app.domain.publishing import ExistingVideo
        draft = PublishDraft(long_title="gta3 9", long_source=LongSource.YOUTUBE)
        existing = ExistingVideo("0Yo_eUW4Co0", "Grand Theft Aero · GTA III #9", None)
        self.assertEqual(montage_title(title_base(draft, existing), "resumen"), "Resumen · GTA III #9")
        self.assertEqual(title_base(PublishDraft(long_title="NTE #2")), "NTE #2")

    def test_an_episode_without_name_leaves_no_loose_separator(self):
        """GTA 3 #10 (25 dic): « · GTA III #10» se subió como «Resumen · · GTA III #10»."""
        from shorts_app.domain.publishing import LongSource, PublishDraft, title_base, without_loose_separators
        from shorts_app.domain.publishing import ExistingVideo
        for title in (" · GTA III #10", "· GTA III #10", "| GTA III #10", "Señuelo · GTA III #10", "GTA III #10 · "):
            self.assertEqual(title_base(PublishDraft(long_title=title)), "GTA III #10")
            draft = PublishDraft(long_source=LongSource.YOUTUBE)
            self.assertEqual(title_base(draft, ExistingVideo("mqk8m36X6Ts", title, None)), "GTA III #10")
        self.assertEqual(title_base(PublishDraft(long_title=" · ")), "")
        self.assertEqual(without_loose_separators("Señuelo · GTA III #10"), "Señuelo · GTA III #10")
