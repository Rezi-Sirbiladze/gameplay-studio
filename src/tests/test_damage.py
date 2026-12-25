"""El marcador de daño (Apex 77): sube cuando aciertas. Los números son lecturas de verdad del OCR."""
import tempfile
import unittest
from pathlib import Path

from shorts.analysis.kill_reader import save_notices, saved_notices
from shorts.planning.damage import hit_seconds
from shorts.planning.kill_feed import TextBox
from shorts.planning.kills import Kill, Notices


def counter(text, right=293):
    return TextBox(text, right - 9 * len(text), 268, right, 282)


def every_two(*texts):
    return [(2 * k, [counter(t)] if t else []) for k, t in enumerate(texts)]


class DamageTest(unittest.TestCase):
    RISING = ("8", "80", "156", "156", "362", "402", "458")

    def test_it_goes_up_when_you_hit(self):
        self.assertEqual(hit_seconds(every_two(*self.RISING)), [1, 2, 3, 4, 7, 8, 9, 10, 11, 12])

    def test_the_icon_read_as_a_digit_is_not_a_hit(self):
        """«✶498» se lee «1498», «￥498» o «498楼»."""
        read = every_two(*self.RISING, "￥458", "1458", "458楼", "11458", "458")
        self.assertEqual(hit_seconds(read), hit_seconds(every_two(*self.RISING)))

    def test_a_single_misreading_is_not_a_hit(self):
        read = every_two(*self.RISING, "844", "458", "58", "458")
        self.assertEqual(hit_seconds(read), hit_seconds(every_two(*self.RISING)))

    def test_another_match_starts_again(self):
        found = hit_seconds(every_two(*self.RISING, "", "20", "20", "20", "90", "90"))
        self.assertEqual(found[-2:], [21, 22])

    def test_if_it_was_not_seen_for_a_while_nobody_knows_when(self):
        read = every_two(*self.RISING) + [(40, [counter("700")]), (42, [counter("700")])]
        self.assertEqual(max(hit_seconds(read)), 12)

    def test_a_number_that_goes_up_and_down_is_not_a_counter(self):
        self.assertEqual(hit_seconds(every_two("19", "17", "16", "15", "12", "10", "9", "8", "5")), [])
        self.assertEqual(hit_seconds(every_two(*("+20 RP", "+32 RP", "+68 RP", "0/22", "12:30", "12:40") * 3)), [])
        self.assertEqual(hit_seconds([]), [])

    def test_it_is_found_among_other_numbers(self):
        read = [(s, [counter(str(60 - s), 180), *boxes]) for s, boxes in every_two(*self.RISING)]
        self.assertEqual(hit_seconds(read), hit_seconds(every_two(*self.RISING)))


class DamageInFightsTest(unittest.TestCase):
    def piece(self, shots, magazine):
        from shorts_app.domain.match_montage import KILL_KIND, Moment, fights_with
        return fights_with([Moment(500, KILL_KIND)], shots, [], 1000, magazine)[0]

    def test_the_fight_goes_on_while_you_hurt_them(self):
        """Una escopeta o una granada: ni ráfaga que se oiga ni cargador que se mueva."""
        from shorts_app.domain.match_montage import Magazine
        quiet, still = [0] * 1000, tuple(range(501, 512))
        self.assertEqual(self.piece(quiet, Magazine((), still, (503, 504, 507, 508))).end, 511)
        self.assertLess(self.piece(quiet, Magazine((), still)).end, 505)

    def test_it_can_start_earlier_but_never_later(self):
        """Apex 77: 12:21 (el daño de la pelea de antes quitaba los primeros disparos de esta) y 1:20:28."""
        from shorts_app.domain.match_montage import Magazine
        shots = [0] * 1000
        shots[480:482], shots[488:491], shots[497:500] = [3] * 2, [3] * 3, [3] * 3
        before = self.piece(shots, Magazine()).start
        self.assertEqual(before, 486)
        self.assertEqual(self.piece(shots, Magazine(hits=(482, 483, 484, 485))).start, before)
        late = [0] * 1000
        late[495:500] = [3] * 5
        self.assertLess(self.piece(late, Magazine(hits=(484, 485, 489, 490))).start, self.piece(late, Magazine()).start)

    def test_it_is_kept_and_older_videos_still_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            found = Notices((Kill(7, "fulano"),), (), (), (5,), (8,), (5, 6))
            save_notices(Path(tmp), video, found)
            self.assertEqual(saved_notices(Path(tmp), video), found)
            path = next(Path(tmp).rglob("*.bajas.json"))
            path.write_text(path.read_text(encoding="utf-8").replace("golpes", "otra"), encoding="utf-8")
            old = saved_notices(Path(tmp), video)
            self.assertEqual((old.hits, old.complete), ((), True))


if __name__ == "__main__":
    unittest.main()
