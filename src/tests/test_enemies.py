"""El nombre del enemigo en los Shorts de acción: qué texto es, títulos, servicio y presenter."""
from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from shorts_app.domain.boss_names import TextLine
from shorts_app.domain.chapters import Chapter, ChapterKind, VideoChapters
from shorts_app.domain.enemies import clean_enemy, floating_names, rank_enemies
from shorts_app.domain.matches import MATCH_ICON, is_match_video
from shorts_app.domain.publishing import PublishDraft, build_plan, propose_short_titles
from shorts_app.presenters import PublishPresenter
from shorts_app.services.contracts import EnemyReader, TextRecognizer
from shorts_app.services.enemy_reader import CachedEnemyReader, OcrEnemyReader
from shorts_app.services.frame_grabber import FrameGrabber
from tests.test_boss_names import _FakeFFmpeg
from tests.test_publishing import (CHAPTERS, NOW, SCHEDULE, _FakeAccount, _FakeJobs, _FakeRunner, _FakeShell,
                                   _FakeThumbnails, _FakeView, _MemoryDrafts, _MemoryRegistry, _short, _SyncTasks)

WIDTH, HEIGHT = 1920, 1080


def _line(text, left, top, conf=0.99):
    return TextLine(text, conf, top, top + 24, left, left + 11 * len(text))


def _rank(*frames):
    return rank_enemies([floating_names(lines, WIDTH, HEIGHT) for lines in frames])


# Lo que leyó el OCR en Witcher 1 (`witcher1 11`), a 1920 px de ancho.
FLEDER = [[_line("Fleder", 911, 140), _line("20", 933, 88)], [_line("Fleder", 856, 361)],
          [_line("Fleder", 899, 144), _line("2nd Accuracy combo!", 840, 272)],
          [_line("PA RRY", 630, 50), _line("Fleder", 910, 131)], [_line("Fleder", 920, 130)],
          [_line("PARRY", 688, 390), _line("Fleder", 917, 126)], [_line("PARRY", 678, 331)],
          [_line("PA RRY", 672, 298)], [_line("PARRY", 645, 142)]]


class PatternTest(unittest.TestCase):
    def test_name_that_follows_the_enemy_not_the_combat_notices(self):
        self.assertEqual(_rank(*FLEDER), ["Fleder"])

    def test_most_seen_enemy_first_with_its_spaces(self):
        bandit = [[_line("Ramsmeat'sbandit", 678 + 60 * i, 101 + 30 * i)] for i in range(4)]
        bandit += [[_line("Ramsmeat's bandit", 835, 226)], [_line("Ramsmeat's bandit", 886, 270)]]
        ghouls = [[_line("Ghoul", 911 - 40 * i, 324 - 20 * i)] for i in range(4)]
        self.assertEqual(_rank(*ghouls, *bandit), ["Ramsmeat's bandit", "Ghoul"])

    def test_damage_numbers_stuck_to_the_name(self):
        self.assertEqual([clean_enemy(t) for t in ("7Fleder", "Fleder 16", "Nv.9 Ghoul")], ["Fleder", "Fleder", "Ghoul"])

    def test_fixed_texts_are_hud(self):
        self.assertEqual(_rank(*[[_line("Quest Updated", 754, 877)]] * 9), [])

    def test_teammate_also_listed_in_the_hud(self):
        frames = [[_line("Pepito", 300 + 90 * i, 400), _line("Pepito", 60, 950)] for i in range(8)]
        self.assertEqual(_rank(*frames), [])

    def test_scenery_sign_moves_as_one_piece(self):
        # Cartel de una azotea en nte 1 (10:24), al girar la cámara.
        places = [(467, 44), (563, 195), (493, 168), (650, 237), (1143, 112)]
        frames = [[_line("FLOOR", x, y), _line("SING", x + 116 + i, y + 20), _line("LOUD", x + 119, y + 38)]
                  for i, (x, y) in enumerate(places)]
        self.assertEqual(_rank(*frames), [])

    def test_two_enemies_that_move_on_their_own(self):
        frames = [[_line("Ghoul", 900 - 60 * i, 300), _line("Fleder", 500 + 90 * i, 200 + 30 * i)] for i in range(5)]
        self.assertEqual(sorted(_rank(*frames)), ["Fleder", "Ghoul"])

    def test_player_nicknames_are_not_enemies(self):
        for nick in ("[CLAN] Pepe", "Pepe_99", "BoBlittle", "Free@n"):
            self.assertEqual(_rank(*[[_line(nick, 300 + 90 * i, 400)] for i in range(8)]), [], nick)

    def test_seen_only_a_moment_is_not_enough(self):
        self.assertEqual(_rank(*[[_line("Thug", 866 + 50 * i, 249)] for i in range(3)], *[[]] * 11), [])

    def test_speaker_of_a_subtitle_is_not_an_enemy(self):
        frames = [[_line("Mint", 616 + 60 * i, 542), _line("Bueno, vamos a ver si reacciona al", 446 + 60 * i, 575)]
                  for i in range(6)]
        self.assertEqual(_rank(*frames), [])


class TitleTest(unittest.TestCase):
    SHORTS = [_short("a1.mp4", start=100), _short("a2.mp4", start=300), _short("a3.mp4", start=500),
              _short("a4.mp4", start=950)]
    ENEMIES = {"a1.mp4": ["Fleder"], "a2.mp4": ["Fleder", "Bandit leader"], "a3.mp4": ["Ghoul"]}

    def test_enemy_in_title_numbered_only_if_repeated(self):
        self.assertEqual(propose_short_titles("The Witcher #11", self.SHORTS, CHAPTERS, enemies=self.ENEMIES),
                         {"a1.mp4": "Fleder (1) · The Witcher #11", "a2.mp4": "Fleder (2) · The Witcher #11",
                          "a3.mp4": "Ghoul · The Witcher #11", "a4.mp4": "The Witcher #11 4"})

    def test_enemy_is_a_tag_but_not_a_character_of_the_description(self):
        items = build_plan(PublishDraft(long_title="The Witcher #11"), Path("w.mkv"), "", self.SHORTS, CHAPTERS,
                           date(2026, 12, 22), SCHEDULE, enemies=self.ENEMIES)
        ghoul = next(i for i in items if i.file.name == "a3.mp4")
        self.assertIn("Ghoul", ghoul.tags)
        self.assertNotIn("Personajes", ghoul.description)

    def test_match_video(self):
        matches = [Chapter(0, MATCH_ICON, "Partida 1"), Chapter(600, MATCH_ICON, "Partida 2")]
        self.assertTrue(is_match_video(matches))
        self.assertFalse(is_match_video(CHAPTERS))


class _Recognizer(TextRecognizer):
    def __init__(self, frames): self.frames, self.calls = frames, 0
    def read(self, image):
        self.calls += 1
        return self.frames[(self.calls - 1) % len(self.frames)]


class _CountingReader(EnemyReader):
    def __init__(self, names): self.names, self.calls = names, []
    @property
    def available(self): return True
    def read(self, video, start, end):
        self.calls.append((video, start, end))
        return list(self.names)


class ServiceTest(unittest.TestCase):
    def test_reads_the_whole_frame_with_one_ffmpeg_call(self):
        ffmpeg = _FakeFFmpeg()
        reader = OcrEnemyReader(_Recognizer(FLEDER), FrameGrabber(ffmpeg))
        self.assertEqual(reader.read(Path("w.mkv"), 1307, 1335), ["Fleder"])
        self.assertEqual(len(ffmpeg.calls), 1)
        self.assertNotIn("crop=", " ".join(ffmpeg.calls[0]))
        self.assertFalse(OcrEnemyReader(None).available)

    def test_cache_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            inner, file = _CountingReader(["Ghoul"]), Path(tmp) / "enemigos.json"
            for _ in range(2):
                self.assertEqual(CachedEnemyReader(inner, file).read(Path(tmp) / "w.mkv", 10, 40), ["Ghoul"])
            self.assertEqual(len(inner.calls), 1)


class PresenterTest(unittest.TestCase):
    def _titles(self, chapters, read=True):
        view, reader = _FakeView(), _CountingReader(["Fleder"])
        shorts = [_short("d1.mp4", "dialogo", 100), _short("a1.mp4", "accion", 300)]
        presenter = PublishPresenter(
            view, _FakeAccount(), _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(), _FakeJobs(),
            shorts_reader=lambda output, video: list(shorts), chapters=lambda: VideoChapters(2000, chapters),
            schedule=SCHEDULE, clock=lambda: NOW, shell=_FakeShell(), thumbnails=_FakeThumbnails(), enemies=reader)
        presenter.start()
        presenter.on_context_changed(Path("w 11.mkv"), Path("salida"))
        presenter.on_long_title_changed("The Witcher #11")
        presenter.on_shown()
        # solo el de acción; en partidas en línea ni se lee (sería un apodo y lleva minutos)
        self.assertEqual(reader.calls, [(Path("w 11.mkv"), 300, 330)] if read else [])
        return [r.title for r in view.rows[1:]]

    def test_action_shorts_get_a_one_word_mission(self):
        """Publicar le pasa a los títulos las misiones leídas en sus carteles."""
        from types import SimpleNamespace
        view = _FakeView()
        presenter = PublishPresenter(
            view, _FakeAccount(), _SyncTasks(), _MemoryDrafts(), _MemoryRegistry(), _FakeRunner(), _FakeJobs(),
            shorts_reader=lambda output, video: [_short("a1.mp4", "accion", 300)],
            chapters=lambda: VideoChapters(2000, (Chapter(0, "🎬", "Decoy", ChapterKind.CINEMATIC),)),
            schedule=SCHEDULE, clock=lambda: NOW, shell=_FakeShell(), thumbnails=_FakeThumbnails(),
            missions=SimpleNamespace(missions=lambda video: [SimpleNamespace(name="Decoy")]))
        presenter.start()
        presenter.on_context_changed(Path("gta3 10.mkv"), Path("salida"))
        presenter.on_long_title_changed(" · GTA III #10")
        self.assertEqual([r.title for r in view.rows[1:]], ["Decoy · GTA III #10"])

    def test_action_shorts_get_the_enemy(self):
        self.assertEqual(self._titles(CHAPTERS), ["The Witcher #11 1", "Fleder · The Witcher #11"])

    def test_online_matches_never_publish_other_players_names(self):
        matches = (Chapter(0, MATCH_ICON, "Partida 1"), Chapter(600, MATCH_ICON, "Partida 2"))
        self.assertEqual(self._titles(matches, read=False), ["The Witcher #11 1", "The Witcher #11 2"])


if __name__ == "__main__":
    unittest.main()
