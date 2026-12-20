"""Análisis repartido en trozos (CPU + GPU a la vez, 16 dic): mismas señales que de una vez."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import numpy as np

from shorts.analysis import video_analyzer
from shorts.analysis.frame_analyzers import (BossBarAnalyzer, BrightnessAnalyzer, FixedEdgesAnalyzer,
                                             SceneChangeAnalyzer)
from shorts.analysis.video_analyzer import Lane, VideoAnalyzer, chunks, gpu_decoder_args
from shorts.config import AnalysisSettings
from shorts.ffmpeg import FFmpeg

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


class AbsorbTest(unittest.TestCase):
    def test_a_later_piece_is_added_as_if_fed_in_order(self):
        rng = np.random.default_rng(1)
        frames = [(rng.random((360, 640)) * 255).astype(np.uint8) for _ in range(12)]
        for kind in (BrightnessAnalyzer, FixedEdgesAnalyzer, BossBarAnalyzer, SceneChangeAnalyzer):
            whole, first, later = kind(), kind(), kind()
            for i, frame in enumerate(frames):
                whole.feed(frame, i / 2)
                (first if i < 6 else later).feed(frame, i / 2)
            first.absorb(later)
            self.assertEqual(first.per_second(6), whole.per_second(6), kind.__name__)

    def test_gpu_decoder_only_for_known_codecs(self):
        settings = AnalysisSettings()
        self.assertEqual(gpu_decoder_args("h264", settings), ["-c:v", "h264_cuvid", "-resize", "1280x720"])
        self.assertEqual(gpu_decoder_args("prores", settings), [])

    def test_the_video_is_cut_in_pieces_and_the_last_goes_to_the_end(self):
        self.assertEqual([(c.start, c.length) for c in chunks(700, 300)], [(0, 300), (300, 300), (600, None)])
        self.assertEqual([(c.start, c.length) for c in chunks(100, 300)], [(0, None)])

    def test_lanes_seek_to_their_piece(self):
        self.assertEqual(Lane(0, 100, ()).seek_args(), ["-t", "100"])
        self.assertEqual(Lane(100, None, ()).seek_args(), ["-ss", "100"])


class _NoGpu(FFmpeg):
    def can_decode(self, decoder_args, video):
        return False


@unittest.skipUnless(HAS_FFMPEG, "hace falta ffmpeg")
class SplitAnalysisTest(unittest.TestCase):
    """Con un vídeo sintético y la «GPU» hecha con la CPU: las señales de dos trozos son las de uno."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.video = cls.dir / "v.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=24",
                        "-f", "lavfi", "-i", "sine=f=440:d=24", "-shortest", "-c:v", "libx264", "-g", "30",
                        "-c:a", "aac", str(cls.video)], check=True)

    def _analyze(self, ffmpeg, **changes):
        settings = replace(AnalysisSettings(), gpu_min_seconds=0, **changes)
        log = []
        return VideoAnalyzer(ffmpeg, settings, log.append).analyze(self.video), log

    def test_two_pieces_give_the_same_signals(self):
        whole, _ = self._analyze(FFmpeg(), gpu_decode=False)
        with mock.patch.object(video_analyzer, "gpu_decoder_args", lambda codec, s: ["-threads", "2"]):
            split, log = self._analyze(FFmpeg(), chunk_seconds=5)
        self.assertIn("CPU y GPU a la vez, en 5 trozos", log[0])
        self.assertTrue(any(line.startswith("  Trozos hechos:") for line in log))
        self.assertEqual(split.duration, whole.duration)
        self.assertEqual(split.loudness_db, whole.loudness_db)
        self.assertEqual(split.cuts, whole.cuts)
        # Tras saltar a la mitad, el filtro fps puede quedarse con el fotograma de al lado: casi igual.
        for name in ("brightness", "letterbox", "boss_bar", "fixed_edges", "corner_ui"):
            for a, b in zip(getattr(split, name), getattr(whole, name)):
                self.assertAlmostEqual(a, b, delta=0.03, msg=name)
        for a, b in zip(split.scene, whole.scene):     # el primer fotograma de cada trozo, con el anterior
            self.assertAlmostEqual(a, b, delta=0.03, msg="scene")
        self.assertTrue(any("100 %" in line or "90 %" in line for line in log))

    def test_without_gpu_it_is_one_piece(self):
        _, log = self._analyze(_NoGpu())
        self.assertIn("una sola lectura", log[0])

    def test_a_gpu_that_fails_midway_is_redone_by_the_cpu(self):
        whole, _ = self._analyze(FFmpeg(), gpu_decode=False)
        with mock.patch.object(video_analyzer, "gpu_decoder_args", lambda codec, s: ["-c:v", "no_existe"]), \
                mock.patch.object(FFmpeg, "can_decode", lambda self, args, video: True):
            split, log = self._analyze(FFmpeg(), chunk_seconds=5)
        self.assertTrue(any("sigue la CPU" in line for line in log))
        self.assertEqual(split.loudness_db, whole.loudness_db)
        self.assertEqual(split.brightness, whole.brightness)


if __name__ == "__main__":
    unittest.main()
