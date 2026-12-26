"""Tests de la capa de la app (`shorts_app`) sin Qt: servicios puros y presenter con fakes."""
from __future__ import annotations

import argparse
import contextlib
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import List, Optional

from shorts.analysis import VideoSignals
from shorts.cache import AnalysisCache
from shorts.cli import build_parser, settings_from_args
from shorts.config import AnalysisSettings
from shorts.ffmpeg import FFmpegError
from shorts_app.domain import (Engine, GenerationRequest, MomentsOverview, PinOptions, PinRequest, Progress,
                               Suggestion, VideoInfo, bucket_max, format_hms, intensity_profile, kind_segments, with_kinds, format_size, plan_pin_segments, suggest_moments)
from shorts_app.domain.chapters import (Chapter, ChapterKind, VideoChapters, build_chapters, format_timestamp,
                                        parse_timestamp, rename_boss)
from shorts_app.domain.pin_planning import MAX_CLIP, PinSignals, merge_segments, pins_outside, plan_pins
from shorts_app.presenters import ChaptersPresenter, CloseGuard, MainPresenter, PinsPresenter
from shorts_app.presenters.main_presenter import default_form_values
from shorts_app.services.contracts import (AnalysisLocator, AnalysisReuser, ChapterDetector, ChapterStore, PinStore, PreferencesStore, ShortsRunner, SuggestionProvider, SystemShell,
                                          VideoInspector)
from shorts_app.services.engine_command import engine_args, pins_job, validate
from shorts_app.services.chapter_detector import chapter_labels
from shorts_app.services.preferences import JsonChapterStore, JsonPinStore, JsonPreferencesStore
from shorts_app.services.progress_parser import ProgressParser
from shorts_app.pin_cutter import _render_all, build_parser as pins_parser
from shorts_app.services.cut_registry import REGISTRY_NAME, CutRegistry, clip_signature
from shorts_app.services.report_reader import PINS_REPORT_NAME, REPORT_NAME, read_report
from shorts_app.services.signals_lookup import find_signals, reuse_analysis


def _request(source: Path, **changes) -> GenerationRequest:
    base = GenerationRequest(source=source, output_dir=source.parent / "salida", kinds=("jefe", "cine"),
                             mode="blur", zoom=1.0, clip_duration=30, action_clips=3,
                             max_cinematic=60, prefix="NTE")
    return replace(base, **changes)


class _TempVideo(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.video = self.dir / "nte 1.mkv"
        self.video.write_bytes(b"x")

    def tearDown(self) -> None:
        self._tmp.cleanup()


class EngineCommandTest(_TempVideo):
    def test_best_shorts_reach_the_engine(self):
        request = _request(self.video, best_shorts=8, max_cinematics=1, max_dialogues=4)
        selection = settings_from_args(build_parser().parse_args(engine_args(request))).selection
        self.assertEqual((selection.max_shorts, selection.max_cinematics, selection.max_dialogues), (8, 1, 4))

    def test_scene_format_reaches_the_engine_and_is_blur_by_default(self):
        from shorts_app.presenters.main_presenter import _form_from_dict
        request = _request(self.video, mode="crop", scene_mode="blur")
        render = settings_from_args(build_parser().parse_args(engine_args(request))).render
        self.assertEqual((render.mode, render.scene_mode), ("crop", "blur"))
        form = _form_from_dict({"mode": "crop"})           # preferencias de antes de la opción
        self.assertEqual((form.mode_for("accion"), form.mode_for("jefe")), ("crop", "crop"))
        self.assertEqual((form.mode_for("cine"), form.mode_for("dialogo")), ("blur", "blur"))

    def test_voice_subtitles_reach_the_engine_and_are_on_by_default(self):
        from shorts_app.presenters.main_presenter import _form_from_dict
        on = settings_from_args(build_parser().parse_args(engine_args(_request(self.video, subtitles=True))))
        off = settings_from_args(build_parser().parse_args(engine_args(_request(self.video))))
        self.assertEqual((on.speech.subtitles, off.speech.subtitles), (True, False))
        self.assertTrue(_form_from_dict({"mode": "crop"}).subtitles)   # preferencias de antes

    def test_your_exclamations_reach_the_engine(self):
        mine = settings_from_args(build_parser().parse_args(engine_args(_request(self.video, reaction_words="ostras, vaya"))))
        default = settings_from_args(build_parser().parse_args(engine_args(_request(self.video))))
        none = settings_from_args(build_parser().parse_args(engine_args(_request(self.video, reaction_words=""))))
        self.assertEqual(mine.scoring.reaction_words, ("ostras", "vaya"))
        self.assertIn("backflip", default.scoring.reaction_words)
        self.assertEqual(none.scoring.reaction_words, ())

    def test_app_proposes_only_the_best_by_default(self):
        from shorts_app.presenters.main_presenter import DEFAULT_BEST_SHORTS, _form_from_dict
        self.assertGreater(DEFAULT_BEST_SHORTS, 0)
        self.assertEqual(_form_from_dict({}).best_shorts, DEFAULT_BEST_SHORTS)
        self.assertEqual(_form_from_dict({"best_shorts": -3}).best_shorts, DEFAULT_BEST_SHORTS)

    def test_args_round_trip_through_engine_parser(self):
        request = _request(self.video, dry_run=True, zoom=1.4, mode="crop", encoder="h264_nvenc")
        settings = settings_from_args(build_parser().parse_args(engine_args(request)))
        self.assertEqual(settings.kinds, frozenset({"jefe", "cine"}))
        self.assertEqual(settings.prefix, "NTE")
        self.assertTrue(settings.dry_run)
        self.assertEqual(settings.render.mode, "crop")
        self.assertEqual(settings.render.encoder, "h264_nvenc")
        self.assertAlmostEqual(settings.render.zoom, 1.4)

    def test_valid_request(self):
        self.assertIsNone(validate(_request(self.video)))

    def test_engine_rules_are_reused(self):
        self.assertIn("--duracion", validate(_request(self.video, clip_duration=500)))

    def test_missing_source_and_empty_kinds(self):
        self.assertIn("No existe", validate(_request(self.dir / "no.mkv")))
        self.assertIsNotNone(validate(_request(self.video, kinds=())))
        self.assertIsNotNone(validate(_request(self.video, prefix="  ")))


class ProgressParserTest(unittest.TestCase):
    def test_analysis_then_render(self):
        parser = ProgressParser()
        lines = ["", "[1/1] nte 1.mkv", "  Duración: 146 min. Analizando...", "    40 %",
                 "  Clips: 2 jefe, 1 cine", "  0:12:30 (30 s) -> A.mp4", "  0:20:00 (40 s) -> B.mp4"]
        out = [parser.feed(line) for line in lines]
        self.assertIsNone(out[0])
        self.assertIsNone(out[1].percent)
        self.assertEqual(out[3], Progress("Analizando el vídeo…", 40))
        self.assertEqual(out[4].stage, "3 clips encontrados")
        self.assertEqual(out[5], Progress("1 de 3 clips hechos", 33))
        self.assertEqual(out[6], Progress("2 de 3 clips hechos", 66))

    def test_montage_steps_show_progress(self):
        parser = ProgressParser()
        self.assertEqual(parser.feed("  Montando 25 trozos: transiciones, 3 cámaras lentas, rótulos y color…"),
                         Progress("Montando 25 trozos: efectos…", 0))
        self.assertEqual(parser.feed("  Paso: Efectos (5/25)"), Progress("Montando: efectos 5 de 25", 20))
        self.assertEqual(parser.feed("  Paso: Uniendo (1/1)"), Progress("Montando: uniendo 1 de 1", 100))

    def test_parallel_render_with_encoder_and_errors(self):
        parser = ProgressParser()
        for line in ("[1/1] nte 1.mkv", "  Clips: 2 jefe, 1 cine"):
            parser.feed(line)
        self.assertEqual(parser.feed("  Codificador: h264_nvenc").stage, "Generando 3 clips con h264_nvenc…")
        parser.feed("  0:20:00 (40 s) -> B.mp4")                     # terminan en cualquier orden
        self.assertEqual(parser.feed("  ERROR en A.mp4: fallo").percent, 66)
        last = parser.feed("  0:12:30 (30 s) -> C.mp4")
        self.assertEqual(last, Progress("3 de 3 clips hechos (h264_nvenc)", 100))

    def test_a_finished_step_never_stays_at_100(self):
        """Rezi (25 dic, Apex 78): media hora en «Analizando el vídeo… 100 %» mientras leía las bajas."""
        feed = ProgressParser().feed
        self.assertEqual(feed("    100 %"), Progress("Terminando el análisis…", None))
        self.assertEqual(feed("  Usando el análisis guardado (caché)."), Progress("Usando el análisis guardado…", None))
        self.assertEqual(feed("  Buscando tus bajas en pantalla..."), Progress("Leyendo tus bajas en pantalla…", None))
        self.assertEqual(feed("  Tus bajas: 73/146 trozos leídos."), Progress("Leyendo tus bajas: 73 de 146", 50))
        for line in ("  Tus bajas: 146/146 trozos leídos.", "  Tus bajas: 27 en 0:38:10.", "  Tus bajas: 27 (ya leídas)."):
            self.assertEqual(feed(line), Progress("Eligiendo los mejores momentos…", None), line)
        self.assertEqual(feed("  Pasando tu voz a texto (pista 3)..."), Progress("Pasando tu voz a texto…", None))
        self.assertEqual(feed("  Tu voz: 40 %"), Progress("Pasando tu voz a texto…", 40))
        self.assertIsNone(feed("  Tu voz: 100 %").percent)
        self.assertIsNone(feed("  Paso: Transiciones (24/24)").percent)       # queda unirlo todo
        self.assertEqual(feed("  Uniendo 12 trozos…"), Progress("Uniendo los trozos…", None))

    def test_waiting_for_youtube_is_said(self):
        from shorts_app.services.upload_progress import UploadProgressParser
        line = "Esperando a que YouTube procese 3 vídeos para ponerles la miniatura…"
        self.assertEqual(UploadProgressParser().feed(line), Progress(line, None))

    def test_several_videos_and_unknown_lines(self):
        parser = ProgressParser()
        self.assertTrue(parser.feed("[2/3] b.mkv").stage.startswith("Vídeo 2 de 3"))
        self.assertIsNone(parser.feed("algo que el motor imprima en el futuro"))


class ReportReaderTest(_TempVideo):
    def test_reads_engine_csv(self):
        (self.dir / REPORT_NAME).write_text(
            "video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\n"
            "nte 1.mkv;NTE_1_jefe01_00h12m30s.mp4;jefe;0:12:30;0:13:00;30;;\n",
            encoding="utf-8-sig")
        clips = read_report(self.dir)
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0].kind, "jefe")
        self.assertEqual(clips[0].duration_s, 30)
        self.assertEqual(clips[0].file, self.dir / "NTE_1_jefe01_00h12m30s.mp4")
        self.assertFalse(clips[0].exists)

    def test_missing_report(self):
        self.assertEqual(read_report(self.dir / "nada"), [])

    def test_short_rows_and_bad_encoding_do_not_break(self):
        (self.dir / REPORT_NAME).write_text(
            "video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\nnte 1.mkv;a.mp4;jefe\n;;\n",
            encoding="utf-8-sig")
        clips = read_report(self.dir)
        self.assertEqual([(c.file.name, c.duration_s, c.end) for c in clips], [("a.mp4", 0, "")])
        (self.dir / REPORT_NAME).write_bytes(b"\xff\xfe\x00roto")
        self.assertEqual(read_report(self.dir), [])


# --- fakes para el presenter ----------------------------------------------------------------
class FakeView:
    def __init__(self) -> None:
        self.values = default_form_values()
        self.errors: List[str] = []
        self.output: Optional[Path] = None
        self.running = False
        self.results = None
        self.progress: List[Progress] = []
        self.log: List[str] = []
        self.info: Optional[VideoInfo] = None
        self.answer = True

    def form_values(self): return self.values
    def set_form_values(self, values): self.values = values
    def show_source(self, path, is_folder, detail): self.source = (path, is_folder, detail)
    def show_video_info(self, info): self.info = info
    def show_output_dir(self, path): self.output = path
    def set_browse_directory(self, path): self.browse = path
    def set_running(self, running): self.running = running
    def show_progress(self, progress): self.progress.append(progress)
    def append_log(self, line): self.log.append(line)
    def clear_log(self): self.log.clear()
    def show_results(self, clips): self.results = clips
    def show_error(self, message): self.errors.append(message)
    def confirm(self, question): return self.answer
    def set_status(self, message, error=False): self.status = (message, error)
    def show_analysis_status(self, ready, text): self.analysis = (ready, text)


class FakeRunner(ShortsRunner):
    def __init__(self) -> None:
        super().__init__()
        self.request = None
        self.cancelled = False

    def start(self, job): self.request = job
    def cancel(self): self.cancelled = True
    def is_running(self): return self.request is not None and not self.cancelled


class FakeInspector(VideoInspector):
    def inspect(self, video, on_done): on_done(VideoInfo(video, 60, 1), "")


class MemoryPrefs(PreferencesStore):
    def __init__(self, data=None): self.data = data or {}
    def load_section(self, name): return dict(self.data.get(name, {}))
    def save_section(self, name, values): self.data[name] = values


class FakeShell(SystemShell):
    def __init__(self): self.opened = []
    def open_path(self, path): self.opened.append(path)


class FakeReuser(AnalysisReuser):
    def __init__(self, runner): self.runner, self.calls = runner, []
    def prepare(self, source, output_dir):
        self.calls.append((source, output_dir, self.runner.request is None))   # ¿antes de arrancar?
        return ["Reutilizando el análisis"]


class FakeLocator(AnalysisLocator):
    def __init__(self): self.found = None
    def locate(self, video, output_dir): return self.found


class MainPresenterTest(_TempVideo):
    def _presenter(self, prefs=None):
        self.view, self.runner, self.prefs, self.shell = FakeView(), FakeRunner(), prefs or MemoryPrefs(), FakeShell()
        self.reuser = FakeReuser(self.runner)
        self.locator = FakeLocator()
        presenter = MainPresenter(self.view, self.runner, FakeInspector(), self.prefs, self.shell, self.reuser,
                                  self.locator)
        presenter.start()
        return presenter

    def test_selecting_a_video_proposes_output_and_shows_info(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        self.assertEqual(self.view.output, self.dir / "shorts_salida" / "nte 1")   # una carpeta por vídeo
        self.assertEqual(self.view.info.duration_s, 60)

    def test_manual_output_is_kept_when_changing_video(self):
        p = self._presenter()
        p.on_output_selected(self.dir / "mis_shorts")
        p.on_source_selected(self.video)
        self.assertEqual(self.view.output, self.dir / "mis_shorts" / "nte 1")

    def test_each_video_in_its_own_folder_but_old_outputs_are_kept(self):
        """Rezi (19 dic): «que cree una carpeta nueva con el nombre del vídeo y ahí dentro
        genere todo»."""
        from shorts_app.presenters.main_presenter import video_output
        base = self.dir / "shorts_salida"
        self.assertEqual(video_output(base, self.video), base / "nte 1")
        self.assertEqual(video_output(base / "nte 1", self.video), base / "nte 1")    # ya es la suya
        self.assertEqual(video_output(base, None), base)                              # lote: la elegida
        (base / ".cache").mkdir(parents=True)
        (base / ".cache" / "nte 1.abc.json").write_text("{}")                         # salida de antes
        self.assertEqual(video_output(base, self.video), base)
        (base / "nte 1").mkdir()                                                       # ya tiene la suya
        self.assertEqual(video_output(base, self.video), base / "nte 1")

    def test_shows_whether_the_video_is_analyzed(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        self.assertEqual(self.view.analysis[0], False)
        self.locator.found = self.dir / "shorts_salida_v20"
        p.on_output_selected(self.dir / "otra")
        self.assertEqual(self.view.analysis, (True, "Analizado (guardado en shorts_salida_v20)."))
        p.on_source_selected(self.dir)                       # una carpeta: no aplica
        self.assertIsNone(self.view.analysis[0])

    def test_analyze_runs_the_engine_without_generating_and_with_the_image(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        self.view.values = replace(self.view.values, kinds=(), audio_only=True)
        p.on_analyze()
        args = list(self.runner.request.args)
        self.assertIn("--solo-analizar", args)
        self.assertNotIn("--solo-audio", args)
        self.assertEqual(self.view.errors, [])

    def test_remembers_where_outputs_go_for_next_time(self):
        p = self._presenter()
        (self.dir / "Shorts").mkdir()
        p.on_output_selected(self.dir / "Shorts" / "shorts_salida_v20")
        again = self._presenter(self.prefs)                 # otra sesión, mismas preferencias
        again.on_source_selected(self.video)
        self.assertEqual(self.view.output, self.dir / "Shorts" / "shorts_salida_v20" / "nte 1")

    def test_rejects_non_video_and_empty_folder(self):
        p = self._presenter()
        (self.dir / "notas.txt").write_text("x")
        p.on_source_selected(self.dir / "notas.txt")
        empty = self.dir / "vacia"
        empty.mkdir()
        p.on_source_selected(empty)
        self.assertEqual(len(self.view.errors), 2)

    def test_generate_builds_request_from_form(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        self.view.values = replace(self.view.values, kinds=("accion",), prefix=" NTE ")
        p.on_generate()
        self.assertTrue(self.view.running)
        job = self.runner.request
        self.assertEqual(job.engine, Engine.AUTO)
        args = list(job.args)
        self.assertEqual(args[args.index("-t") + 1], "accion")
        self.assertEqual(args[args.index("--prefijo") + 1], "NTE")

    def test_tells_listeners_when_a_generation_starts_but_not_an_analysis(self):
        p = self._presenter()
        started = []
        p.add_started_listener(started.append)      # los montajes empiezan a buscar carteles ya
        p.on_source_selected(self.video)
        p.on_analyze()
        self.runner.cancelled, self.runner.request = True, None
        self.runner.on_finished(0)
        self.runner.cancelled = False
        p.on_generate()
        self.assertEqual(started, [self.video])

    def test_tells_listeners_when_shorts_are_generated_but_not_after_analysis(self):
        p = self._presenter()
        generated, finished = [], []
        p.add_generated_listener(lambda video, out: generated.append((video, out)) or "Creando montajes…")
        p.add_finished_listener(finished.append)      # el botón único de inicio sigue con el resumen
        p.on_source_selected(self.video)
        out = self.dir / "shorts_salida" / "nte 1"
        out.mkdir(parents=True)
        (out / REPORT_NAME).write_text("video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\n"
                                       "v.mkv;S_1.mp4;jefe;0:00:10;0:00:40;30;;\n", encoding="utf-8-sig")
        p.on_analyze()
        self.runner.cancelled = True
        self.runner.on_finished(0)
        self.assertEqual(generated, [])                     # solo analizar: no hay Shorts nuevos
        self.runner.cancelled, self.runner.request = False, None
        p.on_generate()
        self.runner.cancelled = True
        self.runner.on_finished(1)
        self.assertEqual(generated, [])                     # falló
        self.runner.cancelled, self.runner.request = False, None
        p.on_generate()
        self.runner.cancelled = True
        self.runner.on_finished(0)
        self.assertEqual(generated, [(self.video, out)])
        self.assertEqual(self.view.status, ("Listo: 1 Shorts. Creando montajes…", False))
        self.assertEqual(finished, [False, True])           # el análisis no cuenta
        (out / REPORT_NAME).write_text("video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\n",
                                       encoding="utf-8-sig")
        self.runner.cancelled, self.runner.request = False, None
        p.on_generate()
        self.runner.cancelled = True
        self.runner.on_finished(0)
        self.assertEqual(len(generated), 2)                 # sin Shorts: los montajes, igual
        self.assertEqual(p.shorts_made, 0)

    def test_reuses_saved_analysis_before_starting_the_engine(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        p.on_generate()
        self.assertEqual(self.reuser.calls, [(self.video, self.dir / "shorts_salida" / "nte 1", True)])
        self.assertIn("Reutilizando el análisis", self.view.log)

    def test_audio_only_does_not_reuse(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        self.view.values = replace(self.view.values, audio_only=True, kinds=("accion",))
        p.on_generate()
        self.assertEqual(self.reuser.calls, [])

    def test_generate_without_video_or_with_invalid_form(self):
        p = self._presenter()
        p.on_generate()
        p.on_source_selected(self.video)
        self.view.values = replace(self.view.values, kinds=())
        p.on_generate()
        self.assertEqual(len(self.view.errors), 2)
        self.assertIsNone(self.runner.request)

    def test_engine_output_updates_progress_and_results(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        p.on_generate()
        self.runner.on_output("    50 %")
        self.assertEqual(self.view.progress[-1].percent, 50)
        self.runner.request = None  # el proceso terminó
        self.runner.on_finished(0)
        self.assertFalse(self.view.running)
        self.assertEqual(self.view.results, [])

    def test_cancel_asks_first(self):
        p = self._presenter()
        p.on_source_selected(self.video)
        p.on_generate()
        self.view.answer = False
        p.on_cancel()
        self.assertFalse(self.runner.cancelled)
        self.view.answer = True
        p.on_cancel()
        self.assertTrue(self.runner.cancelled)

    def test_preferences_are_restored_and_saved(self):
        prefs = MemoryPrefs({"general": {"opciones": {"prefix": "LOTF", "kinds": ["jefe", "raro"], "obsoleta": 1}}})
        p = self._presenter(prefs)
        self.assertEqual(self.view.values.prefix, "LOTF")
        self.assertEqual(self.view.values.kinds, ("jefe",))
        p.on_source_selected(self.video)
        p.save_preferences()
        self.assertEqual(prefs.data["general"]["ultima_carpeta"], str(self.dir))

    def test_open_clip_only_if_it_exists(self):
        p = self._presenter()
        p.on_open_clip(self.video)
        p.on_open_clip(self.dir / "no.mp4")
        self.assertEqual(self.shell.opened, [self.video])
        self.assertEqual(len(self.view.errors), 1)


class FormattingTest(unittest.TestCase):
    def test_hms_and_size(self):
        self.assertEqual(format_hms(3723.45), "1:02:03")
        self.assertEqual(format_hms(3723.45, tenths=True), "1:02:03.4")
        self.assertEqual(format_hms(-3), "0:00:00")
        self.assertEqual(format_size(500), "500 B")
        self.assertEqual(format_size(65 * 1024 ** 3), "65.0 GB")


class PinPlanningTest(unittest.TestCase):
    def test_window_around_pin(self):
        self.assertEqual(plan_pin_segments([100.4], 20, 10, 600), [(80, 111)])

    def test_clamped_to_video_and_too_short_dropped(self):
        self.assertEqual(plan_pin_segments([5], 20, 10, 600), [(0, 16)])
        self.assertEqual(plan_pin_segments([1], 0, 2, 600), [])

    def test_overlapping_pins_merge(self):
        self.assertEqual(plan_pin_segments([100, 115, 300], 20, 10, 600), [(80, 126), (280, 311)])

    def test_snaps_to_nearest_cut_but_keeps_the_pin(self):
        cuts = [0.0] * 600
        cuts[78] = cuts[113] = 1.0
        self.assertEqual(plan_pin_segments([100], 20, 10, 600, cuts), [(78, 113)])
        cuts = [0.0] * 600
        cuts[101] = 1.0          # corte justo después del pin: el inicio no puede saltarse el pin
        self.assertEqual(plan_pin_segments([100], 2, 10, 600, cuts)[0][0], 98)

    def test_without_cuts_nearby_nothing_moves(self):
        cuts = [0.0] * 600
        cuts[50] = 1.0
        self.assertEqual(plan_pin_segments([100], 20, 10, 600, cuts), [(80, 111)])


class SmartPinTest(unittest.TestCase):
    def _signals(self, peaks=(), loud_until=None):
        loud = [-30.0] * 1200
        for t in peaks:
            loud[t] = -16.0
        if loud_until:
            for t in range(*loud_until):
                loud[t] = -24.0
        return PinSignals.build(loudness_db=loud)

    def test_moves_to_strong_moment_near_pin(self):
        planned = plan_pins([500], 20, 10, 1200, self._signals(peaks=[508]), search=15)[0]
        self.assertEqual(planned.moment, 508)
        self.assertEqual(planned.segment, (480, 519))   # incluye el pin y el momento

    def test_no_clear_peak_keeps_the_pin(self):
        planned = plan_pins([500], 20, 10, 1200, self._signals(peaks=[560]), search=15)[0]
        self.assertEqual((planned.moment, planned.segment), (500, (480, 511)))

    def test_without_search_fixed_window(self):
        planned = plan_pins([500], 20, 10, 1200, self._signals(peaks=[508]), search=0)[0]
        self.assertEqual(planned.moment, 500)

    def test_reaction_extends_the_end(self):
        planned = plan_pins([500], 20, 10, 1200, self._signals(loud_until=(505, 530)), search=0)[0]
        self.assertEqual(planned.segment, (480, 519))   # +8 s como mucho

    def test_never_longer_than_a_short(self):
        planned = plan_pins([500], 120, 120, 1200)[0]
        self.assertLessEqual(planned.segment[1] - planned.segment[0], MAX_CLIP)
        self.assertTrue(planned.segment[0] <= 500 < planned.segment[1])

    def test_snapping_never_makes_a_clip_longer_than_a_short(self):
        cuts = [0.0] * 200
        cuts[97] = 1.0                               # corte 3 s antes del inicio ideal (100)
        cuts[162] = 1.0                              # y otro 2 s después del final ideal
        [planned] = plan_pins([130], 30, 29, 300, PinSignals(cuts=cuts))
        start, end = planned.segment
        self.assertLessEqual(end - start, MAX_CLIP)
        self.assertTrue(start <= 130 < end)

    def test_pins_after_the_end_are_left_out_and_reported(self):
        self.assertEqual([p.pin for p in plan_pins([100, 1000], 10, 10, 500)], [100])
        self.assertEqual(pins_outside([100, 1000, 500], 500), [500, 1000])

    def test_merge_respects_max_length(self):
        planned = plan_pins([100, 140], 20, 10, 1200)
        for start, end in merge_segments(planned):
            self.assertLessEqual(end - start, MAX_CLIP)


class PinsJobTest(_TempVideo):
    def test_args_round_trip_through_pin_cutter_parser(self):
        request = PinRequest(self.video, self.dir / "out", (30.0, 12.5), PinOptions(15, 5, snap=False, search=False),
                             "crop", 1.0, "NTE")
        job = pins_job(request)
        self.assertEqual(job.engine, Engine.PINS)
        args = pins_parser().parse_args(list(job.args))
        self.assertEqual(args.pin, [12.5, 30.0])
        self.assertEqual((args.antes, args.despues, args.sin_ajustar, args.sin_buscar, args.modo, args.codificador),
                         (15, 5, True, True, "crop", "auto"))


class MemoryPins(PinStore):
    def __init__(self): self.data = {}
    def load(self, video): return list(self.data.get(video, []))
    def save(self, video, pins): self.data[video] = list(pins)


class FakePinsView:
    def __init__(self) -> None:
        self.position = 0.0
        self.intensity = None
        self.options = PinOptions()
        self.pins: List[float] = []
        self.errors: List[str] = []
        self.video = None
        self.can_cut = (False, "")
        self.sought = None
        self.running = False
        self.results = None
        self.results_history = []
        self.answer = True

    def load_video(self, path): self.video = path
    def current_position(self): return self.position
    def seek(self, seconds): self.sought = seconds
    def show_pins(self, pins, windows): self.pins, self.windows = pins, windows
    def show_suggestions(self, suggestions, message):
        self.suggestions, self.suggestion_message = [s.second for s in suggestions], message
        self.suggestion_kinds = [s.kind for s in suggestions]
    def show_intensity(self, profile, deaths=(), segments=()):
        self.intensity, self.deaths, self.segments = profile, list(deaths), list(segments)
    def pin_options(self): return self.options
    def set_pin_options(self, options): self.options = options
    def set_running(self, running): self.running = running
    def set_can_cut(self, enabled, label): self.can_cut = (enabled, label)
    def show_progress(self, progress): self.progress = progress
    def append_log(self, line): pass
    def clear_log(self): pass
    def show_results(self, clips): self.results = clips; self.results_history.append(clips)
    def show_error(self, message): self.errors.append(message)
    def confirm(self, question): return self.answer


class FakeSuggester(SuggestionProvider):
    def __init__(self, result=None): self.result = result

    def overview(self, video, output_dir):
        if self.result is None:
            return None
        return MomentsOverview(self.result, intensity_profile([-30.0, -10.0, -30.0]))


class PinsPresenterTest(_TempVideo):
    def setUp(self) -> None:
        super().setUp()
        self.view, self.runner, self.store = FakePinsView(), FakeRunner(), MemoryPins()
        self.prefs = MemoryPrefs({"general": {"opciones": {"prefix": "X"}}})
        self.suggester = FakeSuggester()
        self.p = PinsPresenter(self.view, self.runner, self.store, self.prefs, FakeShell(), default_form_values,
                               self.suggester)
        self.p.start()

    def _load(self):
        self.p.on_context_changed(self.video, self.dir / "out")

    def test_pin_needs_a_video(self):
        self.p.on_add_pin()
        self.assertEqual(len(self.view.errors), 1)

    def test_add_sorted_dedupe_and_persist(self):
        self._load()
        for position in (50.0, 10.0, 50.4):
            self.view.position = position
            self.p.on_add_pin()
        self.assertEqual(self.view.pins, [10.0, 50.0])
        self.assertEqual(self.store.data[self.video], [10.0, 50.0])
        self.assertEqual(self.view.can_cut, (True, "Recortar 2 pines"))
        self.assertEqual(self.view.windows, [(0, 21), (30, 61)])

    def test_pins_are_restored_per_video(self):
        self.store.data[self.video] = [42.0]
        self._load()
        self.assertEqual(self.view.pins, [42.0])
        self.p.on_context_changed(None, self.dir / "out")   # carpeta: sin vídeo
        self.assertEqual(self.view.pins, [])
        self.assertFalse(self.view.can_cut[0])

    def test_remove_clear_and_jump(self):
        self._load()
        for position in (30.0, 60.0):
            self.view.position = position
            self.p.on_add_pin()
        self.p.on_jump_to_pin(1)
        self.assertEqual(self.view.sought, 60.0 - PinOptions().before)
        self.p.on_remove_pin(0)
        self.assertEqual(self.view.pins, [60.0])
        self.p.on_clear_pins()
        self.assertEqual(self.view.pins, [])

    def test_cut_launches_pin_job_with_form_render_options(self):
        self._load()
        self.view.position = 30.0
        self.p.on_add_pin()
        self.p.on_cut()
        self.assertTrue(self.view.running)
        self.assertEqual(self.runner.request.engine, Engine.PINS)
        self.assertIn("--pin", self.runner.request.args)
        self.assertEqual(self.prefs.data["general"], {"opciones": {"prefix": "X"}})   # no pisa otras secciones
        self.assertIn("pines", self.prefs.data)
        self.runner.request = None
        self.runner.on_finished(0)
        self.assertFalse(self.view.running)
        self.assertEqual(self.view.results, [])


    def test_without_analysis_explains_how_to_get_suggestions(self):
        self._load()
        self.assertEqual(self.view.suggestions, [])
        self.assertIn("Analizar el vídeo", self.view.suggestion_message)

    def test_intensity_is_shown_only_with_analysis(self):
        self._load()
        self.assertIsNone(self.view.intensity)
        self.suggester.result = [Suggestion(100, 9.0)]
        self.p.on_context_changed(self.video, self.dir / "out2")
        self.assertEqual(self.view.intensity.seconds, 3)

    def test_navigate_suggestions(self):
        self.suggester.result = [Suggestion(100, 9.0), Suggestion(300, 6.0)]
        self._load()
        self.assertEqual(self.view.suggestions, [100, 300])
        self.p.on_next_suggestion()
        self.assertEqual(self.view.sought, 95)
        self.view.position = 95
        self.p.on_next_suggestion()
        self.assertEqual(self.view.sought, 295)
        self.view.position = 295
        self.p.on_previous_suggestion()
        self.assertEqual(self.view.sought, 95)


    def test_context_change_during_a_cut_waits_and_results_use_the_job_output(self):
        self._load()
        self.view.position = 30.0
        self.p.on_add_pin()
        self.p.on_cut()
        other = self.dir / "otro.mkv"
        other.write_bytes(b"x")
        self.p.on_context_changed(other, self.dir / "otra_salida")
        self.assertEqual(self.view.video, self.video)      # no cambia en mitad del recorte
        (self.dir / "out").mkdir()
        (self.dir / "out" / PINS_REPORT_NAME).write_text(
            "video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\nv;a.mp4;pin;0:00:10;0:00:40;30;;\n",
            encoding="utf-8-sig")
        self.runner.request = None
        self.runner.on_finished(0)
        self.assertEqual(self.view.video, other)           # se aplica al terminar…
        self.assertEqual(self.view.pins, [])
        shown = [c.file for clips in self.view.results_history for c in clips]
        self.assertIn(self.dir / "out" / "a.mp4", shown)   # …tras enseñar lo recortado en SU salida


    def test_changing_only_the_output_shows_that_folder_clips(self):
        self._load()
        other = self.dir / "otra_salida"
        other.mkdir()
        (other / PINS_REPORT_NAME).write_text(
            "video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\nv;b.mp4;pin;0:00:10;0:00:40;30;;\n",
            encoding="utf-8-sig")
        self.p.on_context_changed(self.video, other)
        self.assertEqual([c.file for c in self.view.results], [other / "b.mp4"])


class SuggestionKindsTest(unittest.TestCase):
    def test_each_suggestion_gets_the_kind_of_its_second(self):
        kinds = ["explorar"] * 10 + ["jefe"] * 10
        found = with_kinds([Suggestion(3, 5.0), Suggestion(12, 9.0), Suggestion(40, 7.0)], kinds)
        self.assertEqual([s.kind for s in found], ["explorar", "jefe", "explorar"])   # fuera: se queda igual
        self.assertEqual([s.score for s in found], [5.0, 9.0, 7.0])


class KindSegmentsTest(unittest.TestCase):
    def test_runs_of_the_same_kind_without_exploring(self):
        kinds = ["explorar"] * 3 + ["cine"] * 2 + ["jefe"] * 4 + ["explorar"] + ["cine"]
        self.assertEqual(kind_segments(kinds), [(3, 5, "cine"), (5, 9, "jefe"), (10, 11, "cine")])
        self.assertEqual(kind_segments([]), [])


class IntensityTest(unittest.TestCase):
    def test_volume_is_normalised_and_peaks_stand_out_from_their_surroundings(self):
        loud = [-30.0] * 600
        loud[300] = -14.0                        # golpe en un tramo tranquilo: pico
        for t in range(400, 500):                # música alta un rato: volumen, no picos
            loud[t] = -14.0
        profile = intensity_profile(loud)
        self.assertEqual(profile.seconds, 600)
        self.assertEqual(profile.volume[300], 1.0)
        self.assertEqual(profile.volume[10], 0.0)
        self.assertEqual(profile.peaks[300], 1.0)
        self.assertEqual(profile.peaks[450], 0.0)
        self.assertTrue(all(0.0 <= v <= 1.0 for v in profile.volume + profile.peaks))

    def test_empty_analysis(self):
        self.assertEqual(intensity_profile([]).seconds, 0)

    def test_bucket_max_keeps_short_spikes(self):
        values = [0.0] * 1000
        values[517] = 0.9
        columns = bucket_max(values, 10)
        self.assertEqual(len(columns), 10)
        self.assertEqual(columns[5], 0.9)
        self.assertEqual(bucket_max([0.2, 0.4], 5), [0.2, 0.2, 0.2, 0.4, 0.4])   # más columnas que segundos
        self.assertEqual(bucket_max([], 4), [])


class SuggestionsTest(unittest.TestCase):
    def test_finds_loud_spikes_against_local_baseline(self):
        loud = [-30.0] * 1200
        loud[300] = -18.0                       # golpe: 12 dB sobre lo normal
        loud[700] = -24.0                       # algo más flojo
        for t in range(900, 1000):              # un tramo entero de música alta: no es un pico
            loud[t] = -15.0
        result = [s.second for s in suggest_moments(loud)]
        self.assertEqual(result[:2], [300, 700])
        self.assertTrue(all(not 905 <= t <= 995 for t in result))

    def test_image_change_breaks_ties_and_min_gap(self):
        loud = [-30.0] * 1200
        loud[300] = loud[320] = -22.0
        scene = [0.1] * 1200
        scene[320] = 0.9
        result = [s.second for s in suggest_moments(loud, scene)]
        self.assertIn(320, result)
        self.assertNotIn(300, result)           # a menos de min_gap del mejor

    def test_short_or_flat_video(self):
        self.assertEqual(suggest_moments([-30.0] * 30), [])
        self.assertEqual(suggest_moments([-30.0] * 1200), [])


class CloseGuardTest(unittest.TestCase):
    class Part:
        def __init__(self, busy): self.busy, self.cancelled, self.saved = busy, False, False
        def is_busy(self): return self.busy
        def cancel(self): self.cancelled = True
        def save_preferences(self): self.saved = True

    def test_asks_once_and_cancels_only_busy_parts(self):
        questions = []
        a, b = self.Part(True), self.Part(False)
        guard = CloseGuard(lambda q: questions.append(q) or True, [a, b])
        self.assertTrue(guard.can_close())
        self.assertEqual(len(questions), 1)
        self.assertTrue(a.cancelled and not b.cancelled and a.saved and b.saved)

    def test_refusing_keeps_everything_running(self):
        a = self.Part(True)
        self.assertFalse(CloseGuard(lambda q: False, [a]).can_close())
        self.assertFalse(a.cancelled or a.saved)

    def test_nothing_running_closes_without_asking(self):
        a = self.Part(False)
        self.assertTrue(CloseGuard(lambda q: self.fail("no debe preguntar"), [a]).can_close())


class ReuseAnalysisTest(_TempVideo):
    def test_copies_analysis_from_another_output_next_to_the_video(self):
        old = AnalysisCache(self.dir / "shorts_salida_v18" / ".cache", AnalysisSettings())
        old.save(self.video, VideoSignals(duration=3, loudness_db=[-30.0, -20.0, -30.0]))
        new_output = self.dir / "shorts_salida"
        messages = reuse_analysis(self.video, new_output)
        self.assertEqual(len(messages), 1)
        self.assertIn("shorts_salida_v18", messages[0])
        copied = AnalysisCache(new_output / ".cache", AnalysisSettings()).load(self.video)
        self.assertEqual(copied.loudness_db, [-30.0, -20.0, -30.0])
        self.assertEqual(reuse_analysis(self.video, new_output), [])   # ya estaba: no repite

    def test_nothing_to_reuse(self):
        self.assertEqual(reuse_analysis(self.video, self.dir / "salida"), [])

    def test_finds_analysis_one_folder_deeper_or_next_to_the_chosen_output(self):
        signals = VideoSignals(duration=1, loudness_db=[-30.0])
        AnalysisCache(self.dir / "Shorts" / "shorts_salida_v20" / ".cache", AnalysisSettings()).save(self.video, signals)
        self.assertIsNotNone(find_signals(self.video, None))                       # Videos/Shorts/salida
        elsewhere = self.dir / "otro_disco"
        AnalysisCache(elsewhere / "v1" / ".cache", AnalysisSettings()).save(self.video, signals)
        found = find_signals(self.video, elsewhere / "v2")
        self.assertIsNotNone(found)

    def test_video_gone_means_no_analysis(self):
        AnalysisCache(self.dir / "salida" / ".cache", AnalysisSettings()).save(
            self.video, VideoSignals(duration=1, loudness_db=[-30.0]))
        self.video.unlink()
        self.assertIsNone(find_signals(self.video, self.dir / "salida"))


class FakeRenderer:
    """Escribe un archivo en vez de llamar a ffmpeg; `fail` = nombres que fallan."""

    class encoder:
        name = "libx264"

    def __init__(self, fail=()):
        self.rendered: List[str] = []
        self.fail = set(fail)

    def render(self, source, clip, destination, subtitles="", audio_track=0):
        if any(destination.name.startswith(Path(f).stem) for f in self.fail):
            raise FFmpegError("roto")
        destination.parent.mkdir(parents=True, exist_ok=True)   # como ClipRenderer
        destination.write_bytes(b"mp4")
        self.rendered.append(destination.name)


class IncrementalCutTest(_TempVideo):
    def _args(self, **changes):
        base = dict(video=self.video, salida=self.dir / "out", prefijo="NTE", modo="blur", zoom=1.0, rehacer=False)
        return argparse.Namespace(**{**base, **changes})

    def _cut(self, segments, renderer=None, **changes):
        renderer = renderer or FakeRenderer()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rows = _render_all(renderer, self._args(**changes), segments, workers=2)
        return renderer, rows, out.getvalue()

    def test_only_new_or_changed_clips_are_rendered(self):
        first, rows, _ = self._cut([(10, 40), (100, 130)])
        self.assertEqual(len(first.rendered), 2)
        self.assertEqual(len(rows), 2)
        again, rows, log = self._cut([(10, 40), (100, 130), (200, 230)])
        self.assertEqual(again.rendered, ["NTE_1_pin03_00h03m20s.mp4"])
        self.assertEqual(len(rows), 3)                                  # el informe lista los 3
        self.assertEqual(log.count("ya estaba recortado"), 2)
        self.assertFalse(list((self.dir / "out").glob("*.parcial.mp4")))  # renombrado al terminar

    def test_a_pin_in_the_middle_renames_the_following_clips(self):
        self._cut([(10, 40), (300, 330)])
        old_second = (self.dir / "out" / "NTE_1_pin02_00h05m00s.mp4")
        old_second.write_bytes(b"segundo")
        again, rows, _ = self._cut([(10, 40), (100, 130), (300, 330)])
        self.assertEqual(again.rendered, ["NTE_1_pin02_00h01m40s.mp4"])   # solo el nuevo
        self.assertFalse(old_second.exists())
        self.assertEqual((self.dir / "out" / "NTE_1_pin03_00h05m00s.mp4").read_bytes(), b"segundo")
        self.assertEqual(len(rows), 3)
        self.assertEqual(self._cut([(10, 40), (100, 130), (300, 330)])[0].rendered, [])

    def test_names_that_cross_are_swapped_safely(self):
        self._cut([(100, 130), (300, 330)])          # pin01 = 1:40, pin02 = 5:00
        out = self.dir / "out"
        (out / "NTE_1_pin01_00h01m40s.mp4").write_bytes(b"A")
        (out / "NTE_1_pin02_00h05m00s.mp4").write_bytes(b"B")
        again, _, _ = self._cut([(10, 40), (100, 130), (300, 330)])
        self.assertEqual(again.rendered, ["NTE_1_pin01_00h00m10s.mp4"])
        self.assertEqual((out / "NTE_1_pin02_00h01m40s.mp4").read_bytes(), b"A")
        self.assertEqual((out / "NTE_1_pin03_00h05m00s.mp4").read_bytes(), b"B")

    def test_format_change_or_missing_file_or_force_renders_again(self):
        self._cut([(10, 40)])
        self.assertEqual(len(self._cut([(10, 40)], modo="crop")[0].rendered), 1)
        self.assertEqual(len(self._cut([(10, 40)], modo="crop")[0].rendered), 0)
        (self.dir / "out" / "NTE_1_pin01_00h00m10s.mp4").unlink()
        self.assertEqual(len(self._cut([(10, 40)], modo="crop")[0].rendered), 1)
        self.assertEqual(len(self._cut([(10, 40)], modo="crop", rehacer=True)[0].rendered), 1)

    def test_a_failed_clip_is_reported_and_not_registered(self):
        renderer = FakeRenderer(fail=["NTE_1_pin02_00h01m40s.mp4"])
        _, rows, log = self._cut([(10, 40), (100, 130)], renderer)
        self.assertIn("ERROR en NTE_1_pin02_00h01m40s.mp4", log)
        self.assertEqual([r[1] for r in rows], ["NTE_1_pin01_00h00m10s.mp4"])
        self.assertFalse(CutRegistry(self.dir / "out").is_done(
            "NTE_1_pin02_00h01m40s.mp4", clip_signature(self.video, 100, 130, "blur", 1.0)))
        self.assertEqual(len(self._cut([(10, 40), (100, 130)])[0].rendered), 1)   # se reintenta solo ese

    def test_another_video_with_the_same_times_is_not_reused(self):
        self._cut([(10, 40)])
        other = self.dir / "nte 1.mp4"     # mismo capítulo → mismo nombre de archivo
        other.write_bytes(b"x")
        self.assertEqual(len(self._cut([(10, 40)], video=other)[0].rendered), 1)

    def test_corrupt_registry_means_render_everything(self):
        (self.dir / "out").mkdir()
        (self.dir / "out" / REGISTRY_NAME).write_text("{roto")
        self.assertEqual(len(self._cut([(10, 40)])[0].rendered), 1)


class JsonPreferencesTest(_TempVideo):
    def test_sections_are_independent(self):
        store = JsonPreferencesStore(self.dir / "prefs.json")
        store.save_section("general", {"a": 1})
        store.save_section("pines", {"b": 2})
        self.assertEqual(store.load_section("general"), {"a": 1})
        self.assertEqual(store.load_section("nada"), {})

    def test_pin_store_round_trip(self):
        store = JsonPinStore(self.dir / "pines")
        self.assertEqual(store.load(self.video), [])
        store.save(self.video, [30.0, 12.5])
        self.assertEqual(store.load(self.video), [12.5, 30.0])
        self.assertEqual(store.load(self.dir / "otro.mkv"), [])

    def test_round_trip_and_corrupt_file(self):
        store = JsonPreferencesStore(self.dir / "sub" / "prefs.json")
        self.assertEqual(store.load_section("general"), {})
        store.save_section("general", {"a": "ñ"})
        self.assertEqual(store.load_section("general"), {"a": "ñ"})
        (self.dir / "sub" / "prefs.json").write_text("{roto")
        self.assertEqual(store.load_section("general"), {})


# --- capítulos de YouTube --------------------------------------------------------------------
E, C, D, J = ChapterKind.EXPLORE, ChapterKind.CINEMATIC, ChapterKind.DIALOGUE, ChapterKind.BOSS


def _labels(*runs):
    """_labels((E, 0, 100), (J, 1, 50)) → una etiqueta por segundo."""
    return [(kind, group) for kind, group, length in runs for _ in range(length)]


class BossAttemptsTest(unittest.TestCase):
    """Muerte = la barra desaparece y la pantalla se va a negro; el menú de pausa no cuenta."""

    def _signals(self, gaps):
        from shorts.analysis.signals import VideoSignals
        n = 400
        bar, bright = [1.0] * n, [0.5] * n
        for start, length, brightness in gaps:
            for t in range(start, start + length):
                bar[t], bright[t] = 0.0, brightness
        return VideoSignals(duration=n, loudness_db=[-30.0] * n, letterbox=[0.0] * n, boss_bar=bar,
                            boss_row=[5] * n, boss_seen_row=[5] * n, brightness=bright, fixed_edges=[0.0] * n)

    def test_black_gap_is_a_death_and_menu_gap_is_not(self):
        from shorts_app.services.chapter_detector import boss_attempts
        signals = self._signals([(100, 20, 0.3),     # menú de pausa: sin barra pero no negro
                                 (200, 10, 0.01)])   # muerte: negro
        labels = [(ChapterKind.BOSS, 1)] * 400
        attempts = boss_attempts(signals, labels)[1]
        self.assertEqual(attempts.deaths, [200])
        self.assertEqual(attempts.starts, [0, 210])
        self.assertEqual(attempts.last, 210)


class FinalAttemptTest(unittest.TestCase):
    E, B = (ChapterKind.EXPLORE, 0), (ChapterKind.BOSS, 7)

    def test_last_attempt_is_its_own_chapter_with_the_cross(self):
        labels = [self.E] * 60 + [self.B] * 300 + [self.E] * 60
        lines = [c.line for c in build_chapters(labels, final_attempts={7: 260})]
        self.assertEqual(lines, ["00:00 [🗺️] Explorando", "01:00 Jefe 1", "04:20 [❌] Jefe 1", "06:00 [🗺️] Explorando"])

    def test_single_attempt_marks_the_boss_chapter(self):
        labels = [self.E] * 60 + [self.B] * 300 + [self.E] * 60
        chapters = build_chapters(labels, final_attempts={7: 60})
        self.assertEqual([c.line for c in chapters][1], "01:00 [❌] Jefe 1")
        self.assertEqual(len(chapters), 3)

    def test_renaming_the_boss_renames_its_last_attempt_too(self):
        labels = [self.E] * 60 + [self.B] * 300 + [self.E] * 60
        chapters = rename_boss(build_chapters(labels, final_attempts={7: 260}), 1, "El Monarca")
        self.assertEqual([c.title for c in chapters][1:3], ["El Monarca", "El Monarca"])


class ChapterBuildTest(unittest.TestCase):
    def test_runs_become_chapters_with_default_names(self):
        chapters = build_chapters(_labels((E, 0, 275), (C, 0, 35), (J, 1, 105), (C, 0, 72), (J, 1, 800),
                                          (E, 0, 300), (J, 2, 200)))
        self.assertEqual([(c.start, c.icon, c.title) for c in chapters], [
            (0, "🗺️", "Explorando"), (275, "🎬", "Cinemática"), (310, "", "Jefe 1"), (415, "🎬", "Cinemática"),
            (487, "", "Jefe 1"), (1287, "🗺️", "Explorando"), (1587, "", "Jefe 2")])

    def test_short_pieces_join_the_longer_neighbour_and_first_starts_at_zero(self):
        chapters = build_chapters(_labels((C, 0, 12), (E, 0, 200), (C, 0, 8), (E, 0, 100), (D, 0, 40)))
        self.assertEqual([(c.start, c.kind) for c in chapters], [(0, E), (320, D)])

    def test_youtube_text_and_rules(self):
        video = VideoChapters(4000, (Chapter(0, "🗺️", "Castillo"), Chapter(275, "🎬", "Cinemática"),
                                     Chapter(3958, "", "El Monarca")))
        self.assertEqual(video.text.splitlines(), ["00:00 [🗺️] Castillo", "04:35 [🎬] Cinemática",
                                                   "01:05:58 El Monarca"])
        self.assertEqual(video.problems, [])
        short = VideoChapters(600, (Chapter(5, "", "A"), Chapter(100, "", " ")))
        problems = " ".join(short.problems)
        for expected in ("al menos 3", "00:00", "sin título"):
            self.assertIn(expected, problems)
        self.assertEqual(VideoChapters(600, (Chapter(0, "", "A"),)).text, "00:00 A")

    def test_timestamps(self):
        self.assertEqual(format_timestamp(275), "04:35")
        self.assertEqual(format_timestamp(3958), "01:05:58")
        self.assertEqual([parse_timestamp(t) for t in ("4:35", "04:35", "1:05:58", "  0:07 ", "4:75", "x", "1:65:00")],
                         [275, 275, 3958, 7, None, None, None])

    def test_renaming_a_boss_renames_the_rest_of_that_fight_only(self):
        chapters = build_chapters(_labels((J, 1, 100), (C, 0, 60), (J, 1, 100), (E, 0, 100), (J, 2, 100)))
        renamed = rename_boss(chapters, 0, "El Monarca Postergado")
        self.assertEqual([c.title for c in renamed],
                         ["El Monarca Postergado", "Cinemática", "El Monarca Postergado", "Explorando", "Jefe 2"])


class ChapterDetectorTest(unittest.TestCase):
    def test_boss_bar_and_letterboxed_cinematic_from_the_engine_signals(self):
        n = 600
        bar = [1.0 if 200 <= t < 400 else 0.0 for t in range(n)]
        letterbox = [1.0 if 450 <= t < 520 else 0.0 for t in range(n)]
        signals = VideoSignals(duration=n, loudness_db=[-30.0] * n, scene=[0.3] * n, letterbox=letterbox,
                               boss_bar=bar, boss_row=[100 if b else -1 for b in bar],
                               boss_seen_row=[100 if b else -1 for b in bar], brightness=[0.5] * n)
        chapters = build_chapters(chapter_labels(signals))
        kinds = [(c.kind, c.start) for c in chapters]
        self.assertEqual([k for k, _ in kinds], [E, J, E, C, E])
        self.assertAlmostEqual(kinds[1][1], 200, delta=5)
        self.assertAlmostEqual(kinds[3][1], 450, delta=5)


class CinematicWithCornerUiTest(unittest.TestCase):
    def test_a_scene_is_not_cut_into_pieces_too_short_to_be_a_chapter(self):
        """GTA 3: dentro de una cinemática la esquina parpadea entre «botones» y nada. Segundo a
        segundo salían trozos de cinemática y conversación de < 30 s que acababan en «Explorando»."""
        n = 600
        inside = lambda s: 300 <= s < 340
        hud = [0.05 if inside(s) else 0.9 for s in range(n)]
        corner = [0.2 if (s // 10) % 3 == 0 else 0.0 for s in range(n)]
        signals = VideoSignals(duration=n, loudness_db=[-30.0] * n, scene=[0.3] * n, letterbox=[0.0] * n,
                               brightness=[0.5] * n, fixed_edges=[0.5] * n, cuts=[0.0] * n,
                               corner_ui=corner, hud=hud)
        chapters = build_chapters(chapter_labels(signals))
        self.assertEqual([c.kind for c in chapters], [E, C, E])
        self.assertAlmostEqual(chapters[1].start, 300, delta=3)


class MemoryChapters(ChapterStore):
    def __init__(self): self.data = {}
    def load(self, video): return self.data.get(video)
    def save(self, video, chapters): self.data[video] = chapters


class FakeChaptersView:
    def __init__(self):
        self.chapters, self.text, self.problems, self.message = [], "", [], ""
        self.errors, self.clipboard, self.answer = [], None, True

    def show_chapters(self, chapters, text, problems, message):
        self.chapters, self.text, self.problems, self.message = chapters, text, problems, message
    def show_names(self, available, busy, message):
        self.names = (available, busy, message)
    def copy_to_clipboard(self, text): self.clipboard = text
    def show_error(self, message): self.errors.append(message)
    def confirm(self, question): return self.answer


class FakeDetector(ChapterDetector):
    def __init__(self, result): self.result, self.calls = result, 0
    def detect(self, video, output_dir):
        self.calls += 1
        return self.result


class ChaptersPresenterTest(_TempVideo):
    def setUp(self):
        super().setUp()
        detected = VideoChapters(3000, tuple(build_chapters(_labels((E, 0, 300), (J, 1, 200), (C, 0, 100),
                                                                     (J, 1, 400), (E, 0, 2000)))))
        self.view, self.store, self.detector = FakeChaptersView(), MemoryChapters(), FakeDetector(detected)
        self.position = 0.0
        self.p = ChaptersPresenter(self.view, self.detector, self.store, lambda: self.position)
        self.p.start()

    def _load(self):
        self.p.on_context_changed(self.video, self.dir / "out")

    def test_without_video_or_analysis_explains_what_to_do(self):
        self.assertIn("Elige un vídeo", self.view.message)
        self.detector.result = None
        self._load()
        self.assertIn("analízalo", self.view.message)

    def test_detects_once_then_edits_are_saved_and_reloaded(self):
        self._load()
        self.assertEqual(len(self.view.chapters), 5)
        self.p.on_title_edited(1, "El Monarca")
        self.assertEqual([c.title for c in self.view.chapters if c.kind == J], ["El Monarca", "El Monarca"])
        self.assertIn("05:00 El Monarca", self.view.text)
        other = self.dir / "otro.mkv"
        self.p.on_context_changed(other, self.dir / "out")
        self.p.on_context_changed(self.video, self.dir / "out")
        self.assertEqual(self.detector.calls, 2)                 # el de este vídeo salió de lo guardado
        self.assertEqual(self.view.chapters[1].title, "El Monarca")

    def test_icon_time_add_remove_and_copy(self):
        self._load()
        self.p.on_icon_changed(0, "❗")
        self.assertTrue(self.view.text.startswith("00:00 [❗] Explorando"))
        self.p.on_time_edited(1, "4:50")
        self.assertEqual(self.view.chapters[1].start, 290)
        self.p.on_time_edited(1, "99:99")
        self.assertEqual(len(self.view.errors), 1)
        self.position = 1234.6
        self.p.on_add()
        self.assertIn(1234, [c.start for c in self.view.chapters])
        self.p.on_remove(0)
        self.assertNotEqual(self.view.chapters[0].start, 0)
        self.assertTrue(any("00:00" in p for p in self.view.problems))
        self.p.on_copy()
        self.assertEqual(self.view.clipboard, self.view.text)

    def test_detect_again_asks_first(self):
        self._load()
        self.p.on_title_edited(1, "El Monarca")
        self.view.answer = False
        self.p.on_detect_again()
        self.assertEqual(self.view.chapters[1].title, "El Monarca")
        self.view.answer = True
        self.p.on_detect_again()
        self.assertEqual(self.view.chapters[1].title, "Jefe 1")

    def test_chapter_store_round_trip(self):
        store = JsonChapterStore(self.dir / "capitulos")
        self.assertIsNone(store.load(self.video))
        chapters = VideoChapters(100, (Chapter(0, "🗺️", "Inicio"), Chapter(50, "", "Jefe", J, 1)))
        store.save(self.video, chapters)
        self.assertEqual(store.load(self.video), chapters)


if __name__ == "__main__":
    unittest.main()


class FFmpegNoWindowTest(unittest.TestCase):
    """En Windows la app no debe abrir una consola negra por cada ffmpeg (Rezi, 0.18.0)."""

    def test_every_ffmpeg_call_asks_for_no_window(self):
        from unittest import mock
        from shorts import ffmpeg as module
        done = mock.Mock(returncode=0, stdout='{"format": {"duration": "1"}}', stderr="")
        with mock.patch.object(module, "NO_WINDOW", 0x08000000), \
                mock.patch.object(module.subprocess, "run", return_value=done) as run, \
                mock.patch.object(module.subprocess, "Popen") as popen:
            tool = module.FFmpeg()
            tool.run(["-i", "x"])
            tool.probe_duration(Path("x"))
            tool.popen(["-i", "x"], stderr_file=None)
        for call in run.call_args_list + popen.call_args_list:
            self.assertEqual(call.kwargs.get("creationflags"), 0x08000000)


class CutRegistryRenameFailureTest(_TempVideo):
    def test_failed_second_step_puts_the_clip_back_instead_of_leaving_a_mover_file(self):
        import os as _os
        from unittest import mock
        out = self.dir / "out"
        out.mkdir()
        (out / "pin01.mp4").write_bytes(b"clip")
        registry = CutRegistry(out)
        real_replace = _os.replace

        def locked(src, dst):          # el nombre nuevo está «abierto en un reproductor»
            if str(dst).endswith("pin02.mp4"):
                raise PermissionError("en uso")
            return real_replace(src, dst)

        with mock.patch("shorts_app.services.cut_registry.os.replace", side_effect=locked):
            registry.rename({"pin01.mp4": "pin02.mp4"})
        self.assertEqual(sorted(p.name for p in out.iterdir() if p.suffix != ".json"), ["pin01.mp4"])
