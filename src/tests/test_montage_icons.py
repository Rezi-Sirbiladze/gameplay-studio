"""Los capítulos del resumen llevan emojis como los del vídeo completo (Rezi, 20 dic:
«los resúmenes no llevan emojis»)."""
from __future__ import annotations

import unittest
from pathlib import Path

from shorts_app.cli_types import piece_range
from shorts_app.domain.montage import MontagePiece, named_pieces, youtube_chapters
from shorts_app.domain.models import MontageRequest
from shorts_app.services.engine_command import montage_job


class SummaryChapterIconsTest(unittest.TestCase):
    def setUp(self):
        self.chapters = [(0, "explorar", "Explorando", "🗺️"), (100, "cine", "La llegada", "🎬"),
                         (200, "jefe", "Marco de cuadro", "")]
        self.pieces = [MontagePiece(0, 8, "intro"), MontagePiece(20, 50, "short"),
                       MontagePiece(110, 140, "cine"), MontagePiece(210, 250, "jefe"),
                       MontagePiece(300, 315, "outro")]

    def test_each_chapter_carries_the_icon_of_its_act(self):
        named = named_pieces(self.pieces, self.chapters, by_act=True)
        self.assertEqual(youtube_chapters(named),
                         ["00:00 [🎮] Presentación", "00:08 [🗺️] Explorando", "00:38 [🎬] La llegada",
                          "01:08 Marco de cuadro", "01:48 [👋] Despedida"])

    def test_chapters_without_icons_still_work(self):
        named = named_pieces(self.pieces, [c[:3] for c in self.chapters], by_act=True)
        self.assertEqual(youtube_chapters(named)[1], "00:08 Explorando")

    def test_the_icon_travels_to_the_montage_maker(self):
        piece = MontagePiece(10, 30, "cine", title="Rey: el Loco", icon="🎬")
        job = montage_job(MontageRequest(Path("v.mkv"), Path("out"), "r.mp4", (piece,)))
        argument = job.args[job.args.index("--tramo") + 1]
        back = piece_range(argument)
        self.assertEqual((back.kind, back.icon, back.title), ("cine", "🎬", "Rey: el Loco"))
        self.assertEqual(piece_range("1-20:jefe:Rey: el Loco").icon, "")


if __name__ == "__main__":
    unittest.main()
