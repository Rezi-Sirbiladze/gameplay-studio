"""Lo que se ve en inicio antes de «Subir todo» (Rezi, 16 y 23 dic)."""
from __future__ import annotations

import unittest
from datetime import date
from pathlib import Path

from shorts_app.domain.plan_overview import ALWAYS, NOT_CREATED, NOTHING_LEFT, PlanContext, PlanRow, plan_overview
from shorts_app.domain.publishing import UploadItem, UploadKind
from tests.test_publishing import SCHEDULE


def _short(n, day, tags=("nte",)):
    return UploadItem(Path(f"s{n}.mp4"), UploadKind.SHORT, f"NTE {n}", publish_at=SCHEDULE.at(day) if day else None,
                      tags=tags, thumbnail_at=15.0)


def _summary(day):
    return UploadItem(Path("r.mp4"), UploadKind.MONTAGE, "Resumen · NTE #2", publish_at=SCHEDULE.at(day),
                      clip_kind="resumen", thumbnail=Path("miniatura_resumen.jpg"), tags=("nte", "gameplay"))


class PlanOverviewTest(unittest.TestCase):
    def _dates(self, *days):
        row = plan_overview([_short(n, day) for n, day in enumerate(days)], SCHEDULE).rows[0]
        return row.when, row.note

    def test_one_row_each_and_the_rest_apart(self):
        shorts = [_short(n, date(2026, 12, 21 + n), ("Taygedo", "nte") if n == 1 else ("nte",)) for n in range(1, 11)]
        plan = plan_overview(shorts + [_summary(date(2026, 12, 27))], SCHEDULE,
                             PlanContext("Otra cosa · NTE #2", "la del vídeo completo", "RESUMEN #2"))
        self.assertEqual(plan.rows, (
            PlanRow("Vídeo completo", "Ya está en YouTube"),
            PlanRow("10 Shorts", "del mar 22 al jue 31 dic, 20:00", "uno al día"),
            PlanRow("Resumen", "dom 27 dic, 20:00")))
        self.assertEqual(plan.details, (
            "Título: «Otra cosa · NTE #2»",
            "Con miniatura: Shorts, resumen («RESUMEN #2»)",
            "Lista: la del vídeo completo",
            "Etiquetas: nte, gameplay",
            ALWAYS))
        self.assertEqual((plan.message, plan.warnings), ("", ()))
        self.assertEqual(plan.as_lines()[1], "10 Shorts: del mar 22 al jue 31 dic, 20:00 (uno al día)")

    def test_dates_of_the_shorts(self):
        self.assertEqual(self._dates(date(2027, 1, 6), date(2027, 1, 7)), ("mié 6 y jue 7 ene, 20:00", ""))
        self.assertEqual(self._dates(date(2026, 12, 31), date(2027, 1, 1)), ("jue 31 dic y vie 1 ene, 20:00", ""))
        self.assertEqual(self._dates(date(2026, 12, 22)), ("mar 22 dic, 20:00", ""))
        self.assertEqual(self._dates(None), ("Al subirlo", ""))

    def test_skipping_a_day_is_not_one_a_day(self):
        self.assertEqual(self._dates(date(2026, 12, 22), date(2026, 12, 23), date(2026, 12, 25))[1], "")

    def test_only_shorts_show_the_tags_they_share(self):
        plan = plan_overview([_short(1, date(2026, 12, 22), ("Taygedo", "nte")), _short(2, date(2026, 12, 23))],
                             SCHEDULE)
        self.assertIn("Etiquetas: nte", plan.details)
        self.assertIn("Lista: ninguna (escríbela en Configuración › Publicar)", plan.details)

    def test_before_creating_and_when_all_is_uploaded(self):
        self.assertEqual(plan_overview([], SCHEDULE, PlanContext(shorts_ready=False)).as_lines(), [NOT_CREATED])
        left = plan_overview([], SCHEDULE, PlanContext(stale_montages=("resumen",)))
        self.assertEqual(left.message, NOTHING_LEFT)
        self.assertIn("No se sube «Resumen»", left.warnings[0])


if __name__ == "__main__":
    unittest.main()
