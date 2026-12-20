"""Limpieza de restos propios de trabajos cancelados y audio por trozos."""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from shorts.analysis.audio import loudness_per_second
from shorts.housekeeping import remove_stale_analysis_dirs, remove_stale_partials

OLD = time.time() - 2 * 3600


def _age(path: Path, when: float = OLD) -> None:
    os.utime(path, (when, when))


class HousekeepingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _dir(self, name, files, old=True):
        folder = self.root / name
        folder.mkdir()
        for file in files:
            (folder / file).write_bytes(b"x")
            if old:
                _age(folder / file)
        if old:
            _age(folder)
        return folder

    def test_only_our_abandoned_analysis_folders_are_removed(self):
        ours_new = self._dir("shorts_analisis_abc", ["audio.raw", "ffmpeg.log"])
        ours_old = self._dir("shorts_x1y2", ["audio.raw", "cortes.txt"])
        running = self._dir("shorts_analisis_now", ["audio.raw"], old=False)     # análisis en marcha
        thumbs = self._dir("shorts_app_miniaturas", ["a.jpg"])                  # caché de la app
        other = self._dir("shorts_de_alguien", ["video.mp4"])                   # no es nuestro
        removed = remove_stale_analysis_dirs(self.root)
        self.assertEqual(sorted(p.name for p in removed), ["shorts_analisis_abc", "shorts_x1y2"])
        self.assertFalse(ours_new.exists() or ours_old.exists())
        self.assertTrue(running.exists() and thumbs.exists() and other.exists())

    def test_only_old_partial_clips_are_removed(self):
        old = self.root / "SHORT_1_jefe01.parcial.mp4"
        recent = self.root / "SHORT_1_jefe02.parcial.mp4"
        finished = self.root / "SHORT_1_jefe03.mp4"
        for file in (old, recent, finished):
            file.write_bytes(b"x")
        _age(old)
        _age(finished)
        self.assertEqual(remove_stale_partials(self.root), [old])
        self.assertTrue(recent.exists() and finished.exists())


class AudioChunksTest(unittest.TestCase):
    def test_reading_by_chunks_gives_the_same_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            pcm = Path(tmp) / "audio.raw"
            samples = (np.random.default_rng(1).standard_normal(8000 * 25 + 333) * 3000).astype("<i2")
            samples[8000 * 3: 8000 * 4] = 0                                  # un segundo en silencio
            samples.tofile(pcm)
            whole = loudness_per_second(pcm, 8000, chunk_seconds=1000)
            self.assertEqual(loudness_per_second(pcm, 8000, chunk_seconds=7), whole)
            self.assertEqual(len(whole), 25)
            self.assertEqual(whole[3], -90.0)
