import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shorts.disk_space import GB, space_problem


class DiskSpaceTest(unittest.TestCase):
    def test_enough_space_says_nothing_and_little_space_says_how_much(self):
        folder = Path(tempfile.gettempdir()) / "no existe aún" / "salida ñ"
        self.assertEqual(space_problem(folder, 300, lambda _: 50 * GB), "")
        problem = space_problem(folder, 300, lambda _: GB // 2)       # 10 Shorts de 30 s: ~3,6 GB
        self.assertIn("quedan 0,5 GB", problem)
        self.assertIn("3,6 GB", problem)

    def test_unknown_free_space_does_not_block(self):
        def broken(_):
            raise OSError("sin permiso")
        self.assertEqual(space_problem(Path("/x"), 300, broken), "")


class FailedRunKeepsReportTest(unittest.TestCase):
    def test_a_run_where_every_video_fails_keeps_the_previous_report(self):
        from shorts.config import Settings
        from shorts.pipeline import ShortsPipeline
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            report = out / "informe_shorts.csv"
            report.write_text("antes", encoding="utf-8")
            pipeline = ShortsPipeline(Settings(output_dir=out), ffmpeg=mock.Mock(), log=lambda _: None)
            with mock.patch.object(pipeline, "_process", side_effect=RuntimeError("Poco espacio")), \
                    mock.patch.object(pipeline, "_clean_leftovers"):
                self.assertEqual(pipeline.run([out / "a.mkv"]), [])
            self.assertEqual(pipeline.failed, [out / "a.mkv"])
            self.assertEqual(report.read_text(encoding="utf-8"), "antes")


if __name__ == "__main__":
    unittest.main()
