import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shorts_app.services import atomic_file
from shorts_app.services.atomic_file import atomic_write_text


class AtomicWriteTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "carpeta ñ" / "registro.json"

    def tearDown(self):
        self._tmp.cleanup()

    def _replace_failing(self, times):
        real, calls = os.replace, []

        def fake(source, target):
            calls.append(target)
            if len(calls) <= times:
                raise PermissionError("abierto por otro proceso")
            real(source, target)
        return fake, calls

    def test_a_file_open_for_a_moment_is_retried(self):
        atomic_write_text(self.path, "antes")
        fake, calls = self._replace_failing(3)
        with mock.patch.object(atomic_file.os, "replace", fake), mock.patch.object(atomic_file, "REPLACE_WAIT", 0):
            atomic_write_text(self.path, "después")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "después")
        self.assertEqual(len(calls), 4)

    def test_if_it_never_frees_the_old_file_stays_and_no_temporary_is_left(self):
        atomic_write_text(self.path, "antes")
        fake, _ = self._replace_failing(99)
        with mock.patch.object(atomic_file.os, "replace", fake), mock.patch.object(atomic_file, "REPLACE_WAIT", 0):
            with self.assertRaises(PermissionError):
                atomic_write_text(self.path, "después")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "antes")
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["registro.json"])


if __name__ == "__main__":
    unittest.main()
