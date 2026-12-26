"""Juegos por partidas (Apex 75, 21 dic): tus bajas, los resultados, los menús y los capítulos."""
import struct
import tempfile
import unittest
from pathlib import Path

from shorts.analysis import VideoSignals
from shorts.analysis.audio import audio_roles
from shorts.analysis.kill_reader import PartialReadings, KillReader, blocks_to_read, has_gunfire, save_notices, saved_notices
from shorts.config import DetectionSettings, KillSettings, ScoringSettings, SelectionSettings
from shorts.detection import EventDetector
from shorts.planning import ClipPlanner
from shorts.planning.kill_feed import (FeedLine, TextBox, feed_falls, feed_kills, feed_lines, player_name,
                                       with_feed_falls, with_feed_kills)
from shorts.planning.kills import Kill, Notices, assist_rival, downs, kill_rival, kills, own_kills
from shorts_app.domain.boss_names import TextLine
from shorts_app.domain.chapters import Chapter, VideoChapters
from shorts_app.domain.deaths import SHORT_MAX, death_pieces, deaths_short
from shorts_app.domain.highlights import _kill_plays, scripted_summary
from shorts_app.domain.matches import (Match, Result, find_matches, label_below, lost_seconds, match_chapters,
                                       match_results, real_menus, result_sign, tidy, word_spans)
from shorts_app.presenters.chapters_presenter import ChaptersPresenter
from shorts_app.services.match_reader import OcrMatchReader

GAME, QUIET = -25.0, -80.0


class ForeignTrackTest(unittest.TestCase):
    """Un vídeo de YouTube abierto a ratos en su propia pista no es tu voz."""

    def test_sound_in_a_few_stretches_is_not_your_voice(self):
        other = [QUIET] * 1200 + [GAME] * 350 + [QUIET] * 4000
        roles = audio_roles([[GAME] * 5550, [GAME] * 5550, other])
        self.assertEqual((roles.voice, roles.foreign, roles.output), (None, 2, 1))   # los clips, sin él

    def test_talking_all_along_is_your_voice(self):
        mic = [GAME if t % 6 < 2 else QUIET for t in range(5550)]
        roles = audio_roles([[GAME] * 5550, [GAME] * 5550, mic])
        self.assertEqual((roles.voice, roles.foreign, roles.output), (2, None, 0))


class BossNeedsHudTest(unittest.TestCase):
    def fights(self, hud_in_fight, hud_elsewhere=1.0):
        n = 400
        bar = [1.0 if 100 <= t < 180 else 0.0 for t in range(n)]
        rows = [40 if b else -1 for b in bar]
        hud = [hud_in_fight if b else hud_elsewhere for b in bar]
        signals = VideoSignals(duration=n, loudness_db=[-30.0] * n, scene=[0.6] * n, boss_bar=bar, boss_row=rows,
                               boss_seen_row=rows, brightness=[0.5] * n, hud=hud)
        return EventDetector(DetectionSettings()).boss_fights(signals)

    def test_a_bar_only_seen_without_the_hud_is_a_menu(self):
        self.assertEqual(len(self.fights(1.0)), 1)
        self.assertEqual(self.fights(0.0), [])

    def test_games_without_hud_keep_their_bosses(self):
        self.assertEqual(len(self.fights(0.0, 0.0)), 1)


class BossNeedsARunTest(unittest.TestCase):
    def fights(self, *spans):
        n = 400
        bar = [1.0 if any(a <= t < b for a, b in spans) else 0.0 for t in range(n)]
        rows = [40 if b else -1 for b in bar]
        signals = VideoSignals(duration=n, loudness_db=[-30.0] * n, scene=[0.6] * n, boss_bar=bar, boss_row=rows,
                               boss_seen_row=rows, brightness=[0.5] * n)
        return EventDetector(DetectionSettings()).boss_fights(signals)

    def test_a_few_loose_glimpses_are_not_a_fight(self):
        self.assertEqual(self.fights((100, 112), (150, 162)), [])      # la brújula de Apex

    def test_a_fight_cut_by_a_menu_is(self):
        self.assertEqual(len(self.fights((100, 118), (150, 162))), 1)


class KillTextTest(unittest.TestCase):
    def test_your_kills_with_reading_mistakes(self):
        for text in ("KNOCKED DOWN Fulano3052 +150", "KNOCKEDDOWNFULANO3O52+15O", "KNOCKED D0WN Fulano3052 +150",
                     "ELIMINATEDFulano3052", "RE-KNOCKED Fulano3052 +50", "Has eliminado a Fulano3052"):
            self.assertIn("fulan", kill_rival(text), text)

    def test_what_is_not_your_kill(self):
        for text in ("Alter: Killed an enemy.", "Killed an enemy", "Squad eliminated", "Knockdown Shield",
                     "Eliminated by Fulano", "Announcer: Champion eliminated.", "37 DAMAGE INFLICTED", "ELIMINATED"):
            self.assertEqual(kill_rival(text), "", text)

    def test_knock_and_finish_are_one(self):
        found = kills([(10, ["KNOCKED DOWN Fulano"]), (12, ["KNOCKED DOWN Fulan0"]), (30, ["ELIMINATED Fulano"]),
                       (31, ["KNOCKED DOWN Mengana"])])
        self.assertEqual([k.second for k in found], [10, 31])


    def test_a_name_misread_twice_is_one_kill(self):
        """Apex 78, 49:58: contaban dos y salía un Short de una «racha» de una sola baja."""
        found = kills([(2998, ["KNOCKED DOWN VERDHRNU52+150"]), (3011, ["ELIMINATED VERDKROJ52"])])
        self.assertEqual([k.second for k in found], [2998])

    def test_the_ones_you_watch_are_not_yours(self):
        hud = [0.7] * 100 + [0.4] * 100      # 100 en adelante: viendo jugar a otro
        self.assertEqual(own_kills([Kill(50), Kill(150)], hud, 0.47, 4), [Kill(50)])


    def test_your_hud_going_right_after_does_not_lose_it(self):
        """Apex 78, 35:29: la tercera baja de la pelea, un segundo antes de abrir un menú. En la repetición de
        cómo caes, el HUD ya se había ido antes del aviso."""
        hud = [0.72 if t < 50 else 0.1 for t in range(100)]
        self.assertEqual(own_kills([Kill(49), Kill(52)], hud, 0.47, 4), [Kill(49)])
        back = [0.43 if t < 50 else 0.8 for t in range(100)]          # 29:19: mirando a otro, y reaparece
        self.assertEqual(own_kills([Kill(50), Kill(60)], back, 0.47, 4), [Kill(60)])


class KillReaderTest(unittest.TestCase):
    def reader(self, lines, seen, log=lambda line: None):
        class Ffmpeg:
            def sample_frames(self, video, directory, start, length, width, keyframes, every, args, crop, corners):
                directory.mkdir(parents=True, exist_ok=True)
                seen.append(start)
                shots = []
                for k in range(int(length / every)):
                    image = directory / f"{int(start + k * every)}.png"
                    image.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 640, 382))
                    shots.append((start + k * every, image))
                return shots
        return KillReader(Ffmpeg(), KillSettings(probe_blocks=2, workers=1),
                          read_boxes=lambda image: [t if isinstance(t, TextBox) else TextBox(t, 100, 200, 300, 212)
                                                    for t in lines.get(int(image.stem), [])],
                          log=log)

    def test_what_was_read_is_not_read_again(self):
        """Apex 78 (25 dic): parar a medias tiraba toda la lectura de las bajas."""
        lines = {250: ["KNOCKED DOWN Fulano +150", TextBox("25", 560, 300, 585, 325)], 20: ["ELIMINATED Mengana"]}
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            seen, log = [], []

            def read(settings=KillSettings()):
                seen.clear(), log.clear()
                return self.reader(lines, seen, log.append).read(
                    video, [True] * 600, loud, [0.8] * 600, partial=PartialReadings(Path(tmp), video, settings))
            whole = read()
            self.assertEqual((len(seen), log[0], log[-1]),
                             (10, "  Tus bajas: 0/10 trozos leídos.", "  Tus bajas: 10/10 trozos leídos."))
            file = Path(tmp) / ".cache" / "v.bajas_a_medias.jsonl"
            text = file.read_text(encoding="utf-8").splitlines()
            file.write_text("\n".join(text[:5]) + "\n" + text[5][:20], encoding="utf-8")     # parado escribiendo el 5.º
            self.assertEqual(read(), whole)
            self.assertEqual((len(seen), log[0]), (6, "  Tus bajas: 4/10 trozos leídos."))
            self.assertEqual(read(), whole)                       # y lo de detrás de la línea cortada también vale
            self.assertEqual(seen, [])
            read(KillSettings(every=4.0))                         # leído de otra manera: no vale
            self.assertEqual(len(seen), 10)
            video.write_bytes(b"otro")
            read()
            self.assertEqual(len(seen), 10)

    def test_after_shooting_it_also_looks_in_between(self):
        """Apex 78, 35:29 y 1:51:23: el aviso se tapa antes de 2 s y caía entre dos lecturas."""
        lines = {250: ["KNOCKED DOWN Fulano +150"], 275: ["KNOCKED DOWN Mengana +150"], 295: ["KNOCKED DOWN Zutano"]}
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        shots = [3 if t == 274 else 0 for t in range(600)]
        found = self.reader(lines, []).read(Path("v.mkv"), [True] * 600, loud, [0.8] * 600, shots)
        self.assertEqual([k.second for k in found.kills], [250, 275])      # sin disparos no se mira: es lento

    def test_without_kills_where_it_is_loud_it_stops(self):
        seen = []
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        self.assertEqual(self.reader({}, seen).read(Path("v.mkv"), [True] * 600, loud, [0.8] * 600).kills, ())
        self.assertEqual(sorted(seen), [240, 300])

    def test_with_kills_it_reads_the_rest(self):
        seen = []
        lines = {250: ["KNOCKED DOWN Fulano +150"], 20: ["ELIMINATED Mengana"]}
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        found = self.reader(lines, seen).read(Path("v.mkv"), [True] * 600, loud, [0.8] * 600)
        self.assertEqual([k.second for k in found.kills], [20, 250])
        self.assertEqual(len(seen), 10)

    def test_the_corners_say_what_the_center_does_not(self):
        """Apex 77, 1:21:30: rematar al que tumbó un compañero solo sale en el registro."""
        feed = lambda left, right, y=270: [TextBox(left, 200, y, 230, y + 12), TextBox(right, 290, y, 350, y + 12)]
        ammo = lambda n: TextBox(str(n), 560, 300, 585, 325)
        lines = {250: ["KNOCKED DOWN Fulano +150", *feed("Yo99", "Fulano"), ammo(25)],
                 252: [*feed("Yo99", "Fulano"), ammo(18)],
                 270: ["KNOCKED DOWN Mengana +150", *feed("Yo99", "Mengana")],
                 300: feed("Yo99", "Zutano"), 330: feed("Perengano", "Yo99")}
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        found = self.reader(lines, []).read(Path("v.mkv"), [True] * 600, loud, [0.8] * 600)
        self.assertEqual([k.second for k in found.kills], [250, 270, 300])
        self.assertEqual((found.downs, found.firing), ((330,), (251, 252)))

    def test_the_damage_is_read_in_the_feed_corner(self):
        damage = lambda n: TextBox(f"￥{n}", 250, 268, 293, 282)
        lines = {250 + 2 * k: ["KNOCKED DOWN Fulano +150", damage(n)] for k, n in enumerate((10, 40, 90, 90, 120, 200, 260))}
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        found = self.reader(lines, []).read(Path("v.mkv"), [True] * 600, loud, [0.8] * 600)
        self.assertEqual(found.hits, (251, 252, 253, 254, 257, 258, 259, 260, 261, 262))

    def test_menus_are_not_read(self):
        self.assertEqual(blocks_to_read([t >= 60 for t in range(120)], [-30.0] * 120, KillSettings()), [60])
        self.assertTrue(has_gunfire([], KillSettings()))                  # caché vieja: se busca
        self.assertFalse(has_gunfire([1, 2] * 3000, KillSettings()))      # GTA 3: golpes sueltos, sin ráfagas
        self.assertTrue(has_gunfire([0] * 3000 + [4] * 10, KillSettings()))
        loud_first = [-10.0] * 60 + [-30.0] * 60
        self.assertEqual(blocks_to_read([True] * 120, loud_first, KillSettings()), [0, 60])
        shots = [0] * 60 + [3] * 60                         # los disparos mandan sobre el ruido
        self.assertEqual(blocks_to_read([True] * 120, loud_first, KillSettings(), shots), [60, 0])

    def test_they_are_kept_next_to_the_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            self.assertIsNone(saved_notices(Path(tmp), video))
            found = Notices((Kill(7, "fulano"),), (), (90,), (5, 6), (8, 9))
            save_notices(Path(tmp), video, found)
            self.assertEqual(saved_notices(Path(tmp), video), found)
            self.assertTrue(found.complete)

    def test_what_was_read_before_looking_for_falls_is_read_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "v.mkv"
            video.write_bytes(b"x")
            (Path(tmp) / ".cache").mkdir()
            (Path(tmp) / ".cache" / "v.bajas.json").write_text('{"size": 1, "bajas": [[7, "fulano"]]}', encoding="utf-8")
            old = saved_notices(Path(tmp), video)
        self.assertEqual((old.kills, old.complete), ((Kill(7, "fulano"),), False))


class KillFeedTest(unittest.TestCase):
    """Rezi (24 dic): «mi nombre a la izquierda, hice nock/kill; a la derecha, me mataron o me noquearon»."""

    @staticmethod
    def box(text, left, right, top=0):
        return TextBox(text, left, top, right, top + 12)

    def test_a_line_is_two_names_with_the_weapon_between(self):
        boxes = [self.box("Yo99", 10, 40), self.box("[AB] Fulano +6RP", 90, 160), self.box("Yo99 has entered", 10, 120, 20),
                 self.box("Pepe:", 10, 40, 40), self.box("Gracias Yo99", 60, 120, 40)]
        self.assertEqual(feed_lines(boxes), [FeedLine("yo99", "abfulano")])

    def test_your_name_is_found_out(self):
        readings = [(10, [FeedLine("yo99", "fulano"), FeedLine("otro", "nadie")]), (50, [FeedLine("yo99arp", "mengana")]),
                    (52, [FeedLine("yo99", "mengana")])]
        self.assertEqual(player_name(readings, [Kill(10, "fulano"), Kill(50, "mengana")]), "yo99")
        self.assertEqual(player_name(readings, [Kill(10, "fulano")]), "")          # una vez puede ser casualidad

    def test_your_side_says_if_it_is_a_kill_or_a_fall(self):
        readings = [(10, [FeedLine("yo99", "fulano")]), (14, [FeedLine("qyo99", "fulano")]),
                    (30, [FeedLine("rival", "yo99")]), (34, [FeedLine("rivalr", "yo99")]), (60, [FeedLine("a", "b")])]
        self.assertEqual(feed_kills(readings, "yo99"), [Kill(10, "fulano")])
        self.assertEqual(feed_falls(readings, "yo99"), [Kill(30, "rival")])

    def test_a_misread_rival_is_not_another_kill(self):
        center = [Kill(100, "one"), Kill(200, "fulano")]
        fed = [Kill(98, "mengana"), Kill(230, "fulano"), Kill(300, "nuevo")]
        self.assertEqual(with_feed_kills(center, fed), [Kill(100, "mengana"), Kill(200, "fulano"), Kill(300, "nuevo")])

    def test_finishing_a_misread_rival_is_not_another_kill(self):
        """Apex 77: tumbas a Mengana a las 43:42 (el centro se lee «one») y le rematas a las 44:16."""
        self.assertEqual(with_feed_kills([Kill(2622, "one")], [Kill(2656, "engana")]), [Kill(2622, "engana")])
        self.assertEqual(len(with_feed_kills([Kill(2622, "one")], [Kill(2700, "engana")])), 2)

    def test_down_again_after_being_revived(self):
        """Apex 77: te tumban a las 2:08:43, te levantan y te vuelven a tumbar a las 2:08:55."""
        floor = {100: True, 102: True, 104: False, 106: False, 108: False, 112: True}
        self.assertEqual(with_feed_falls([99], [Kill(100, "a"), Kill(111, "b")], floor), [99, 111])
        finished = {100: True, 104: True, 108: True, 112: False}
        self.assertEqual(with_feed_falls([99], [Kill(100, "a"), Kill(111, "b")], finished), [99])     # le rematan
        self.assertEqual(with_feed_falls([], [Kill(50, "a")], {}), [50])


class AmmoTest(unittest.TestCase):
    """Rezi (24 dic): «la munición, si se gasta entre frame y frame significa que estoy disparando»."""

    def test_spending_bullets_is_shooting_and_reloading_is_not(self):
        from shorts.planning.ammo import firing_seconds
        big = lambda n: TextBox(str(n), 560, 300, 585, 325)
        reserve = TextBox("95", 560, 330, 580, 342)
        readings = [(10, [big(25), reserve]), (12, [big(18), reserve]), (14, [big(25), reserve]), (16, [big(25)]),
                    (30, [big(10)]), (32, [TextBox("5", 300, 300, 312, 325)])]
        self.assertEqual(firing_seconds(readings), [11, 12])

    def test_the_same_bullets_is_not_shooting(self):
        from shorts.planning.ammo import still_seconds
        big = lambda n: TextBox(str(n), 560, 300, 585, 325)
        readings = [(10, [big(25)]), (12, [big(25)]), (14, [big(18)]), (16, [big(25)]), (40, [big(25)]), (42, [])]
        self.assertEqual(still_seconds(readings), [11, 12])      # ni gastar, ni recargar, ni leerlo muy lejos

    def test_it_counts_as_a_shot_that_is_heard(self):
        from shorts_app.domain.match_montage import FIRE, with_firing
        self.assertEqual(with_firing([0, 5, 0, 1], [1, 3, 99]), [0, 5, 0, FIRE])


class KillShortsTest(unittest.TestCase):
    def plan(self, kill_seconds, hud=()):
        n = 3000
        loud = [-10.0 if 500 <= t < 700 else -30.0 - t % 3 for t in range(n)]   # lo más ruidoso, sin bajas
        signals = VideoSignals(duration=n, loudness_db=loud, scene=[0.6] * n, boss_bar=[0.0] * n, boss_row=[-1] * n,
                               boss_seen_row=[-1] * n, brightness=[0.5] * n, hud=list(hud))
        planner = ClipPlanner(DetectionSettings(), ScoringSettings(), frozenset({"accion"}),
                              SelectionSettings(max_shorts=10))
        return planner.plan(signals, kills=kill_seconds)

    def test_every_short_shows_a_streak_with_what_leads_to_it(self):
        seconds = [t + k for t in (1000, 1500, 2000, 2500) for k in (0, 4, 8)]
        clips = self.plan(seconds)
        self.assertGreater(len(clips), ScoringSettings().action_clips)     # más de 3: son fiables
        for c in clips:
            self.assertGreaterEqual(sum(c.start + 6 <= k <= c.end - 3 for k in seconds), 2, c)
        self.assertTrue(any(c.start <= 1500 and c.end > 1504 for c in clips))

    def test_single_kills_make_no_shorts(self):
        self.assertEqual(self.plan([1000, 1500, 1530, 2000, 2500]), [])
        self.assertEqual(len(self.plan([1000, 1500, 1510, 2000, 2500])), 1)    # dos seguidas, sí

    def test_the_scoreboard_after_the_kill_is_left_out(self):
        hud = [0.0 if 1012 <= t < 1100 else 0.8 for t in range(3000)]
        clip = next(c for c in self.plan([996, 1000, 1500, 2000], hud) if c.start < 1000 < c.end)
        self.assertLessEqual(clip.end, 1012)

    def test_the_streak_is_whole(self):
        """Rezi (Apex 78, accion03): «se corta, falta otro kill»: la tercera era 19 s después."""
        clip = next(c for c in self.plan([1000, 1008, 1027, 1500, 2000]) if c.start < 1000 < c.end)
        self.assertGreater(clip.end, 1029)
        self.assertLessEqual(clip.start, 994)
        far = next(c for c in self.plan([1000, 1008, 1060, 1500, 2000]) if c.start < 1000 < c.end)
        self.assertLess(far.end, 1060)

    def test_a_menu_right_after_does_not_take_the_kill_away(self):
        hud = [0.0 if 1028 <= t < 1100 else 0.8 for t in range(3000)]
        clip = next(c for c in self.plan([1000, 1008, 1027, 1500, 2000], hud) if c.start < 1000 < c.end)
        self.assertGreaterEqual(clip.end, 1029)
        self.assertLessEqual(clip.end, 1031)

    def test_without_kill_notices_nothing_changes(self):
        self.assertTrue(any(500 <= c.start < 700 for c in self.plan([])))
        self.assertEqual(self.plan([]), self.plan([1000]))   # una suelta puede ser un error del lector


class ResultsTest(unittest.TestCase):
    def test_signs(self):
        self.assertEqual(result_sign("PLACED #12"), (12, False))
        self.assertEqual(result_sign("Placed #1"), (1, True))
        self.assertEqual(result_sign("Derrota"), (0, False))
        self.assertEqual(result_sign("VICTORY"), (1, True))
        self.assertIsNone(result_sign("STORM POINT"))
        self.assertIsNone(result_sign("la derrota de los orcos"))

    def test_losing_is_a_fail_and_winning_is_not(self):
        found = match_results([(100, "PLACED #6"), (101, "PLACED #6"), (900, "PLACED #1")])
        self.assertEqual([(r.second, r.place) for r in found], [(100, 6), (900, 1)])
        self.assertEqual(lost_seconds(found), [100])

    def test_what_happened_before_the_sign_is_shown(self):
        self.assertEqual([(p.start, p.end) for p in death_pieces([100, 300], 1000, [300])], [(94, 101), (290, 301)])
        six = deaths_short([100, 200, 300, 400, 500, 600], 1000)
        self.assertEqual((six[0].start, six[0].end), (93, 102))
        self.assertLessEqual(sum(p.end - p.start for p in six), SHORT_MAX)


class ShootoutsTest(unittest.TestCase):
    def test_bursts_of_shots_are_shootouts_and_walking_is_not(self):
        from shorts.config import DetectionSettings
        from shorts.planning.fights import shootouts
        shots = [1, 0, 0, 1] * 10 + [4, 9, 6, 0, 5, 3] + [0, 1, 1] * 10 + [2, 3, 2, 2]
        found = shootouts(shots, [True] * len(shots), DetectionSettings())
        self.assertEqual(found, [(40, 46)])
        self.assertEqual(shootouts(shots, [False] * len(shots), DetectionSettings()), [])
        self.assertEqual(shootouts([], [], DetectionSettings()), [])

    def test_shots_per_second_counts_sudden_loud_hits(self):
        import tempfile
        import numpy as np
        from shorts.analysis.audio import shots_per_second
        rate = 8000
        rng = np.random.default_rng(0)
        audio = rng.normal(0, 200, rate * 6)
        for k in range(5):                      # 5 disparos en el segundo 3
            start = 3 * rate + k * 1500
            audio[start:start + 300] = rng.normal(0, 12000, 300)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.raw"
            np.clip(audio, -32000, 32000).astype("<i2").tofile(path)
            shots = shots_per_second(path, rate)
        self.assertEqual(len(shots), 6)
        self.assertEqual(shots[3], 5)
        self.assertEqual(sum(shots) - shots[3], 0)

    def test_no_fake_shot_where_a_chunk_starts(self):
        """Se lee a trozos de 5 min: el salto entre el final de uno y el principio del otro no es
        un golpe (antes se comparaba la primera muestra con 0)."""
        import tempfile
        import numpy as np
        from shorts.analysis.audio import shots_per_second
        rate = 8000
        audio = np.full(rate * 6, 9000.0)                 # nivel alto y quieto: sin agudos, sin golpes
        audio[: rate] = np.random.default_rng(1).normal(0, 50, rate)   # 1 s casi en silencio
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.raw"
            audio.astype("<i2").tofile(path)
            whole = shots_per_second(path, rate)
            chunked = shots_per_second(path, rate, chunk_seconds=2)
        self.assertEqual(chunked, whole)


class KillFightPlaysTest(unittest.TestCase):
    def test_a_kill_shows_its_whole_shootout(self):
        from shorts_app.domain.highlights import _kill_plays
        scores = [1.0] * 1000
        self.assertEqual([(p.start, p.end) for p in _kill_plays(scores, [500], [], [])], [(495, 503)])
        plays = _kill_plays(scores, [500, 800], [], [(780, 790)], [(480, 498)])
        self.assertEqual([(p.start, p.end) for p in plays], [(482, 503), (790, 803)])


class FiredWindowsTest(unittest.TestCase):
    def test_with_shots_a_shootout_beats_a_portal(self):
        from shorts.config import ScoringSettings
        from shorts.planning.action import ActionScorer
        total = 200
        scene = [0.3] * total
        for t in range(40, 60):
            scene[t] = 1.0                      # el portal: mucho cambio de imagen
        fired = [1.0 if 120 <= t < 140 else 0.0 for t in range(total)]
        kills = [60, 64, 68, 140, 144, 148]
        scorer = ActionScorer(ScoringSettings())
        best = lambda shots: scorer.best([-20.0] * total, scene, 1, kills=kills, fired=shots)[0]
        self.assertLess(best(()).start, 100)
        self.assertGreater(best(fired).start, 100)


class FallMomentsTest(unittest.TestCase):
    def test_a_lost_match_falls_when_your_hud_goes_not_at_the_sign(self):
        from shorts_app.domain.deaths import fall_moments
        hud = [0.7] * 100 + [0.1] * 8 + [0.7] * 50 + [0.1] * 40
        self.assertEqual(fall_moments([106, 150, 195], hud), {106: 100, 150: 150, 195: 195})

    def test_the_fails_short_stops_when_you_fall(self):
        from shorts_app.domain.deaths import deaths_short
        ends = [p.end for p in deaths_short([100, 300, 500], 1000, results=[300])]
        self.assertEqual(ends, [102, 301, 502])


class SilentOutroTest(unittest.TestCase):
    def test_no_farewell_without_voice_when_the_video_ends_without_playing(self):
        from shorts_app.domain.highlights import outro_piece
        self.assertEqual(outro_piece([], 300, [(280, 300)], by_matches=True), [])
        self.assertEqual(len(outro_piece([], 300, [(280, 300)])), 1)
        self.assertEqual(len(outro_piece([], 300, [], by_matches=True)), 1)
        self.assertEqual(len(outro_piece([(285.0, "pues nada gente")], 300, [(295, 300)], by_matches=True)), 1)


class KillsShortTest(unittest.TestCase):
    def test_the_kills_report_keeps_the_fails_row(self):
        import csv, tempfile
        from shorts_app.services.report_writer import write_deaths_report
        with tempfile.TemporaryDirectory() as folder:
            write_deaths_report(Path(folder), "v.mkv", "V_montaje_fails.mp4", [(1, 5)])
            write_deaths_report(Path(folder), "v.mkv", "V_montaje_bajas.mp4", [(7, 9)], "bajas")
            write_deaths_report(Path(folder), "v.mkv", "V_montaje_bajas.mp4", [(7, 10)], "bajas")
            with (Path(folder) / "informe_fails.csv").open(encoding="utf-8-sig") as fh:
                rows = list(csv.reader(fh, delimiter=";"))[1:]
        self.assertEqual(sorted(r[2] for r in rows), ["bajas", "fails"])

    def test_several_kills_shorts_have_their_row_until_they_are_made_again(self):
        from shorts_app.services.report_reader import read_report
        from shorts_app.services.report_writer import write_deaths_report
        with tempfile.TemporaryDirectory() as folder:
            names = lambda: [c.file.name for c in read_report(Path(folder), "informe_fails.csv")]
            for name in ("V_montaje_bajas.mp4", "V_montaje_bajas_2.mp4", "V_montaje_bajas_2.mp4"):
                write_deaths_report(Path(folder), "v.mkv", name, [(7, 9)], "bajas")
            self.assertEqual(names(), ["V_montaje_bajas.mp4", "V_montaje_bajas_2.mp4"])
            write_deaths_report(Path(folder), "v.mkv", "V_montaje_bajas.mp4", [(7, 9)], "bajas")
            self.assertEqual(names(), ["V_montaje_bajas.mp4"])

    def test_their_file_names(self):
        from shorts_app.domain.montage import MontageKind, montage_file_name, montage_kind_of
        self.assertEqual(montage_file_name("S", "77", MontageKind.KILLS), "S_77_montaje_bajas.mp4")
        self.assertEqual(montage_kind_of(montage_file_name("S", "77", MontageKind.KILLS, 2)), "bajas")

    def test_its_title(self):
        from shorts_app.domain.publishing import ShortCandidate, propose_short_titles
        short = ShortCandidate(file=Path("A_75_montaje_bajas.mp4"), kind="bajas", start=94, end=901)
        self.assertEqual(propose_short_titles("Apex Legends #75", [short], []),
                         {"A_75_montaje_bajas.mp4": "Todas mis bajas · Apex Legends #75"})


class FailsCoverTest(unittest.TestCase):
    def test_the_cover_shows_the_result_sign_with_long_pieces_too(self):
        from shorts_app.domain.publishing import ShortCandidate, thumbnail_second
        parts = tuple((t - 7, t + 2) for t in (100, 200, 300))
        short = ShortCandidate(file=Path("a_fails.mp4"), kind="fails", start=93, end=302, parts=parts)
        self.assertEqual(thumbnail_second(short), 9 + 7.5)


class RealMenusTest(unittest.TestCase):
    def test_a_fight_full_of_notices_is_not_a_menu(self):
        hud = [1.0] * 1000
        hud[300:340] = [0.0] * 40
        menus = [(100, 130), (300, 340), (500, 700)]       # pelea, equipo, sala con dibujos fijos
        self.assertEqual(real_menus(menus, hud, 0.5), [(300, 340), (500, 700)])

    def test_without_hud_all_stay(self):
        self.assertEqual(real_menus([(1, 9)], [], 0.5), [(1, 9)])


READINGS = [(302, "TRIOS"), (303, "A TRIOS"), (330, "CITY HALL"), (900, "PLACED #6"), (961, "TRIOS")]


class MatchesTest(unittest.TestCase):
    def test_a_match_starts_with_the_banner_after_the_lobby(self):
        menus = [(0, 120), (126, 301), (400, 412), (600, 660), (905, 960)]   # 400: equipo; 600: ver a otro
        self.assertEqual(find_matches(menus, READINGS),
                         [Match(302, "trios", "", Result(900, 6)), Match(961, "trios")])

    def test_a_story_game_has_no_matches(self):
        self.assertEqual(find_matches([(0, 120), (600, 660)], [(121, "TITULO DEL JUEGO"), (662, "GOTHIC ZONE")]), [])

    def test_chapters(self):
        found = match_chapters([Match(302, "Trios", "Storm Point", Result(900, 6)), Match(961, "Trios")])
        self.assertEqual([(c.start, c.title) for c in found],
                         [(0, "Menú y preparación"), (302, "Partida 1 · Trios · Storm Point · puesto 6"),
                          (961, "Partida 2 · Trios")])

    def test_the_map_is_the_small_line_under_the_banner(self):
        lines = [("A TRIOS", 80, 50, 220, 90), ("STORM POINT", 90, 130, 190, 146), ("WAITING", 500, 130, 600, 150),
                 ("Rezi has entered", 90, 400, 300, 420)]
        self.assertEqual(label_below(lines, "trios"), [0, 1])
        self.assertEqual(label_below(lines[2:], "trios"), [])
        self.assertEqual(tidy("WORLD'S E-DISTRICT"), "World's E-District")


    def test_words_are_split_by_the_gaps(self):
        """«STORMPOINT»: 3-4 columnas entre letras y 12 entre palabras, con letras de 25 de alto."""
        ink = ([True] * 14 + [False] * 4) * 5 + [False] * 8 + ([True] * 14 + [False] * 4) * 5
        self.assertEqual(word_spans(ink, 25), [(0, 86), (98, 184)])


class Signs:
    available = True
    found = [900]
    def known(self, video): return self.found
    def menus(self, video): return [(0, 301), (905, 960)]
    def signs(self, video): return READINGS


class MatchReaderTest(unittest.TestCase):
    def test_reads_the_map_once(self):
        grabbed = []

        class Grabber:
            def grab(self, video, shots, directory):
                grabbed.append(len(shots))
                return [Path("x.png")] * len(shots)

        class Recognizer:
            def read(self, image):
                return [TextLine("TRIOS", 1.0, 50, 90, 80, 220), TextLine("STORM POINT", 1.0, 130, 146, 90, 190)]
        with tempfile.TemporaryDirectory() as tmp:
            make = lambda: OcrMatchReader(Recognizer(), Signs(), Path(tmp) / "p.json", Grabber(), lambda v, o: None)
            self.assertEqual([m.place for m in make().read(Path("v.mkv"), None)], ["Storm Point"] * 2)
            make().read(Path("v.mkv"), None)
        self.assertEqual(len(grabbed), 1)


class MatchChaptersPresenterTest(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        self.found = []
        matches = mock.Mock(read=lambda video, output: self.found)
        tasks = mock.Mock(run=lambda work, done: done(work(), ""))
        detector = mock.Mock(detect=lambda video, output: VideoChapters(3000, (Chapter(0, "", "Explorando"),)))
        store = mock.Mock(load=lambda video: None)
        self.p = ChaptersPresenter(mock.Mock(), detector, store, lambda: 0.0, tasks=tasks, matches=matches)
        self.p.on_context_changed(Path("v.mkv"), Path("out"))

    def titles(self):
        return [c.title for c in self.p.current().chapters]

    def test_the_matches_become_the_chapters_once_the_signs_are_known(self):
        self.assertEqual(self.titles(), ["Explorando"])
        self.found = [Match(302, "Trios"), Match(961, "Trios")]
        self.p.on_signs_found(Path("v.mkv"))
        self.assertEqual(len(self.titles()), 3)

    def test_chapters_edited_by_hand_are_kept(self):
        self.p.on_title_edited(0, "Mi título")
        self.found = [Match(302, "Trios"), Match(961, "Trios")]
        self.p.on_signs_found(Path("v.mkv"))
        self.assertEqual(self.titles(), ["Mi título"])


class KillsInTheSummaryTest(unittest.TestCase):
    def test_each_kill_not_already_in_a_short(self):
        plays = _kill_plays([1.0] * 1000, [100, 106, 300, 500], [(290, 320)], [(495, 505)])
        self.assertEqual([(p.start, p.end) for p in plays], [(95, 109)])

    def test_with_kills_there_is_less_filler(self):
        zones = [(a, a + 12, 1.0) for a in range(30, 960, 12)]
        scores = [3.0 if t % 40 == 0 else 0.0 for t in range(1000)]
        make = lambda kills: scripted_summary(scores, [-20.0] * 1000, zones, [], [], [], [], [0, 500], kills=kills)
        with_kills = [p for p in make([700]) if p.kind == "accion"]
        self.assertLess(len(with_kills), len([p for p in make([]) if p.kind == "accion"]))
        self.assertTrue(any(p.start <= 695 and p.end > 700 for p in with_kills))


class SpectatingTest(unittest.TestCase):
    """Apex 76: 3 «jefes» y 3 bajas eran de un compañero al que miraba tras caer."""

    def signals(self, hud, bar, **extra):
        n = len(hud)
        return VideoSignals(**{**dict(duration=n, loudness_db=[-20.0] * n, scene=[0.6] * n, boss_bar=bar, hud=hud,
                                      boss_row=[10 if b else -1 for b in bar], boss_seen_row=[10 if b else -1 for b in bar],
                                      brightness=[0.5] * n), **extra})

    def setUp(self):     # juega, cae en 500, mira a otro hasta 600 (barra desde 505) y vuelve a jugar
        self.hud = [0.75] * 450 + [0.55] * 50 + [0.1] * 5 + [0.52] * 95 + [0.75] * 400
        self.bar = [0.0] * 505 + [1.0] * 95 + [0.0] * 400

    def test_it_starts_when_you_fall_and_your_last_kill_is_yours(self):
        from shorts.planning.spectating import played_kills, spectating
        watched = spectating(self.signals(self.hud, self.bar), DetectionSettings())
        self.assertEqual(watched, [(500, 600)])
        found = [Kill(490, "a"), Kill(550, "b"), Kill(700, "c")]      # 490: con el HUD bajo de tanto tiro
        self.assertEqual([k.second for k in played_kills(found, watched)], [490, 700])

    def test_a_boss_with_your_whole_hud_is_not_watching(self):
        from shorts.planning.spectating import spectating
        self.assertEqual(spectating(self.signals([0.75] * 1000, self.bar), DetectionSettings()), [])

    def test_a_game_with_kill_notices_has_no_bosses(self):
        signals = self.signals([0.75] * 1000, self.bar)
        planner = ClipPlanner(DetectionSettings(), ScoringSettings(), frozenset({"jefe"}), SelectionSettings())
        self.assertEqual(len(planner.plan(signals)), 1)
        self.assertEqual(planner.plan(signals, kills=[100, 300, 700, 900]), [])


class SameTrackTest(unittest.TestCase):
    """Apex 76: la pista 2 era la mezcla repetida, con ratos callados, y pasaba por tu voz."""
    track = [GAME if t % 6 < 4 else QUIET for t in range(3000)]

    def test_a_copy_of_the_mix_is_not_your_voice(self):
        roles = audio_roles([self.track, list(self.track), [QUIET] * 3000])
        self.assertEqual((roles.voice, roles.foreign, roles.game), (None, None, 1))

    def test_an_old_analysis_is_corrected_on_reading(self):
        from dataclasses import asdict
        from shorts.analysis.signals import SIGNALS_VERSION
        old = VideoSignals(duration=3000, loudness_db=self.track, voice_db=list(self.track), voice_track=1)
        read = VideoSignals.from_dict({**asdict(old), "version": SIGNALS_VERSION})
        self.assertEqual((read.voice_db, read.voice_track), ([], -1))


class WinsTest(unittest.TestCase):
    """Apex 76: ganó dos partidas y ni los capítulos ni el resumen lo decían."""

    def test_the_champion_sign_is_a_win(self):
        from shorts_app.domain.matches import won_seconds
        found = match_results([(100, "PLACED #6"), (900, "CHAMPION"), (1500, "CAMPEONES")])
        self.assertEqual((won_seconds(found), lost_seconds(found)), ([900, 1500], [100]))


class FalseStartsTest(unittest.TestCase):
    MENUS = [(0, 301), (905, 960), (1500, 1560)]

    def test_a_sign_with_your_hud_on_is_mid_match(self):
        """«ANYON» y «BENBO»: letreros del mapa leídos a media partida."""
        readings = [*READINGS, (1561, "CANYON"), (1900, "PLACED #3")]
        hud = [0.1] * 1540 + [0.7] * 500
        self.assertEqual([m.start for m in find_matches(self.MENUS, readings, hud)], [302, 961])
        self.assertEqual(len(find_matches(self.MENUS, readings)), 3)

    def test_the_mode_is_the_name_the_matches_share(self):
        readings = [*READINGS, (1558, "TRIOS"), (1561, "HAMMOND"), (1562, "HAMMOND"), (1900, "PLACED #3")]
        self.assertEqual([m.mode for m in find_matches(self.MENUS, readings)], ["trios"] * 3)

    def test_the_same_map_is_always_written_the_same(self):
        from shorts_app.domain.matches import same_spelling
        self.assertEqual(same_spelling(["World'sedge", "World's Edge", "E-District", ""]),
                         ["World's Edge", "World's Edge", "E-District", ""])


class LogoTest(unittest.TestCase):
    """Apex 77: tres de las diez partidas salieron como «Apex · Legends» y una no salió."""

    def match(self, at, mode, wait=0):       # cartel del modo, espera y el logo dos veces
        return [(at, mode), (at + 1, mode), (at + 12 + wait, "LOGO"), (at + 54 + wait, "LOGO")]

    def setUp(self):
        self.readings = [*self.match(302, "TRIOS"), (900, "PLACED #6"), *self.match(961, "TRIOS"), (1500, "PLACED #4"),
                         *self.match(1564, "RANKED", 40), (2100, "PLACED #3"), *self.match(2164, "RANKED", 40),
                         (2900, "PLACED #2")]
        self.menus = [(0, 301), (905, 960), (1505, 1616), (2105, 2216)]   # la espera larga parece menú

    def test_the_game_logo_is_not_the_mode(self):
        self.assertEqual([(m.start, m.mode) for m in find_matches(self.menus, self.readings)],
                         [(302, "trios"), (961, "trios"), (1564, "ranked"), (2164, "ranked")])

    def test_a_match_without_going_through_the_lobby(self):
        readings = [*self.readings, *self.match(1200, "TRIOS")]
        hud = [0.7] * 1190 + [0.1] * 80 + [0.7] * 1700
        for a, b in ((302, 380), (961, 1040), (1564, 1660), (2164, 2260)):
            hud[a:b] = [0.1] * (b - a)
        starts = lambda hud: [m.start for m in find_matches(self.menus, readings, hud)]
        self.assertEqual(starts(hud), [302, 961, 1200, 1564, 2164])
        hud[1190:1270] = [0.7] * 80                    # con tu HUD es un letrero a media partida
        self.assertEqual(starts(hud), [302, 961, 1564, 2164])


class LostMatchesTest(unittest.TestCase):
    def test_falling_long_before_the_sign(self):
        from shorts_app.domain.deaths import fall_moments
        self.assertEqual(fall_moments([700], [0.5] * 1000, watched=[(590, 690)]), {700: 590})


class SummaryWaitsForMatchesTest(unittest.TestCase):
    """Apex 76: el resumen se montó 34 s antes de saber las partidas («Jefe 1», «Explorando»)."""

    def setUp(self):
        from unittest import mock
        self.pending, self.matches = [], []
        tasks = mock.Mock(run=lambda work, done: self.pending.append((work, done)))
        detector = mock.Mock(detect=lambda video, output: VideoChapters(3000, (Chapter(0, "", "Explorando"),)))
        reader = mock.Mock(read=lambda video, output: self.matches)
        self.p = ChaptersPresenter(mock.Mock(), detector, mock.Mock(load=lambda video: None), lambda: 0.0,
                                   tasks=tasks, matches=reader)
        self.p.on_context_changed(Path("v.mkv"), Path("out"))
        self.p.on_signs_found(Path("v.mkv"))
        self.seen = []
        self.p.when_matches_known(lambda: self.seen.append(len(self.p.current().chapters)))

    def finish(self):
        work, done = self.pending.pop(0)
        done(work(), "")

    def test_it_is_called_with_the_matches_already_in_the_chapters(self):
        self.assertEqual(self.seen, [])
        self.matches = [Match(302, "Trios"), Match(961, "Trios")]
        self.finish()
        self.assertEqual(self.seen, [3])

    def test_signs_found_meanwhile_make_it_look_again(self):
        self.p.on_signs_found(Path("v.mkv"))
        self.finish()                          # se miró sin carteles
        self.assertEqual(self.seen, [])
        self.matches = [Match(302, "Trios"), Match(961, "Trios")]
        self.finish()
        self.assertEqual(self.seen, [3])

    def test_a_game_without_matches_does_not_block_it(self):
        self.finish()
        self.assertEqual(self.seen, [1])


class OwnNoticesTest(unittest.TestCase):
    """Apex 76: los fails eran solo 3 (las partidas perdidas) y te tumbaron 5 veces."""

    def test_you_are_down_once_per_time_not_per_reading(self):
        lines = [(155, ["Knockdown Shield"]), (163, ["KnockdownShield"]), (184, ["Knockdown Shiele"]),
                 (726, ["Ash: I've been downed.", "Knockdown Shield"]), (900, ["Ash: I've been downed. Unacceptable."])]
        self.assertEqual(downs(lines), [154, 725])

    def test_an_assist_is_not_a_kill(self):
        self.assertEqual(assist_rival("ASSIST,KNOCKEDDOWNFULANO+100"), "fulano")
        self.assertEqual(kill_rival("ASSIST,KNOCKEDDOWNFULANO+100"), "")
        self.assertEqual(assist_rival("KNOCKEDDOWNFULANO+150"), "")

    def test_a_mate_going_down_while_you_watch_is_not_you(self):
        from shorts.planning.spectating import played_notices
        found = Notices((Kill(300, "a"),), (Kill(150, "b"),), (101, 200, 500))
        self.assertEqual(played_notices(found, [(100, 260)]), Notices((Kill(300, "a"),), (), (101, 500)))


class WholeFightsTest(unittest.TestCase):
    """Rezi, Apex 76: «corta una baja», «se corta el fight», «empieza en medio», «corta cuando me matan»."""

    def pieces(self, moments, shooting, stops=()):
        from shorts_app.domain.match_montage import match_pieces
        shots = [0] * 2000
        for a, b in shooting:
            shots[a:b] = [4] * (b - a)
        return [(p.start, p.end, p.kind) for p in match_pieces(moments, shots, stops, 2000)]

    def test_it_lasts_while_you_keep_shooting(self):
        from shorts_app.domain.match_montage import Moment
        self.assertEqual(self.pieces([Moment(500)], [(491, 501), (503, 506)]), [(489, 508, "accion")])

    def test_it_starts_after_the_longest_pause_not_in_the_middle(self):
        from shorts_app.domain.match_montage import Moment
        self.assertEqual(self.pieces([Moment(500)], [(470, 484), (490, 493), (495, 501)]), [(488, 503, "accion")])

    def test_a_fall_is_seen(self):
        from shorts_app.domain.match_montage import fall
        self.assertEqual(self.pieces([fall(500)], [(494, 500)]), [(492, 505, "fallo")])
        self.assertEqual(self.pieces([fall(500, 502)], [(494, 500)]), [(492, 503, "fallo")])     # y el cartel
        self.assertEqual(self.pieces([fall(500, 620)], [(494, 500)]), [(492, 505, "fallo")])     # sale minutos después

    def test_the_inventory_ends_it_but_a_glance_at_the_map_does_not_cut_the_start(self):
        from shorts_app.domain.match_montage import Moment
        self.assertEqual(self.pieces([Moment(500)], [(490, 510)], [(493, 494), (504, 520)]), [(488, 504, "accion")])

    def test_moments_of_the_same_fight_are_one_piece(self):
        from shorts_app.domain.match_montage import Moment, win
        self.assertEqual(self.pieces([Moment(500), Moment(507), win(512)], [(495, 512)]), [(493, 517, "victoria")])

    def test_a_kill_is_shown_until_you_fall_in_the_same_fight(self):
        """Apex 76: baja a las 2:30, te tumban a las 2:33 y el trozo acababa justo ahí, disparando."""
        from shorts_app.domain.match_montage import Moment, fall, to_the_fall
        kills = to_the_fall([Moment(500), Moment(900)], [fall(503), fall(925)])
        self.assertEqual(self.pieces(kills, [(494, 510)], [(503, 600)]),
                         [(492, 508, "accion"), (894, 903, "accion")])

    def test_the_kills_short_uses_it(self):
        from unittest import mock
        from shorts_app.domain.montage import MontageKind, MontageOptions
        from shorts_app.services import montage_source as ms
        n = 1000
        signals = VideoSignals(duration=n, loudness_db=[-20.0] * n, hud=[0.75] * n, shots=[0] * n, scene=[0.5] * n,
                               brightness=[0.5] * n)
        found = Notices(tuple(Kill(t, str(t)) for t in (100, 300, 500, 700)), (), (103,))
        source = ms.SignalsMontageSource(lambda o, v: [], finder=lambda v, o: (signals, Path(".")))
        with mock.patch.object(ms, "saved_notices", lambda o, v: found):
            pieces = source.pieces(Path("v"), Path("o"), MontageOptions(kind=MontageKind.KILLS))
        self.assertEqual([p.end for p in pieces], [108, 303, 503, 703])

    def test_the_assists_that_start_the_fight_are_in(self):
        """Rezi (Apex 78, montaje de bajas 6, 1:44): empezaba después de las dos ayudas de esa pelea."""
        from shorts_app.domain.match_montage import with_assists_before
        self.assertEqual(with_assists_before([152, 160], [40, 120, 165, 400]), [120, 152, 160])

    def test_two_moments_with_shots_all_along_are_one_fight(self):
        """Apex 77, 7:34: el trozo llegaba a su tope disparando y el siguiente empezaba 13 s después."""
        from shorts_app.domain.match_montage import Moment
        kills = [Moment(500), Moment(538)]
        self.assertEqual(self.pieces(kills, [(490, 540)]), [(488, 542, "accion")])
        self.assertEqual(len(self.pieces(kills, [(490, 512), (530, 540)])), 2)
        self.assertEqual(len(self.pieces(kills, [(490, 540)], [(517, 521)])), 2)       # un menú los separa

    def test_a_loose_shot_right_after_is_still_the_fight(self):
        from shorts_app.domain.match_montage import Moment, match_pieces
        shots = [0] * 1000
        shots[495:500], shots[501], shots[503], shots[506] = [3] * 5, 1, 1, 1          # escopeta… y un paso
        self.assertEqual([p.end for p in match_pieces([Moment(500)], shots, [], 1000)], [506])

    def test_the_shots_of_others_do_not_make_it_longer(self):
        """Rezi, Apex 77: «los últimos 40 s creo que sobran»: curarse y registrar cajas con tiros de fondo."""
        from shorts_app.domain.match_montage import KILL_KIND, Magazine, Moment, fights_with
        shots = [0] * 1000
        shots[495:530] = [4] * 35
        end = lambda magazine: fights_with([Moment(500, KILL_KIND)], shots, [], 1000, magazine)[0].end
        self.assertGreaterEqual(end(Magazine()), 514)
        self.assertLessEqual(end(Magazine(still=tuple(range(502, 530)))), 506)
        self.assertGreaterEqual(end(Magazine((507, 508), tuple(range(502, 507)))), 514)     # solo era una pausa

    def test_the_kills_short_uses_the_magazine(self):
        from unittest import mock
        from shorts_app.domain.montage import MontageKind, MontageOptions
        from shorts_app.services import montage_source as ms
        n = 1000
        shots = [4 if t % 200 >= 95 and t % 200 < 130 else 0 for t in range(n)]
        signals = VideoSignals(duration=n, loudness_db=[-20.0] * n, hud=[0.75] * n, shots=shots, scene=[0.5] * n,
                               brightness=[0.5] * n)
        still = tuple(t for t in range(n) if 102 <= t % 200 < 130)
        found = Notices(tuple(Kill(t, str(t)) for t in (100, 300, 500, 700)), (), (), (), still)
        source = ms.SignalsMontageSource(lambda o, v: [], finder=lambda v, o: (signals, Path(".")))
        with mock.patch.object(ms, "saved_notices", lambda o, v: found):
            pieces = source.pieces(Path("v"), Path("o"), MontageOptions(kind=MontageKind.KILLS), [])
        self.assertEqual([p.peak for p in pieces], [100, 300, 500, 700])
        self.assertTrue(all(p.end <= p.peak + 6 for p in pieces), pieces)

    def test_every_fight_is_there_and_whole(self):
        """Rezi, Apex 77: «en fails y kills faltan algunos». En un solo Short salían 12 de sus 27 bajas."""
        from shorts_app.domain.match_montage import KILL_KIND, Moment, fights_with
        from shorts_app.domain.montage import SHORT_LIMIT, split_shorts, total_seconds
        kills = [Moment(100 * k, KILL_KIND) for k in range(1, 15)]
        shots = [4 if 85 <= t % 100 else 0 for t in range(2000)]
        pieces = fights_with(kills, shots, [], 2000)
        self.assertEqual(len(pieces), 14)
        shorts = split_shorts(pieces)
        self.assertEqual([p for short in shorts for p in short], pieces)
        self.assertEqual(len(shorts), 2)
        self.assertTrue(all(total_seconds(short) <= SHORT_LIMIT for short in shorts))
        self.assertLess(abs(total_seconds(shorts[0]) - total_seconds(shorts[1])), 20)        # parecidos

    def test_the_knock_wins_over_the_sign_that_comes_later(self):
        """Apex 77: te tumban a las 20:07, el cartel sale a las 20:21 y el fail empezaba a las 20:13."""
        from unittest import mock
        from shorts_app.domain.montage import MontageKind, MontageOptions
        from shorts_app.services import montage_source as ms
        n = 1000
        hud = [0.1 if 414 <= t < 430 else 0.75 for t in range(n)]
        signals = VideoSignals(duration=n, loudness_db=[-20.0] * n, hud=hud, shots=[0] * n, scene=[0.5] * n,
                               brightness=[0.5] * n)
        found = Notices(tuple(Kill(t, str(t)) for t in (100, 300, 500, 700)), (), (150, 400, 800))
        source = ms.SignalsMontageSource(lambda o, v: [], finder=lambda v, o: (signals, Path(".")))
        with mock.patch.object(ms, "saved_notices", lambda o, v: found):
            fails = source.pieces(Path("v"), Path("o"), MontageOptions(kind=MontageKind.DEATHS), results=[415])
        self.assertEqual([p.peak for p in fails], [150, 400, 800])

    def test_shots_without_notices_only_fill_a_match_without_any(self):
        """Apex 76, 2:09 del resumen: una baliza suena como un tiroteo."""
        from shorts_app.domain.match_montage import Moment, quiet_acts
        shots = [0] * 100 + [6] * 5 + [0] * 1000 + [7] * 5 + [0] * 500
        found = quiet_acts([0, 1000], [Moment(1300)], [(100, 105), (1105, 1110)], shots)
        self.assertEqual([m.second for m in found], [100])

    def test_the_montage_uses_the_falls_the_game_announces(self):
        from unittest import mock
        from shorts_app.domain.montage import MontageKind, MontageOptions
        from shorts_app.services import montage_source as ms
        n = 1000
        signals = VideoSignals(duration=n, loudness_db=[-20.0] * n, hud=[0.75] * n, shots=[0] * n, scene=[0.5] * n,
                               brightness=[0.5] * n)
        found = Notices(tuple(Kill(t, str(t)) for t in (100, 300, 500, 700)), (), (150, 400, 800))
        source = ms.SignalsMontageSource(lambda o, v: [], finder=lambda v, o: (signals, Path(".")))
        with mock.patch.object(ms, "saved_notices", lambda o, v: found):
            fails = source.pieces(Path("v.mkv"), Path("o"), MontageOptions(kind=MontageKind.DEATHS), [0, 500])
            summary = source.pieces(Path("v.mkv"), Path("o"), MontageOptions(kind=MontageKind.SUMMARY), [0, 500], wins=[950])
        self.assertEqual([p.peak for p in fails], [150, 400, 800])
        self.assertEqual([p.peak for p in summary], [100, 150, 300, 400, 500, 700, 800, 950])


if __name__ == "__main__":
    unittest.main()
