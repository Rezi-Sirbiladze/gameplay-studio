"""La miniatura del vídeo largo de verdad: ffmpeg saca el fotograma y Qt pinta el rótulo."""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from shorts_app.domain.long_thumbnail import ThumbnailPlan


@unittest.skipUnless(importlib.util.find_spec("PySide6") and shutil.which("ffmpeg"), "sin PySide6 o ffmpeg")
class LongThumbnailRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication      # no QGuiApplication: los tests de widgets que vengan detrás lo necesitan
        cls.app = QApplication.instance() or QApplication([])
        cls._tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls._tmp.name) / "salida ñá"
        cls.folder.mkdir()
        cls.video = cls.folder / "vídeo corto.mkv"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=854x480:rate=30:duration=10", "-c:v", "libx264", "-preset", "ultrafast",
                        str(cls.video)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _maker(self):
        from shorts_app.services.long_thumbnail_maker import QtLongThumbnailMaker
        return QtLongThumbnailMaker()

    def test_makes_a_1280x720_jpg_with_the_caption_and_leaves_nothing_behind(self):
        from PySide6.QtGui import QImage
        out = self._maker().make(self.video, ThumbnailPlan(5, "Jefe de la Torre", around=2),
                                 self.folder / "miniatura.jpg")
        image = QImage(str(out))
        self.assertEqual((image.width(), image.height()), (1280, 720))
        self.assertLess(out.stat().st_size, 2 * 1024 * 1024)              # lo que admite YouTube
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["miniatura.jpg", "vídeo corto.mkv"])

    def test_a_second_past_the_end_is_an_error_without_leftovers(self):
        with self.assertRaises(OSError):
            self._maker().make(self.video, ThumbnailPlan(500), self.folder / "fuera.jpg")
        self.assertFalse(any(p.name.startswith("fuera") for p in self.folder.iterdir()))


if __name__ == "__main__":
    unittest.main()
