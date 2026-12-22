"""Vídeos comentados: pistas de audio, reacciones, bordes sin cortar frases y subtítulos."""
import unittest
from pathlib import Path

from shorts.analysis.audio import audio_roles
from shorts.config import RenderSettings, ScoringSettings
from shorts.planning import Clip, ClipKind
from shorts.planning.action import ActionScorer, avoid_cutting_speech, avoid_cutting_words, reaction_seconds
from shorts.rendering.layouts import CenterCropLayout
from shorts.rendering.renderer import ClipRenderer
from shorts.rendering.encoders import build_encoder
from shorts.speech import SubtitleStyle, Word, clip_subtitles, phrases

QUIET, GAME, TALK = -80.0, -25.0, -20.0


def speech(pattern):
    """'x' = habla ese segundo; '.' = calla."""
    return [TALK if c == "x" else QUIET for c in pattern]


class AudioRolesTest(unittest.TestCase):
    def test_obs_tracks_mix_game_and_mic_are_told_apart(self):
        mix, game, mic = [GAME] * 100, [GAME] * 100, speech("xx...." * 16 + "xxxx")
        roles = audio_roles([mix, game, mic])
        self.assertEqual((roles.game, roles.voice), (1, 2))

    def test_a_silent_mic_is_not_a_voice(self):
        """NTE: tres pistas, el micro sin conectar (-91 dB)."""
        roles = audio_roles([[GAME] * 100, [GAME] * 100, [-91.0] * 100])
        self.assertEqual((roles.game, roles.voice), (1, None))

    def test_one_track_says_nothing(self):
        self.assertEqual((audio_roles([[GAME] * 100]).game, audio_roles([[GAME] * 100]).voice), (None, None))


class ReactionTest(unittest.TestCase):
    def test_only_a_jump_over_your_own_level_is_a_reaction(self):
        s = ScoringSettings()
        voice = [-30.0] * 50 + [-18.0] * 3 + [-30.0] * 50 + [QUIET] * 10
        flags = reaction_seconds(voice, s)
        self.assertEqual([i for i, f in enumerate(flags) if f], [50, 51, 52])

    def test_talking_loud_all_the_time_is_not_a_reaction(self):
        self.assertFalse(any(reaction_seconds([-15.0] * 200, ScoringSettings())))

    def test_reacting_wins_between_two_equal_stretches(self):
        s = ScoringSettings(clip_duration=10, skip_start=0, skip_end=0, min_gap=0)
        loud, scene = [-20.0] * 60, [0.5] * 60
        voice = [-30.0] * 60
        voice[45:49] = [-15.0] * 4
        best = ActionScorer(s).best(loud, scene, 1, voice=voice)
        self.assertTrue(best[0].start <= 45 < best[0].end)
        without = ActionScorer(s).best(loud, scene, 1)
        self.assertFalse(without[0].start <= 45 < without[0].end)


class SpeechEdgesTest(unittest.TestCase):
    def test_edges_move_out_to_a_pause(self):
        voice = speech("....xxxxxx" + "." * 10 + "xxxxx.....")
        clip = Clip(ClipKind.ACTION, 6, 22)          # empieza y acaba a media frase
        moved = avoid_cutting_speech(clip, voice, 3, len(voice))
        self.assertEqual((moved.start, moved.end), (3, 25))

    def test_never_further_than_the_limit(self):
        voice = speech("x" * 40)
        clip = Clip(ClipKind.ACTION, 10, 20)
        self.assertEqual(avoid_cutting_speech(clip, voice, 3, 40), clip)

    def test_without_voice_nothing_changes(self):
        clip = Clip(ClipKind.ACTION, 10, 20)
        self.assertEqual(avoid_cutting_speech(clip, [], 3, 40), clip)


class AvoidCuttingWordsTest(unittest.TestCase):
    """gta3 9 (22 dic): el Short de 4:02 acababa justo cuando empezaba «aguanto un cohetazo», y el de
    1:13:44 empezaba a mitad de «…así que | se diferencie»."""

    def test_the_end_waits_for_the_phrase_that_starts_at_the_cut(self):
        words = [(269.0, 269.6), (272.0, 273.2), (273.2, 273.4), (273.4, 274.6), (275.7, 276.3)]
        moved = avoid_cutting_words(Clip(ClipKind.ACTION, 242, 272), words, 5, 6000)
        self.assertEqual((moved.start, moved.end), (242, 275))

    def test_the_start_goes_back_to_the_pause_before_the_sentence(self):
        words = [(4417.4, 4417.9), (4419.9, 4420.4), (4420.5, 4420.8), (4420.8, 4421.1), (4421.1, 4421.6),
                 (4421.6, 4422.1), (4422.1, 4422.5), (4422.5, 4422.8), (4422.8, 4423.9), (4425.1, 4425.6)]
        moved = avoid_cutting_words(Clip(ClipKind.ACTION, 4424, 4457), words, 5, 6000)
        self.assertEqual(moved.start, 4419)

    def test_no_pause_near_enough_or_no_words_leaves_it(self):
        talking = [(t / 2, t / 2 + 0.5) for t in range(0, 200)]     # hablando sin parar
        clip = Clip(ClipKind.ACTION, 30, 60)
        self.assertEqual(avoid_cutting_words(clip, talking, 5, 100), clip)
        self.assertEqual(avoid_cutting_words(clip, [], 5, 100), clip)


class SubtitlesTest(unittest.TestCase):
    def test_words_are_grouped_in_short_pieces_split_at_pauses(self):
        words = [Word(0.0, 0.3, "pero"), Word(0.3, 0.5, "qué"), Word(0.5, 0.6, "es"), Word(0.6, 0.9, "esto"),
                 Word(0.9, 1.1, "tío"), Word(3.0, 3.4, "ostras")]
        shown = phrases(words, SubtitleStyle())
        self.assertEqual([t for _, _, t in shown], ["PERO QUÉ ES ESTO", "TÍO", "OSTRAS"])
        self.assertLessEqual(shown[1][1], 3.0)       # no se pisa con el siguiente

    def test_clip_times_start_at_zero_and_skip_words_outside(self):
        words = [Word(98.0, 99.5, "antes"), Word(101.0, 101.5, "dentro"), Word(130.0, 131.0, "después")]
        ass = clip_subtitles(words, [(100, 120)], 1080, 1920)
        self.assertIn("Dialogue: 0,0:00:01.00,", ass)
        self.assertIn("DENTRO", ass)
        self.assertNotIn("ANTES", ass)
        self.assertNotIn("DESPUÉS", ass)
        self.assertEqual(clip_subtitles(words, [(200, 220)], 1080, 1920), "")

    def test_several_segments_follow_each_other(self):
        words = [Word(10.5, 11.0, "uno"), Word(50.5, 51.0, "dos")]
        ass = clip_subtitles(words, [(10, 20), (50, 60)], 1080, 1920)
        self.assertIn("0:00:10.50", ass)             # 10 s del primer tramo + 0,5

    def test_braces_cannot_inject_ass_commands(self):
        ass = clip_subtitles([Word(0.1, 0.5, "{\\b1}hola")], [(0, 5)], 1080, 1920)
        self.assertNotIn("{", ass.split("[Events]")[1])


class SubtitledRenderTest(unittest.TestCase):
    def test_the_subtitles_go_over_the_vertical_video(self):
        settings = RenderSettings(encoder="libx264")
        renderer = ClipRenderer(None, CenterCropLayout(settings), settings, build_encoder("libx264", settings))
        clip = Clip(ClipKind.ACTION, 10, 37)
        plain = renderer._command(Path("v.mkv"), clip, Path("o.mp4"), renderer.encoder, [])
        subbed = renderer._command(Path("v.mkv"), clip, Path("o.mp4"), renderer.encoder, [], subtitled=True)
        self.assertNotIn("ass=", " ".join(plain))
        graph = subbed[subbed.index("-filter_complex") + 1]
        self.assertIn("[v]ass=voz.ass:fontsdir=.[vs]", graph)
        self.assertEqual(subbed[subbed.index("-map") + 1], "[vs]")


if __name__ == "__main__":
    unittest.main()


class AnalyzerTracksTest(unittest.TestCase):
    def test_game_track_measures_the_moments_and_the_voice_is_kept_apart(self):
        from shorts.analysis.video_analyzer import Lane, VideoAnalyzer, _LaneResult
        from shorts.config import AnalysisSettings
        analyzer = VideoAnalyzer(None, AnalysisSettings(analyze_frames=False), log=lambda line: None)
        analyzer._tracks = 3
        mix, game, mic = [-10.0] * 100, [GAME] * 100, speech("xx...." * 16 + "xxxx")
        lanes = [Lane(0, 60, ()), Lane(60, None, ())]
        results = [_LaneResult([], [t[:60] for t in (mix, game, mic)], []),
                   _LaneResult([], [t[60:] for t in (mix, game, mic)], [])]
        signals = analyzer._merge(results, lanes, 100, None)
        self.assertEqual(signals.loudness_db, game)
        self.assertEqual((signals.voice_db, signals.voice_track), (mic, 2))


class ExclamationTest(unittest.TestCase):
    def test_a_reaction_word_said_on_its_own_counts_but_not_inside_a_long_comment(self):
        from shorts.speech import exclamation_seconds
        words = [Word(10.0, 10.5, "¡Ostras!"),
                 Word(20.0, 20.3, "increíble"), Word(20.3, 20.5, "que"), Word(20.5, 20.8, "cloud"),
                 Word(20.8, 21.0, "siempre"), Word(21.0, 21.3, "tenga"),
                 Word(30.0, 30.4, "madre"), Word(30.4, 30.8, "mía")]
        flags = exclamation_seconds(words, ["ostras", "increíble", "madre mia"], 40)
        self.assertEqual([i for i, f in enumerate(flags) if f], [10, 30])
        self.assertFalse(any(exclamation_seconds(words, [], 40)))

    def test_a_quiet_exclamation_beats_an_equal_stretch_and_adds_extra_clips(self):
        s = ScoringSettings(clip_duration=10, skip_start=0, skip_end=0, min_gap=0)
        loud, scene = [-20.0] * 100, [0.5] * 100
        loud[5:15] = [-10.0] * 10                     # el tramo más ruidoso, sin exclamar
        exclaimed = [False] * 100
        exclaimed[62] = exclaimed[85] = True
        scorer = ActionScorer(s)
        self.assertEqual(scorer.best(loud, scene, 1)[0].start, 5)
        exclaims = lambda c: any(c.start <= e < c.end for e in (62, 85))
        best = scorer.best(loud, scene, 2, exclaimed=exclaimed)
        self.assertTrue(exclaims(best[1]))           # sin exclamación, el 2.º sería uno cualquiera
        self.assertFalse(exclaims(scorer.best(loud, scene, 2)[1]))
        weak = scorer.best(loud, scene, 1, exclaimed=exclaimed, extra=2)
        self.assertEqual(len(weak), 1)               # de relleno, una exclamación suelta no basta
        exclaimed[64] = exclaimed[87] = True         # dos en cada uno («ostras… ¡backflip!»): sí
        self.assertEqual(len(scorer.best(loud, scene, 1, exclaimed=exclaimed, extra=2)), 3)

    def test_extra_clips_close_to_the_best_need_no_exclamation(self):
        """Rezi (19 dic): los de relleno flojos «no aportan nada»; los fuertes sí entran."""
        s = ScoringSettings(clip_duration=10, skip_start=0, skip_end=0, min_gap=0)
        loud, scene = [-30.0] * 100, [0.5] * 100
        loud[5:15] = [-10.0] * 10
        loud[40:50] = [-11.0] * 10                   # casi tan bueno como el mejor
        self.assertEqual([c.start for c in ActionScorer(s).best(loud, scene, 1, extra=3)], [5, 40])

    def test_a_stretched_word_still_counts_as_said_alone(self):
        """gta3 9 (19 dic): Whisper estiró «backflip» hasta «perfecto me vale por eso…»."""
        words = [Word(1610.0, 1611.2, "ostras"), Word(1611.2, 1613.2, "vamos"), Word(1616.1, 1619.2, "backflip"),
                 Word(1619.2, 1620.7, "perfecto"), Word(1620.7, 1620.9, "me"), Word(1620.9, 1621.2, "vale"),
                 Word(1621.2, 1622.0, "por"), Word(1622.0, 1622.2, "eso")]
        from shorts.speech import exclamation_seconds
        flags = exclamation_seconds(words, ["backflip", "ostras"], 1700)
        self.assertEqual([i for i, f in enumerate(flags) if f], [1610, 1616])

    def test_a_commented_video_fills_the_free_slots_with_action(self):
        """Rezi: «si salen 8 me faltan 2»."""
        from shorts.analysis import VideoSignals
        from shorts.config import DetectionSettings, SelectionSettings
        from shorts.planning import ClipPlanner
        n = 600
        signals = VideoSignals(duration=n, loudness_db=[-20.0 + (i % 50) / 10 for i in range(n)], scene=[0.5] * n)
        exclaimed = [False] * n
        exclaimed[300] = True
        planner = ClipPlanner(DetectionSettings(), ScoringSettings(clip_duration=20, action_clips=2),
                              frozenset({"accion"}), SelectionSettings(max_shorts=6))
        self.assertEqual(len(planner.plan(signals)), 2)
        self.assertEqual(len(planner.plan(signals, exclaimed)), 6)


class LaterCutsKeepSubtitlesTest(unittest.TestCase):
    """Un Short vuelto a cortar en el editor (o un pin) también lleva lo que dices."""

    def test_saved_words_are_found_next_to_the_shorts(self):
        import tempfile
        from shorts.speech import save_words, saved_words, transcript_path
        with tempfile.TemporaryDirectory() as tmp:
            out, video = Path(tmp), Path("gta3 9.mkv")
            self.assertEqual(saved_words(out, video), [])
            save_words(transcript_path(out, video), [Word(1.0, 1.5, "ostras")], {"model": "x"})
            self.assertEqual(saved_words(out, video), [Word(1.0, 1.5, "ostras")])

    def test_editor_and_pins_ask_for_subtitles(self):
        from shorts_app.domain.models import PinRequest, RecutRequest
        from shorts_app.domain import PinOptions
        from shorts_app.services.engine_command import pins_job, recut_job
        from shorts_app.short_editor import build_parser
        recut = recut_job(RecutRequest(Path("v.mkv"), Path("s.mp4"), ((10, 40),), "crop", 1.0, subtitles=True))
        self.assertTrue(build_parser().parse_args(list(recut.args)).subtitulos)
        pins = pins_job(PinRequest(Path("v.mkv"), Path("o"), (30.0,), PinOptions(), "crop", 1.0, "S", subtitles=True))
        self.assertIn("--subtitulos", pins.args)


class TitleSpellingVoteTest(unittest.TestCase):
    """gta3 9 (19 dic): el título animado salía «Grand Gheft Aero»."""

    def test_word_by_word_vote(self):
        from shorts_app.domain.zone_names import Sighting, _best_spelling
        reads = [("Grand I Theft Aero", .83), ("Grand I Thert Aero", .81), ("Grand Gheft Aero", .84),
                 ("Grand Gheft Aero", .7), ("Grand' Theft Aero-", .79)]
        group = [Sighting(3721 + i, text, conf) for i, (text, conf) in enumerate(reads)]
        self.assertEqual(_best_spelling(group), "Grand Theft Aero")

    def test_titles_keep_their_letters_and_signs(self):
        from shorts_app.domain.zone_names import Sighting, _best_spelling
        self.assertEqual(_best_spelling([Sighting(1, "A Drop In The Ocean", .9),
                                         Sighting(2, "A Drop In The Ocean", .8)]), "A Drop In The Ocean")
        self.assertEqual(_best_spelling([Sighting(1, "Waka-gashira Wipeout!", .9),
                                         Sighting(2, "Waka-gashira Wipeout!", .8)]), "Waka-gashira Wipeout!")
        self.assertEqual(_best_spelling([Sighting(1, "Plaster Blaster", .9)]), "Plaster Blaster")


class AudioSummaryTest(unittest.TestCase):
    def test_voice_without_a_game_track(self):
        """NTE 1 (19 dic): «None + 1» al escribir el registro y 0 Shorts tras 17 min de análisis."""
        from shorts.analysis.video_analyzer import audio_summary
        self.assertEqual(audio_summary(None, 2), "  Audio: voz en la pista 3.")
        self.assertIn("juego en la pista 2, voz en la pista 3", audio_summary(1, 2))


class MergeTracksTest(unittest.TestCase):
    def test_a_track_missing_in_one_chunk_does_not_shift_the_rest(self):
        from shorts.analysis.audio import SILENCE_DB
        from shorts.analysis.video_analyzer import merge_tracks
        parts = [[[1, 1], [2, 2]], [[1, 1]], [[1, 1], [2, 2]]]        # el 2.º trozo sin la pista 2
        tracks, short = merge_tracks(parts, [2, 2, None], 2)
        self.assertEqual(tracks[1], [2, 2, SILENCE_DB, SILENCE_DB, 2, 2])
        self.assertEqual(short, 1)
