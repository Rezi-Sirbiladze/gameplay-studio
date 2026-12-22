"""Juegos por partidas (Apex 75, 21 dic): tus bajas, los resultados, los menús y los capítulos."""
import tempfile
import unittest
from pathlib import Path

from shorts.analysis import VideoSignals
from shorts.analysis.audio import audio_roles
from shorts.analysis.kill_reader import KillReader, blocks_to_read, has_gunfire, save_kills, saved_kills
from shorts.config import DetectionSettings, KillSettings, ScoringSettings, SelectionSettings
from shorts.detection import EventDetector
from shorts.planning import ClipPlanner
from shorts.planning.kills import Kill, kill_rival, kills, own_kills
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
                     "ELIMINATEDFulano3052", "Has eliminado a Fulano3052"):
            self.assertIn("fulan", kill_rival(text), text)

    def test_what_is_not_your_kill(self):
        for text in ("Alter: Killed an enemy.", "Killed an enemy", "Squad eliminated", "Knockdown Shield",
                     "Eliminated by Fulano", "Announcer: Champion eliminated.", "37 DAMAGE INFLICTED", "ELIMINATED"):
            self.assertEqual(kill_rival(text), "", text)

    def test_knock_and_finish_are_one(self):
        found = kills([(10, ["KNOCKED DOWN Fulano"]), (12, ["KNOCKED DOWN Fulan0"]), (30, ["ELIMINATED Fulano"]),
                       (31, ["KNOCKED DOWN Mengana"])])
        self.assertEqual([k.second for k in found], [10, 31])


    def test_the_ones_you_watch_are_not_yours(self):
        hud = [0.7] * 100 + [0.4] * 100      # 100 en adelante: viendo jugar a otro
        self.assertEqual(own_kills([Kill(50), Kill(150)], hud, 0.47, 4), [Kill(50)])


class KillReaderTest(unittest.TestCase):
    def reader(self, lines, seen):
        class Ffmpeg:
            def sample_frames(self, video, directory, start, length, width, keyframes, every, args, crop):
                directory.mkdir(parents=True, exist_ok=True)
                seen.append(start)
                shots = []
                for k in range(int(length / every)):
                    image = directory / f"{int(start + k * every)}.png"
                    image.write_bytes(b"")
                    shots.append((start + k * every, image))
                return shots
        return KillReader(Ffmpeg(), KillSettings(probe_blocks=2, workers=1),
                          read_lines=lambda image: lines.get(int(image.stem), []), log=lambda line: None)

    def test_without_kills_where_it_is_loud_it_stops(self):
        seen = []
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        self.assertEqual(self.reader({}, seen).read(Path("v.mkv"), [True] * 600, loud, [0.8] * 600), [])
        self.assertEqual(sorted(seen), [240, 300])

    def test_with_kills_it_reads_the_rest(self):
        seen = []
        lines = {250: ["KNOCKED DOWN Fulano +150"], 20: ["ELIMINATED Mengana"]}
        loud = [-10.0 if 240 <= t < 360 else -30.0 for t in range(600)]
        found = self.reader(lines, seen).read(Path("v.mkv"), [True] * 600, loud, [0.8] * 600)
        self.assertEqual([k.second for k in found], [20, 250])
        self.assertEqual(len(seen), 10)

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
            self.assertIsNone(saved_kills(Path(tmp), video))
            save_kills(Path(tmp), video, [Kill(7, "fulano")])
            self.assertEqual(saved_kills(Path(tmp), video), [Kill(7, "fulano")])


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
    def test_all_your_kills_together_in_one_short(self):
        from shorts_app.domain.deaths import KILLS_SHORT_MAX, kills_short
        pieces = kills_short([100, 300, 303, 900], 1000)
        self.assertEqual([(p.start, p.end) for p in pieces], [(94, 101), (294, 304), (894, 901)])
        many = kills_short(list(range(100, 3100, 100)), 4000)
        self.assertEqual(len(many), 30)
        self.assertLessEqual(sum(p.end - p.start for p in many), KILLS_SHORT_MAX + 30)
        self.assertEqual(kills_short([100, 200], 1000), [])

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



if __name__ == "__main__":
    unittest.main()
