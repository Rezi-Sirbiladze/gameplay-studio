"""Tests de los montajes (peleas / historia) y del editor de Shorts, sin Qt ni ffmpeg real."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import List

from shorts.analysis import VideoSignals
from shorts.config import RenderSettings
from shorts.planning.models import Clip, ClipKind
from shorts.rendering import ClipJoiner, ClipRenderer, build_encoder, layout_for
from shorts_app.cli_types import piece_range
from shorts_app.domain.chapters import Chapter, ChapterKind, VideoChapters
from shorts_app.domain import Engine, MontageRequest, RecutRequest
from shorts_app.domain.montage import (SHORT_KINDS, MontageKind, MontageOptions, MontagePiece, included, montage_file_name,
                                       montage_description, montage_index, named_pieces, youtube_chapters, subtract, toggled, total_seconds)
from shorts_app.domain.publishing import ShortCandidate
from shorts_app.domain.short_edit import (MAX_SECONDS, ShortEdit, check, format_parts, length_note, parse_parts,
                                          retime)
from shorts_app.montage_maker import (build_parser as montage_parser, horizontal_settings, inside_video,
                                     remove_stale_work_dirs)
from shorts_app.presenters import MontagePresenter, ShortEditorPresenter
from shorts_app.presenters.main_presenter import default_form_values
from shorts_app.presenters.montage_presenter import NO_ANALYSIS, NO_VIDEO, options_from_dict
from shorts_app.services.contracts import MontageSource
from shorts_app.services.engine_command import montage_job, recut_job
from shorts_app.services.montage_source import SignalsMontageSource
from shorts_app.services.report_reader import PINS_REPORT_NAME, REPORT_NAME, read_all_clips, read_report
from shorts_app.services.report_writer import update_clip_times
from shorts_app.short_editor import build_parser as editor_parser, current_segments
from shorts_app.services.short_backups import BACKUP_DIR, ShortBackups
from tests.test_app import FakeRunner, FakeShell, MemoryPrefs
from tests.test_rendering import CPU_ONLY, FakeFFmpeg


def _piece(start, end, score=0.5, kind="accion"):
    return MontagePiece(start, end, kind, score)


class SubtractTest(unittest.TestCase):
    def test_subtract(self):
        self.assertEqual(subtract([(0, 100)], [(10, 20), (50, 60)]), [(0, 10), (20, 50), (60, 100)])
        self.assertEqual(subtract([(0, 10)], [(0, 10)]), [])


class MontageHelpersTest(unittest.TestCase):
    def test_totals_toggle_and_index(self):
        pieces = [_piece(0, 12), _piece(100, 115, kind="cine"), _piece(3700, 3710)]
        pieces = toggled(pieces, 1, False)
        self.assertEqual(total_seconds(pieces), 22)
        self.assertEqual(len(included(pieces)), 2)
        self.assertEqual(montage_index(pieces), ["00:00  Pelea · 0:00:00 del vídeo original",
                                                 "00:12  Pelea · 1:01:40 del vídeo original"])

    def test_file_name_and_options_limits(self):
        self.assertEqual(montage_file_name("SHORT", "1", MontageKind.FIGHTS), "SHORT_1_montaje_peleas.mp4")
        odd = MontageOptions(reel_minutes=999, max_cut=1, output_height=333).normalized()
        self.assertEqual((odd.reel_minutes, odd.max_cut, odd.output_height), (10, 3, 0))

    def test_options_from_saved_preferences(self):
        self.assertEqual(options_from_dict({}), MontageOptions())
        self.assertEqual(options_from_dict({"kind": "historia", "height": 1440}).kind, MontageKind.STORY)
        self.assertEqual(options_from_dict({"kind": "otra"}), MontageOptions())
        self.assertEqual(options_from_dict({"include_dialogue": "sí"}), MontageOptions())
        self.assertEqual(options_from_dict({"skip_used": False, "kind": "jefes"}), MontageOptions())   # de antes


def _signals(seconds=600) -> VideoSignals:
    """Vídeo sintético: acción fuerte en 100-160 y 400-460 (con un golpe cada 5 s), un jefe en
    300-360, el resto tranquilo."""
    loud = [-40.0] * seconds
    scene = [0.3] * seconds
    for a, b in ((100, 160), (300, 360), (400, 460)):
        for t in range(a, b):
            loud[t], scene[t] = (-2.0 if t % 5 == 2 else -10.0), 0.8
    boss = [0.0] * seconds
    rows = [-1] * seconds
    for t in range(300, 360):
        boss[t], rows[t] = 1.0, 500
    return VideoSignals(duration=seconds, loudness_db=loud, scene=scene, boss_bar=boss, boss_row=rows,
                        boss_seen_row=rows, brightness=[0.5] * seconds)


class SignalsMontageSourceTest(unittest.TestCase):
    def test_fights_avoid_bosses_and_used_shorts(self):
        used = [ShortCandidate(Path("a.mp4"), "accion", 100, 130)]
        source = SignalsMontageSource(lambda out, video: used, finder=lambda v, o: (_signals(), Path(".")))
        pieces = source.pieces(Path("v.mkv"), Path("salida"), MontageOptions(reel_minutes=1, max_cut=12))
        self.assertTrue(pieces)
        for p in pieces:
            self.assertFalse(p.start < 360 and p.end > 300, "nunca un combate de jefe")
            self.assertFalse(p.start < 130 and p.end > 100, "nunca lo que ya está en un Short")
        without_shorts = SignalsMontageSource(lambda out, video: [], finder=lambda v, o: (_signals(), Path(".")))
        all_in = without_shorts.pieces(Path("v.mkv"), Path("salida"), MontageOptions(reel_minutes=1))
        self.assertTrue(any(p.start < 130 and p.end > 100 for p in all_in))

    def test_without_analysis(self):
        source = SignalsMontageSource(lambda o, v: [], finder=lambda v, o: None)
        self.assertIsNone(source.pieces(Path("v.mkv"), None, MontageOptions()))

class FakeMontageView:
    def __init__(self):
        self.options = MontageOptions()
        self.pieces: List[MontagePiece] = []
        self.summary = self.message = ""
        self.can_create = (False, "")
        self.result = (None, "")
        self.errors: List[str] = []
        self.answer = True
        self.running = False
        self.log: List[str] = []

    def montage_options(self): return self.options
    def set_montage_options(self, options): self.options = options
    def show_pieces(self, pieces, summary, message): self.pieces, self.summary, self.message = pieces, summary, message
    def set_can_create(self, enabled, label): self.can_create = (enabled, label)
    def set_can_create_all(self, enabled): self.can_create_all = enabled
    def show_result(self, path, text): self.result = (path, text)
    def set_running(self, running): self.running = running
    stages = ()
    def show_progress(self, progress): self.stages += (progress.stage,)
    def append_log(self, line): self.log.append(line)
    def clear_log(self): self.log.clear()
    def show_error(self, message): self.errors.append(message)
    def confirm(self, question): return self.answer


class FakeMontageSource(MontageSource):
    def __init__(self, pieces): self.result, self.calls, self.deaths_short = pieces, 0, []
    def pieces(self, video, output_dir, options, chapters=(), deaths=(), menus=(), notices=(), results=(), wins=(), passes=(), skipped=()):
        self.calls += 1
        return self.deaths_short if options.kind in SHORT_KINDS else self.result


class MontagePresenterTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.video = self.dir / "LOTF 13.mkv"
        self.video.write_bytes(b"x")
        self.out = self.dir / "salida"
        self.view, self.runner, self.shell, self.seeks = FakeMontageView(), FakeRunner(), FakeShell(), []
        self.source = FakeMontageSource([_piece(10, 30, kind="accion"), _piece(100, 120, kind="cine")])
        self.prefs = MemoryPrefs()
        self.presenter = MontagePresenter(self.view, self.runner, self.source, self.prefs, self.shell,
                                          default_form_values, self.seeks.append)
        self.presenter.start()

    def tearDown(self):
        self._tmp.cleanup()

    def test_needs_a_video_and_an_analysis(self):
        self.assertEqual(self.view.message, NO_VIDEO)
        self.source.result = None
        self.presenter.on_context_changed(self.video, self.out)
        self.assertEqual(self.view.message, NO_ANALYSIS)
        self.assertFalse(self.view.can_create[0])

    def test_toggle_and_create(self):
        self.presenter.on_context_changed(self.video, self.out)
        self.assertIn("2 de 2 trozos", self.view.summary)
        self.presenter.on_piece_toggled(1, False)
        self.assertIn("1 de 2 trozos", self.view.summary)
        self.presenter.on_piece_activated(1)
        self.assertEqual(self.seeks, [100.0])
        self.presenter.on_create()
        job = self.runner.request
        self.assertEqual(job.engine, Engine.MONTAGE)
        self.assertIn("SHORT_13_montaje_peleas.mp4", job.args)
        self.assertEqual([a for a in job.args if a.startswith("10-")], ["10-30:accion"])   # sin el quitado
        self.assertEqual(self.prefs.data["montaje"]["kind"], "peleas")

    def test_asks_before_replacing_and_shows_result(self):
        self.presenter.on_context_changed(self.video, self.out)
        self.out.mkdir()
        target = self.out / "SHORT_13_montaje_peleas.mp4"
        target.write_bytes(b"old")
        self.view.answer = False
        self.presenter.on_create()
        self.assertIsNone(self.runner.request)
        self.view.answer = True
        self.presenter.on_create()
        self.runner.cancelled = True          # el proceso termina
        self.runner.on_finished(0)
        self.assertEqual(self.view.result[0], target)
        self.presenter.on_open_result()
        self.assertEqual(self.shell.opened, [target])

    def test_context_change_while_running_waits(self):
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_create()
        self.presenter.on_context_changed(self.video, self.dir / "otra_salida")
        calls = self.source.calls
        self.runner.cancelled = True
        self.runner.on_finished(1)
        self.assertGreater(self.source.calls, calls)   # se aplica al terminar
        self.assertIn("No se terminó", self.view.result[1])


class MontageAutoTest(MontagePresenterTest):
    """Lo principal es automático: los tres montajes al terminar los Shorts."""

    def _finish(self, code=0):
        """El proceso del montaje termina (con éxito, el vídeo existe)."""
        job = self.runner.request
        name = job.args[list(job.args).index("--nombre") + 1]
        if code == 0:
            self.out.mkdir(exist_ok=True)
            (self.out / name).write_bytes(b"mp4")
        self.runner.request = None
        self.runner.on_finished(code)
        return name

    def test_creates_the_summary_after_generating_shorts(self):
        self.presenter.on_context_changed(self.video, self.out)
        self.assertTrue(self.view.can_create_all)
        self.assertEqual(self.presenter.on_shorts_generated(self.video, self.out),
                         "Creando los montajes (pestaña Montajes)…")
        made = []
        self.presenter.add_batch_listener(made.append)
        self.assertEqual(self._finish(), "SHORT_13_montaje_resumen.mp4")   # solo el resumen (botón único)
        self.assertEqual(made, [[self.out / "SHORT_13_montaje_resumen.mp4"]])
        self.assertIsNone(self.runner.request)
        self.assertEqual(self.view.result[0], self.out / "SHORT_13_montaje_resumen.mp4")
        self.assertIn("Montajes automáticos. Hechos:", self.view.result[1])

    def test_automatic_keeps_a_montage_made_from_these_shorts(self):
        import os
        self.out.mkdir()
        (self.out / "informe_shorts.csv").write_text("x", encoding="utf-8")
        os.utime(self.out / "informe_shorts.csv", (1000, 1000))
        (self.out / "SHORT_13_montaje_resumen.mp4").write_bytes(b"de Rezi")
        self.view.answer = False                                  # nunca debe preguntar
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertIsNone(self.runner.request)
        self.assertEqual((self.out / "SHORT_13_montaje_resumen.mp4").read_bytes(), b"de Rezi")
        self.assertIn("Resumen: ya estaba hecho", self.view.result[1])

    def test_automatic_redoes_a_montage_older_than_the_shorts(self):
        """Un resumen de una generación anterior (con efectos ya quitados) no se queda."""
        import os
        self.out.mkdir()
        old = self.out / "SHORT_13_montaje_resumen.mp4"
        old.write_bytes(b"viejo")
        os.utime(old, (1000, 1000))
        (self.out / "informe_shorts.csv").write_text("x", encoding="utf-8")   # Shorts recién hechos
        self.view.answer = False                                  # nunca debe preguntar
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertIsNotNone(self.runner.request)
        self.assertEqual(self._finish(), "SHORT_13_montaje_resumen.mp4")
        self.assertEqual(old.read_bytes(), b"mp4")

    def test_can_be_turned_off_and_skips_kinds_without_pieces(self):
        self.view.options = MontageOptions(auto_after_shorts=False)
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertIsNone(self.runner.request)
        self.view.options = MontageOptions()
        self.source.result = []
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertIsNone(self.runner.request)
        self.assertIn("No se hizo ningún montaje", self.view.result[1])

    def test_a_failure_stops_the_rest(self):
        self.presenter.on_shorts_generated(self.video, self.out)
        self._finish(code=1)
        self.assertIsNone(self.runner.request)
        self.assertIn("no se terminó", self.view.result[1])

    def test_create_all_asks_before_replacing(self):
        self.presenter.on_context_changed(self.video, self.out)
        self.out.mkdir()
        (self.out / "SHORT_13_montaje_peleas.mp4").write_bytes(b"old")
        self.view.answer = False
        self.presenter.on_create_all()
        self.assertIsNone(self.runner.request)
        self.view.answer = True
        self.presenter.on_create_all()
        self.assertEqual(self._finish(), "SHORT_13_montaje_peleas.mp4")
        self.assertEqual(self._finish(), "SHORT_13_montaje_historia.mp4")
        self.assertNotIn("automáticos", self.view.result[1])

    def test_pieces_carry_chapter_names_and_renaming_keeps_choices(self):
        chapters = VideoChapters(3600, (Chapter(0, "", "Explorando", ChapterKind.EXPLORE),
                                        Chapter(95, "", "Cinemática", ChapterKind.CINEMATIC)))
        current = [chapters]
        presenter = MontagePresenter(self.view, self.runner, self.source, self.prefs, self.shell,
                                     default_form_values, self.seeks.append, chapters=lambda: current[0])
        presenter.start()
        presenter.on_context_changed(self.video, self.out)
        presenter.on_piece_toggled(0, False)
        current[0] = chapters.with_chapters(chapters.chapters[:1] + (
            Chapter(95, "", "La llegada", ChapterKind.CINEMATIC),))
        presenter.on_chapters_changed()
        self.assertEqual([p.label for p in self.view.pieces], ["Pelea", "La llegada"])
        self.assertFalse(self.view.pieces[0].include)
        presenter.on_create()
        self.assertIn("100-120:cine:La llegada", self.runner.request.args)

    def test_auto_option_is_saved(self):
        self.view.options = MontageOptions(auto_after_shorts=False)
        self.presenter.save_preferences()
        self.assertFalse(options_from_dict(self.prefs.data["montaje"]).auto_after_shorts)
        self.assertEqual(options_from_dict({"auto_after_shorts": "sí"}), MontageOptions())


class MontageNamesTest(unittest.TestCase):
    CHAPTERS = [(0, "explorar", "Explorando"), (90, "jefe", "Marco de cuadro"), (480, "cine", "La llegada"),
                (700, "explorar", "Explorando"), (880, "jefe", "Jefe 2")]

    def test_boss_and_scene_pieces_take_the_chapter_name(self):
        pieces = [_piece(85, 160, kind="jefe"), _piece(500, 540, kind="cine"), _piece(720, 732, kind="accion"),
                  _piece(705, 740, kind="dialogo")]
        named = named_pieces(pieces, self.CHAPTERS)
        self.assertEqual([p.label for p in named], ["Marco de cuadro", "La llegada", "Pelea", "Conversación"])

    def test_youtube_chapters_join_equal_names_and_need_three(self):
        pieces = named_pieces([_piece(100, 160, kind="jefe"), _piece(300, 305, kind="jefe"),
                               _piece(500, 540, kind="cine"), _piece(900, 950, kind="jefe")], self.CHAPTERS)
        self.assertEqual(youtube_chapters(pieces), ["00:00 Marco de cuadro", "01:05 La llegada", "01:45 Jefe 2"])
        self.assertEqual(youtube_chapters(pieces[:2]), [])
        fights = [_piece(i * 100, i * 100 + 12, kind="accion") for i in range(5)]
        self.assertEqual(youtube_chapters(fights), [])
        text = montage_description(pieces)
        self.assertIn("Capítulos (para la descripción de YouTube):\n00:00 Marco de cuadro", text)
        self.assertIn("De dónde sale cada trozo:", text)

    def test_short_piece_joins_the_previous_chapter(self):
        pieces = [_piece(0, 30, kind="cine"), _piece(100, 105, kind="dialogo"), _piece(200, 240, kind="jefe"),
                  _piece(300, 340, kind="cine")]
        self.assertEqual(youtube_chapters(pieces), ["00:00 Cinemática", "00:35 Jefe", "01:15 Cinemática"])

    def test_names_travel_through_the_command_line(self):
        request = MontageRequest(video=Path("v.mkv"), output_dir=Path("o"), file_name="m.mp4",
                                 pieces=(MontagePiece(100, 160, "jefe", title="Marco  de cuadro", peak=159),
                                         MontagePiece(500, 540, "cine")), height=720, encoder="libx264",
                                 style="historia")
        job = montage_job(request)
        args = montage_parser().parse_args(list(job.args))
        self.assertEqual([(p.kind, p.title, p.peak) for p in args.tramo],
                         [("jefe", "Marco de cuadro", 159), ("cine", "", -1)])
        self.assertEqual(args.estilo, "historia")
        self.assertEqual(piece_range("1-20:jefe:Rey: el Loco").title, "Rey: el Loco")
        hit = piece_range("97-100@99~99:jefe:Rey")
        self.assertEqual((hit.peak, hit.score, hit.kind, hit.title), (99, 99.0, "jefe", "Rey"))


class MontageCommandTest(unittest.TestCase):
    def test_job_round_trips_through_the_maker_parser(self):
        request = MontageRequest(Path("v.mkv"), Path("out"), "M.mp4",
                                 (MontagePiece(10, 22, "accion"), MontagePiece(100, 130, "cine")), height=1440,
                                 encoder="h264_nvenc")
        job = montage_job(request)
        args = montage_parser().parse_args(list(job.args))
        self.assertEqual([(p.start, p.end, p.kind) for p in args.tramo], [(10, 22, "accion"), (100, 130, "cine")])
        self.assertEqual((args.alto, args.codificador, args.nombre), (1440, "h264_nvenc", "M.mp4"))

    def test_inside_video_and_settings(self):
        pieces = [_piece(-5, 10), _piece(50, 70), _piece(80, 90)]
        self.assertEqual([(p.start, p.end) for p in inside_video(pieces, 60)], [(0, 10), (50, 60)])
        settings = horizontal_settings(1080, "libx264", 0.4)
        self.assertEqual((settings.width, settings.height, settings.mode), (1920, 1080, "horizontal"))


class StaleWorkDirsTest(unittest.TestCase):
    def test_only_old_montage_dirs(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            old, new, other = out / ".montaje_A", out / ".montaje_B", out / "mis_cosas"
            for d in (old, new, other):
                d.mkdir()
                (d / "001.mp4").write_bytes(b"x")
            for d in (old, other):
                os.utime(d, (0, 0))
            self.assertEqual(remove_stale_work_dirs(out), [old])
            self.assertTrue(new.exists() and other.exists())


class HorizontalRenderTest(unittest.TestCase):
    def test_horizontal_layout_with_fades(self):
        ffmpeg = FakeFFmpeg()
        settings = RenderSettings(mode="horizontal", width=1920, height=1080, encoder="libx264",
                                  hwaccel_decode=False, video_fade=0.4)
        with tempfile.TemporaryDirectory() as tmp:
            ClipRenderer(ffmpeg, layout_for(settings), settings).render(Path("v.mkv"), Clip(ClipKind.ACTION, 0, 10),
                                                                        Path(tmp) / "a.mp4")
        command = ffmpeg.calls[0]
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("force_original_aspect_ratio=decrease", graph)
        self.assertIn("fade=t=in:d=0.4", graph)
        self.assertIn("fade=t=out:st=9.6", graph)
        self.assertEqual(command[command.index("-map") + 1], "[vf]")

    def test_shorts_keep_no_video_fade(self):
        ffmpeg = FakeFFmpeg()
        with tempfile.TemporaryDirectory() as tmp:
            ClipRenderer(ffmpeg, layout_for(CPU_ONLY), CPU_ONLY).render(Path("v.mkv"), Clip(ClipKind.ACTION, 0, 10),
                                                                        Path(tmp) / "a.mp4")
        self.assertNotIn("[vf]", ffmpeg.calls[0][ffmpeg.calls[0].index("-filter_complex") + 1])


class _FailCopy(FakeFFmpeg):
    def run(self, args):
        super().run(args)
        if "copy" in args:
            raise __import__("shorts.ffmpeg", fromlist=["FFmpegError"]).FFmpegError("no casan")


class JoinerTest(unittest.TestCase):
    def test_copy_first_then_reencode(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            parts = [tmp / "001.mp4", tmp / "002 o'k.mp4"]
            encoder = build_encoder("libx264", CPU_ONLY)
            ffmpeg = FakeFFmpeg()
            self.assertFalse(ClipJoiner(ffmpeg, encoder).join(parts, tmp / "M.mp4", tmp / "w"))
            self.assertIn("copy", ffmpeg.calls[0])
            self.assertTrue((tmp / "M.mp4").exists())
            listing = (tmp / "w" / "lista.txt").read_text(encoding="utf-8")
            self.assertIn("002 o'\\''k.mp4", listing)
            failing = _FailCopy()
            self.assertTrue(ClipJoiner(failing, encoder).join(parts, tmp / "N.mp4", tmp / "w"))
            self.assertIn("libx264", failing.calls[1])


class ShortEditDomainTest(unittest.TestCase):
    def test_retime_keeps_inner_jumps(self):
        parts = ((100, 120), (130, 140), (150, 160))
        self.assertEqual(retime(parts, 95, 165), ((95, 120), (130, 140), (150, 165)))
        self.assertEqual(retime(parts, 135, 158), ((135, 140), (150, 158)))
        self.assertEqual(retime((), 10, 40), ((10, 40),))
        self.assertEqual(retime(parts, 200, 230), ((200, 230),))

    def test_check_and_note(self):
        self.assertIsNone(check(ShortEdit(10, 40)))
        self.assertIn("después", check(ShortEdit(40, 10)))
        self.assertIn("corto", check(ShortEdit(10, 12)))
        self.assertIn("largo", check(ShortEdit(0, MAX_SECONDS + 1)))
        self.assertIn("final del vídeo", check(ShortEdit(10, 70), video_duration=60))
        self.assertIn("más de 1 min", length_note(ShortEdit(0, 90)))
        self.assertIn("2 tramos", length_note(ShortEdit(0, 40, ((0, 10), (20, 40)))))

    def test_parts_text_round_trip(self):
        text = "0:41:02-0:41:20 + 0:41:25-0:41:37"
        self.assertEqual(format_parts(parse_parts(text)), text)
        self.assertEqual(parse_parts(""), ())
        self.assertEqual(format_parts(((1, 5),)), "")


def _write_report(path: Path, rows) -> None:
    lines = ["video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos"] + [";".join(r) for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


class ReportWriterTest(unittest.TestCase):
    def test_updates_only_that_row_in_its_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            _write_report(out / REPORT_NAME, [
                ["v.mkv", "A.mp4", "jefe", "0:41:02", "0:41:37", "30", "", "0:41:02-0:41:20 + 0:41:25-0:41:37"],
                ["v.mkv", "B.mp4", "cine", "0:03:14", "0:03:59", "45", "0.7", ""]])
            changed = update_clip_times(out, "A.mp4", ((2460, 2480), (2485, 2500)))
            self.assertEqual(changed, [REPORT_NAME])
            clips = {c.file.name: c for c in read_report(out)}
            self.assertEqual((clips["A.mp4"].start, clips["A.mp4"].end, clips["A.mp4"].duration_s),
                             ("0:41:00", "0:41:40", 35))
            self.assertEqual(clips["A.mp4"].parts, ((2460, 2480), (2485, 2500)))
            self.assertEqual(clips["B.mp4"].start, "0:03:14")
            self.assertEqual(update_clip_times(out, "nada.mp4", ((1, 5),)), [])
            self.assertFalse((out / PINS_REPORT_NAME).exists())


class EditorCommandTest(unittest.TestCase):
    def test_job_round_trips_through_editor_parser(self):
        request = RecutRequest(Path("v.mkv"), Path("out/A.mp4"), ((10, 20), (25, 40)), mode="crop", zoom=1.2)
        job = recut_job(request)
        self.assertEqual(job.engine, Engine.RECUT)
        args = editor_parser().parse_args(list(job.args))
        self.assertEqual([(p.start, p.end) for p in args.tramo], [(10, 20), (25, 40)])
        self.assertEqual((args.modo, args.zoom, args.short), ("crop", 1.2, Path("out/A.mp4")))

    def test_backup_only_the_first_time_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            short = out / "A.mp4"
            short.write_bytes(b"motor")
            _write_report(out / REPORT_NAME, [["v", "A.mp4", "jefe", "0:41:02", "0:43:37", "28", "",
                                               "0:41:02-0:41:17 + 0:43:24-0:43:37"]])
            backups = ShortBackups()
            self.assertFalse(backups.has_original(short))
            original = current_segments(short)
            self.assertEqual(original, [(2462, 2477), (2604, 2617)])
            self.assertEqual(backups.keep_original(short, original), out / BACKUP_DIR / "A.mp4")
            short.write_bytes(b"editado")
            update_clip_times(out, "A.mp4", ((2450, 2490),))
            self.assertIsNone(backups.keep_original(short, [(2450, 2490)]))   # se queda la del motor
            self.assertTrue(backups.has_original(short))
            self.assertEqual(backups.restore(short), [REPORT_NAME])
            self.assertEqual(short.read_bytes(), b"motor")
            self.assertEqual(read_report(out)[0].parts, ((2462, 2477), (2604, 2617)))


class FakeOriginals:
    def __init__(self): self.available, self.restored, self.fail = False, [], False
    def has_original(self, short): return self.available
    def restore(self, short):
        if self.fail:
            raise OSError("abierto")
        self.restored.append(short)
        return [REPORT_NAME]


class FakeEditorView:
    def __init__(self):
        self.can_restore = None
        self.opened = None
        self.edit = None
        self.closed = 0
        self.position = 0.0
        self.errors: List[str] = []
        self.answer = True
        self.running = False

    def open_editor(self, video, title, start, end): self.opened = (video, title, start, end)
    def show_edit(self, start, end, note, problem, changed): self.edit = (start, end, note, problem, changed)
    def show_can_restore(self, enabled): self.can_restore = enabled
    def player_position(self): return self.position
    def close_editor(self): self.closed += 1
    def set_running(self, running): self.running = running
    def show_progress(self, progress): pass
    def append_log(self, line): pass
    def clear_log(self): pass
    def show_error(self, message): self.errors.append(message)
    def confirm(self, question): return self.answer


class ShortEditorPresenterTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.video = self.dir / "nte 1.mkv"
        self.video.write_bytes(b"x")
        self.out = self.dir / "salida"
        self.out.mkdir()
        self.short = self.out / "SHORT_1_jefe01.mp4"
        self.short.write_bytes(b"mp4")
        _write_report(self.out / REPORT_NAME, [["nte 1.mkv", self.short.name, "jefe", "0:41:02", "0:41:37", "30",
                                                "", "0:41:02-0:41:20 + 0:41:25-0:41:37"]])
        self.view, self.runner, self.saved, self.originals = FakeEditorView(), FakeRunner(), [], FakeOriginals()
        self.presenter = ShortEditorPresenter(self.view, self.runner, read_all_clips, default_form_values,
                                              self.saved.append, self.originals)
        self.presenter.on_context_changed(self.video, self.out)

    def tearDown(self):
        self._tmp.cleanup()

    def test_open_move_and_save(self):
        self.presenter.on_edit(self.short)
        self.assertEqual(self.view.opened, (self.video, self.short.name, 2462, 2497))
        self.assertFalse(self.view.edit[4])                       # sin cambios aún
        self.view.position = 2458.7
        self.presenter.on_start_here()
        self.assertEqual(self.view.edit[:2], (2458, 2497))
        self.assertTrue(self.view.edit[4])
        self.presenter.on_save()
        job = self.runner.request
        self.assertEqual(job.engine, Engine.RECUT)
        self.assertIn("2458-2480", job.args)                      # el salto de dentro se conserva
        self.assertIn("2485-2497", job.args)
        self.runner.cancelled = True
        self.runner.on_finished(0)
        self.assertEqual(self.view.closed, 1)
        self.assertEqual(self.saved, [self.short])

    def test_an_uploaded_short_is_not_opened(self):
        presenter = ShortEditorPresenter(self.view, self.runner, read_all_clips, default_form_values,
                                         self.saved.append, self.originals, is_uploaded=lambda f: f == self.short)
        presenter.on_context_changed(self.video, self.out)
        presenter.on_edit(self.short)
        self.assertIsNone(self.view.opened)
        self.assertIn("ya está subido", self.view.errors[-1])

    def test_invalid_edit_is_not_saved(self):
        self.presenter.on_edit(self.short)
        self.presenter.on_end_changed(2463)
        self.assertIn("corto", self.view.edit[3])
        self.presenter.on_save()
        self.assertIsNone(self.runner.request)
        self.presenter.on_reset()
        self.assertEqual(self.view.edit[:2], (2462, 2497))

    def test_unchanged_just_closes(self):
        self.presenter.on_edit(self.short)
        self.presenter.on_save()
        self.assertIsNone(self.runner.request)
        self.assertEqual(self.view.closed, 1)

    def test_needs_the_original_video(self):
        self.presenter.on_context_changed(None, self.out)
        self.presenter.on_edit(self.short)
        self.assertIn("vídeo original", self.view.errors[-1])
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_edit(self.out / "no_existe.mp4")
        self.assertIn("ya no está", self.view.errors[-1])

    def test_back_to_the_original(self):
        self.presenter.on_edit(self.short)
        self.assertFalse(self.view.can_restore)
        self.originals.available = True
        self.presenter.on_edit(self.short)
        self.assertTrue(self.view.can_restore)
        self.originals.fail = True
        self.presenter.on_restore()
        self.assertIn("No se pudo", self.view.errors[-1])
        self.originals.fail = False
        self.presenter.on_restore()
        self.assertEqual(self.originals.restored, [self.short])
        self.assertEqual(self.saved, [self.short])

    def test_close_while_saving_asks(self):
        self.presenter.on_edit(self.short)
        self.presenter.on_end_changed(2500)
        self.presenter.on_save()
        self.view.answer = False
        self.assertFalse(self.presenter.on_close_requested())
        self.view.answer = True
        self.assertTrue(self.presenter.on_close_requested())
        self.assertTrue(self.runner.cancelled)


class ReadAllClipsTest(unittest.TestCase):
    def test_both_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            _write_report(out / REPORT_NAME, [["v", "A.mp4", "jefe", "0:00:01", "0:00:31", "30", "", ""]])
            _write_report(out / PINS_REPORT_NAME, [["v", "P.mp4", "pin", "0:01:00", "0:01:30", "30", "", ""]])
            self.assertEqual([c.file.name for c in read_all_clips(out)], ["A.mp4", "P.mp4"])


class QualityTest(unittest.TestCase):
    """Rezi (23 dic): «la calidad quiero el original o casi»."""

    def height(self, size, asked=0):
        from argparse import Namespace
        from unittest import mock
        from shorts_app.montage_maker import _height
        return _height(mock.Mock(probe_size=lambda video: size), Namespace(alto=asked, video=Path("v.mkv")))

    def test_the_summary_keeps_the_height_of_the_original(self):
        self.assertEqual([self.height(s) for s in ((2560, 1440), (1920, 1080), (3440, 1440))], [1440, 1080, 1936])
        self.assertEqual(self.height((2560, 1440), 720), 720)

    def test_the_old_default_is_not_taken_as_a_choice(self):
        self.assertEqual(options_from_dict({"height": 1080}).output_height, 0)


if __name__ == "__main__":
    unittest.main()


class TooShortMontageTest(MontagePresenterTest):
    """GTA 3 (19 dic): la historia fuera de los Shorts eran 11 s. No es un vídeo."""

    def test_warned_by_hand_and_skipped_when_creating_all(self):
        self.source.result = [_piece(10, 13, kind="cine"), _piece(100, 103, kind="cine")]
        self.presenter.on_context_changed(self.video, self.out)
        self.assertIn("muy poco", self.view.message)
        self.assertTrue(self.view.can_create[0])          # a mano se puede igualmente
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertIsNone(self.runner.request)
        self.assertIn("muy poco", self.view.result[1])


class ScriptedSummaryTest(unittest.TestCase):
    """Rezi (19 dic): el resumen «confuso», con cortes que no se entienden; quiere un guion:
    presentación, cinemática de la misión, sus mejores momentos, la siguiente misión…"""

    def _video(self):
        n = 600
        loud, scene = [-40.0] * n, [0.3] * n
        for t in list(range(150, 260, 9)) + list(range(330, 560, 11)):
            loud[t] = -5.0
            scene[t] = 0.9
        from shorts_app.domain.suggestions import moment_scores
        scores = moment_scores(loud, scene)
        zones = [(140, 270, 1.0), (320, 570, 1.0)]
        scenes = [(100, 130, "cine"), (300, 318, "cine")]
        return scores, loud, zones, scenes

    def test_acts_in_order_opening_scene_then_its_moments(self):
        from shorts_app.domain.highlights import SCRIPT_PLAY_MIN, scripted_summary
        scores, loud, zones, scenes = self._video()
        pieces = scripted_summary(scores, loud, zones, [], [], scenes, [], [0, 100])   # 300: sin capítulo
        starts = [p.start for p in pieces]
        self.assertEqual(starts, sorted(starts))                       # siempre en orden
        self.assertEqual(pieces[0].kind, "intro")
        self.assertTrue(all(p.end - p.start >= SCRIPT_PLAY_MIN - 1 for p in pieces))   # nada de 2 s
        kinds = [p.kind for p in pieces]
        first_act = kinds[kinds.index("cine") + 1:]
        self.assertEqual(first_act[0], "accion")                       # tras la cinemática, sus momentos
        self.assertEqual(sum(1 for k in kinds if k == "cine"), 2)       # la 2.ª cinemática abre otro acto
        second = next(i for i, p in enumerate(pieces) if p.kind == "cine" and p.start >= 300)
        self.assertTrue(all(p.start < 300 for p in pieces[:second]))
        self.assertTrue(all(p.start >= 300 for p in pieces[second:]))

    def test_pieces_are_named_by_their_act(self):
        from shorts_app.domain.montage import MontagePiece, named_pieces
        chapters = [(0, "explorar", "Explorando"), (100, "cine", "Plaster Blaster")]
        pieces = [MontagePiece(0, 8, "intro"), MontagePiece(150, 156, "accion"), MontagePiece(100, 107, "cine")]
        self.assertEqual([p.label for p in named_pieces(pieces, chapters, by_act=True)],
                         ["Presentación", "Plaster Blaster", "Plaster Blaster"])
        self.assertEqual(named_pieces(pieces, chapters)[1].label, "Pelea")


class SummaryWithShortsTest(ScriptedSummaryTest):
    """Rezi (19 dic): «en resumen debería entrar los Shorts… donde toca»."""

    def test_the_best_of_each_short_goes_in_its_place(self):
        from shorts_app.domain.highlights import scripted_summary
        scores, loud, zones, scenes = self._video()
        quiet = [(40, 70)]                                  # un Short donde el resumen no iría solo
        pieces = scripted_summary(scores, loud, zones, [], [], scenes, [], [0, 100], featured=quiet)
        self.assertTrue(any(40 <= p.start and p.end <= 70 for p in pieces))
        alone = scripted_summary(scores, loud, zones, [], [], scenes, [], [0, 100])
        self.assertFalse(any(40 <= p.start and p.end <= 70 for p in alone))
        starts = [p.start for p in pieces]
        self.assertEqual(starts, sorted(starts))


class DeathsTest(unittest.TestCase):
    """Rezi (19 dic): «que encuentre todos los sitios que mueres… para poner al final»."""

    def test_death_texts_with_reader_typos(self):
        from shorts_app.domain.deaths import death_text
        for text in ("Wasted!", "Wasced!", "WasGed!", "YOU DIED", "Has muerto", "GAME OVER"):
            self.assertTrue(death_text(text), text)
        self.assertTrue(death_text("mission FaiLed!"))           # fallar sin morir también cuenta
        for text in ("Waka-gashira Wipeout!", "Mission Passed!", "Kenji is fender meat!", "Fort Staunton", "305-25"):
            self.assertFalse(death_text(text), text)

    def test_one_death_per_sign_and_a_piece_before_it(self):
        from shorts_app.domain.deaths import DEATH_BEFORE, death_pieces, death_seconds
        readings = [(1581, "wasced!"), (1582, "Wasced!"), (1583, "mission Failed"), (1700, "Fort Staunton"),
                    (1941, "Wasted!")]
        self.assertEqual(death_seconds(readings), [1581, 1941])
        pieces = death_pieces([1581, 1941], 5000)
        self.assertEqual([(p.start, p.end) for p in pieces], [(1581 - DEATH_BEFORE, 1582), (1941 - DEATH_BEFORE, 1942)])
        self.assertEqual({p.kind for p in pieces}, {"fallo"})


class FakeDeaths:
    available = True

    def __init__(self): self.found, self.reads = None, 0
    def known(self, video): return self.found
    def menus(self, video): return []
    def results(self, video): return []
    def read(self, video):
        self.reads += 1
        self.found = [50]
        return self.found


class FakeTasks:
    def __init__(self): self.pending = []
    def run(self, work, on_done): self.pending.append((work, on_done))
    def finish(self):
        work, on_done = self.pending.pop(0)
        on_done(work(), "")


class SummaryDeathsTest(unittest.TestCase):
    def setUp(self):
        MontagePresenterTest.setUp(self)
        self.deaths, self.tasks = FakeDeaths(), FakeTasks()
        seen = self.seen = []
        source = self.source

        class Recording(FakeMontageSource):
            def pieces(self, video, output_dir, options, chapters=(), deaths=(), menus=(), notices=(), results=(), wins=(), passes=(), skipped=()):
                seen.append(list(deaths))
                return source.pieces(video, output_dir, options)
        self.presenter = MontagePresenter(self.view, self.runner, Recording([]), self.prefs, self.shell,
                                          default_form_values, self.seeks.append, deaths=self.deaths,
                                          tasks=self.tasks)
        self.presenter.start()

    def test_searching_starts_with_the_shorts_and_is_not_repeated(self):
        """Se busca mientras el motor hace los Shorts; si al acabar aún no ha terminado, el
        resumen espera a esa misma búsqueda (no lanza otra)."""
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_generation_started(self.video)
        self.assertEqual(len(self.tasks.pending), 1)
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertEqual((len(self.tasks.pending), self.runner.request), (1, None))   # la misma, esperando
        self.tasks.finish()
        self.assertEqual(self.deaths.reads, 1)
        self.assertIsNotNone(self.runner.request)                                     # y sigue el resumen

    def test_the_summary_waits_for_the_chapters(self):
        """Apex 76: salía con «Explorando» y «Jefe 1» porque las partidas se leían después."""
        from shorts_app.presenters.montage_presenter import STAGE_CHAPTERS, STAGE_SEARCHING
        waiting = []
        self.presenter._when_chapters_ready = waiting.append
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertEqual(self.view.stages, (STAGE_SEARCHING,))       # en cada espera se ve qué hace
        self.tasks.finish()
        self.assertEqual(self.view.stages, (STAGE_SEARCHING, STAGE_CHAPTERS))
        self.assertIsNone(self.runner.request)
        waiting.pop()()
        self.assertIsNotNone(self.runner.request)

    def test_searches_the_deaths_once_before_the_summary(self):
        from shorts_app.presenters.montage_presenter import SEARCHING_DEATHS
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertIsNone(self.runner.request)                 # primero, buscarlas
        self.assertEqual(self.view.result[1], SEARCHING_DEATHS)
        self.tasks.finish()
        self.assertIsNotNone(self.runner.request)              # y luego el resumen, con ellas
        self.assertEqual(self.seen[-1], [50])
        self.assertEqual(self.deaths.reads, 1)

    def test_other_video_while_searching_closes_the_batch(self):
        """Antes la tanda quedaba abierta para siempre y «Crear todo» no acababa nunca."""
        finished = []
        self.presenter.add_batch_listener(finished.append)
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_shorts_generated(self.video, self.out)
        self.presenter.on_context_changed(self.out / "otro.mkv", self.out)
        self.tasks.finish()
        self.assertEqual((finished, self.runner.request, self.presenter.is_working()), ([[]], None, False))

    def test_cancel_while_searching_closes_the_batch(self):
        finished = []
        self.presenter.add_batch_listener(finished.append)
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_shorts_generated(self.video, self.out)
        self.assertTrue(self.presenter.is_working())
        self.presenter.cancel()
        self.assertEqual((finished, self.presenter.is_working()), ([[]], False))
        self.tasks.finish()                                      # la búsqueda acaba después: nada más
        self.assertIsNone(self.runner.request)

    def tearDown(self):
        self._tmp.cleanup()


class SignMemoryTest(unittest.TestCase):
    def test_reads_only_new_big_text(self):
        from shorts_app.domain.deaths import SignMemory
        memory = SignMemory()
        hud = (0.8, 0.05, 0.9, 0.11)                 # el reloj: pequeño, siempre ahí
        wasted = (0.64, 0.82, 0.97, 0.91)
        self.assertFalse(memory.worth_reading([hud]))
        self.assertTrue(memory.worth_reading([hud, wasted]))
        self.assertTrue(memory.worth_reading([hud, wasted]))
        self.assertFalse(memory.worth_reading([hud, wasted]))   # ya visto: algo fijo


class DeathsInTheirActTest(unittest.TestCase):
    """Rezi (19 dic): «cinemática, intento, fallo, intento, fallo… cinemática 2…»."""

    def test_each_setback_goes_in_its_place(self):
        from shorts_app.domain.deaths import death_pieces
        from shorts_app.services.montage_source import _with_deaths
        acts = [MontagePiece(100, 107, "cine"), MontagePiece(150, 156, "accion"), MontagePiece(300, 306, "accion")]
        result = _with_deaths(acts, death_pieces([155], 1000))
        self.assertEqual([(p.start, p.kind) for p in result], [(100, "cine"), (149, "fallo"), (300, "accion")])

    def test_a_setback_already_in_a_short_is_not_repeated(self):
        from shorts_app.domain.deaths import death_pieces
        from shorts_app.services.montage_source import _with_deaths
        acts = [MontagePiece(140, 170, "short")]
        self.assertEqual([p.kind for p in _with_deaths(acts, death_pieces([155], 1000))], ["short"])


class SummaryChaptersTest(unittest.TestCase):
    def test_every_act_gets_its_chapter_though_its_cuts_are_short(self):
        """gta3 9 (19 dic): con cortes de 5-7 s, cada acto se pegaba al anterior y faltaban
        capítulos («Grand Theft Aero», «Muertes»)."""
        from shorts_app.domain.montage import youtube_chapters
        names = ["Presentación"] + ["Plaster Blaster"] * 3 + ["Waka"] * 3 + ["Muertes"] * 3
        pieces = [MontagePiece(i * 10, i * 10 + 6, "accion", title=n) for i, n in enumerate(names)]
        self.assertEqual(youtube_chapters(pieces), ["00:00 Presentación", "00:06 Plaster Blaster", "00:24 Waka",
                                                    "00:42 Muertes"])


class ReadBoxesTest(unittest.TestCase):
    def test_default_keeps_the_text_inside_each_box(self):
        from shorts_app.domain.boss_names import TextLine
        from shorts_app.services.contracts import TextRecognizer

        class Whole(TextRecognizer):
            def read(self, image):
                return [TextLine("05:21", 0.9, 10, 30, 500, 560), TextLine("Wasted!", 0.9, 300, 330, 410, 620)]
        box = TextLine("", 1.0, 298, 331, 409, 622)
        self.assertEqual(Whole().read_boxes(Path("x.png"), [box]), ["Wasted!"])


class ReactionsTest(unittest.TestCase):
    def test_your_exclamations_lift_the_seconds_before(self):
        from shorts_app.domain.highlights import REACTION_BONUS, with_reactions
        scores = [1.0] * 10
        lifted = with_reactions(scores, [False] * 6 + [True] + [False] * 3)
        self.assertEqual(lifted[2], 1.0)
        self.assertEqual(lifted[3:7], [1.0 + REACTION_BONUS] * 4)
        self.assertEqual(lifted[7], 1.0)


class AllDeathsTest(unittest.TestCase):
    def test_signs_and_boss_retries_together_without_repeats(self):
        """NTE 1: ningún cartel, pero tres muertes contra el 4.º jefe (pantalla en negro)."""
        from shorts_app.domain.deaths import all_deaths
        self.assertEqual(all_deaths([596, 1581], [1590, 6842, 7087]), [596, 1581, 6842, 7087])
        self.assertEqual(all_deaths([], [6842]), [6842])


class BossShortsInSummaryTest(ScriptedSummaryTest):
    def test_a_boss_short_wins_over_the_boss_plays(self):
        from shorts_app.domain.highlights import BossFight, scripted_summary
        scores, loud, zones, scenes = self._video()
        fight = BossFight(((150, 255),), 260)
        pieces = scripted_summary(scores, loud, zones, [fight], [(150, 260)], scenes, [], [0, 100],
                                  featured=[(200, 225)])
        self.assertTrue(any(p.kind == "short" and p.start >= 200 and p.end <= 225 for p in pieces))
        self.assertFalse(any(p.kind == "jefe" and p.start < 225 and 200 < p.end for p in pieces))


class PinsTimelineDeathsTest(unittest.TestCase):
    def test_the_timeline_marks_the_signs_already_found(self):
        from unittest import mock
        from shorts.analysis.signals import VideoSignals
        from shorts_app.services import suggestion_provider as sp

        class Known:
            available = True
            def known(self, video): return [40]
            def read(self, video): return [40]
        signals = VideoSignals(duration=60, loudness_db=[-30.0] * 60)
        with mock.patch.object(sp, "find_signals", return_value=(signals, None)):
            overview = sp.CachedSignalsSuggestionProvider(Known()).overview(Path("v.mkv"), None)
        self.assertEqual(overview.deaths, (40,))


class DeathsShortTest(MontagePresenterTest):
    """Rezi (19 dic): sí al Short con todas sus muertes; sale solo, tras el resumen."""

    def test_made_after_the_summary_when_there_are_deaths(self):
        from shorts_app.domain.deaths import deaths_short
        self.source.deaths_short = deaths_short([100, 200, 300], 1000)
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_shorts_generated(self.video, self.out)
        names = []
        for _ in range(2):
            job = self.runner.request
            names.append(job.args[list(job.args).index("--nombre") + 1])
            self.out.mkdir(exist_ok=True)
            (self.out / names[-1]).write_bytes(b"mp4")
            self.runner.request = None
            self.runner.on_finished(0)
        self.assertEqual(names, ["SHORT_13_montaje_resumen.mp4", "SHORT_13_montaje_fails.mp4"])
        self.assertIn("fails", job.args)

    def test_what_does_not_fit_in_a_short_goes_in_another(self):
        """Rezi (24 dic, Apex 77): «en fails y kills faltan algunos»."""
        self.source.deaths_short = [_piece(100 * k, 100 * k + 60, kind="fallo") for k in range(1, 6)]
        self.presenter.on_context_changed(self.video, self.out)
        self.presenter.on_shorts_generated(self.video, self.out)
        made = []
        while self.runner.request is not None:
            args = list(self.runner.request.args)
            made.append((args[args.index("--nombre") + 1], sum(a.endswith(":fallo") for a in args)))
            self.out.mkdir(exist_ok=True)
            (self.out / made[-1][0]).write_bytes(b"mp4")
            self.runner.request = None
            self.runner.on_finished(0)
        self.assertEqual(made[1:4], [("SHORT_13_montaje_fails.mp4", 2), ("SHORT_13_montaje_fails_2.mp4", 2),
                                     ("SHORT_13_montaje_fails_3.mp4", 1)])

    def test_stops_before_a_loading_screen(self):
        from shorts_app.domain.deaths import deaths_short
        dead = [False] * 1000
        dead[185] = True                                     # gta3 9: carga tras «Mission failed» (3:04)
        self.assertEqual([(p.start, p.end) for p in deaths_short([184, 500], 1000, dead)], [(177, 185), (493, 502)])

    def test_none_is_left_out(self):
        """gta3 10: salían 11 de 17 para caber en un minuto; ahora todas, en los Shorts que hagan falta."""
        from shorts_app.domain.deaths import deaths_short
        from shorts_app.domain.montage import SHORT_LIMIT, split_shorts, total_seconds
        deaths = list(range(100, 5000, 100))
        shorts = split_shorts(deaths_short(deaths, 5000))
        self.assertEqual([p.peak for short in shorts for p in short], deaths)
        self.assertTrue(all(total_seconds(short) <= SHORT_LIMIT for short in shorts))


class MultiPartShortsTest(unittest.TestCase):
    def test_a_short_made_of_pieces_only_takes_its_pieces(self):
        """El Short de muertes va de 0:10 a 4:50 a trozos: la cinemática de 1:40 sigue libre."""
        from unittest import mock
        from shorts_app.domain.montage import MontageOptions
        from shorts_app.domain.publishing import ShortCandidate
        from shorts_app.services import montage_source as ms
        long_short = ShortCandidate(file=Path("SHORT_9_montaje_fails.mp4"), kind="fails", start=10, end=290,
                                    parts=((10, 15), (285, 290)))
        source = ms.SignalsMontageSource(lambda out, video: [long_short])
        analysis = mock.Mock(scenes=[(100, 140, "cine")])
        analysis.signals.hud = []
        analysis.scores.return_value, analysis.dead_runs.return_value = [1.0] * 300, []
        with mock.patch.object(source, "_analysis", return_value=analysis), \
                mock.patch.object(source, "_exclaimed", return_value=[False] * 300), \
                mock.patch.object(ms, "story_cuts", return_value=[]) as story:
            source.pieces(Path("v.mkv"), Path("out"), MontageOptions(kind=MontageKind.STORY))
        self.assertEqual(story.call_args[0][1], [(100, 140, "cine")])


class DeathsReportTest(unittest.TestCase):
    def test_the_deaths_short_is_listed_with_the_others(self):
        from shorts_app.services.report_reader import read_short_candidates
        from shorts_app.services.report_writer import write_deaths_report
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "SHORT_9_montaje_fails.mp4").write_bytes(b"x")
            write_deaths_report(out, "gta3 9.mkv", "SHORT_9_montaje_fails.mp4", [(593, 597), (822, 826)])
            write_deaths_report(out, "gta3 9.mkv", "SHORT_9_montaje_fails.mp4", [(593, 597)])   # rehecho: una fila
            found = read_short_candidates(out, Path("gta3 9.mkv"))
        self.assertEqual([(s.kind, s.start, s.end) for s in found], [("fails", 593, 597)])



class FailsShortLastTest(unittest.TestCase):
    def test_published_after_the_others(self):
        from shorts_app.domain.publishing import ShortCandidate, ordered_shorts
        fails = ShortCandidate(file=Path("SHORT_9_montaje_fails.mp4"), kind="fails", start=181, end=4685)
        later = ShortCandidate(file=Path("SHORT_9_accion01.mp4"), kind="accion", start=242, end=272)
        self.assertEqual(ordered_shorts([fails, later], ()), [later, fails])
        self.assertEqual(ordered_shorts([fails, later], (fails.file.name,)), [fails, later])   # si tú lo mueves


class ThumbnailInsideTheShortTest(unittest.TestCase):
    def test_a_short_of_pieces_takes_its_thumbnail_inside_itself(self):
        from datetime import date
        from shorts_app.domain.publishing import PublishDraft, Schedule, ShortCandidate, build_plan
        fails = ShortCandidate(file=Path("SHORT_9_montaje_fails.mp4"), kind="fails", start=181, end=4685,
                               parts=((181, 186), (593, 598), (4680, 4685)))
        items = build_plan(PublishDraft(long_title="GTA 3 #9"), None, "", [fails], [], date(2026, 12, 21), Schedule())
        self.assertEqual([i.thumbnail_at for i in items if i.file == fails.file], [8.5])   # el cartel del 2.º


class FailsNotRepeatedTest(unittest.TestCase):
    def test_the_fails_short_does_not_repeat_every_short(self):
        from shorts_app.domain.publishing import ShortCandidate, repeated_moments
        fails = ShortCandidate(file=Path("f.mp4"), kind="fails", start=181, end=4685, parts=((181, 186), (4680, 4685)))
        action = ShortCandidate(file=Path("a.mp4"), kind="accion", start=242, end=272)
        same = ShortCandidate(file=Path("p.mp4"), kind="pin", start=245, end=270)
        self.assertEqual(repeated_moments([fails, action, same]), [("a.mp4", "p.mp4")])


class FailsEditedInBlurTest(unittest.TestCase):
    def test_editing_the_fails_short_keeps_the_blur(self):
        from shorts_app.presenters.views import FormValues
        form = FormValues(kinds=("accion",), mode="crop", zoom=1.0, clip_duration=27, action_clips=3, max_cinematic=60,
                          prefix="SHORT", dry_run=False, audio_only=False, use_gpu=True)
        self.assertEqual((form.mode_for("accion"), form.mode_for("fails")), ("crop", "blur"))


class FailsChapterTest(unittest.TestCase):
    def test_a_fail_without_act_is_not_a_chapter(self):
        """Sin capítulos (resumen sin actos) salía «01:57 Intento fallido» como capítulo."""
        from shorts_app.domain.montage import youtube_chapters
        pieces = [MontagePiece(0, 60, "accion"), MontagePiece(100, 107, "fallo"), MontagePiece(200, 207, "fallo"),
                  MontagePiece(300, 360, "cine"), MontagePiece(400, 460, "accion")]
        self.assertEqual(youtube_chapters(pieces, [0, 60, 67, 74, 134]),
                         ["00:00 Pelea", "01:14 Cinemática", "02:14 Pelea"])


class NoDeathWordOnYouTubeTest(unittest.TestCase):
    """Rezi (19 dic): «En yt no pongas muertes». Ni en títulos ni en capítulos."""

    def test_titles_and_chapter_labels(self):
        from shorts_app.domain.montage import KIND_LABELS
        from shorts_app.domain.publishing import DEATHS_TITLE, ShortCandidate, propose_short_titles
        short = ShortCandidate(file=Path("SHORT_9_montaje_fails.mp4"), kind="fails", start=10, end=290)
        titles = propose_short_titles("GTA 3 #9", [short], [])
        self.assertEqual(titles, {short.file.name: f"{DEATHS_TITLE} · GTA 3 #9"})
        for text in (*titles.values(), *KIND_LABELS.values()):
            self.assertNotIn("muert", text.lower())


class TooFewFailsTest(unittest.TestCase):
    def test_no_short_with_only_three(self):
        """NTE: 3 reintentos contra un jefe daban un Short de 15 s; mejor ninguno."""
        from unittest import mock
        from shorts_app.domain.montage import MontageOptions
        from shorts_app.services import montage_source as ms
        source = ms.SignalsMontageSource(lambda out, video: [])
        analysis = mock.Mock(dead=[False] * 900, scenes=[])
        analysis.signals.hud = []
        analysis.scores.return_value, analysis.dead_runs.return_value = [1.0] * 900, []
        analysis.boss_deaths.return_value = []
        with mock.patch.object(source, "_analysis", return_value=analysis):
            few = source.pieces(Path("v.mkv"), None, MontageOptions(kind=MontageKind.DEATHS), deaths=[100, 300, 500])
            enough = source.pieces(Path("v.mkv"), None, MontageOptions(kind=MontageKind.DEATHS),
                                   deaths=[100, 200, 300, 400, 500])
        self.assertEqual((few, len(enough)), ([], 5))


class MenusTest(unittest.TestCase):
    """NTE (19 dic): en el resumen se colaban los menús de «Logros» y «Atuendo»."""

    def test_text_heavy_seconds_make_a_menu(self):
        from shorts_app.domain.deaths import menu_ranges
        boxes = [(t, 5) for t in range(100)] + [(3916, 29), (3920, 30), (3961, 36), (3962, 36), (5000, 13)]
        self.assertEqual(menu_ranges(boxes, 6000), [(3914, 3923), (3959, 3965)])   # 5000: un cartel suelto

    def test_the_cache_keeps_the_menus(self):
        from shorts_app.services.death_reader import CachedDeathReader

        class Scanner:
            available = True
            def known(self, video): return None
            def read(self, video): raise AssertionError("debe usar scan")
            def scan(self, video): return [40], [(100, 30), (103, 25), (400, 7)], [(40.0, "wasted"), (300.0, "PLACED #6"), (500.0, "PLACED #1")]
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            reader = CachedDeathReader(Scanner(), Path(tmp) / "m.json")
            self.assertEqual((reader.menus(video), reader.read(video)), ([], [40, 300]))   # quedar 6.º también es un fail
            again = CachedDeathReader(Scanner(), Path(tmp) / "m.json")
            self.assertEqual((again.known(video), again.menus(video)), ([40, 300], [(98, 106)]))
            self.assertEqual(again.results(video), [300])

    def test_the_summary_skips_menus(self):
        from unittest import mock
        from shorts_app.domain.montage import MontageOptions
        from shorts_app.services import montage_source as ms
        source = ms.SignalsMontageSource(lambda out, video: [])
        analysis = mock.Mock(dead=[False] * 900, scenes=[], bosses=[])
        analysis.signals.hud = []
        analysis.signals.brightness, analysis.signals.loudness_db = [0.5] * 900, [-30.0] * 900
        analysis.scores.return_value, analysis.dead_runs.return_value = [1.0] * 900, [(5, 8)]
        analysis.boss_deaths.return_value = []
        analysis.black.return_value = [False] * 900
        with mock.patch.object(source, "_analysis", return_value=analysis), \
                mock.patch.object(ms, "summary_cuts", return_value=[]) as cuts:
            source.pieces(Path("v.mkv"), None, MontageOptions(kind=MontageKind.SUMMARY), menus=[(300, 340)])
        self.assertEqual(cuts.call_args[0][6], [(5, 8), (300, 340)])


class OcrScanTest(unittest.TestCase):
    """El escaneo de verdad (con lector y ffmpeg falsos): 19 dic se rompía al juntar menús."""

    def test_finds_signs_and_menus(self):
        import struct
        from shorts_app.domain.boss_names import TextLine
        from shorts_app.services.death_reader import OcrDeathReader
        header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 640, 360)

        class Ffmpeg:
            def probe_duration(self, video): return 20.0
            def sample_frames(self, video, directory, start, length, width, keyframes, every, args):
                directory.mkdir(parents=True, exist_ok=True)
                shots = []
                for s in range(start, start + int(length)):
                    image = directory / f"{s}.png"
                    image.write_bytes(header)
                    shots.append((float(s), image))
                return shots

        class Recognizer:
            def locate(self, image):
                second = int(image.stem)
                if second == 5:     # cartel grande
                    return [TextLine("", 1.0, 150, 190, 200, 440)]
                if 12 <= second <= 13:   # menú (dos fotogramas)
                    return [TextLine("", 1.0, 10 * k, 10 * k + 8, 10, 100) for k in range(20)]
                return []
            def read_boxes(self, image, boxes): return ["wasted"]
        deaths, menus, signs = OcrDeathReader(Recognizer(), Ffmpeg()).scan(Path("v.mkv"))   # menus: el texto
        self.assertEqual((deaths, menus), ([5], [(12, 20), (13, 20)]))
        self.assertIn((5.0, "wasted"), signs)


class OutroTest(unittest.TestCase):
    """Rezi (20 dic): «lo único que falta son los últimos 10 s… que suele ser despedida»."""

    def test_starts_where_you_say_goodbye(self):
        from shorts_app.domain.highlights import outro_piece
        said = "perfecto perfecto pues gente vamos a dejar aquí el episodio y nos vemos en el siguiente"
        times = [5579, 5580, 5581, 5581.3, 5581.6, 5581.8, 5582, 5582.2, 5582.4, 5582.7, 5584, 5584.3,
                 5585, 5585.3, 5585.6, 5586]
        words = [(5560.0, "me"), (5561.0, "pregunto")] + list(zip(times, said.split()))
        self.assertEqual([(p.start, p.end, p.kind) for p in outro_piece(words, 5587)], [(5579, 5587, "outro")])

    def test_without_words_the_last_ten_seconds_before_the_black(self):
        from shorts_app.domain.highlights import outro_piece
        dark = [False] * 995 + [True] * 5
        self.assertEqual([(p.start, p.end) for p in outro_piece([], 1000, (), dark)], [(985, 995)])

    def test_the_summary_ends_with_it(self):
        from shorts_app.domain.highlights import with_outro
        pieces = [MontagePiece(100, 107, "accion"), MontagePiece(980, 990, "accion"), MontagePiece(992, 999, "fallo")]
        result = with_outro(pieces, [MontagePiece(985, 995, "outro")])
        self.assertEqual([(p.start, p.end, p.kind) for p in result],
                         [(100, 107, "accion"), (980, 985, "accion"), (985, 995, "outro")])
