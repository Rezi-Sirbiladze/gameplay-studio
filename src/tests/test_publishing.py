"""Tests de la publicación en YouTube (pestaña Publicar) sin red ni Qt."""
from __future__ import annotations

import io
import tempfile
import unittest
from unittest import mock
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from shorts_app.domain import Engine, EngineJob
from shorts_app.domain.chapters import Chapter, ChapterKind, VideoChapters
from shorts_app.domain.publishing import (LONG_LINK_PLACEHOLDER, ExistingVideo, LongSource, LongTiming, PlaylistTarget, parse_video_id, PublishDraft, Schedule, ScheduledVideo,
                                          ShortCandidate, ShortChoice, UploadItem, UploadKind, UploadRecord, boss_name,
                                          build_plan, fill_long_link, first_free_day, format_day, move,
                                          ordered_shorts, plan_problems, propose_short_titles, short_boss)
from shorts_app.presenters import AccountState, PublishPresenter
from shorts_app.services.contracts import (BackgroundTasks, PublishDraftStore, PublishError, PublishStopped,
                                          ShortsRunner, SystemShell, ThumbnailProvider, UploadJobFactory, UploadRegistry, VideoUploader,
                                          YouTubeAccount)
from shorts_app.services.engine_command import ENGINE_FLAGS, ENGINE_MODULES
from shorts_app.services.preferences import JsonPublishDraftStore
from shorts_app.services.report_reader import read_short_candidates
from shorts_app.services.upload_plan import PlanFileJobFactory, load_plan, save_plan
from shorts_app.services.upload_progress import UploadProgressParser
from shorts_app.services.upload_registry import JsonUploadRegistry
from shorts_app.uploader import build_parser, upload_all

MADRID = timezone(timedelta(hours=1))      # diciembre: hora de invierno (sin depender de tzdata)
SCHEDULE = Schedule(time(20, 0), MADRID)
NOW = datetime(2026, 12, 12, 19, 0, tzinfo=timezone.utc)   # sáb 12 dic, 20:00 en Madrid


def _short(name: str, kind: str = "accion", start: int = 0, end: Optional[int] = None) -> ShortCandidate:
    return ShortCandidate(Path(name), kind, start, end if end is not None else start + 30)


CHAPTERS = (Chapter(0, "🗺️", "Explorando"), Chapter(600, "", "Congregador de Carroña", ChapterKind.BOSS, 1),
            Chapter(900, "🗺️", "Explorando"), Chapter(1200, "", "Jefe 2", ChapterKind.BOSS, 2))


# --- dominio ---------------------------------------------------------------------------------
class CalendarTest(unittest.TestCase):
    def test_continues_after_the_last_scheduled_short(self):
        scheduled = [ScheduledVideo(datetime(2026, 12, 21, 19, 0, tzinfo=timezone.utc), True),
                     ScheduledVideo(datetime(2026, 12, 25, 19, 0, tzinfo=timezone.utc), False)]   # largo: no cuenta
        self.assertEqual(first_free_day(scheduled, NOW, SCHEDULE), date(2026, 12, 22))

    def test_never_today_even_if_the_calendar_is_empty(self):
        self.assertEqual(first_free_day([], NOW, SCHEDULE), date(2026, 12, 13))
        old = [ScheduledVideo(datetime(2026, 11, 1, 19, tzinfo=timezone.utc), True)]
        self.assertEqual(first_free_day(old, NOW, SCHEDULE), date(2026, 12, 13))

    def test_day_is_read_in_the_channel_time_zone(self):
        # 23:30 UTC del 21 = 00:30 del 22 en Madrid: el último día ocupado es el 22.
        late = [ScheduledVideo(datetime(2026, 12, 21, 23, 30, tzinfo=timezone.utc), True)]
        self.assertEqual(first_free_day(late, NOW, SCHEDULE), date(2026, 12, 23))

    def test_format_day_in_spanish(self):
        self.assertEqual(format_day(SCHEDULE.at(date(2026, 12, 22)), SCHEDULE), "mar 22 dic, 20:00")
        self.assertEqual(format_day(None, SCHEDULE), "Al subirlo")


class TitlesTest(unittest.TestCase):
    def test_numbered_titles_and_named_boss(self):
        shorts = [_short("a.mp4", start=100), _short("b.mp4", "jefe", 700), _short("c.mp4", "jefe", 1250)]
        titles = propose_short_titles("LOTF #13", shorts, CHAPTERS)
        self.assertEqual(titles, {"a.mp4": "LOTF #13 1", "b.mp4": "Congregador de Carroña · LOTF #13",
                                  "c.mp4": "Jefe 2 · LOTF #13"})   # sin nombre aún: al menos se sabe cuál

    def test_boss_short_cut_by_a_chapter_change_finds_its_boss(self):
        # Empieza explorando y acaba en el combate (golpe de gracia): la mitad cae fuera.
        short = _short("x.mp4", "jefe", 560, 610)
        self.assertEqual(short_boss(CHAPTERS, short), "Congregador de Carroña")

    def test_boss_name_only_inside_a_named_fight(self):
        self.assertEqual(boss_name(CHAPTERS, 650), "Congregador de Carroña")
        self.assertEqual(boss_name(CHAPTERS, 950), "")
        self.assertEqual(boss_name(CHAPTERS, 1300), "")

    def test_order_and_move(self):
        shorts = [_short("a.mp4", start=300), _short("b.mp4", start=100), _short("c.mp4", start=200)]
        self.assertEqual([s.file.name for s in ordered_shorts(shorts, ())], ["b.mp4", "c.mp4", "a.mp4"])
        self.assertEqual([s.file.name for s in ordered_shorts(shorts, ("a.mp4",))], ["a.mp4", "b.mp4", "c.mp4"])
        self.assertEqual(move(("a", "b", "c"), "c", -1), ("a", "c", "b"))
        self.assertEqual(move(("a", "b", "c"), "a", -1), ("a", "b", "c"))


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.shorts = [_short("s1.mp4", start=100), _short("s2.mp4", "jefe", 700), _short("s3.mp4", start=1000)]
        self.draft = PublishDraft(long_title="LOTF #13", intro="Mi partida.")
        self.long = Path("nte 13.mkv")

    def _plan(self, draft=None, uploaded=()):
        return build_plan(draft or self.draft, self.long, "00:00 Inicio", self.shorts, CHAPTERS,
                          date(2026, 12, 22), SCHEDULE, uploaded)

    def test_long_same_day_as_first_short_then_one_a_day(self):
        items = self._plan()
        self.assertEqual([i.kind for i in items], [UploadKind.LONG] + [UploadKind.SHORT] * 3)
        days = [i.publish_at for i in items]
        self.assertEqual(days[0], days[1])
        self.assertEqual(days[1].date(), date(2026, 12, 22))
        self.assertEqual(days[3].date(), date(2026, 12, 24))
        self.assertTrue(all(d.time() == time(20, 0) for d in days))
        self.assertEqual(items[0].description, "Mi partida.\n\n00:00 Inicio")
        self.assertIn(LONG_LINK_PLACEHOLDER, items[1].description)

    def test_day_before_and_immediate(self):
        before = self._plan(PublishDraft(long_title="X", timing=LongTiming.DAY_BEFORE))
        self.assertEqual(before[1].publish_at.date(), date(2026, 12, 23))
        now = self._plan(PublishDraft(long_title="X", timing=LongTiming.IMMEDIATE))
        self.assertIsNone(now[0].publish_at)
        self.assertEqual(now[1].publish_at.date(), date(2026, 12, 22))

    def test_excluded_and_renamed_shorts(self):
        draft = self.draft.with_choice("s1.mp4", include=False).with_choice("s3.mp4", title="Mi título")
        items = self._plan(draft)
        self.assertEqual([i.file.name for i in items], ["nte 13.mkv", "s2.mp4", "s3.mp4"])
        self.assertEqual(items[2].title, "Mi título")
        self.assertEqual(items[2].publish_at.date(), date(2026, 12, 23))

    def test_without_long_video_no_link(self):
        items = self._plan(PublishDraft(long_title="X", long_source=LongSource.NONE))
        self.assertEqual(items[0].kind, UploadKind.SHORT)
        self.assertEqual(items[0].description, "")

    def test_long_already_on_youtube(self):
        draft = PublishDraft(long_title="LOTF #13", long_source=LongSource.YOUTUBE, existing_long_id="Ab3dEf6hIj9")
        later = ExistingVideo("Ab3dEf6hIj9", "LOTF #13", SCHEDULE.at(date(2026, 12, 24)))
        items = build_plan(draft, self.long, "", self.shorts, CHAPTERS, date(2026, 12, 22), SCHEDULE,
                           existing_long=later)
        self.assertEqual([i.kind for i in items], [UploadKind.SHORT] * 3)   # el largo no se sube
        self.assertEqual(items[0].publish_at.date(), date(2026, 12, 24))    # no antes que el largo
        self.assertEqual(items[0].description, "Vídeo completo: https://youtu.be/Ab3dEf6hIj9")
        earlier = ExistingVideo("Ab3dEf6hIj9", "LOTF #13", SCHEDULE.at(date(2026, 12, 1)))
        items = build_plan(draft, self.long, "", self.shorts, CHAPTERS, date(2026, 12, 22), SCHEDULE,
                           existing_long=earlier)
        self.assertEqual(items[0].publish_at.date(), date(2026, 12, 22))    # ya publicado: el primer día libre

    def test_video_id_from_any_link(self):
        for text in ("https://youtu.be/Ab3dEf6hIj9", "https://www.youtube.com/watch?v=Ab3dEf6hIj9&t=3",
                     "https://studio.youtube.com/video/Ab3dEf6hIj9/edit", " Ab3dEf6hIj9 "):
            self.assertEqual(parse_video_id(text), "Ab3dEf6hIj9")
        self.assertEqual(parse_video_id("hola"), "")

    def test_already_uploaded_takes_no_day(self):
        items = self._plan(uploaded={self.long, Path("s1.mp4")})
        self.assertEqual([i.file.name for i in items], ["s2.mp4", "s3.mp4"])
        self.assertEqual(items[0].publish_at.date(), date(2026, 12, 22))
        self.assertIn(LONG_LINK_PLACEHOLDER, items[0].description)   # el enlace sale del registro

    def test_problems(self):
        past = UploadItem(Path("a.mp4"), UploadKind.SHORT, "Hola <3", publish_at=NOW - timedelta(hours=1))
        long_title = UploadItem(Path("b.mp4"), UploadKind.SHORT, "x" * 101, publish_at=NOW + timedelta(days=1))
        problems = plan_problems([past, long_title, UploadItem(Path("c.mp4"), UploadKind.SHORT, " ")], NOW)
        self.assertEqual(len(problems), 4)
        self.assertEqual(plan_problems([], NOW), ["No hay nada que subir."])
        self.assertEqual(plan_problems(self._plan(), NOW), [])

    def test_fill_long_link(self):
        text = f"Vídeo completo: {LONG_LINK_PLACEHOLDER}"
        self.assertEqual(fill_long_link(text, "https://youtu.be/x"), "Vídeo completo: https://youtu.be/x")
        self.assertEqual(fill_long_link(text, ""), "")


# --- servicios -------------------------------------------------------------------------------
class _TempDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def file(self, name: str, size: int = 10) -> Path:
        path = self.dir / name
        path.write_bytes(b"x" * size)
        return path


class StorageTest(_TempDir):
    def test_plan_round_trip(self):
        items = [UploadItem(self.dir / "a.mp4", UploadKind.LONG, "LOTF #1", "desc", SCHEDULE.at(date(2026, 12, 22))),
                 UploadItem(self.dir / "b.mp4", UploadKind.SHORT, "LOTF #1-1", "", None, "jefe", 30,
                            tags=("Taygedo", "nte"), thumbnail_at=14.5)]
        save_plan(self.dir / "plan.json", items, self.dir / "a.mp4", PlaylistTarget("NTE", "Ab3dEf6hIj9"))
        plan = load_plan(self.dir / "plan.json")
        self.assertEqual(plan.items, items)
        self.assertEqual(plan.long_video, self.dir / "a.mp4")
        self.assertEqual(plan.playlist, PlaylistTarget("NTE", "Ab3dEf6hIj9"))
        (self.dir / "roto.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_plan(self.dir / "roto.json")

    def test_job_factory_points_to_the_uploader(self):
        job = PlanFileJobFactory(self.dir / "subidas", self.dir).job_for([], None)
        self.assertEqual(job.engine, Engine.UPLOAD)
        self.assertTrue((self.dir / "subidas" / "plan.json").is_file())
        args = build_parser().parse_args(job.args)
        self.assertEqual(args.datos, self.dir)
        self.assertEqual((ENGINE_MODULES[Engine.UPLOAD], ENGINE_FLAGS[Engine.UPLOAD]), ("shorts_app.uploader", "--subir"))

    def test_registry_forgets_deleted_videos(self):
        video = self.file("SHORT_1_jefe01.mp4", 10)
        registry = JsonUploadRegistry(self.dir / "subidas" / "registro.json")
        registry.record(video, UploadRecord("abc", "Jefe", SCHEDULE.at(date(2026, 12, 22))))
        self.assertEqual((registry.forget(["zzz"]), registry.forget(["abc"])), (0, 1))
        self.assertIsNone(JsonUploadRegistry(self.dir / "subidas" / "registro.json").get(video))

    def test_registry_survives_and_changes_with_the_file(self):
        video = self.file("a.mp4")
        registry = JsonUploadRegistry(self.dir / "subidas" / "registro.json")
        self.assertIsNone(registry.get(video))
        registry.record(video, UploadRecord("abc", "LOTF", SCHEDULE.at(date(2026, 12, 22))))
        again = JsonUploadRegistry(self.dir / "subidas" / "registro.json").get(video)
        self.assertEqual(again.url, "https://youtu.be/abc")
        self.assertEqual(again.publish_at, SCHEDULE.at(date(2026, 12, 22)))
        video.write_bytes(b"otro tamano")   # regenerado: es otro vídeo
        self.assertIsNone(registry.get(video))

    def test_draft_round_trip(self):
        store = JsonPublishDraftStore(self.dir / "publicar")
        video = self.file("nte 1.mkv")
        self.assertEqual(store.load(video), PublishDraft())
        draft = PublishDraft("LOTF #1", LongSource.YOUTUBE, "Ab3dEf6hIj9", "Hola", False, date(2026, 12, 30),
                             LongTiming.DAY_BEFORE, ("b.mp4", "a.mp4"), {"a.mp4": ShortChoice("Jefe", False)})
        store.save(video, draft)
        self.assertEqual(store.load(video), draft)

    def test_drafts_from_0_17_0_still_load(self):
        import json
        store = JsonPublishDraftStore(self.dir / "publicar")
        video = self.file("nte 1.mkv")
        store.save(video, PublishDraft("X"))
        path = next((self.dir / "publicar").glob("*.json"))
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["origen_largo"]
        data["subir_largo"] = False
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(store.load(video).long_source, LongSource.NONE)

    def test_short_candidates_from_both_reports(self):
        out = self.dir / "salida"
        out.mkdir()
        (out / "S_1.mp4").write_bytes(b"x")
        (out / "P_1.mp4").write_bytes(b"x")
        header = "video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\n"
        (out / "informe_shorts.csv").write_text(header + "nte 1.mkv;S_1.mp4;jefe;0:40:17;0:40:47;30;;\n"
                                                "otro.mkv;O.mp4;cine;0:01:00;0:01:30;30;;\n"
                                                "nte 1.mkv;falta.mp4;cine;0:01:00;0:01:30;30;;\n", encoding="utf-8")
        (out / "informe_pines.csv").write_text(header + "nte 1.mkv;P_1.mp4;pin;1:05:00;1:05:30;30;;\n",
                                               encoding="utf-8")
        found = read_short_candidates(out, self.dir / "nte 1.mkv")
        self.assertEqual([(s.file.name, s.kind, s.start, s.end) for s in found],
                         [("S_1.mp4", "jefe", 2417, 2447), ("P_1.mp4", "pin", 3900, 3930)])


class UploadProgressTest(unittest.TestCase):
    def test_lines(self):
        parser = UploadProgressParser()
        self.assertEqual(parser.feed("[2/11] «LOTF #13-1»").stage, "Subiendo 2 de 11: «LOTF #13-1»")
        progress = parser.feed("  37 % del total · 52 % de este vídeo")
        self.assertEqual(progress.percent, 37)
        self.assertIn("52 %", progress.stage)
        self.assertEqual(parser.feed("Terminado: 11 subidos.").percent, 100)
        self.assertIsNone(parser.feed("otra cosa"))


# --- subidor ---------------------------------------------------------------------------------
class _FakeUploader(VideoUploader):
    def __init__(self, fail: Optional[dict] = None) -> None:
        self.uploaded: List[UploadItem] = []
        self.thumbnails: List[tuple] = []
        self._fail = fail or {}

    def upload(self, item, on_progress):
        if item.file.name in self._fail:
            raise self._fail[item.file.name]
        on_progress(5, 10)
        on_progress(10, 10)
        self.uploaded.append(item)
        return f"id{len(self.uploaded)}"

    def set_thumbnail(self, video_id, image):
        if "miniatura" in self._fail:
            raise self._fail["miniatura"]
        self.thumbnails.append((video_id, image.name))

    # listas y procesado: por defecto, sin lista y procesado al momento
    playlists: List[str] = []
    processing: dict = {}

    def processing_states(self, video_ids):
        self.processing_calls = getattr(self, "processing_calls", 0) + 1
        return {video_id: self._state(video_id) for video_id in video_ids}

    def _state(self, video_id):
        states = self.processing.get(video_id)
        return states.pop(0) if states else True

    def find_playlists(self, target):
        self.target = target
        if "lista" in self._fail:
            raise self._fail["lista"]
        return list(self.playlists)

    def add_to_playlist(self, playlist_id, video_id):
        if "añadir" in self._fail:
            raise self._fail["añadir"]
        self.added = getattr(self, "added", []) + [(playlist_id, video_id)]


class UploaderTest(_TempDir):
    def setUp(self):
        super().setUp()
        self.registry = JsonUploadRegistry(self.dir / "registro.json")
        self.long = self.file("largo.mkv", 100)
        self.items = [UploadItem(self.long, UploadKind.LONG, "LOTF #1", "caps", SCHEDULE.at(date(2026, 12, 22))),
                      UploadItem(self.file("s1.mp4"), UploadKind.SHORT, "LOTF #1-1",
                                 f"Vídeo completo: {LONG_LINK_PLACEHOLDER}", SCHEDULE.at(date(2026, 12, 22))),
                      UploadItem(self.file("s2.mp4"), UploadKind.SHORT, "LOTF #1-2",
                                 f"Vídeo completo: {LONG_LINK_PLACEHOLDER}", SCHEDULE.at(date(2026, 12, 23)))]

    def _run(self, uploader):
        out = io.StringIO()
        code = upload_all(self.items, self.long, uploader, self.registry, out)
        return code, out.getvalue()

    def test_uploads_long_first_and_links_it_in_shorts(self):
        uploader = _FakeUploader()
        code, log = self._run(uploader)
        self.assertEqual(code, 0)
        self.assertEqual(uploader.uploaded[1].description, "Vídeo completo: https://youtu.be/id1")
        self.assertIn("Subido: https://youtu.be/id2 · programado mar 22 dic, 20:00", log)
        self.assertIn("Terminado: 3 subidos.", log)
        self.assertIsNotNone(self.registry.get(self.items[2].file))

    def test_never_uploads_twice(self):
        self._run(_FakeUploader())
        again = _FakeUploader()
        code, log = self._run(again)
        self.assertEqual((code, again.uploaded), (0, []))
        self.assertIn("3 ya estaban", log)

    def test_one_failure_continues_quota_stops(self):
        uploader = _FakeUploader({"s1.mp4": PublishError("vídeo roto")})
        code, log = self._run(uploader)
        self.assertEqual(code, 1)
        self.assertEqual([i.file.name for i in uploader.uploaded], ["largo.mkv", "s2.mp4"])
        self.assertIn("ERROR en «LOTF #1-1»: vídeo roto", log)
        stopped = _FakeUploader({"largo.mkv": PublishStopped("Se acabó la cuota")})
        self.registry = JsonUploadRegistry(self.dir / "otro.json")
        code, log = self._run(stopped)
        self.assertEqual((code, stopped.uploaded), (1, []))
        self.assertIn("Se para la subida", log)

    def test_long_failure_stops_its_shorts(self):
        """0.45.1: sin el vídeo completo, sus Shorts saldrían sin enlace (para siempre)."""
        uploader = _FakeUploader({"largo.mkv": PublishError("no")})
        code, log = self._run(uploader)
        self.assertEqual((code, uploader.uploaded), (1, []))
        self.assertIn("sin el vídeo completo no se suben sus Shorts", log)

    def test_a_missing_file_is_an_error_and_a_missing_long_stops_its_shorts(self):
        self.items[1].file.unlink()
        uploader = _FakeUploader()
        code, log = self._run(uploader)
        self.assertEqual(code, 1)
        self.assertEqual([i.file.name for i in uploader.uploaded], ["largo.mkv", "s2.mp4"])
        self.assertIn("no existe", log)
        self.long.unlink()
        self.registry = JsonUploadRegistry(self.dir / "otro.json")
        uploader = _FakeUploader()
        code, log = self._run(uploader)
        self.assertEqual((code, uploader.uploaded), (1, []))
        self.assertIn("sin el vídeo completo no se suben sus Shorts", log)

    def test_uploaded_but_not_recorded_stops_so_nothing_goes_up_twice(self):
        uploader = _FakeUploader()
        with mock.patch.object(self.registry, "record", side_effect=OSError("disco lleno")):
            code, log = self._run(uploader)
        self.assertEqual((code, len(uploader.uploaded)), (1, 1))
        self.assertIn("no se pudo apuntar en el registro (disco lleno)", log)

    def test_short_without_long_link_loses_the_line(self):
        items = self.items[1:]                      # el vídeo completo no está en el plan
        uploader = _FakeUploader()
        upload_all(items, None, uploader, self.registry, io.StringIO())
        self.assertEqual(uploader.uploaded[0].description, "")


class YouTubeApiHelpersTest(unittest.TestCase):
    def setUp(self):
        try:
            from shorts_app.services.youtube import api
        except ImportError:
            self.skipTest("faltan las librerías de Google (requirements-app.txt)")
        self.api = api

    def test_iso_duration(self):
        d = self.api.duration_seconds
        self.assertEqual((d("PT45S"), d("PT1M5S"), d("PT2H26M"), d("P1DT1S"), d("raro")), (45, 65, 8760, 86401, 0))

    def test_calendar_also_sees_private_scheduled_videos(self):
        """La lista de subidas no trae los programados (canal de Rezi): se busca también con forMine."""
        class _Request:
            def __init__(self, result): self._result = result
            def execute(self): return self._result

        video = lambda vid, when: {"id": vid, "status": {"privacyStatus": "private", "publishAt": when},
                                   "snippet": {}, "contentDetails": {"duration": "PT31S"}}
        published = {"id": "pub", "status": {"privacyStatus": "public"},
                     "snippet": {"publishedAt": "2026-12-12T19:00:00Z"}, "contentDetails": {"duration": "PT31S"}}

        class _YouTube:
            def search(self): return self
            def channels(self): return self
            def playlistItems(self): return self
            def videos(self): return self

            def list(self, **kwargs):
                if kwargs.get("forMine"):
                    return _Request({"items": [{"id": {"videoId": "s21"}}, {"id": {"videoId": "pub"}}]})
                if kwargs.get("mine"):
                    return _Request({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]})
                if "playlistId" in kwargs:
                    return _Request({"items": [{"contentDetails": {"videoId": "pub"}}]})
                items = {"s21": video("s21", "2026-12-21T19:00:00Z"), "pub": published}
                return _Request({"items": [items[i] for i in kwargs["id"].split(",")]})

        client = self.api.YouTubeApi.__new__(self.api.YouTubeApi)
        client._youtube, client._sleep = _YouTube(), lambda s: None
        scheduled = client.scheduled_videos()
        self.assertEqual(len(scheduled), 2)   # sin repetir el que sale en las dos listas
        self.assertEqual(first_free_day(scheduled, NOW, SCHEDULE), date(2026, 12, 22))

    def _client_with(self, *outcomes):
        """Un cliente cuya única llamada devuelve/lanza `outcomes` en orden (sin red ni esperas)."""
        class _Request:
            def __init__(self): self.calls = 0
            def execute(self):
                outcome = outcomes[self.calls]
                self.calls += 1
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
        client = self.api.YouTubeApi.__new__(self.api.YouTubeApi)
        client._sleep = lambda s: None
        return client, _Request()

    def _http_error(self, status, reason=""):
        import json as _json
        from googleapiclient.errors import HttpError
        resp = mock.Mock(status=status, reason="x")
        body = _json.dumps({"error": {"errors": [{"reason": reason}], "message": reason}}).encode()
        return HttpError(resp, body)

    def test_network_cuts_and_rate_limits_are_retried(self):
        import httplib2
        from google.auth.exceptions import TransportError
        client, request = self._client_with(httplib2.ServerNotFoundError("sin DNS"), TransportError("sin red"),
                                            self._http_error(429), self._http_error(403, "rateLimitExceeded"),
                                            {"ok": True})
        self.assertEqual(client._call(request), {"ok": True})
        self.assertEqual(request.calls, 5)

    def test_lost_permission_and_quota_stop_everything(self):
        from google.auth.exceptions import RefreshError
        client, request = self._client_with(RefreshError("revocado"))
        with self.assertRaises(PublishStopped):
            client._call(request)
        client, request = self._client_with(self._http_error(403, "quotaExceeded"))
        with self.assertRaises(PublishStopped):
            client._call(request)

    def test_network_down_for_minutes_stops_instead_of_trying_every_video(self):
        import httplib2
        client, request = self._client_with(*[httplib2.ServerNotFoundError("sin DNS")] * (self.api.MAX_RETRIES + 1))
        with self.assertRaises(PublishStopped) as caught:
            client._call(request)
        self.assertIn("conexión", str(caught.exception))
        self.assertEqual(request.calls, self.api.MAX_RETRIES + 1)

    def test_scheduled_from_api_item(self):
        item = {"status": {"privacyStatus": "private", "publishAt": "2026-12-21T19:00:00Z"},
                "snippet": {"publishedAt": "2026-12-01T10:00:00Z"}, "contentDetails": {"duration": "PT31S"}}
        video = self.api._scheduled(item)
        self.assertEqual((video.publish_at, video.is_short), (datetime(2026, 12, 21, 19, tzinfo=timezone.utc), True))
        self.assertIsNone(self.api._scheduled({"status": {"privacyStatus": "private"}, "snippet": {}}))


# --- presenter -------------------------------------------------------------------------------
class _FakeView:
    def __init__(self):
        self.account = None
        self.settings = None
        self.rows = []
        self.problems = []
        self.note = ""
        self.can_upload = (False, "")
        self.errors: List[str] = []
        self.confirm_answer = True
        self.questions: List[str] = []
        self.running = False

    def show_account(self, state, text): self.account = (state, text)
    def show_settings(self, settings): self.settings = settings
    def show_calendar_note(self, text): self.note = text
    def show_rows(self, rows): self.rows = rows
    def show_problems(self, problems): self.problems = problems
    def set_can_upload(self, enabled, label): self.can_upload = (enabled, label)
    def set_running(self, running): self.running = running
    def show_progress(self, progress): pass
    def append_log(self, line): pass
    def clear_log(self): pass
    def show_error(self, message): self.errors.append(message)

    def confirm(self, question):
        self.questions.append(question)
        return self.confirm_answer


class _FakeAccount(YouTubeAccount):
    def __init__(self, secret=True, authorized=True):
        self.secret, self.authorized = secret, authorized
        self.scheduled = [ScheduledVideo(datetime(2026, 12, 21, 19, tzinfo=timezone.utc), True)]

    def has_client_secret(self): return self.secret
    def install_client_secret(self, source): self.secret = True
    def is_authorized(self): return self.authorized

    def connect(self):
        self.authorized = True
        return "Rezi Games"

    def channel_name(self): return "Rezi Games"
    def disconnect(self): self.authorized = False
    def scheduled_videos(self): return self.scheduled

    def existing_video(self, video_id):
        if video_id != "Ab3dEf6hIj9":
            raise PublishError("No encuentro ese vídeo.")
        return ExistingVideo(video_id, "Lords of the Fallen 13", SCHEDULE.at(date(2026, 12, 23)))

    previous = None                      # capítulo anterior de la serie que «está» en el canal
    asked_previous: list = []

    thumbnails_asked: list = []

    def video_thumbnail(self, video_id, destination):
        self.thumbnails_asked = self.thumbnails_asked + [video_id]
        return destination

    def previous_chapter(self, title):
        self.asked_previous = self.asked_previous + [title]
        return self.previous


class _SyncTasks(BackgroundTasks):
    def run(self, work, on_done):
        try:
            on_done(work(), "")
        except PublishError as exc:
            on_done(None, str(exc))


class _MemoryDrafts(PublishDraftStore):
    def __init__(self): self.saved = {}
    def load(self, video): return self.saved.get(video, PublishDraft())
    def save(self, video, draft): self.saved[video] = draft


class _MemoryRegistry(UploadRegistry):
    def __init__(self): self.records = {}
    def get(self, file): return self.records.get(file)
    def record(self, file, record): self.records[file] = record

    def forget(self, video_ids):
        gone = [f for f, r in self.records.items() if r.video_id in video_ids]
        for f in gone:
            del self.records[f]
        return len(gone)


class _FakeRunner(ShortsRunner):
    def __init__(self):
        super().__init__()
        self.jobs: List[EngineJob] = []

    def start(self, job): self.jobs.append(job)
    def cancel(self): pass
    def is_running(self): return False


class _FakeJobs(UploadJobFactory):
    def __init__(self): self.plans = []

    def job_for(self, items, long_video, playlist=None):
        self.plans.append(list(items))
        self.playlist = playlist
        return EngineJob(Engine.UPLOAD, ("plan.json",))


class _FakeShell(SystemShell):
    def __init__(self): self.opened = []
    def open_path(self, path): self.opened.append(path)


class _FakeThumbnails(ThumbnailProvider):
    def __init__(self): self.requests = []

    def request(self, video, second, on_done):
        self.requests.append((video, second))
        on_done(video, Path(f"{video.stem}.jpg"))


class PublishPresenterTest(unittest.TestCase):
    def setUp(self):
        self.view = _FakeView()
        self.account = _FakeAccount()
        self.drafts = _MemoryDrafts()
        self.registry = _MemoryRegistry()
        self.runner = _FakeRunner()
        self.jobs = _FakeJobs()
        self.shell = _FakeShell()
        self.thumbnails = _FakeThumbnails()
        self.edited = []
        self.video = Path("nte 13.mkv")
        self.shorts = [_short("s1.mp4", start=100), _short("s2.mp4", "jefe", 700)]
        chapters = VideoChapters(2000, CHAPTERS)
        self.presenter = PublishPresenter(
            self.view, self.account, _SyncTasks(), self.drafts, self.registry, self.runner, self.jobs,
            shorts_reader=lambda output, video: list(self.shorts), chapters=lambda: chapters,
            schedule=SCHEDULE, clock=lambda: NOW, shell=self.shell, thumbnails=self.thumbnails,
            editor=self.edited.append)

    def _ready(self):
        self.presenter.start()
        self.presenter.on_context_changed(self.video, Path("salida"))
        self.presenter.on_long_title_changed("LOTF #13")

    def test_connects_and_follows_the_channel_calendar(self):
        self._ready()
        self.assertEqual(self.view.account, (AccountState.CONNECTED, "Conectado: Rezi Games"))
        self.assertEqual(self.view.settings.first_day, date(2026, 12, 22))
        self.assertIn("lun 21 dic", self.view.note)
        self.assertEqual([r.title for r in self.view.rows],
                         ["LOTF #13", "LOTF #13 1", "Congregador de Carroña · LOTF #13"])
        self.assertEqual([r.when for r in self.view.rows], ["mar 22 dic, 20:00"] * 2 + ["mié 23 dic, 20:00"])
        self.assertEqual(self.view.can_upload, (True, "Subir y programar 3 vídeos"))

    def test_a_video_deleted_on_youtube_is_uploaded_again(self):
        """NTE, 20 dic: se borraron los vídeos viejos en Studio y los Shorts rehechos, idénticos,
        seguían «subidos» en el registro: solo se subió 1 de 10."""
        self.registry.records[self.shorts[0].file] = UploadRecord("borrado", "LOTF #13-1", SCHEDULE.at(date(2026, 12, 22)))
        self.registry.records[self.shorts[1].file] = UploadRecord("sigue", "Jefe", SCHEDULE.at(date(2026, 12, 23)))
        self.account.missing_videos = lambda ids: [i for i in ids if i == "borrado"]
        self._ready()
        self.assertNotIn(self.shorts[0].file, self.registry.records)
        self.assertIn(self.shorts[1].file, self.registry.records)
        self.assertIn("se volverán a subir", self.view.note)

    def test_edit_opens_the_editor_unless_already_uploaded(self):
        edited = self.edited
        self._ready()
        self.presenter.on_edit("s2.mp4")
        self.assertEqual(edited, [self.shorts[1].file])
        self.registry.records[self.shorts[0].file] = UploadRecord("xyz", "LOTF #13-1", SCHEDULE.at(date(2026, 12, 22)))
        self.presenter.on_edit("s1.mp4")
        self.assertEqual(len(edited), 1)
        self.assertIn("ya está subido", self.view.errors[-1])

    def test_upload_asks_first_and_sends_the_plan(self):
        self._ready()
        self.view.confirm_answer = False
        self.presenter.on_upload()
        self.assertEqual(self.runner.jobs, [])
        self.assertIn("2 Shorts, uno al día del mar 22 dic, 20:00 al mié 23 dic, 20:00", self.view.questions[-1])
        self.view.confirm_answer = True
        self.presenter.on_upload()
        self.assertEqual(len(self.runner.jobs), 1)
        self.assertEqual([i.title for i in self.jobs.plans[0]],
                         ["LOTF #13", "LOTF #13 1", "Congregador de Carroña · LOTF #13"])

    def test_nothing_without_credentials_or_connection(self):
        self.account.secret = False
        self._ready()
        self.assertEqual(self.view.account[0], AccountState.NO_CREDENTIALS)
        self.assertFalse(self.view.can_upload[0])
        self.presenter.on_upload()
        self.assertTrue(self.view.errors)
        self.assertEqual(self.runner.jobs, [])

    def test_unknown_calendar_blocks_until_a_day_is_chosen(self):
        self.account.scheduled_videos = lambda: (_ for _ in ()).throw(PublishError("sin red"))
        self._ready()
        self.assertIn("sin red", self.view.note)
        self.assertFalse(self.view.can_upload[0])
        self.presenter.on_first_day_changed(date(2026, 12, 28))
        self.assertTrue(self.view.can_upload[0])
        self.assertEqual(self.view.rows[1].when, "lun 28 dic, 20:00")

    def test_edits_are_kept_per_video(self):
        self._ready()
        self.presenter.on_title_edited("s1.mp4", "Qué susto")
        self.presenter.on_include_toggled("s2.mp4", False)
        self.presenter.on_move("s2.mp4", -1)
        draft = self.drafts.saved[self.video]
        self.assertEqual(draft.choice("s1.mp4").title, "Qué susto")
        self.assertFalse(draft.choice("s2.mp4").include)
        self.assertEqual(draft.order, ("s2.mp4", "s1.mp4"))
        self.assertEqual([r.when for r in self.view.rows][1:], ["No se sube", "mar 22 dic, 20:00"])

    def test_uploaded_rows_show_their_link_and_are_skipped(self):
        self.registry.records[Path("s1.mp4")] = UploadRecord("xyz", "LOTF #13-1", SCHEDULE.at(date(2026, 12, 22)))
        self._ready()
        row = self.view.rows[1]
        self.assertEqual((row.url, row.when), ("https://youtu.be/xyz", "Subido · mar 22 dic, 20:00"))
        self.assertEqual(self.view.can_upload[1], "Subir y programar 2 vídeos")

    def test_long_video_uploaded_by_hand(self):
        self._ready()
        self.presenter.on_long_source_changed(LongSource.YOUTUBE.value)
        self.assertFalse(self.view.can_upload[0])   # falta el enlace
        self.presenter.on_existing_link_changed("enlace roto")
        self.assertTrue(self.view.errors)
        self.presenter.on_existing_link_changed("https://youtu.be/Ab3dEf6hIj9")
        self.assertIn("Lords of the Fallen 13", self.view.settings.existing_status)
        long_row = self.view.rows[0]
        self.assertEqual((long_row.url, long_row.when), ("https://youtu.be/Ab3dEf6hIj9", "En YouTube · mié 23 dic, 20:00"))
        self.assertEqual(self.view.rows[1].when, "mié 23 dic, 20:00")   # los Shorts no salen antes que el largo
        self.assertEqual(self.view.can_upload, (True, "Subir y programar 2 vídeos"))
        self.presenter.on_upload()
        self.assertTrue(all(i.kind == UploadKind.SHORT for i in self.jobs.plans[0]))
        self.assertIn("ya está en YouTube", self.view.questions[-1])

    def test_one_button_uploads_without_asking(self):
        """Botón único de inicio: «al terminar sube todo» (Rezi), sin la pregunta de antes."""
        self._ready()
        finished = []
        self.presenter.add_finished_listener(finished.append)
        self.view.confirm_answer = False
        self.assertIsNone(self.presenter.upload_without_asking())
        self.assertEqual(len(self.runner.jobs), 1)
        self.assertEqual(self.view.questions, [])
        self.runner.on_finished(0)
        self.assertEqual(finished, [True])

    def test_one_button_says_why_it_cannot_upload(self):
        self.account.secret = False
        self._ready()
        self.assertIn("Conecta", self.presenter.upload_without_asking())
        self.assertEqual(self.runner.jobs, [])

    def test_home_link_switches_where_the_long_video_comes_from(self):
        self._ready()
        self.presenter.set_existing_link("https://youtu.be/Ab3dEf6hIj9")
        self.assertEqual(self.view.settings.long_source, LongSource.YOUTUBE.value)
        self.assertEqual(self.presenter.existing_link(), "https://youtu.be/Ab3dEf6hIj9")
        self.presenter.set_existing_link("")
        self.assertEqual(self.view.settings.long_source, LongSource.APP.value)
        self.assertEqual(self.presenter.existing_link(), "")

    def test_wrong_existing_video_blocks(self):
        self._ready()
        self.presenter.on_long_source_changed(LongSource.YOUTUBE.value)
        self.presenter.on_existing_link_changed("https://youtu.be/AAAAAAAAAAA")
        self.assertIn("No encuentro", self.view.settings.existing_status)
        self.assertFalse(self.view.can_upload[0])

    def test_rows_help_to_recognise_each_short(self):
        self._ready()
        row = self.view.rows[2]
        self.assertEqual((row.moment, row.thumbnail), ("11:40", Path("s2.jpg")))
        self.assertEqual(self.thumbnails.requests[0], (Path("s1.mp4"), 15.0))   # la mitad del Short
        self.presenter.refresh()
        self.assertEqual(len(self.thumbnails.requests), 2)   # no se repiten
        self.presenter.on_preview("s2.mp4")
        self.assertEqual(self.shell.opened, [])   # el archivo no existe en el test: no se abre nada

    def test_unnamed_boss_is_flagged_but_does_not_block(self):
        self.shorts.append(_short("s3.mp4", "jefe", 1250))
        self._ready()
        self.assertEqual(self.view.rows[3].title, "Jefe 2 · LOTF #13")
        self.assertTrue(any("Jefe 2 (20:50)" in p for p in self.view.problems))
        self.assertTrue(self.view.can_upload[0])
        self.presenter.on_title_edited("s3.mp4", "Dragón · LOTF #13")
        self.assertFalse(any("Sin nombre" in p for p in self.view.problems))

    def test_disconnect(self):
        self._ready()
        self.presenter.on_disconnect()
        self.assertEqual(self.view.account[0], AccountState.DISCONNECTED)
        self.assertFalse(self.view.can_upload[0])


class TitleFitTest(unittest.TestCase):
    def test_the_same_speaker_twice_is_numbered_and_long_titles_fit(self):
        from shorts_app.domain.publishing import TITLE_MAX, fit_title, montage_title
        shorts = [ShortCandidate(Path(f"d{i}.mp4"), "dialogo", i * 100, i * 100 + 30) for i in range(2)]
        titles = propose_short_titles("NTE #1", shorts, [], {"d0.mp4": ["Mint"], "d1.mp4": ["Mint"]})
        self.assertEqual(titles, {"d0.mp4": "Mint (1) · NTE #1", "d1.mp4": "Mint (2) · NTE #1"})
        series = "Un episodio con un nombre larguísimo que no acaba nunca · Neverness To Everness #12"
        title = fit_title("Jinete sin Cabeza", series)
        self.assertLessEqual(len(title), TITLE_MAX)
        self.assertTrue(title.startswith("Jinete sin Cabeza · Un episodio"))
        self.assertTrue(title.endswith("… #12"))
        self.assertEqual(fit_title("Mint", "NTE #1"), "Mint · NTE #1")
        self.assertLessEqual(len(montage_title(series + " y más", "resumen")), TITLE_MAX)


if __name__ == "__main__":
    unittest.main()
