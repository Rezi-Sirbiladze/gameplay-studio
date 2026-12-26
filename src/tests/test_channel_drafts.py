"""«Preparar borradores» (Rezi, 25 dic): lo subido a mano y dejado en borrador lo completa la app."""
from __future__ import annotations

import io
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from shorts_app.domain.publishing import (ChannelDraft, UploadItem, UploadKind, UploadRecord, match_drafts)
from shorts_app.presenters.autopilot_presenter import DRAFTS_STEP, AutopilotPresenter, StepState
from shorts_app.services.contracts import PublishError
from shorts_app.services.upload_plan import load_plan, save_plan
from shorts_app.services.upload_progress import UploadProgressParser
from shorts_app.services.upload_registry import JsonUploadRegistry
from shorts_app.uploader import upload_all

from .test_autopilot import FakeSteps, FakeView
from . import test_publishing as base      # el módulo: importar su clase de tests los repetiría aquí
from .test_publishing import SCHEDULE, _FakeUploader, _short, _TempDir

WHEN = SCHEDULE.at(date(2026, 12, 22))


class MatchTest(unittest.TestCase):
    def test_same_name_and_exact_size_or_nothing(self):
        files = {Path("salida/S1.mp4"): 10, Path("salida/s2.mp4"): 20, Path("salida/s3.mp4"): 30}
        drafts = [ChannelDraft("a", "S1", "s1.mp4", 10), ChannelDraft("b", "s2", "s2.mp4", 21),    # rehecho: pesa otra cosa
                  ChannelDraft("c", "s3"), ChannelDraft("d", "otro", "otro.mp4", 30)]
        matches = match_drafts(files, drafts)
        self.assertEqual({f.name: d.video_id for f, d in matches.found.items()}, {"S1.mp4": "a"})
        self.assertEqual(matches.repeated, ())

    def test_uploaded_twice_by_hand_is_not_touched(self):
        file = Path("s1.mp4")
        matches = match_drafts({file: 10}, [ChannelDraft("a", "", "s1.mp4", 10), ChannelDraft("b", "", "s1.mp4", 10)])
        self.assertEqual((matches.found, matches.repeated), ({}, (file,)))


class _Uploader(_FakeUploader):
    def __init__(self, drafts=(), fail=None):
        super().__init__(fail)
        self.drafts, self.completed = list(drafts), []

    def channel_drafts(self):
        if "mirar" in self._fail:
            raise self._fail["mirar"]
        return self.drafts

    def complete_draft(self, item):
        if item.video_id in self._fail:
            raise self._fail[item.video_id]
        self.completed.append(item)


class UploaderDraftsTest(_TempDir):
    def setUp(self):
        super().setUp()
        self.registry = JsonUploadRegistry(self.dir / "registro.json")
        self.items = [UploadItem(self.file(name), UploadKind.SHORT, title, "", WHEN)
                      for name, title in (("s1.mp4", "Uno"), ("s2.mp4", "Dos"))]

    def _draft(self, item, video_id):
        return ChannelDraft(video_id, "", item.file.name, item.file.stat().st_size)

    def _run(self, uploader, items=None):
        out = io.StringIO()
        return upload_all(items or self.items, None, uploader, self.registry, out), out.getvalue()

    def test_completes_the_draft_without_uploading_and_records_it(self):
        uploader = _Uploader()
        code, log = self._run(uploader, [replace(i, video_id=f"v{n}") for n, i in enumerate(self.items)])
        self.assertEqual((code, uploader.uploaded, [i.video_id for i in uploader.completed]), (0, [], ["v0", "v1"]))
        self.assertEqual(self.registry.get(self.items[0].file).video_id, "v0")
        self.assertIn("Completado: https://youtu.be/v0", log)
        self.assertIn("Terminado: 2 borradores completados.", log)
        self.assertIn("100 % del total · 100 % de este vídeo", log)

    def test_upload_all_completes_what_is_already_a_draft_instead_of_repeating_it(self):
        uploader = _Uploader([self._draft(self.items[0], "mano")])
        code, log = self._run(uploader)
        self.assertEqual((code, [i.title for i in uploader.uploaded], [i.video_id for i in uploader.completed]),
                         (0, ["Dos"], ["mano"]))
        self.assertIn("1 subidos, 1 borradores completados", log)

    def test_two_equal_drafts_are_an_error_not_a_third_copy(self):
        uploader = _Uploader([self._draft(self.items[0], "a"), self._draft(self.items[0], "b")])
        code, log = self._run(uploader)
        self.assertEqual((code, uploader.completed, [i.title for i in uploader.uploaded]), (1, [], ["Dos"]))
        self.assertIn("más de una vez en borrador", log)

    def test_not_knowing_the_drafts_uploads_nothing(self):
        uploader = _Uploader(fail={"mirar": PublishError("sin red")})
        code, log = self._run(uploader)
        self.assertEqual((code, uploader.uploaded), (1, []))
        self.assertIn("sin red", log)

    def test_a_draft_that_fails_is_not_recorded(self):
        code, _ = self._run(_Uploader(fail={"v": PublishError("ya no es un borrador")}),
                            [replace(self.items[0], video_id="v")])
        self.assertEqual((code, self.registry.get(self.items[0].file)), (1, None))

    def test_the_plan_file_keeps_the_draft(self):
        path = self.dir / "plan.json"
        save_plan(path, [replace(self.items[0], video_id="v")], None)
        self.assertEqual(load_plan(path).items[0].video_id, "v")

    def test_progress_says_preparing_not_uploading(self):
        progress = UploadProgressParser().feed("[1/3] Borrador «Uno»")
        self.assertEqual(progress.stage, "Preparando 1 de 3: «Uno»")


class ApiDraftsTest(_TempDir):
    def setUp(self):
        super().setUp()
        try:
            from shorts_app.services.youtube import api
        except ImportError:
            self.skipTest("faltan las librerías de Google (requirements-app.txt)")
        self.api = api
        file = self.file("s1.mp4", 7)
        self.item = UploadItem(file, UploadKind.SHORT, "Título", "Texto", WHEN, tags=("a1",), video_id="v")
        self.found = {"id": "v", "snippet": {"title": "s1", "description": "Hola", "categoryId": "24", "defaultLanguage": "es"},
                      "status": {"privacyStatus": "private", "license": "youtube", "embeddable": False},
                      "fileDetails": {"fileName": "s1.mp4", "fileSize": "7"}}
        self.sent = []

    def _client(self, saved_date=True):
        test = self

        class _Request:
            def __init__(self, answer): self.answer = answer
            def execute(self): return self.answer

        class _Videos:
            def list(self, **_): return _Request({"items": [test.found]})

            def update(self, part, body):
                test.sent.append((part, body))
                return _Request({"status": {"publishAt": body["status"]["publishAt"]} if saved_date else {}})

        client = self.api.YouTubeApi.__new__(self.api.YouTubeApi)
        client._youtube = type("Y", (), {"videos": lambda _self: _Videos()})()
        return client

    def test_writes_ours_and_keeps_what_the_app_does_not_decide(self):
        self._client().complete_draft(self.item)
        part, body = self.sent[0]
        self.assertEqual(part, "snippet,status,paidProductPlacementDetails")
        self.assertEqual((body["id"], body["snippet"]["title"], body["snippet"]["defaultLanguage"]), ("v", "Título", "es"))
        self.assertEqual((body["status"]["privacyStatus"], body["status"]["embeddable"]), ("private", False))
        self.assertEqual(body["status"]["publishAt"], "2026-12-22T19:00:00.000Z")

    def test_never_touches_a_scheduled_public_or_different_video(self):
        changes = ({"status": {"privacyStatus": "public"}},
                   {"status": {"privacyStatus": "private", "publishAt": "2026-12-30T19:00:00Z"}},
                   {"liveStreamingDetails": {"scheduledStartTime": "2026-12-30T19:00:00Z"}},
                   {"fileDetails": {"fileName": "s1.mp4", "fileSize": "8"}}, {"fileDetails": {}})
        original = self.found
        for change in changes:
            self.found = {**original, **change}
            with self.subTest(change), self.assertRaises(PublishError):
                self._client().complete_draft(self.item)
        self.assertEqual(self.sent, [])

    def test_says_so_when_youtube_does_not_keep_the_date(self):
        with self.assertRaises(PublishError):
            self._client(saved_date=False).complete_draft(self.item)


class PublishDraftsTest(_TempDir):
    """El presenter con archivos de verdad (el tamaño cuenta)."""

    def setUp(self):
        super().setUp()
        base.PublishPresenterTest.setUp(self)
        self.shorts = [_short(str(self.file("s1.mp4", 11)), start=100), _short(str(self.file("s2.mp4", 12)), start=700)]
        self.drafts_found = [ChannelDraft("dos", "s2", "s2.mp4", 12), ChannelDraft("x", "ajeno", "ajeno.mp4", 5)]
        self.account.channel_drafts = lambda: self.drafts_found
        self.results = []

    def _press(self):
        base.PublishPresenterTest._ready(self)
        self.presenter.prepare_drafts(self.results.append)

    def test_only_the_recognised_ones_with_their_own_title_and_the_first_free_day(self):
        self._press()
        self.assertEqual(self.results, [None])
        plan = self.jobs.plans[0]
        self.assertEqual([(i.video_id, i.title) for i in plan], [("dos", "LOTF #13 2")])
        self.assertEqual(plan[0].publish_at, WHEN)
        self.assertIn("LOTF #13 2: mar 22 dic, 20:00", self.view.questions[-1])
        self.assertIn("sin el enlace del vídeo completo", self.view.questions[-1])

    def test_saying_no_changes_nothing(self):
        self.view.confirm_answer = False
        self._press()
        self.assertEqual((self.results, self.jobs.plans), ([""], []))

    def test_without_drafts_explains_what_to_do(self):
        self.drafts_found = [ChannelDraft("p", "procesando")]
        self._press()
        self.assertIn("sin cambiarles el nombre", self.results[0])
        self.assertIn("en unos minutos", self.results[0])
        self.assertEqual(self.jobs.plans, [])

    def test_already_completed_ones_are_left_alone(self):
        self.registry.records[self.shorts[1].file] = UploadRecord("dos", "ya", WHEN)
        self._press()
        self.assertEqual(self.jobs.plans, [])

    def test_stopping_the_search_ignores_its_result(self):
        base.PublishPresenterTest._ready(self)
        waiting = []
        self.presenter._tasks.run = lambda work, on_done: waiting.append((work, on_done))
        self.presenter.prepare_drafts(self.results.append)
        self.assertTrue(self.presenter.is_busy())
        self.presenter.cancel()
        work, on_done = waiting[-1]
        on_done(work(), "")
        self.assertEqual((self.results, self.jobs.plans, self.presenter.is_busy()), ([], [], False))


class AutopilotDraftsTest(_TempDir):
    def setUp(self):
        super().setUp()
        self.view, self.steps = FakeView(), FakeSteps()
        self.problem = None
        self.steps.prepare_drafts = lambda done: done(self.problem)
        self.presenter = AutopilotPresenter(self.view, self.steps)
        self.presenter.on_context_changed(self.file("nte 1.mkv"), self.dir)

    def test_ends_saying_it_was_the_drafts(self):
        self.presenter.on_prepare_drafts()
        self.assertTrue(self.view.running)
        self.assertEqual((self.view.steps[2].label, self.view.steps[2].state), (DRAFTS_STEP, StepState.RUNNING))
        self.presenter.on_upload_finished(True)
        self.assertIn("borradores completados", self.view.outcome[1])
        self.presenter.on_upload()
        self.assertNotEqual(self.view.steps[2].label, DRAFTS_STEP)

    def test_a_problem_or_a_no_leaves_the_buttons_ready(self):
        for self.problem, errors in (("", []), ("No hay borradores", ["No hay borradores"])):
            self.presenter.on_prepare_drafts()
            self.assertEqual((self.view.errors, self.view.running, self.view.can_upload), (errors, False, True))


if __name__ == "__main__":
    unittest.main()
