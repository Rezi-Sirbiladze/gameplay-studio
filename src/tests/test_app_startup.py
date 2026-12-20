"""Arranque de la app: que abra rápido y que la ventana se pueda hacer pequeña (Rezi, 20 dic).

Cada comprobación va en un proceso aparte: lo que mide es qué módulos se importan al abrir.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
HAS_QT = importlib.util.find_spec("PySide6") is not None


def _run(code: str) -> str:
    result = subprocess.run([sys.executable, "-c", code], cwd=SRC, capture_output=True, text=True,
                            env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=120)
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return result.stdout.strip()


class LazyHeavyLibrariesTest(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("googleapiclient"), "sin librerías de Google")
    def test_youtube_account_does_not_import_google_until_used(self):
        tmp = tempfile.mkdtemp()
        out = _run("import sys; from pathlib import Path\n"
                   "from shorts_app.services.youtube.account import GoogleYouTubeAccount\n"
                   f"a = GoogleYouTubeAccount(Path({tmp!r}))\n"
                   "a.has_client_secret(); a.is_authorized()\n"
                   "print(sorted(m for m in ('googleapiclient', 'google_auth_oauthlib', 'requests') if m in sys.modules))")
        self.assertEqual(out, "[]")

    def test_checking_for_the_ocr_does_not_load_it(self):
        out = _run("import sys\n"
                   "from shorts_app.services.text_reader import RapidOcrRecognizer\n"
                   "RapidOcrRecognizer.installed()\n"
                   "print('rapidocr_onnxruntime' in sys.modules)")
        self.assertEqual(out, "False")


@unittest.skipUnless(HAS_QT, "sin PySide6")
class SmallWindowTest(unittest.TestCase):
    def test_window_can_be_made_small(self):
        out = _run("import tempfile; from pathlib import Path\n"
                   "from PySide6.QtWidgets import QApplication\n"
                   "app = QApplication([])\n"
                   "from shorts_app.main import build_app\n"
                   "w = build_app(Path(tempfile.mkdtemp())).window\n"
                   "hint, low = w.minimumSizeHint(), w.minimumSize()\n"
                   "print(max(hint.width(), low.width()), max(hint.height(), low.height()))")
        width, height = map(int, out.split()[-2:])
        self.assertLessEqual(width, 500)      # antes ~1490 × 860
        self.assertLessEqual(height, 420)


if __name__ == "__main__":
    unittest.main()
