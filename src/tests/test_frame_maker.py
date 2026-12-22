import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shorts_app.services.frame_maker import FFmpegFrameMaker


@unittest.skipUnless(shutil.which("ffmpeg"), "sin ffmpeg")
class FrameMakerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.video = Path(cls._tmp.name) / "short ñ.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=1080x1920:rate=30:duration=4", "-c:v", "libx264", "-preset", "ultrafast",
                        str(cls.video)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_a_vertical_frame_fits_in_1280(self):
        out = FFmpegFrameMaker().frame(self.video, 2, Path(self._tmp.name) / "miniaturas" / "a.jpg")
        self.assertIsNotNone(out)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                                str(out)], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(probe, "720,1280")

    def test_past_the_end_or_an_unwritable_folder_is_no_thumbnail_not_a_crash(self):
        self.assertIsNone(FFmpegFrameMaker().frame(self.video, 99, Path(self._tmp.name) / "b.jpg"))
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError("no")):
            self.assertIsNone(FFmpegFrameMaker().frame(self.video, 1, Path(self._tmp.name) / "x" / "c.jpg"))


if __name__ == "__main__":
    unittest.main()
