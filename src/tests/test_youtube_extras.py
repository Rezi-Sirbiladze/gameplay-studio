"""Lo que faltaba en lo subido (Rezi, 16 dic, revisando YouTube Studio): estrenos, miniaturas de
Shorts y montajes, lista de reproducción, «sin promoción de pago», «sin IA» y etiquetas."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from shorts_app.domain.chapters import VideoChapters
from shorts_app.domain.publishing import (MONTAGE_FRAME_SECOND, ExistingVideo, LongSource, MontageCandidate,
                                          PlaylistTarget, PublishDraft, ShortCandidate, UploadItem, UploadKind,
                                          build_plan, chapter_number, parse_tags, plan_problems,
                                          previous_chapter, summary_caption, video_tags)
from shorts_app.presenters import PublishPresenter
from shorts_app.services.contracts import FrameMaker, PublishError, SummaryThumbnailMaker
from shorts_app.services.upload_registry import JsonUploadRegistry
from shorts_app.uploader import PROCESSING_WAIT_S, Extras, upload_all
from tests.test_app import MemoryPrefs
from tests.test_publishing import (CHAPTERS, NOW, SCHEDULE, _FakeAccount, _FakeJobs, _FakeRunner, _FakeShell,
                                   _FakeThumbnails, _FakeUploader, _FakeView, _MemoryDrafts, _MemoryRegistry,
                                   _SyncTasks, _short)


class SeriesTest(unittest.TestCase):
    def test_previous_chapter_of_the_same_series(self):
        videos = [("a", "NTE #1"), ("b", "Taygedo · NTE #1"), ("c", "NTE #1-3"), ("d", "nte  #2"),
                  ("e", "NTE #4"), ("f", "LOTF #3"), ("g", "Resumen · NTE #1")]
        self.assertEqual(previous_chapter("NTE #3", videos), "d")
        self.assertEqual(previous_chapter("NTE #2", videos), "a")
        self.assertEqual(previous_chapter("NTE #1", videos), "")
        self.assertEqual(previous_chapter("Directo", videos), "")
        self.assertIsNone(chapter_number("42"))

    def test_real_style_titles(self):
        """Títulos con el formato de un canal real: «episodio · juego #N»; el primero de NTE sin número."""
        videos = [("a1", "Primera incursión en la superficie · ARC Raiders #1"),
                  ("a2", "Saqueo entre las ruinas · ARC Raiders #2"),
                  ("w10", "Pistas en los callejones · The Witcher #10"),
                  ("n1", "Primer vistazo a Hethereau · Neverness To Everness"),
                  ("r1", "Resumen · Neverness To Everness")]
        self.assertEqual(previous_chapter("Extracción al límite · ARC Raiders #3", videos), "a2")
        self.assertEqual(previous_chapter("Otra cosa · Neverness To Everness #2", videos), "n1")
        self.assertEqual(previous_chapter("Lo que sea · The Witcher #11", videos), "w10")
        self.assertIsNone(chapter_number("Resumen · NTE #2"))
        self.assertEqual(summary_caption("Extracción al límite · ARC Raiders #3"), "RESUMEN #3")
        self.assertEqual(summary_caption("Primer vistazo a Hethereau · Neverness To Everness"), "RESUMEN #1")


class TagsTest(unittest.TestCase):
    def test_parse_and_join_without_repeats(self):
        self.assertEqual(parse_tags(" nte, Neverness to Everness ,,gameplay\n"),
                         ("nte", "Neverness to Everness", "gameplay"))
        self.assertEqual(video_tags(["Taygedo", "x", "NTE"], ["nte", "a<b>c"], ["Taygedo"]),
                         ("Taygedo", "NTE", "abc"))

    def test_stays_inside_the_youtube_limit(self):
        tags = video_tags([f"etiqueta larga {i:03d}" for i in range(60)])
        used = sum(len(t) + 2 + 1 for t in tags) - 1          # con espacios: van entre comillas
        self.assertLessEqual(used, 500)
        self.assertGreater(len(tags), 20)
        self.assertEqual(video_tags(["y" * 101]), ())
        self.assertIn("etiquetas", " ".join(plan_problems(
            [UploadItem(Path("a.mp4"), UploadKind.SHORT, "t", tags=("z" * 99,) * 6)], NOW)))


class PlanExtrasTest(unittest.TestCase):
    def test_shorts_get_names_and_series_tags_and_a_frame(self):
        draft = PublishDraft(long_title="NTE #1", long_source=LongSource.YOUTUBE, existing_long_id="Ab3dEf6hIj9",
                             tags="nte, gameplay")
        existing = ExistingVideo("Ab3dEf6hIj9", "NTE #1", SCHEDULE.at(date(2026, 12, 24)), ("Neverness to Everness",))
        shorts = [ShortCandidate(Path("jefe.mp4"), "jefe", 640, 670), ShortCandidate(Path("d.mp4"), "dialogo", 50, 80)]
        montage = MontageCandidate(Path("resumen.mp4"), "resumen")
        items = build_plan(draft, Path("nte 1.mkv"), "", shorts, CHAPTERS, date(2026, 12, 22), SCHEDULE,
                           existing_long=existing, speakers={"d.mp4": ["Mint"]}, montages=[montage])
        by_name = {i.file.name: i for i in items}
        self.assertEqual(by_name["jefe.mp4"].tags, ("Congregador de Carroña", "nte", "gameplay",
                                                    "Neverness to Everness"))
        self.assertEqual(by_name["d.mp4"].tags[0], "Mint")
        self.assertEqual(by_name["jefe.mp4"].thumbnail_at, 15)
        self.assertEqual(by_name["resumen.mp4"].thumbnail_at, MONTAGE_FRAME_SECOND)
        self.assertEqual(by_name["resumen.mp4"].tags, ("nte", "gameplay", "Neverness to Everness"))
        # el estreno manda: ningún Short antes del 24
        self.assertTrue(all(i.publish_at >= SCHEDULE.at(date(2026, 12, 24)) for i in items))


class _Frames(FrameMaker):
    def frame(self, video, second, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"jpg")
        return destination


class UploaderExtrasTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.registry = JsonUploadRegistry(self.dir / "registro.json")
        self.items = []
        for name in ("s1.mp4", "s2.mp4"):
            (self.dir / name).write_bytes(b"v")
            self.items.append(UploadItem(self.dir / name, UploadKind.SHORT, name, "", SCHEDULE.at(date(2026, 12, 25)),
                                         thumbnail_at=10.0))
        self.slept = []
        self.now = [0.0]

    def _run(self, uploader, target=PlaylistTarget(long_id="Ab3dEf6hIj9")):
        def sleep(seconds):
            self.slept.append(seconds)
            self.now[0] += seconds
        extras = Extras(target, _Frames(), self.dir / "miniaturas", sleep, lambda: self.now[0])
        out = io.StringIO()
        code = upload_all(self.items, None, uploader, self.registry, out, extras)
        return code, out.getvalue()

    def test_adds_each_new_video_to_the_playlist_of_the_full_video(self):
        uploader = _FakeUploader()
        uploader.playlists = ["PL1"]
        code, log = self._run(uploader)
        self.assertEqual(code, 0)
        self.assertEqual(uploader.target, PlaylistTarget(long_id="Ab3dEf6hIj9"))
        self.assertEqual(uploader.added, [("PL1", "id1"), ("PL1", "id2")])

    def test_playlist_problems_never_stop_the_upload(self):
        uploader = _FakeUploader({"añadir": PublishError("permiso antiguo")})
        uploader.playlists = ["PL1"]
        code, log = self._run(uploader)
        self.assertEqual((code, len(uploader.uploaded)), (0, 2))
        self.assertEqual(log.count("permiso antiguo"), 1)          # se avisa una vez
        missing = _FakeUploader({"lista": PublishError("No hay ninguna lista llamada «X»")})
        self.registry = JsonUploadRegistry(self.dir / "otro.json")
        code, log = self._run(missing, PlaylistTarget("X"))
        self.assertEqual(code, 0)
        self.assertIn("Sin lista de reproducción: No hay ninguna lista", log)

    def test_frame_thumbnails_wait_until_youtube_processed_them(self):
        uploader = _FakeUploader()
        uploader.processing = {"id1": [False, True], "id2": [None]}
        code, log = self._run(uploader)
        self.assertEqual(uploader.thumbnails, [("id1", "s1.jpg")])
        self.assertEqual(self.slept, [20])
        self.assertEqual(uploader.processing_calls, 2)      # una consulta por vuelta, no una por vídeo
        self.assertIn("Miniatura puesta: «s1.mp4»", log)
        self.assertIn("«s2.mp4» no puesta: YouTube no lo procesó", log)
        self.assertEqual(list((self.dir / "miniaturas").glob("*.jpg")), [])    # los fotogramas no se quedan

    def test_gives_up_waiting_and_says_so(self):
        uploader = _FakeUploader()
        uploader.processing = {"id1": [False] * 1000, "id2": [True]}
        code, log = self._run(uploader)
        self.assertEqual(uploader.thumbnails, [("id2", "s2.jpg")])
        self.assertLessEqual(sum(self.slept), PROCESSING_WAIT_S)
        self.assertIn("Sin miniatura (YouTube aún los procesa): «s1.mp4»", log)

    def test_an_unverified_channel_is_told_once(self):
        uploader = _FakeUploader({"miniatura": PublishError("canal sin verificar")})
        code, log = self._run(uploader)
        self.assertEqual(code, 0)
        self.assertEqual(log.count("canal sin verificar"), 1)


class PresenterExtrasTest(unittest.TestCase):
    def setUp(self):
        self.prefs = MemoryPrefs()
        self.view, self.jobs, self.account = _FakeView(), _FakeJobs(), _FakeAccount()
        self.presenter = PublishPresenter(
            self.view, self.account, _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(), self.jobs,
            shorts_reader=lambda output, video: [_short("s1.mp4", start=100)], chapters=lambda: VideoChapters(2000, CHAPTERS),
            schedule=SCHEDULE, clock=lambda: NOW, shell=_FakeShell(), thumbnails=_FakeThumbnails(),
            preferences=self.prefs)
        self.presenter.start()

    def test_the_next_chapter_takes_list_and_tags_from_the_previous_one(self):
        """Rezi (16 dic): el capítulo 1 lo sube él con lista y etiquetas; los siguientes las heredan."""
        self.account.previous = ExistingVideo("cap1xxxxxxx", "NTE #1", SCHEDULE.at(date(2026, 12, 10)),
                                              ("Neverness to Everness", "nte"))
        self.presenter.on_context_changed(Path("nte 2.mkv"), Path("salida"))
        self.presenter.on_long_title_changed("NTE #2")
        self.assertEqual(self.account.asked_previous[-1], "NTE #2")
        self.assertIn("«NTE #1», el capítulo anterior", self.view.settings.series_note)
        self.presenter.on_tags_changed("gameplay")
        self.assertIsNone(self.presenter.upload_without_asking())
        items = self.jobs.plans[-1]
        self.assertEqual(items[0].tags, ("gameplay", "Neverness to Everness", "nte"))    # el capítulo 2
        self.assertEqual(self.jobs.playlist, PlaylistTarget("", "", "cap1xxxxxxx"))

    def test_says_what_is_still_being_prepared(self):
        self.presenter.on_context_changed(Path("nte 2.mkv"), Path("salida"))
        self.assertEqual(self.presenter.preparing(), "")
        self.presenter._previous_busy = True                 # la búsqueda en el canal no ha vuelto
        self.assertIn("el capítulo anterior", self.presenter.preparing())
        self.presenter.on_long_title_changed("Primer vistazo · NTE")     # capítulo 1: ya no se espera
        self.assertEqual(self.presenter.preparing(), "")

    def test_upload_all_never_starts_while_something_is_being_prepared(self):
        self.presenter.on_context_changed(Path("nte 2.mkv"), Path("salida"))
        self.presenter._reading_names = True              # releer la salida lanzó el OCR de un Short nuevo
        self.assertIn("Un momento", self.presenter.upload_without_asking())
        self.assertEqual(self.jobs.plans, [])

    def test_without_a_previous_chapter_it_says_so(self):
        self.presenter.on_context_changed(Path("nte 2.mkv"), Path("salida"))
        self.presenter.on_long_title_changed("NTE #2")
        self.assertIn("No hay un capítulo anterior", self.view.settings.series_note)
        self.presenter.on_long_title_changed("Primer vistazo · NTE")       # capítulo 1: no se busca
        self.assertEqual(self.view.settings.series_note, "")

    def test_the_upload_knows_the_full_video_for_its_playlist(self):
        self.presenter.on_context_changed(Path("nte 1.mkv"), Path("salida"))
        self.presenter.on_long_title_changed("NTE #1")
        self.presenter.on_long_source_changed(LongSource.YOUTUBE.value)
        self.presenter.on_existing_link_changed("https://youtu.be/Ab3dEf6hIj9")
        self.assertIsNone(self.presenter.upload_without_asking())
        self.assertEqual(self.jobs.playlist, PlaylistTarget("", "Ab3dEf6hIj9", ""))


class _Covers(SummaryThumbnailMaker):
    def __init__(self): self.made = []

    def make(self, base, caption, destination):
        self.made.append((base.name, caption, destination.name))
        return destination


class SummaryCoverTest(unittest.TestCase):
    """Rezi (16 dic): la miniatura del resumen = la de la serie con «RESUMEN #N»."""

    def setUp(self):
        self.view, self.jobs, self.account, self.covers = _FakeView(), _FakeJobs(), _FakeAccount(), _Covers()
        self.montages = [MontageCandidate(Path("S_2_montaje_resumen.mp4"), "resumen"),
                         MontageCandidate(Path("S_2_montaje_peleas.mp4"), "peleas")]
        self.presenter = PublishPresenter(
            self.view, self.account, _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(), self.jobs,
            shorts_reader=lambda output, video: [_short("s1.mp4", start=100)],
            chapters=lambda: VideoChapters(2000, CHAPTERS), schedule=SCHEDULE, clock=lambda: NOW,
            shell=_FakeShell(), thumbnails=_FakeThumbnails(),
            montages_reader=lambda output, video: list(self.montages), summary_covers=self.covers)
        self.presenter.start()

    def test_made_from_the_previous_chapter_and_sent_with_the_summary(self):
        self.account.previous = ExistingVideo("cap1xxxxxxx", "Primer vistazo · NTE", None, ())
        self.presenter.on_context_changed(Path("nte 2.mkv"), Path("salida"))
        self.presenter.on_long_title_changed("Otra cosa · NTE #2")
        self.assertEqual(self.covers.made[-1], ("serie_cap1xxxxxxx.jpg", "RESUMEN #2", "miniatura_resumen_nte 2.jpg"))
        self.assertIn("con «RESUMEN #2»", self.view.settings.series_note)
        rows = {r.key: r for r in self.view.rows}
        self.assertEqual(rows["S_2_montaje_resumen.mp4"].thumbnail, Path("salida/miniatura_resumen_nte 2.jpg"))
        self.assertNotEqual(rows["S_2_montaje_peleas.mp4"].thumbnail, Path("salida/miniatura_resumen_nte 2.jpg"))
        self.assertIsNone(self.presenter.upload_without_asking())
        by_name = {i.file.name: i for i in self.jobs.plans[-1]}
        self.assertEqual(by_name["S_2_montaje_resumen.mp4"].thumbnail, Path("salida/miniatura_resumen_nte 2.jpg"))
        self.assertIsNone(by_name["S_2_montaje_peleas.mp4"].thumbnail)

    def test_prefers_the_full_video_already_on_youtube(self):
        self.account.previous = ExistingVideo("cap1xxxxxxx", "NTE #1", None, ())
        self.presenter.on_context_changed(Path("nte 13.mkv"), Path("salida"))
        self.presenter.on_long_title_changed("LOTF #13")
        self.presenter.on_long_source_changed(LongSource.YOUTUBE.value)
        self.presenter.on_existing_link_changed("https://youtu.be/Ab3dEf6hIj9")
        self.assertEqual(self.covers.made[-1][:2], ("serie_Ab3dEf6hIj9.jpg", "RESUMEN #13"))

    def test_nothing_without_a_summary_or_a_series_image(self):
        self.montages = [MontageCandidate(Path("S_2_montaje_peleas.mp4"), "peleas")]
        self.account.previous = ExistingVideo("cap1xxxxxxx", "NTE #1", None, ())
        self.presenter.on_context_changed(Path("nte 2.mkv"), Path("salida"))
        self.presenter.on_long_title_changed("NTE #2")
        self.assertEqual(self.covers.made, [])


@unittest.skipUnless(__import__("importlib").util.find_spec("PySide6"), "sin PySide6")
class QtSummaryThumbnailTest(unittest.TestCase):
    def test_draws_the_caption_on_the_series_image(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QApplication      # no QGuiApplication: rompería los tests de widgets de detrás
        from shorts_app.services.summary_thumbnail_maker import QtSummaryThumbnailMaker
        app = QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp())
        base = QImage(1280, 720, QImage.Format.Format_RGB32)
        base.fill(QColor("#3060c0"))
        base.save(str(tmp / "serie.jpg"))
        out = QtSummaryThumbnailMaker().make(tmp / "serie.jpg", "RESUMEN #2", tmp / "r.jpg")
        image = QImage(str(out))
        self.assertEqual((image.width(), image.height()), (1280, 720))
        self.assertNotEqual(image.pixelColor(640, 360), image.pixelColor(150, 650))   # hay rótulo abajo
        self.assertFalse((tmp / "r.parcial.jpg").exists())
        del app


class YouTubeApiExtrasTest(unittest.TestCase):
    def setUp(self):
        try:
            from shorts_app.services.youtube import api, auth
        except ImportError:
            self.skipTest("faltan las librerías de Google (requirements-app.txt)")
        self.api, self.auth = api, auth

    def test_a_premiere_comes_out_on_its_premiere_day(self):
        premiere = {"status": {"privacyStatus": "public"}, "snippet": {"publishedAt": "2026-12-16T10:00:00Z"},
                    "liveStreamingDetails": {"scheduledStartTime": "2026-12-24T19:00:00Z"}}
        self.assertEqual(self.api.publish_moment(premiere).isoformat(), "2026-12-24T19:00:00+00:00")
        done = {**premiere, "liveStreamingDetails": {"scheduledStartTime": "2026-12-24T19:00:00Z",
                                                     "actualStartTime": "2026-12-24T19:00:05Z"}}
        self.assertEqual(self.api.publish_moment(done).isoformat(), "2026-12-16T10:00:00+00:00")
        self.assertIsNone(self.api.publish_moment({"status": {"privacyStatus": "private"}}))

    def test_upload_declares_no_ai_no_paid_promotion_and_tags(self):
        body = self.api.insert_body(UploadItem(Path("a.mp4"), UploadKind.SHORT, "t", "d",
                                               SCHEDULE.at(date(2026, 12, 25)), tags=("nte",)))
        self.assertIs(body["status"]["containsSyntheticMedia"], False)
        self.assertIs(body["status"]["selfDeclaredMadeForKids"], False)
        self.assertEqual(body["paidProductPlacementDetails"], {"hasPaidProductPlacement": False})
        self.assertEqual(body["snippet"]["tags"], ["nte"])
        self.assertNotIn("tags", self.api.insert_body(UploadItem(Path("a.mp4"), UploadKind.SHORT, "t"))["snippet"])

    def test_playlists_come_from_the_full_video_or_else_the_previous_chapter(self):
        class _Request:
            def __init__(self, result): self._result = result
            def execute(self): return self._result

        class _YouTube:
            contents = {"PL_NTE": {"cap1"}, "PL_OTRA": {"otro"}}
            def playlists(self): return self
            def playlistItems(self): return self

            def list(self, **kwargs):
                if kwargs.get("mine"):
                    return _Request({"items": [{"id": "PL_NTE", "snippet": {"title": "NTE"}},
                                               {"id": "PL_OTRA", "snippet": {"title": "Otra"}}]})
                inside = kwargs["videoId"] in self.contents[kwargs["playlistId"]]
                return _Request({"items": [{"id": "x"}] if inside else []})

        client = self.api.YouTubeApi.__new__(self.api.YouTubeApi)
        client._youtube, client._sleep = _YouTube(), lambda s: None
        self.assertEqual(client.find_playlists(PlaylistTarget("", "cap2", "cap1")), ["PL_NTE"])   # cap2 sin lista
        self.assertEqual(client.find_playlists(PlaylistTarget("", "otro", "cap1")), ["PL_OTRA"])
        self.assertEqual(client.find_playlists(PlaylistTarget(" nte ")), ["PL_NTE"])
        self.assertEqual(client.find_playlists(PlaylistTarget()), [])
        with self.assertRaises(PublishError):
            client.find_playlists(PlaylistTarget("No existe"))

    def test_a_short_titled_like_a_chapter_is_not_the_previous_chapter(self):
        class _Request:
            def __init__(self, result): self._result = result
            def execute(self): return self._result

        long_one = {"id": "cap1", "snippet": {"title": "Neverness To Everness 1", "tags": ["nte"]},
                    "status": {"privacyStatus": "public"}, "contentDetails": {"duration": "PT1H59M"}}
        short = {"id": "s2", "snippet": {"title": "Neverness To Everness 2"},     # un Short «título espacio número»
                 "status": {"privacyStatus": "public"}, "contentDetails": {"duration": "PT31S"}}

        class _YouTube:
            def search(self): return self
            def channels(self): return self
            def playlistItems(self): return self
            def videos(self): return self

            def list(self, **kwargs):
                if kwargs.get("forMine"):
                    return _Request({"items": [{"id": {"videoId": "s2"}}, {"id": {"videoId": "cap1"}}]})
                if kwargs.get("mine"):
                    return _Request({"items": []})
                items = {"cap1": long_one, "s2": short}
                return _Request({"items": [items[i] for i in kwargs["id"].split(",")]})

        client = self.api.YouTubeApi.__new__(self.api.YouTubeApi)
        client._youtube, client._sleep = _YouTube(), lambda s: None
        previous = client.previous_chapter("Neverness To Everness 3")
        self.assertEqual((previous.video_id, previous.tags), ("cap1", ("nte",)))

    def test_processing_is_asked_for_all_videos_at_once(self):
        class _YouTube:
            asked = []
            def videos(self): return self
            def list(self, **kwargs):
                _YouTube.asked.append(kwargs["id"])
                done = {"a": "succeeded", "b": "processing", "c": "failed"}
                items = [{"id": i, "processingDetails": {"processingStatus": done[i]}} for i in kwargs["id"].split(",")
                         if i in done]
                return type("R", (), {"execute": lambda self: {"items": items}})()

        client = self.api.YouTubeApi.__new__(self.api.YouTubeApi)
        client._youtube, client._sleep = _YouTube(), lambda s: None
        self.assertEqual(client.processing_states(["a", "b", "c", "borrado"]),
                         {"a": True, "b": False, "c": None, "borrado": None})
        self.assertEqual(_YouTube.asked, ["a,b,c,borrado"])

    def test_the_channel_is_read_once_for_calendar_and_previous_chapter(self):
        from shorts_app.services.youtube import account as account_module
        cap1 = {"id": "cap1", "snippet": {"title": "Saqueo · ARC Raiders #1", "publishedAt": "2026-12-10T19:00:00Z"},
                "status": {"privacyStatus": "public"}, "contentDetails": {"duration": "PT1H"}}

        class _Api:
            calls = 0
            def recent_videos(self):
                _Api.calls += 1
                return [cap1]

        now = [0.0]
        google = account_module.GoogleYouTubeAccount(Path(tempfile.mkdtemp()), clock=lambda: now[0])
        google._api = lambda: _Api()
        self.assertEqual(len(google.scheduled_videos()), 1)
        self.assertEqual(google.previous_chapter("Ruinas · ARC Raiders #2").video_id, "cap1")
        self.assertEqual(_Api.calls, 1)                       # 100 unidades de búsqueda, no 200
        google.scheduled_videos()                             # el calendario siempre se lee de nuevo
        self.assertEqual(_Api.calls, 2)
        now[0] = account_module.RECENT_TTL_S + 1
        google.previous_chapter("Ruinas · ARC Raiders #2")    # caducado: vuelve a leer
        self.assertEqual(_Api.calls, 3)

    def test_an_old_permission_without_playlists_asks_to_reconnect(self):
        token = Path(tempfile.mkdtemp()) / "permiso.json"
        token.write_text(json.dumps({"scopes": list(self.auth.SCOPES[:2])}), encoding="utf-8")
        self.assertFalse(self.auth.has_all_scopes(token))
        token.write_text(json.dumps({"scopes": list(self.auth.SCOPES)}), encoding="utf-8")
        self.assertTrue(self.auth.has_all_scopes(token))


if __name__ == "__main__":
    unittest.main()
