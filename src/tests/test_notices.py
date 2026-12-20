"""Avisos de misión y nombres de la pantalla de carga (Witcher 1, 20 dic)."""
import unittest

from shorts_app.domain.chapters import Chapter, ChapterKind
from shorts_app.domain.notices import (MISSION_ICON, MissionEvent, apply_missions, loading_zones, mission_events,
                                       parse_notice)
from shorts_app.domain.zone_names import LOADING, MISSION, TITLE, ZONE, ZoneEvent, apply_place_names


def notices(*items):
    return [n for n in (parse_notice(s, t) for s, t in items) if n is not None]


class NoticeShapeTest(unittest.TestCase):
    def test_header_and_title(self):
        n = parse_notice(10, "Quest Updated: The Crown Witness")
        self.assertEqual((n.header, n.name), ("Quest Updated", "The Crown Witness"))
        # el lector pega palabras y el nombre puede llevar otros dos puntos
        self.assertEqual(parse_notice(1, "QuestUpdated:Vizima Confidential").name, "Vizima Confidential")
        self.assertEqual(parse_notice(1, "New Quest: Suspect: Ramsmeat").name, "Suspect: Ramsmeat")

    def test_sentences_are_not_notices(self):
        self.assertIsNone(parse_notice(1, "Raymond: I need to speak with you."))
        self.assertIsNone(parse_notice(1, "I should speak with Leuvaarden, who can"))
        self.assertIsNone(parse_notice(1, "Thug"))


class MissionTest(unittest.TestCase):
    def test_only_headers_whose_names_come_back_are_missions(self):
        found = notices(
            (100, "New Quest: The Crown Witness"), (102, "New Quest: The Crown Witness"),
            (130, "New entry in Journal: Characters - Thaler"),
            (400, "Quest Updated: The Crown Witness"),
            (900, "Quest Updated: Wanted"),
            (950, "New entry in Journal: Characters - Kalkstein"))
        events = mission_events(found)
        # «Wanted» cuenta: su cabecera es de misiones; el diario no (cada personaje sale una vez)
        self.assertEqual([(e.second, e.name) for e in events],
                         [(100, "The Crown Witness"), (400, "The Crown Witness"), (900, "Wanted")])

    def test_bad_readings_in_a_fight_join_the_right_mission(self):
        found = notices((100, "Quest Updated: Vizima Confidential"), (2201, "Quest Updated: ViziaCentil"),
                        (2203, "Quest Updated: Vizima Confidential"), (2204, "Quest Updated: ViziaConeal"),
                        (3626, "Quest Updated: Vizima Confidential"))
        events = mission_events(found)
        self.assertEqual({e.name for e in events}, {"Vizima Confidential"})
        self.assertEqual([e.second for e in events], [100, 2201, 3626])     # el de la pelea, una vez

    def test_saved_misreadings_are_tidied_too(self):
        from shorts_app.domain.notices import tidy_missions
        saved = [MissionEvent(100, "Vizima Confidential"), MissionEvent(2195, "Suspect: Ramsmeat"),
                 MissionEvent(2201, "ViziaCentil"), MissionEvent(2203, "Vizima Confidential"),
                 MissionEvent(2204, "ViziaConeal"), MissionEvent(3626, "Vizima Confidential")]
        self.assertEqual([(e.second, e.name) for e in tidy_missions(saved)],
                         [(100, "Vizima Confidential"), (2195, "Suspect: Ramsmeat"),
                          (2201, "Vizima Confidential"), (3626, "Vizima Confidential")])

    def test_missions_win_over_a_title_read_at_a_scene(self):
        chapters = [Chapter(0, "🗺️", "Explorando"), Chapter(400, "🎬", "Cinemática", ChapterKind.CINEMATIC),
                    Chapter(450, "🗺️", "Explorando")]
        events = [ZoneEvent(100, "Wanted", MISSION), ZoneEvent(401, "Cityguard", TITLE, opening=400),
                  ZoneEvent(700, "Suspect: Ramsmeat", MISSION), ZoneEvent(900, "Wanted", MISSION)]
        result, _ = apply_place_names(chapters, events, 1200)
        self.assertNotIn("Cityguard", [c.title for c in result])
        self.assertIn((700, "Suspect: Ramsmeat"), [(c.start, c.title) for c in result])

    def test_no_repeated_names_no_missions(self):
        # subtítulos «Nombre: frase corta» que no vuelven: nada
        self.assertEqual(mission_events(notices((10, "Shani: Geralt"), (500, "Zoltan: Witcher"))), [])

    def test_chapters_split_at_each_new_mission(self):
        chapters = [Chapter(0, "🗺️", "Explorando"), Chapter(600, "", "Jefe 1", ChapterKind.BOSS),
                    Chapter(700, "🗺️", "Explorando")]
        missions = [MissionEvent(100, "The Crown Witness"), MissionEvent(300, "The Crown Witness"),
                    MissionEvent(900, "Wanted")]
        result, used = apply_missions(chapters, missions, 1200)
        self.assertEqual([(c.start, c.title) for c in result],
                         [(0, "Explorando"), (100, "The Crown Witness"), (600, "Jefe 1"),
                          (700, "The Crown Witness"), (900, "Wanted")])
        self.assertEqual(result[1].icon, MISSION_ICON)
        self.assertEqual(used, ["The Crown Witness", "Wanted"])


class LoadingScreenTest(unittest.TestCase):
    def test_place_name_on_a_still_screen_without_hud(self):
        n = 40
        scene = [0.3] * n
        hud = [0.9] * n
        for s in range(10, 16):          # pantalla de carga: quieta y sin HUD
            scene[s], hud[s] = 0.0, 0.0
        for s in range(25, 31):          # menú: quieto pero con HUD
            scene[s] = 0.0
        readings = [(12, "Temple Quarter"), (14, "Thale, tsf"), (15, "#RNN"), (27, "Blacksmith"), (35, "Thug"), (13, "Loading, please wait.")]
        self.assertEqual([(e.second, e.name) for e in loading_zones(readings, scene, hud)], [(12, "Temple Quarter")])

    def test_loading_names_replace_floating_labels(self):
        chapters = [Chapter(0, "🗺️", "Explorando")]
        events = [ZoneEvent(100, "Thug"), ZoneEvent(400, "Parcel Trunk"), ZoneEvent(200, "Dike", LOADING),
                  ZoneEvent(800, "Hairy Bear Inn", LOADING)]
        result, used = apply_place_names(chapters, events, 1200)
        self.assertEqual([(c.start, c.title) for c in result], [(0, "Explorando"), (200, "Dike"), (800, "Hairy Bear Inn")])

    def test_missions_come_through_place_names(self):
        chapters = [Chapter(0, "🗺️", "Explorando")]
        events = [ZoneEvent(50, "Dike", LOADING), ZoneEvent(300, "Wanted", MISSION)]
        result, used = apply_place_names(chapters, events, 1200)
        self.assertEqual([(c.start, c.title) for c in result], [(0, "Explorando"), (50, "Dike"), (300, "Wanted")])


if __name__ == "__main__":
    unittest.main()
