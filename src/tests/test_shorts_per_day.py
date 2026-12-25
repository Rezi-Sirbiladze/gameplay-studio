"""Varios Shorts al día (Rezi, 17 dic: «uno al día son 40 días para 4 capítulos»)."""
from __future__ import annotations

import unittest
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict

from shorts_app.domain.chapters import VideoChapters
from shorts_app.domain.plan_overview import PlanRow, plan_overview
from shorts_app.domain.publishing import (ExistingVideo, LongSource, LongTiming, PublishDraft, ShortCandidate, UploadKind, build_plan, clamp_per_day, day_loads,
                                          short_slots)
from shorts_app.presenters import PublishPresenter
from shorts_app.presenters.publish_presenter import PREFS_SECTION, SHORTS_PER_DAY
from shorts_app.services.contracts import PreferencesStore
from tests.test_publishing import (CHAPTERS, NOW, SCHEDULE, _FakeAccount, _FakeJobs, _FakeRunner, _FakeShell,
                                   _FakeThumbnails, _FakeView, _MemoryDrafts, _MemoryRegistry, _SyncTasks)

MADRID = SCHEDULE.tz
THREE = SCHEDULE.with_per_day(3)
DAY = date(2026, 12, 22)


def _at(day: int, hour: int) -> datetime:
    return datetime(2026, 12, day, hour, 0, tzinfo=MADRID)


def _shorts(count: int):
    return [ShortCandidate(Path(f"s{n}.mp4"), "accion", n * 100, n * 100 + 30) for n in range(1, count + 1)]


class DayLoadsTest(unittest.TestCase):
    def test_leftover_goes_to_the_first_days_or_a_shorter_last_day(self):
        self.assertEqual(day_loads(10, 3), [4, 3, 3])          # Rezi: «4 el primer día, el resto 3»
        self.assertEqual(day_loads(11, 3), [3, 3, 3, 2])       # sobran 2: mejor un día más corto
        self.assertEqual(day_loads(9, 3), [3, 3, 3])
        self.assertEqual(day_loads(2, 3), [2])
        self.assertEqual(day_loads(1, 3), [1])
        self.assertEqual(day_loads(0, 3), [])
        self.assertEqual(day_loads(5, 1), [1] * 5)
        self.assertEqual(day_loads(8, 6), [4, 4])             # nunca más de uno de más en un día
        self.assertEqual(day_loads(7, 5), [4, 3])             # eran [7]: Shorts a las 2:00 y las 5:00
        self.assertEqual(day_loads(4, 3), [4])
        self.assertEqual(day_loads(8, 6, most=7), [4, 4])     # 8 a las 20:00 cada 3 h: el 1.º, el día antes

    def test_six_a_day_never_spill_into_the_day_before(self):
        from datetime import date
        from shorts_app.domain.publishing import Schedule, short_slots
        first = date(2026, 12, 23)
        for count in range(1, 20):
            slots = short_slots(first, count, Schedule(per_day=6))
            self.assertTrue(all(s.date() >= first for s in slots), count)
            self.assertEqual(len(set(slots)), count)

    def test_per_day_is_clamped(self):
        self.assertEqual(clamp_per_day(0), 1)
        self.assertEqual(clamp_per_day(99), 6)
        self.assertEqual(clamp_per_day("4"), 4)
        self.assertEqual(clamp_per_day("x"), 3)


class SlotsTest(unittest.TestCase):
    def test_the_last_one_at_20_and_the_others_every_3_hours_before(self):
        self.assertEqual(THREE.day_slots(DAY, 3), [_at(22, 14), _at(22, 17), _at(22, 20)])
        self.assertEqual(short_slots(DAY, 10, THREE)[:5],
                         [_at(22, 11), _at(22, 14), _at(22, 17), _at(22, 20), _at(23, 14)])
        self.assertEqual(short_slots(DAY, 10, THREE)[-1], _at(24, 20))

    def test_one_a_day_as_before(self):
        self.assertEqual(short_slots(DAY, 3, SCHEDULE), [_at(22, 20), _at(23, 20), _at(24, 20)])

    def test_not_before_a_premiere_on_its_day(self):
        # Estreno a las 20:00: ese día solo cabe el de las 20:00; el resto, desde mañana.
        slots = short_slots(DAY, 7, THREE, not_before=_at(22, 20))
        self.assertEqual(slots[0], _at(22, 20))
        self.assertEqual(slots[1:], [_at(23, 14), _at(23, 17), _at(23, 20), _at(24, 14), _at(24, 17), _at(24, 20)])
        # A las 16:00: caben las 17:00 y las 20:00.
        self.assertEqual(short_slots(DAY, 2, THREE, not_before=_at(22, 16)), [_at(22, 17), _at(22, 20)])
        # Antes del primer hueco: el día entero.
        self.assertEqual(short_slots(DAY, 3, THREE, not_before=_at(21, 20)), THREE.day_slots(DAY, 3))

    def test_extra_short_never_before_the_long_video(self):
        """4 a 3 al día van el mismo día (14:00 a 20:00 y uno a las 11:00), pero el vídeo sale a las 13:00."""
        long_at = datetime(2026, 12, 22, 13, 0, tzinfo=MADRID)
        slots = short_slots(DAY, 4, THREE, not_before=long_at)
        self.assertTrue(all(slot >= long_at for slot in slots))
        self.assertEqual(slots, [_at(22, 14), _at(22, 17), _at(22, 20), _at(23, 20)])


class PlanTest(unittest.TestCase):
    def _plan(self, draft: PublishDraft, count: int = 10, **kwargs):
        return build_plan(draft, Path("nte 13.mkv"), "00:00 Inicio", _shorts(count), CHAPTERS, DAY, THREE, **kwargs)

    def test_long_goes_out_with_the_first_short(self):
        items = self._plan(PublishDraft(long_title="NTE #2"))
        self.assertEqual(items[0].kind, UploadKind.LONG)
        self.assertEqual(items[0].publish_at, items[1].publish_at)
        self.assertEqual(items[1].publish_at, _at(22, 11))
        self.assertEqual(items[-1].publish_at, _at(24, 20))

    def test_long_the_day_before(self):
        items = self._plan(PublishDraft(long_title="NTE #2", timing=LongTiming.DAY_BEFORE))
        self.assertEqual(items[0].publish_at, _at(22, 20))
        self.assertEqual(items[1].publish_at, _at(23, 11))

    def test_existing_premiere_shorts_not_before_it(self):
        premiere = ExistingVideo("abcdefghijk", "NTE #2", _at(22, 20))
        items = self._plan(PublishDraft(long_title="NTE #2", long_source=LongSource.YOUTUBE), count=4,
                           existing_long=premiere)
        self.assertTrue(all(i.publish_at >= premiere.publish_at for i in items))
        self.assertEqual([i.publish_at for i in items], [_at(22, 20), _at(23, 14), _at(23, 17), _at(23, 20)])

    def test_montages_spread_over_the_shorts_days(self):
        from shorts_app.domain.publishing import MontageCandidate
        montage = MontageCandidate(Path("SHORT_1_montaje_resumen.mp4"), "resumen")
        items = self._plan(PublishDraft(long_title="NTE #2"), montages=[montage])
        self.assertEqual(items[-1].kind, UploadKind.MONTAGE)
        self.assertEqual(items[-1].publish_at, _at(23, 20))     # el día de en medio de los 3

    def test_overview_says_how_many_each_day(self):
        items = self._plan(PublishDraft(long_title="NTE #2"))
        self.assertIn(PlanRow("10 Shorts", "del mar 22 al jue 24 dic", "3 o 4 al día"),
                      plan_overview(items, THREE).rows)


class _MemoryPrefs(PreferencesStore):
    def __init__(self) -> None:
        self.data: Dict[str, Dict[str, Any]] = {}

    def load_section(self, name: str) -> Dict[str, Any]:
        return dict(self.data.get(name, {}))

    def save_section(self, name: str, values: Dict[str, Any]) -> None:
        self.data[name] = dict(values)


class PresenterTest(unittest.TestCase):
    def _presenter(self, prefs: _MemoryPrefs, view: _FakeView) -> PublishPresenter:
        chapters = VideoChapters(2000, CHAPTERS)
        return PublishPresenter(view, _FakeAccount(), _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(),
                                _FakeJobs(), shorts_reader=lambda output, video: _shorts(4),
                                chapters=lambda: chapters, schedule=THREE, clock=lambda: NOW,
                                shell=_FakeShell(), thumbnails=_FakeThumbnails(), preferences=prefs)

    def test_per_day_is_remembered_for_the_next_videos(self):
        prefs, view = _MemoryPrefs(), _FakeView()
        presenter = self._presenter(prefs, view)
        presenter.start()
        presenter.on_context_changed(Path("nte 13.mkv"), Path("salida"))
        presenter.on_long_title_changed("NTE #2")
        self.assertEqual(view.settings.shorts_per_day, 3)
        self.assertEqual([r.when for r in view.rows][1:],
                         ["mar 22 dic, 11:00", "mar 22 dic, 14:00", "mar 22 dic, 17:00", "mar 22 dic, 20:00"])
        presenter.on_per_day_changed(2)
        self.assertEqual(prefs.data[PREFS_SECTION][SHORTS_PER_DAY], 2)
        self.assertEqual(prefs.data[PREFS_SECTION]["titulos_por_juego"], {"nte": "NTE #2"})   # no pisa lo demás
        self.assertEqual([r.when for r in view.rows][1:],
                         ["mar 22 dic, 17:00", "mar 22 dic, 20:00", "mié 23 dic, 17:00", "mié 23 dic, 20:00"])
        again = _FakeView()
        self._presenter(prefs, again).start()
        self.assertEqual(again.settings.shorts_per_day, 2)


if __name__ == "__main__":
    unittest.main()
