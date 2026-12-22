"""El recorte de pines de verdad (ffmpeg real, libx264): clips, informe, repetir y errores."""
import contextlib
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shorts_app import pin_cutter
from shorts_app.services.report_reader import PINS_REPORT_NAME


@unittest.skipUnless(shutil.which("ffmpeg"), "sin ffmpeg")
class PinCutterRunTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.video = Path(cls._tmp.name) / "partida ñá.mkv"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=640x360:rate=30:duration=40", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=40", "-c:v", "libx264", "-preset", "ultrafast",
                        "-c:a", "aac", str(cls.video)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def setUp(self):
        self.out = Path(tempfile.mkdtemp(dir=self._tmp.name, prefix="salida "))

    def _cut(self, *extra):
        argv = [str(self.video), "-o", str(self.out), "--pin", "10", "--pin", "30", "--antes", "3",
                "--despues", "3", "--sin-ajustar", "--sin-buscar", "--codificador", "libx264", *extra]
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = pin_cutter.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_cuts_each_pin_writes_the_report_and_does_not_repeat_work(self):
        code, log, _ = self._cut()
        self.assertEqual(code, 0, log)
        clips = sorted(p.name for p in self.out.glob("*.mp4"))
        self.assertEqual(len(clips), 2)
        report = (self.out / PINS_REPORT_NAME).read_text(encoding="utf-8-sig")
        self.assertTrue(all(name in report for name in clips))
        self.assertFalse(list(self.out.glob("*.tmp")))
        code, log, _ = self._cut()
        self.assertEqual(code, 0)
        self.assertEqual(log.count("ya estaba recortado"), 2)

    def test_if_no_pin_can_be_cut_it_ends_with_an_error(self):
        with mock.patch.object(pin_cutter.ClipRenderer, "render", side_effect=OSError("disco")):
            code, log, err = self._cut()
        self.assertEqual(code, 1)
        self.assertIn("ERROR en", log)
        self.assertIn("ningún pin", err)

    def test_without_room_on_disk_it_says_so_before_cutting(self):
        with mock.patch.object(pin_cutter, "space_problem", return_value="No cabe: quedan 0,1 GB."):
            code, _, err = self._cut()
        self.assertEqual(code, 1)
        self.assertIn("No cabe", err)
        self.assertFalse(list(self.out.glob("*.mp4")))

    def test_a_folder_it_cannot_write_is_a_message_not_a_traceback(self):
        with mock.patch.object(pin_cutter, "remove_stale_partials", side_effect=PermissionError("sin permiso")):
            code, _, err = self._cut()
        self.assertEqual(code, 1)
        self.assertIn("ERROR: sin permiso", err)

    def test_with_your_voice_a_pin_does_not_end_mid_phrase(self):
        import json
        voice = self.out / ".cache" / f"{self.video.stem}.voz.json"
        voice.parent.mkdir(parents=True)
        voice.write_text(json.dumps({"words": [[12.5, 13.6, "ostras"], [13.6, 14.2, "tío"]]}), encoding="utf-8")
        code, log, _ = self._cut()
        self.assertEqual(code, 0, log)
        self.assertIn("Sin cortar frases: 0:00:07-0:00:14 -> 0:00:07-0:00:15", log)


if __name__ == "__main__":
    unittest.main()
