"""Resumen de un vídeo comentado: los bordes de los trozos no parten palabras."""
import unittest

from shorts_app.domain.highlights import snap_to_words
from shorts_app.domain.montage import MontagePiece


class SnapToWordsTest(unittest.TestCase):
    def test_an_edge_inside_a_word_goes_out_to_the_gap(self):
        words = [(9.5, 10.6), (19.4, 20.7)]
        piece = snap_to_words([MontagePiece(10, 20, "accion")], words, 100)[0]
        self.assertEqual((piece.start, piece.end), (9, 21))

    def test_never_over_another_piece_or_a_menu_and_inward_if_needed(self):
        pieces = [MontagePiece(10, 20, "accion"), MontagePiece(22, 30, "accion")]
        first = snap_to_words(pieces, [(19.4, 21.5)], 100)[0]
        self.assertEqual(first.end, 19)              # hacia fuera pisaría el siguiente: hacia dentro
        first = snap_to_words([MontagePiece(10, 20, "accion")], [(19.4, 20.7)], 100, blocked=[(20, 25)])[0]
        self.assertEqual(first.end, 19)              # ni encima de un menú

    def test_without_words_or_a_gap_close_enough_nothing_moves(self):
        pieces = [MontagePiece(10, 20, "accion")]
        self.assertEqual(snap_to_words(pieces, [], 100), pieces)
        talking = [(t / 2, t / 2 + 0.6) for t in range(0, 80)]
        self.assertEqual(snap_to_words(pieces, talking, 100), pieces)


if __name__ == "__main__":
    unittest.main()
