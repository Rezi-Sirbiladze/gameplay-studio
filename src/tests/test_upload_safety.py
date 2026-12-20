"""Repaso 0.45.1: que nada se suba dos veces ni se pierdan datos de Rezi al escribir."""
from __future__ import annotations

import io
import json
import threading
import unittest
from datetime import date, timedelta

from shorts_app.domain.publishing import UploadItem, UploadKind, UploadRecord
from shorts_app.services.atomic_file import atomic_write_text
from shorts_app.services.json_cache import JsonCache
from shorts_app.services.preferences import JsonPreferencesStore
from shorts_app.services.upload_registry import JsonUploadRegistry
from shorts_app.uploader import upload_all

from tests import test_publishing as base
from tests.test_publishing import NOW, SCHEDULE, _FakeUploader, _TempDir


class AtomicWriteTest(_TempDir):
    def test_writes_and_leaves_no_temporary(self):
        target = self.dir / "sub" / "datos.json"
        atomic_write_text(target, "{}")
        atomic_write_text(target, '{"a": 1}')
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"a": 1})
        self.assertEqual([p.name for p in target.parent.iterdir()], ["datos.json"])

    def test_failure_keeps_the_previous_file(self):
        target = self.dir / "datos.json"
        atomic_write_text(target, "viejo")
        with self.assertRaises(OSError):
            atomic_write_text(self.dir / "datos.json" / "imposible", "nuevo")   # padre es un archivo
        self.assertEqual(target.read_text(encoding="utf-8"), "viejo")

    def test_preferences_are_written_whole(self):
        prefs = JsonPreferencesStore(self.dir / "preferencias.json")
        prefs.save_section("publicar", {"shorts_al_dia": 3})
        self.assertEqual(prefs.load_section("publicar"), {"shorts_al_dia": 3})
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["preferencias.json"])


class RegistryTest(_TempDir):
    def test_moved_output_folder_is_still_recognised(self):
        registry = JsonUploadRegistry(self.dir / "registro.json")
        before = self.file("SHORT_nte_1_jefe01_0-40-10.mp4", 1234)
        registry.record(before, UploadRecord("abc", "Jefe · NTE"))
        moved = self.dir / "otra" / before.name
        moved.parent.mkdir()
        before.rename(moved)
        self.assertEqual(registry.get(moved).video_id, "abc")
        other = self.file("SHORT_nte_1_jefe02_0-50-00.mp4", 1234)
        self.assertIsNone(registry.get(other))               # otro nombre: no
        moved.write_bytes(b"x" * 99)
        self.assertIsNone(registry.get(moved))               # regenerado (otro tamaño): no

    def test_unreadable_registry_uploads_nothing_and_is_not_overwritten(self):
        path = self.dir / "registro.json"
        path.write_text('{"roto": ', encoding="utf-8")
        registry = JsonUploadRegistry(path)
        self.assertIn("No se puede leer el registro", registry.problem())
        uploader = _FakeUploader()
        out = io.StringIO()
        item = UploadItem(self.file("s1.mp4"), UploadKind.SHORT, "NTE 1", "", SCHEDULE.at(date(2026, 12, 22)))
        self.assertEqual(upload_all([item], None, uploader, registry, out), 1)
        self.assertEqual(uploader.uploaded, [])
        with self.assertRaises(OSError):
            registry.record(item.file, UploadRecord("x", "y"))
        self.assertEqual(path.read_text(encoding="utf-8"), '{"roto": ')

    def test_missing_registry_is_fine(self):
        self.assertEqual(JsonUploadRegistry(self.dir / "no_existe.json").problem(), "")

    def test_registry_reread_only_when_it_changes(self):
        registry = JsonUploadRegistry(self.dir / "registro.json")
        short = self.file("s1.mp4")
        registry.record(short, UploadRecord("abc", "NTE 1"))
        self.assertEqual(registry.get(short).video_id, "abc")
        other = JsonUploadRegistry(self.dir / "registro.json")      # el subidor escribe en otro proceso
        other.record(self.file("s2.mp4"), UploadRecord("def", "NTE 2"))
        self.assertEqual(registry.get(self.dir / "s2.mp4").video_id, "def")

    def test_record_failure_stops_the_upload(self):
        class _Broken(JsonUploadRegistry):
            def record(self, file, record):
                raise OSError("disco lleno")
        uploader = _FakeUploader()
        out = io.StringIO()
        items = [UploadItem(self.file(f"s{i}.mp4"), UploadKind.SHORT, f"NTE {i}", "", SCHEDULE.at(date(2026, 12, 22)))
                 for i in (1, 2)]
        self.assertEqual(upload_all(items, None, uploader, _Broken(self.dir / "r.json"), out), 1)
        self.assertEqual(len(uploader.uploaded), 1)
        self.assertIn("no se pudo apuntar", out.getvalue())


class JsonCacheThreadsTest(_TempDir):
    def test_parallel_puts_and_saves(self):
        cache = JsonCache(self.dir / "cache.json")
        errors = []

        def work(n):
            try:
                for i in range(200):
                    cache.put(f"{n}-{i}", i)
                    if i % 20 == 0:
                        cache.save()
            except Exception as exc:     # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        cache.save()
        self.assertEqual(errors, [])
        self.assertEqual(len(json.loads((self.dir / "cache.json").read_text(encoding="utf-8"))), 800)


class StaleCalendarTest(unittest.TestCase):
    """Con la app abierta desde ayer, el «primer día libre» leído entonces ya sería hoy."""

    setUp = base.PublishPresenterTest.setUp
    _ready = base.PublishPresenterTest._ready

    def test_first_day_never_before_tomorrow(self):
        self._ready()
        self.assertEqual(self.view.settings.first_day, date(2026, 12, 22))
        later = NOW + timedelta(days=12)         # la app sigue abierta hasta el 24 (calendario leído el 12)
        self.presenter._now = lambda: later
        self.presenter.refresh()
        self.assertEqual(self.presenter._first_day(), date(2026, 12, 25))


if __name__ == "__main__":
    unittest.main()
