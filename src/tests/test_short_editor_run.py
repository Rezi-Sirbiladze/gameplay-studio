"""El editor de Shorts de verdad (ffmpeg, vídeo sintético): corta, guarda el original y apunta el cambio."""
import contextlib
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from shorts_app import short_editor

HAS_FFMPEG = shutil.which("ffmpeg") is not None


@unittest.skipUnless(HAS_FFMPEG, "sin ffmpeg")
class ShortEditorRunTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="editor ñ "))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.video = self.dir / "vídeo.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "20", "-c:v", "libx264", "-preset",
                        "ultrafast", "-c:a", "aac", str(self.video)], check=True)
        self.short = self.dir / "SHORT_1_accion01_00h00m02s.mp4"
        self.short.write_bytes(b"el del motor")
        (self.dir / "informe_shorts.csv").write_text(
            "video;archivo;tipo;inicio;fin;duracion_s;puntuacion;tramos\n"
            f"vídeo.mkv;{self.short.name};accion;0:00:02;0:00:12;10;1.0;\n", encoding="utf-8-sig")

    def _run(self, *tramos):
        args = [str(self.video), "--short", str(self.short), "--codificador", "libx264"]
        for t in tramos:
            args += ["--tramo", t]
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = short_editor.main(args)
        return code, out.getvalue() + err.getvalue()

    def test_recuts_keeps_the_original_once_and_updates_the_report(self):
        code, log = self._run("4-9", "12-15")
        self.assertEqual(code, 0, log)
        self.assertGreater(self.short.stat().st_size, 1000)              # ya es un vídeo
        backups = list((self.dir / ".ediciones").glob("*.mp4"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), b"el del motor")
        report = (self.dir / "informe_shorts.csv").read_text(encoding="utf-8-sig")
        self.assertIn("0:00:04", report)
        self.assertEqual(self._run("5-10")[0], 0)                        # la segunda vez no pisa la copia
        self.assertEqual(backups[0].read_bytes(), b"el del motor")

    def test_a_cut_past_the_end_is_refused_and_nothing_changes(self):
        code, log = self._run("15-40")
        self.assertEqual(code, 1)
        self.assertIn("ERROR", log)
        self.assertEqual(self.short.read_bytes(), b"el del motor")


if __name__ == "__main__":
    unittest.main()
