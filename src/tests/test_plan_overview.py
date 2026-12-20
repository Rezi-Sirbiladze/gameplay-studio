"""Lo que se ve en inicio antes de «Subir todo» (Rezi, 16 dic)."""
from __future__ import annotations

import unittest
from datetime import date
from pathlib import Path

from shorts_app.domain.plan_overview import ALWAYS, PlanContext, describe_plan
from shorts_app.domain.publishing import UploadItem, UploadKind
from tests.test_publishing import SCHEDULE


def _short(n, day, tags=("nte",)):
    return UploadItem(Path(f"s{n}.mp4"), UploadKind.SHORT, f"NTE {n}", publish_at=SCHEDULE.at(day),
                      tags=tags, thumbnail_at=15.0)


class DescribePlanTest(unittest.TestCase):
    def test_everything_it_will_do(self):
        shorts = [_short(n, date(2026, 12, 21 + n), ("Taygedo", "nte") if n == 1 else ("nte",)) for n in range(1, 11)]
        summary = UploadItem(Path("r.mp4"), UploadKind.MONTAGE, "Resumen · NTE #2", publish_at=SCHEDULE.at(date(2026, 12, 27)),
                             clip_kind="resumen", thumbnail=Path("miniatura_resumen.jpg"), tags=("nte", "gameplay"))
        lines = describe_plan(shorts + [summary], SCHEDULE,
                              PlanContext("Otra cosa · NTE #2", "la del vídeo completo", "RESUMEN #2"))
        self.assertEqual(lines, [
            "Vídeo completo: ya está en YouTube («Otra cosa · NTE #2»), no se vuelve a subir.",
            "10 Shorts, uno al día del mar 22 dic, 20:00 al jue 31 dic, 20:00, cada uno con su miniatura",
            "Resumen: dom 27 dic, 20:00, miniatura «RESUMEN #2»",
            "Lista: la del vídeo completo",
            "Etiquetas: nte, gameplay",
            ALWAYS])

    def test_only_shorts_show_the_tags_they_share(self):
        lines = describe_plan([_short(1, date(2026, 12, 22), ("Taygedo", "nte")), _short(2, date(2026, 12, 23))],
                              SCHEDULE)
        self.assertIn("Etiquetas: nte", lines)
        self.assertIn("Lista: ninguna (escríbela en Configuración › Publicar)", lines)

    def test_before_creating_and_when_all_is_uploaded(self):
        self.assertIn("Crear todo", describe_plan([], SCHEDULE, PlanContext(shorts_ready=False))[0])
        self.assertEqual(describe_plan([], SCHEDULE), ["No queda nada por subir de este vídeo."])


if __name__ == "__main__":
    unittest.main()
