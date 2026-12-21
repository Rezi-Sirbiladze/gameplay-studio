"""Rondas 6-10 de rendimiento (Rezi, 16 dic: «más de todo… sin perder calidad»)."""
from __future__ import annotations

import dataclasses
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from shorts.analysis import VideoSignals
from shorts.analysis.black_frames import BlackFrameSignal, merge_runs, parse_black_metadata, runs_inside
from shorts.analysis.shot_cuts import ShotCutSignal
from shorts.analysis.video_analyzer import VideoAnalyzer, split_graph
from shorts.cache import AnalysisCache
from shorts.config import AnalysisSettings, RenderSettings, ScoringSettings, Settings
from shorts.planning import Clip, ClipKind
from shorts.rendering.color_luts import (grade_expressions, grade_reference, screen_expression,
                                        screen_reference)
from shorts.rendering.montage_fx import MontageComposer, PieceSource

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _ffmpeg_raw(inputs, graph):
    """Un fotograma yuv420p 256x256 de cada entrada (bytes) → el que sale de `graph`."""
    with tempfile.TemporaryDirectory() as tmp:
        args = []
        for i, data in enumerate(inputs):
            path = Path(tmp) / f"{i}.yuv"
            path.write_bytes(data)
            args += ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "256x256", "-i", str(path)]
        out = subprocess.run(["ffmpeg", "-v", "error", *args, "-filter_complex", graph, "-f", "rawvideo",
                              "-frames:v", "1", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8)


def _plane_image(y, u, v):
    return y.astype(np.uint8).tobytes() + u.astype(np.uint8).tobytes() + v.astype(np.uint8).tobytes()


class ColorTableTest(unittest.TestCase):
    """Las tablas dan los mismos píxeles que los filtros de antes, para TODOS los valores."""

    GRADE = (1.12, 1.22, 0.03, 1.08, 7, 5)

    def test_reference_formulas(self):
        self.assertEqual(screen_reference(0, 180, 0.35), 63)      # 0 + 180·0,35 justo: sin perder uno
        self.assertEqual(screen_reference(255, 0, 0.35), 255)
        self.assertEqual(grade_reference(0, 128, 128, *self.GRADE)[0], 16)   # el brillo, en 16-235
        self.assertIn("7/20", screen_expression(0.35))

    @unittest.skipUnless(HAS_FFMPEG, "hace falta ffmpeg")
    def test_one_lutyuv_is_eq_plus_lutyuv(self):
        y = np.tile(np.arange(256), (256, 1))
        chroma = np.tile(np.arange(128) * 2, (128, 1))
        image = _plane_image(y, chroma, chroma + 1)
        old = _ffmpeg_raw([image], "[0:v]eq=contrast=1.12:saturation=1.22:brightness=0.03:gamma=1.08,"
                                   "lutyuv=u='clip(val+7,0,255)':v='clip(val-5,0,255)'")
        new = _ffmpeg_raw([image], f"[0:v]lutyuv={grade_expressions(*self.GRADE)}")
        self.assertTrue(np.array_equal(old, new))
        expected = [grade_reference(int(v), 128, 128, *self.GRADE)[0] for v in range(256)]
        self.assertEqual(list(old[:256]), expected)

    @unittest.skipUnless(HAS_FFMPEG, "hace falta ffmpeg")
    def test_lut2_is_the_screen_blend(self):
        top = np.tile(np.arange(256), (256, 1))
        grey = np.full((128, 128), 128)
        a, b = _plane_image(top, grey, grey), _plane_image(top.T, grey + 20, grey - 20)
        old = _ffmpeg_raw([a, b], "[0:v][1:v]blend=c0_mode=screen:c0_opacity=0.35")
        new = _ffmpeg_raw([a, b], f"[0:v][1:v]lut2={screen_expression(0.35)}")
        # ffmpeg 6 y 8 redondean `blend` justo así; el 4.4 (más viejo) da 1 menos en 2 de los
        # 65 536 pares (0·180 y 1·180): invisible.
        differ = old.astype(int) - new.astype(int)
        self.assertLessEqual(int(np.count_nonzero(differ)), 2)
        self.assertLessEqual(int(np.abs(differ).max()), 1)


class BlackFramesTest(unittest.TestCase):
    METADATA = """frame:3 pts:3 pts_time:0.1
lavfi.black_start=0.1
frame:30 pts:30 pts_time:1
lavfi.black_end=1
frame:90 pts:90 pts_time:3
lavfi.black_start=3"""

    def test_parse_and_an_open_run_lasts_to_the_end_of_the_piece(self):
        self.assertEqual(parse_black_metadata(self.METADATA.splitlines()), [(0.1, 1.0), (3.0, float("inf"))])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / BlackFrameSignal.file_name).write_text(self.METADATA)
            self.assertEqual(BlackFrameSignal().runs(Path(tmp), offset=300, length=5), [(300.1, 301.0), (303.0, 305.0)])

    def test_runs_split_by_two_analysis_pieces_are_joined(self):
        merged = merge_runs([(303.0, 305.0), (305.0, 305.4), (300.1, 301.0), (900, float("inf"))], 0.05, 901)
        self.assertEqual(merged, [[300.1, 301.0], [303.0, 305.4], [900, 901.0]])

    def test_runs_inside_a_piece_are_relative_padded_and_long_enough(self):
        runs = [[99.0, 100.5], [104.0, 104.1], [106.0, 107.0]]
        inside = runs_inside(runs, start=100, length=8, pad=0.04)
        self.assertEqual(inside, [(0.0, 0.54), (5.96, 7.04)])    # 0,1 s de negro no es un fundido

    def test_the_branch_shares_the_cuts_thumbnail(self):
        graph = split_graph("fps=2,scale=640:360,format=gray", 2, ShotCutSignal(30, 10), BlackFrameSignal())
        self.assertEqual(graph.count("scale=160:90"), 1)
        self.assertIn("split=2[cuts_small][blacks_small]", graph)
        self.assertIn("[blacks_small]blackdetect=d=0:pix_th=0.1,", graph)
        self.assertIn("[cuts_small]scdet=", graph)

    def test_old_caches_still_load_and_the_option_does_not_invalidate_them(self):
        old = VideoSignals(3, [0.0] * 3).to_dict()
        del old["blacks"]
        self.assertIsNone(VideoSignals.from_dict(old).blacks)
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            with_blacks = AnalysisCache(Path(tmp), AnalysisSettings())._path_for(video)
            without = AnalysisCache(Path(tmp), dataclasses.replace(AnalysisSettings(), detect_blacks=False))._path_for(video)
            self.assertEqual(with_blacks, without)

    @unittest.skipUnless(HAS_FFMPEG, "hace falta ffmpeg")
    def test_the_analysis_finds_a_fade_to_black(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=12",
                            "-f", "lavfi", "-i", "sine=d=12", "-vf", "drawbox=enable='between(t,5,6.5)':c=black:t=fill",
                            "-c:v", "libx264", "-g", "30", "-c:a", "aac", "-shortest", str(video)], check=True)
            settings = dataclasses.replace(AnalysisSettings(), gpu_decode=False)
            signals = VideoAnalyzer(_ffmpeg(), settings, lambda line: None).analyze(video)
        self.assertEqual(len(signals.blacks), 1)
        start, end = signals.blacks[0]
        self.assertAlmostEqual(start, 5.0, delta=0.05)
        self.assertAlmostEqual(end, 6.5, delta=0.05)


def _ffmpeg():
    from shorts.ffmpeg import FFmpeg
    return FFmpeg()


class KnownBlacksTest(unittest.TestCase):
    def test_the_montage_does_not_read_a_piece_again_when_its_blacks_are_known(self):
        ffmpeg = mock.Mock()
        composer = MontageComposer(ffmpeg, mock.Mock(), workers=2, say=lambda line: None)
        parts = [PieceSource(Path("v.mkv"), 100, 5, blacks=((0.0, 0.5),)), PieceSource(Path("v.mkv"), 200, 4, blacks=())]
        self.assertEqual(composer._black_cuts(parts), [(0.5, 5), (0.0, 4)])
        ffmpeg.black_runs.assert_not_called()


class TransitionBatchTest(unittest.TestCase):
    def test_transitions_go_three_per_ffmpeg_and_can_run_more_at_once(self):
        used, batches = [], []
        composer = MontageComposer(mock.Mock(), mock.Mock(), workers=3, transition_workers=6)
        composer._transitions = lambda wanted, t, work_dir: batches.append([k for k, _ in wanted])
        with mock.patch("shorts.rendering.montage_fx.ThreadPoolExecutor", side_effect=lambda max_workers: used.append(
                max_workers) or __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers)):
            composer._render_transitions(30, 0.25, mock.Mock(transitions=("fade",)), Path("."))
        self.assertEqual(used, [6])
        self.assertEqual(sorted(k for batch in batches for k in batch), list(range(29)))
        self.assertEqual(max(len(batch) for batch in batches), 3)
        self.assertEqual(MontageComposer(mock.Mock(), mock.Mock(), workers=3)._transition_workers, 3)

    def test_a_failed_group_is_redone_one_by_one_with_the_fallback(self):
        from shorts.ffmpeg import FFmpegError
        from shorts.rendering.montage_fx import FALLBACK_TRANSITION
        done = []

        def transitions(wanted, t, work_dir):
            if len(wanted) > 1 or wanted[0] == (1, "zoomin"):
                raise FFmpegError("no")
            done.append(wanted[0])

        composer = MontageComposer(mock.Mock(), mock.Mock(), workers=1)
        composer._transitions = transitions
        composer._render_transitions(4, 0.25, mock.Mock(transitions=("zoomin",)), Path("."))
        self.assertEqual(done, [(0, "zoomin"), (1, FALLBACK_TRANSITION), (2, "zoomin")])


class PairSchedulerTest(unittest.TestCase):
    def test_each_transition_once_as_soon_as_its_two_pieces_exist(self):
        from shorts.rendering.pair_scheduler import PairScheduler
        groups, reports = [], []
        scheduler = PairScheduler(8, 3, lambda ks: groups.append(list(ks)))
        for piece in (1, 0, 3, 2, 7, 5, 6):
            scheduler.ready(piece)
        self.assertNotIn(4, [k for g in groups for k in g])     # falta el trozo 4: ni la 3 ni la 4
        scheduler.ready(4)
        scheduler.finish(lambda done, total: reports.append((done, total)))
        self.assertEqual(sorted(k for g in groups for k in g), list(range(7)))
        self.assertLessEqual(max(len(g) for g in groups), 3)
        self.assertEqual(reports[-1], (7, 7))

    def test_an_error_reaches_finish_and_cancel_stops_launching(self):
        from shorts.ffmpeg import FFmpegError
        from shorts.rendering.pair_scheduler import PairScheduler

        def fail(ks):
            raise FFmpegError("no")

        scheduler = PairScheduler(3, 1, fail)
        for piece in range(3):
            scheduler.ready(piece)
        with self.assertRaises(FFmpegError):
            scheduler.finish()
        calls = []
        other = PairScheduler(5, 3, calls.append)
        other.ready(0)
        other.ready(1)
        other.cancel()
        self.assertEqual(calls, [])


class LongestFirstTest(unittest.TestCase):
    def test_long_clips_start_first_and_the_results_keep_their_order(self):
        from shorts.pipeline import ShortsPipeline
        clips = [Clip(ClipKind.ACTION, 0, 10), Clip(ClipKind.BOSS, 100, 160), Clip(ClipKind.CINEMATIC, 300, 330)]
        started = []
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(output_dir=Path(folder), prefix="T", kinds=frozenset({"accion"}),
                                scoring=ScoringSettings(), render=dataclasses.replace(RenderSettings(), workers=1,
                                                                                      encoder="libx264"))
            pipeline = ShortsPipeline(settings, ffmpeg=mock.Mock(), log=lambda line: None)
            pipeline._signals_for = lambda video: mock.Mock(duration=0, voice_track=-1, hud=[])
            pipeline._planner = mock.Mock(plan=mock.Mock(return_value=clips))
            pipeline._renderer = mock.Mock(encoder=mock.Mock())
            pipeline._renderer.encoder.name = "libx264"
            pipeline._renderer.render.side_effect = lambda video, clip, output, *subtitles, **audio: started.append(clip.duration)
            records = pipeline.run([Path("v.mkv")])
        self.assertEqual(started, [60, 30, 10])
        self.assertEqual([r.clip.start for r in records], [0, 100, 300])


if __name__ == "__main__":
    unittest.main()
