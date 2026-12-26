"""Los botones de inicio (Rezi, 16 dic): «Crear todo» (Shorts → Resumen, y para) y «Subir todo»."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from shorts_app.domain.plan_overview import PlanOverview, PlanRow
from shorts_app.presenters.autopilot_presenter import (BUSY, NO_VIDEO, AutopilotPresenter, StepState)


PLAN = PlanOverview((PlanRow("10 Shorts", "del mar 22 al jue 31 dic, 20:00"),))


class FakeView:
    def __init__(self):
        self.link, self.can_create, self.can_upload, self.running = "", False, False, False
        self.steps, self.outcome, self.errors, self.answer = [], (None, ""), [], True

    def show_link(self, text): self.link = text
    def set_actions(self, can_create, can_upload): self.can_create, self.can_upload = can_create, can_upload
    def set_running(self, running): self.running = running
    def show_steps(self, steps): self.steps = steps
    stages = ()
    def show_progress(self, progress): self.stages += (progress.stage,)
    def show_outcome(self, ok, text): self.outcome = (ok, text)
    def show_error(self, message): self.errors.append(message)
    def show_plan(self, plan): self.plan = plan
    def confirm(self, question): return self.answer

    def states(self):
        return [s.state for s in self.steps]


class FakeSteps:
    def __init__(self):
        self.running = False          # el trabajo en marcha (Shorts, montaje o subida)
        self.montage = True           # al acabar los Shorts arranca el resumen
        self.upload_problem = None
        self.link, self.calls = "", []

    def generate_shorts(self): self.calls.append("shorts"); self.running = True
    def montage_running(self): return self.montage
    made = 4
    def shorts_made(self): return self.made
    def existing_link(self): return self.link
    def set_existing_link(self, text): self.link = text
    def upload_all(self):
        self.calls.append("subir")
        return self.upload_problem
    def busy(self): return self.running
    waiting = ""
    def preparing(self): return self.waiting
    def cancel_all(self): self.calls.append("cancelar"); self.running = False


class AutopilotTest(unittest.TestCase):
    def test_the_summary_keeps_what_the_montage_says_it_is_doing(self):
        """«Resumen…» tapaba el «Buscando…» que el montaje acababa de poner."""
        self.presenter.on_context_changed(self.video, self.dir)
        self.presenter.on_create()
        self.presenter.on_shorts_finished(True)
        self.assertEqual(self.view.stages, ("Shorts…",))

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.video = self.dir / "nte 1.mkv"
        self.video.write_bytes(b"x")
        self.view, self.steps = FakeView(), FakeSteps()
        self.presenter = AutopilotPresenter(self.view, self.steps)
        self.presenter.start()

    def _choose(self):
        self.steps.link = "https://youtu.be/abc"
        self.presenter.on_context_changed(self.video, self.dir / "salida")

    def _create(self):
        self.presenter.on_create()
        self.steps.running = False
        self.presenter.on_shorts_finished(True)

    def test_needs_a_video(self):
        self.assertFalse(self.view.can_create or self.view.can_upload)
        self.presenter.on_create()
        self.presenter.on_upload()
        self.assertEqual(self.view.errors, [NO_VIDEO, NO_VIDEO])
        self.assertEqual(self.steps.calls, [])

    def test_shows_the_video_and_its_link(self):
        self._choose()
        self.assertEqual(self.view.link, "https://youtu.be/abc")
        self.assertTrue(self.view.can_create and self.view.can_upload)
        self.presenter.on_link_changed("")
        self.assertEqual(self.steps.link, "")

    def test_create_makes_shorts_and_summary_and_never_uploads(self):
        self._choose()
        self.presenter.on_create()
        self.assertTrue(self.view.running)
        self.steps.running = False
        self.presenter.on_shorts_finished(True)
        self.assertEqual(self.view.states(), [StepState.DONE, StepState.RUNNING, StepState.PENDING])
        self.presenter.on_montages_finished([self.dir / "resumen.mp4"])
        self.assertEqual(self.steps.calls, ["shorts"])            # no sube: toca revisar
        self.assertEqual(self.view.states(), [StepState.DONE, StepState.DONE, StepState.PENDING])
        self.assertTrue(self.view.outcome[0])
        self.assertIn("Subir todo", self.view.outcome[1])
        self.assertFalse(self.view.running)
        self.assertTrue(self.view.can_upload)

    def test_without_summary_ends_after_the_shorts(self):
        self._choose()
        self.steps.montage = False
        self._create()
        self.assertEqual(self.view.states()[1], StepState.SKIPPED)
        self.assertFalse(self.presenter.is_running())
        self.assertNotIn("subir", self.steps.calls)

    def test_a_failed_summary_keeps_the_shorts(self):
        self._choose()
        self._create()
        self.presenter.on_montages_finished([])
        self.assertEqual(self.view.states()[1], StepState.FAILED)
        self.assertTrue(self.view.outcome[0])
        self.assertIn("resumen no se pudo", self.view.outcome[1])

    def test_without_shorts_the_montages_still_count(self):
        self._choose()
        self.steps.made = 0
        self._create()
        self.presenter.on_montages_finished([self.dir / "resumen.mp4"])
        self.assertTrue(self.view.outcome[0])
        self.assertIn("sin Shorts de jugadas", self.view.outcome[1])

    def test_nothing_created_is_not_done(self):
        self._choose()
        self.steps.made, self.steps.montage = 0, False
        self._create()
        self.assertFalse(self.view.outcome[0])
        self.assertIn("No se ha creado nada", self.view.outcome[1])

    def test_failed_shorts_stop_everything(self):
        self._choose()
        self.presenter.on_create()
        self.presenter.on_shorts_finished(False)
        self.assertEqual(self.view.states()[0], StepState.FAILED)
        self.assertFalse(self.view.outcome[0])
        self.assertFalse(self.presenter.is_running())

    def test_upload_without_asking_and_keeps_what_was_created(self):
        self._choose()
        self._create()
        self.presenter.on_montages_finished([self.dir / "r.mp4"])
        self.view.answer = False                   # pulsar el botón ya es la decisión: no pregunta
        self.presenter.on_upload()
        self.assertEqual(self.steps.calls, ["shorts", "subir"])
        self.assertTrue(self.view.running)
        self.presenter.on_upload_finished(True)
        self.assertEqual(self.view.states(), [StepState.DONE] * 3)
        self.assertTrue(self.view.outcome[0])

    def test_upload_alone_for_what_was_made_before(self):
        self._choose()
        self.presenter.on_upload()
        self.assertEqual(self.steps.calls, ["subir"])
        self.presenter.on_upload_finished(False)
        self.assertEqual(self.view.states(), [StepState.PENDING, StepState.PENDING, StepState.FAILED])
        self.assertIn("Subir todo", self.view.outcome[1])

    def test_waits_until_titles_and_thumbnails_are_ready(self):
        self._choose()
        self.steps.waiting = "Un momento: aún se está preparando quién habla en los Shorts."
        self.presenter.on_upload()
        self.assertEqual(self.steps.calls, [])
        self.assertIn("quién habla", self.view.errors[-1])
        self.steps.waiting = ""
        self.presenter.on_upload()
        self.assertEqual(self.steps.calls, ["subir"])

    def test_plan_that_arrives_before_the_video_is_shown_when_it_is_chosen(self):
        self.presenter.on_plan_changed(PLAN)      # Publicar avisa antes que inicio
        self._choose()
        self.assertEqual(self.view.plan, PLAN)

    def test_upload_problem_says_where_to_fix_it(self):
        self._choose()
        self.steps.upload_problem = "Conecta antes el canal de YouTube."
        self.presenter.on_upload()
        self.assertEqual(self.view.states()[2], StepState.FAILED)
        self.assertIn("Conecta antes el canal", self.view.outcome[1])
        self.assertIn("Configuración", self.view.outcome[1])
        self.assertFalse(self.presenter.is_running())

    def test_ignores_work_started_from_settings(self):
        self._choose()
        self.presenter.on_shorts_finished(True)      # Shorts generados desde Configuración
        self.presenter.on_montages_finished([])
        self.presenter.on_upload_finished(True)
        self.assertEqual(self.steps.calls, [])
        self.assertEqual(self.view.states(), [StepState.PENDING] * 3)

    def test_says_why_nothing_happens_while_settings_is_working(self):
        self._choose()
        self.steps.running = True                    # p. ej. un montaje lanzado desde Configuración
        self.presenter.on_upload()
        self.presenter.on_create()
        self.assertEqual(self.view.errors, [BUSY, BUSY])
        self.assertEqual(self.steps.calls, [])

    def test_new_things_to_prepare_found_when_uploading_wait_too(self):
        self._choose()
        self.steps.upload_problem = "Un momento: aún se está preparando quién habla en los Shorts."

        def upload_all():                            # releer la salida lanzó otra preparación
            self.steps.waiting = self.steps.upload_problem
            return self.steps.upload_problem
        self.steps.upload_all = upload_all
        self.presenter.on_upload()
        self.assertIn("Vuelve a pulsar", self.view.errors[-1])
        self.assertEqual(self.view.states()[2], StepState.PENDING)
        self.assertFalse(self.presenter.is_running() or self.view.running)

    def test_cancel_stops_and_keeps_what_is_done(self):
        self._choose()
        self.presenter.on_create()
        self.presenter.on_cancel()
        self.assertIn("cancelar", self.steps.calls)
        self.assertFalse(self.presenter.is_running())
        self.assertEqual(self.view.states()[0], StepState.FAILED)

    def test_after_cancelling_it_starts_again_and_a_late_result_of_the_old_run_is_ignored(self):
        self._choose()
        self.presenter.on_create()
        self.presenter.on_cancel()
        self.presenter.on_shorts_finished(False)          # el proceso matado avisa tarde
        self.assertEqual(self.view.states()[0], StepState.FAILED)
        self.presenter.on_create()
        self.assertEqual(self.steps.calls, ["shorts", "cancelar", "shorts"])
        self.assertTrue(self.presenter.is_running())
        self.presenter.on_shorts_finished(True)
        self.assertEqual(self.view.states()[0], StepState.DONE)

    def test_shows_what_upload_all_will_do_only_with_a_video(self):
        self.presenter.on_plan_changed(PLAN)
        self.assertIsNone(self.view.plan)
        self._choose()
        self.presenter.on_plan_changed(PLAN)
        self.assertEqual(self.view.plan, PLAN)

    def test_the_plan_hides_while_creating_and_stays_while_uploading(self):
        self._choose()
        self.presenter.on_plan_changed(PLAN)
        self.presenter.on_create()
        self.presenter.on_plan_changed(PLAN)               # Publicar relee la salida a medias
        self.assertIsNone(self.view.plan)
        self.presenter.on_cancel()
        self.assertEqual(self.view.plan, PLAN)
        self.presenter.on_upload()
        self.assertEqual(self.view.plan, PLAN)

    def test_a_folder_is_not_for_the_buttons(self):
        self.presenter.on_context_changed(self.dir, self.dir / "salida")
        self.assertFalse(self.view.can_create or self.view.can_upload)
        self.presenter.on_create()
        self.presenter.on_upload()
        self.assertEqual(self.steps.calls, [])


if __name__ == "__main__":
    unittest.main()
