"""Tests de las reglas genéricas de detección (barra de jefe, combates, cinemáticas).

Usan fotogramas sintéticos: ninguna regla depende de un juego concreto.
"""
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

from shorts.analysis import VideoSignals
from shorts.analysis.frame_analyzers import (BossBarAnalyzer, BrightnessAnalyzer, FixedEdgesAnalyzer,
                                             LetterboxAnalyzer)
from shorts.analysis.shot_cuts import ShotCutSignal, cuts_per_second, parse_scdet_metadata
from shorts.analysis.signals import SIGNALS_VERSION
from shorts.config import DetectionSettings, ScoringSettings
from shorts.detection import EventDetector, Interval, merge_same_bar, split_by_flag
from shorts.planning import BossClipBuilder, ClipKind, ClipPlanner
from shorts.planning.dead_time import DeadTime
from shorts.planning.models import Clip

W, H = 640, 360
BG = 90


def blank() -> np.ndarray:
    return np.full((H, W), BG, np.uint8)


def with_bar(frame: np.ndarray, y: int, height: int = 5, x0: int = 200, x1: int = 440,
             value: int = 210) -> np.ndarray:
    frame[y:y + height, x0:x1] = value
    return frame


def bars_in(frame: np.ndarray) -> set:
    return BossBarAnalyzer()._find_bars(frame)


class BossBarShapeTest(unittest.TestCase):
    """Reglas por fotograma: barra fina, ancho máximo y franjas."""

    def test_thin_centered_bar_is_found(self):
        self.assertTrue(bars_in(with_bar(blank(), 22)))

    def test_bottom_bar_is_found(self):
        self.assertTrue(bars_in(with_bar(blank(), 300)))

    def test_thick_box_is_not_a_bar(self):
        # caja de tutorial / botón: 20 px de alto, sin borde opuesto cercano
        self.assertFalse(bars_in(with_bar(blank(), 20, height=20, value=30)))

    def test_single_edge_without_pair_is_not_a_bar(self):
        frame = blank()
        frame[300:, 200:440] = 220  # bloque claro hasta el borde: un único escalón
        self.assertFalse(bars_in(frame))

    def test_too_wide_row_is_not_a_bar(self):
        # fila de menú que cruza el 75 % de la pantalla
        self.assertFalse(bars_in(with_bar(blank(), 22, x0=80, x1=560)))

    def test_bar_outside_bands_is_ignored(self):
        self.assertFalse(bars_in(with_bar(blank(), 52)))    # 14 % desde arriba: zona de avisos
        self.assertFalse(bars_in(with_bar(blank(), 352, height=4)))  # línea pegada al borde inferior


class BossBarTimeTest(unittest.TestCase):
    """Reglas temporales: persistencia y HUD repartido por todo el vídeo."""

    def test_flickering_edges_are_not_persistent(self):
        analyzer = BossBarAnalyzer()
        rng = np.random.default_rng(1)
        for i in range(120):  # 60 s a 2 fps; la "barra" sale en ~25 % de los fotogramas
            frame = blank()
            if rng.random() < 0.25:
                with_bar(frame, 22)
            analyzer.feed(frame, i / 2)
        self.assertEqual(sum(analyzer.per_second(60)), 0)

    def test_persistent_bar_keeps_first_and_last_second(self):
        analyzer = BossBarAnalyzer()
        for i in range(200):  # 100 s a 2 fps; barra del segundo 40 al 70
            frame = with_bar(blank(), 22) if 80 <= i < 140 else blank()
            analyzer.feed(frame, i / 2)
        signal = analyzer.per_second(100)
        self.assertEqual(signal[40:70], [1.0] * 30)
        self.assertEqual(sum(signal[:40]) + sum(signal[70:]), 0)
        rows = analyzer.rows_per_second(100)
        self.assertEqual(rows[39], -1)
        self.assertEqual(len(set(rows[40:70])), 1)

    def test_brief_sightings_are_kept_apart_from_the_persistent_signal(self):
        analyzer = BossBarAnalyzer()
        for i in range(200):  # barra persistente 40-70 s y una aparición suelta a los 90 s
            frame = with_bar(blank(), 22) if 80 <= i < 140 or i == 180 else blank()
            analyzer.feed(frame, i / 2)
        self.assertEqual(analyzer.per_second(100)[90], 0.0)        # no cuenta como combate…
        seen = analyzer.seen_rows_per_second(100)
        self.assertEqual(seen[90], analyzer.rows_per_second(100)[50])  # …pero se ve, en su fila
        self.assertEqual(seen[85], -1)

    def test_brightness(self):
        analyzer = BrightnessAnalyzer()
        analyzer.feed(np.zeros((H, W), np.uint8), 0)
        analyzer.feed(np.full((H, W), 255, np.uint8), 1)
        self.assertEqual(analyzer.per_second(2), [0.0, 1.0])

    def test_long_boss_fight_is_not_mistaken_for_hud(self):
        # Vídeo de 50 min: la vida del jugador está siempre; el jefe, 24 min seguidos
        # (casi la mitad del vídeo: con un umbral global del 45 % se habría perdido).
        analyzer = BossBarAnalyzer()
        n = 3000
        boss = range(1200, 2640)
        for t in range(0, n, 5):
            frame = with_bar(blank(), 320, x0=240, x1=400, height=4)  # HUD del jugador
            if t in boss:
                with_bar(frame, 22)
            analyzer.feed(frame, t)
        signal = analyzer.per_second(n)
        self.assertEqual(sum(signal[t] for t in range(0, 1200, 5)), 0)    # el HUD no cuenta
        self.assertEqual(sum(signal[t] for t in boss[::5]), len(boss[::5]))  # el jefe sí


class BossFightTest(unittest.TestCase):
    """Un solo clip por combate: unir tramos de la misma barra."""

    def test_merge_same_row_with_short_gap(self):
        pieces = [Interval(0, 30), Interval(70, 100), Interval(300, 330)]
        groups = merge_same_bar(pieces, [2, 2, 2], 90)
        self.assertEqual([[(p.start, p.end) for p in g] for g in groups],
                         [[(0, 30), (70, 100)], [(300, 330)]])

    def test_different_row_is_another_fight(self):
        groups = merge_same_bar([Interval(0, 30), Interval(40, 70)], [2, 26], 90)
        self.assertEqual(len(groups), 2)

    def test_neighbour_row_counts_as_same_bar(self):
        self.assertEqual(len(merge_same_bar([Interval(0, 30), Interval(40, 70)], [2, 3], 90)), 1)

    def test_boss_fights_merge_and_min_duration(self):
        n = 400
        bar = [0.0] * n
        row = [-1] * n
        for s in list(range(50, 80)) + list(range(120, 150)) + list(range(300, 312)):
            bar[s], row[s] = 1.0, 2
        signals = VideoSignals(n, [-30.0] * n, [0.3] * n, [0.0] * n, bar, row)
        fights = EventDetector(DetectionSettings()).boss_fights(signals)
        # 50-80 y 120-150 son el mismo combate (40 s de hueco); 300-312 es demasiado corto
        # (y está a 150 s: otro combate)
        self.assertEqual([(f.start, f.end) for f in fights], [(50, 150)])

    def test_bar_on_a_still_screen_is_not_a_fight(self):
        # Witcher 1: el borde del mapa (imagen quieta) pasaba por barra de jefe 40 s
        n = 200
        bar, row = [0.0] * n, [-1] * n
        for s in range(50, 90):
            bar[s], row[s] = 1.0, 2
        scene = [0.3] * n
        moving = VideoSignals(n, [-30.0] * n, scene, [0.0] * n, bar, row)
        self.assertEqual(len(EventDetector(DetectionSettings()).boss_fights(moving)), 1)
        still = VideoSignals(n, [-30.0] * n, [0.3] * 50 + [0.005] * 40 + [0.3] * 110, [0.0] * n, bar, row)
        self.assertEqual(EventDetector(DetectionSettings()).boss_fights(still), [])

    def test_fight_extends_while_the_bar_is_still_seen(self):
        n = 600
        bar = [1.0 if 50 <= s < 100 else 0.0 for s in range(n)]
        row = [2 if b else -1 for b in bar]
        seen = list(row)
        for s in (200, 201, 202):   # tras un menú largo, la barra vuelve a verse (de pasada)
            seen[s] = 3              # fila vecina: la misma barra
        seen[400] = 2                # demasiado lejos (> boss_seen_gap): no es este combate
        signals = VideoSignals(n, [-30.0] * n, [0.5] * n, [0.0] * n, bar, row, seen)
        fights = EventDetector(DetectionSettings()).boss_fights(signals)
        self.assertEqual([(f.start, f.end, f.row) for f in fights], [(50, 203, 2)])

    def test_fight_extension_stops_at_a_cinematic(self):
        n = 400
        bar = [1.0 if 50 <= s < 100 else 0.0 for s in range(n)]
        row = [2 if b else -1 for b in bar]
        seen = list(row)
        seen[200] = 2
        letterbox = [1.0 if 150 <= s < 170 else 0.0 for s in range(n)]
        signals = VideoSignals(n, [-30.0] * n, [0.5] * n, letterbox, bar, row, seen)
        self.assertEqual([(f.start, f.end) for f in EventDetector(DetectionSettings()).boss_fights(signals)],
                         [(50, 100)])

    @staticmethod
    def fight_signals(scene=None, letterbox=None, loud=None):
        n = 400
        bar = [1.0 if 50 <= s < 80 or 120 <= s < 150 else 0.0 for s in range(n)]
        row = [2 if b else -1 for b in bar]
        return VideoSignals(n, loud or [-30.0] * n, scene or [0.5] * n, letterbox or [0.0] * n, bar, row)

    def boss_clips(self, signals, kinds=("jefe",), actions=0):
        planner = ClipPlanner(DetectionSettings(), ScoringSettings(clip_duration=30, action_clips=actions,
                                                                   skip_start=0, skip_end=0),
                              frozenset(kinds))
        return planner.plan(signals)

    def test_planner_takes_the_end_of_the_whole_fight_plus_finisher(self):
        clips = self.boss_clips(self.fight_signals())
        # un solo clip; termina 12 s después de la barra (remate) porque la imagen sigue moviéndose
        self.assertEqual([(c.start, c.end) for c in clips], [(132, 162)])

    def test_finisher_stops_at_static_screen(self):
        scene = [0.5] * 400
        for s in range(153, 400):
            scene[s] = 0.01  # aviso de recompensa / menú: imagen quieta
        clips = self.boss_clips(self.fight_signals(scene=scene))
        # termina 1 s antes de la imagen quieta: ese segundo es la animación de entrada del aviso
        self.assertEqual([(c.start, c.end) for c in clips], [(122, 152)])

    def test_finisher_stops_at_cinematic(self):
        letterbox = [1.0 if 155 <= s < 175 else 0.0 for s in range(400)]
        clips = self.boss_clips(self.fight_signals(letterbox=letterbox), kinds=("jefe", "cine"))
        boss = [c for c in clips if c.kind is ClipKind.BOSS]
        cine = [c for c in clips if c.kind is ClipKind.CINEMATIC]
        self.assertEqual([(c.start, c.end) for c in boss], [(125, 155)])
        self.assertEqual([(c.start, c.end) for c in cine], [(155, 175)])  # la cinemática no se pierde

    def test_action_does_not_repeat_a_boss_fight(self):
        loud = [-10.0 if 50 <= s < 150 else -40.0 for s in range(400)]  # lo más ruidoso es el combate
        clips = self.boss_clips(self.fight_signals(loud=loud), kinds=("jefe", "accion"), actions=1)
        action = [c for c in clips if c.kind is ClipKind.ACTION]
        self.assertEqual(len(action), 1)
        self.assertFalse(action[0].overlaps(Clip(ClipKind.BOSS, 50, 150)))


class ClipChoiceTest(unittest.TestCase):
    """Qué trozo del combate y de la cinemática se convierte en Short."""

    def planner(self, kinds):
        return ClipPlanner(DetectionSettings(), ScoringSettings(clip_duration=30, action_clips=0),
                           frozenset(kinds))

    def test_boss_clip_jumps_over_pause_menus_and_ends_at_the_real_finisher(self):
        # Combate, luego menús de pausa (imagen quieta, la barra asoma a ratos), el combate
        # se reanuda 10 s, el jefe muere y llega un fogonazo blanco.
        n = 400
        bar = [0.0] * n
        scene = [0.5] * n
        for s in list(range(50, 150)) + list(range(230, 240)):
            bar[s] = 1.0
        for s in range(150, 230):
            scene[s] = 0.01
        for s in range(160, 230, 16):
            for k in range(2):
                bar[s + k] = 1.0
        brightness = [0.4] * n
        brightness[246] = 1.0
        row = [2 if b else -1 for b in bar]
        signals = VideoSignals(n, [-30.0] * n, scene, [0.0] * n, bar, row, row, brightness)
        clips = self.planner({"jefe"}).plan(signals)
        self.assertEqual(len(clips), 1)
        # Termina en el remate real (240 + 6 s hasta el fogonazo) y salta los menús
        # (al trozo anterior se le quitan los 3 s en que se abre el menú).
        self.assertEqual(clips[0].segments, ((133, 147), (230, 246)))
        self.assertEqual(clips[0].duration, 30)

    @staticmethod
    def finisher_signals(n=300, brightness=None, seen=None, scene=None):
        bar = [1.0 if 50 <= s < 150 else 0.0 for s in range(n)]
        row = [2 if b else -1 for b in bar]
        return VideoSignals(n, [-30.0] * n, scene or [0.5] * n, [0.0] * n, bar, row,
                            seen or row, brightness or [0.4] * n)

    def test_finisher_stops_before_a_fade_to_black(self):
        brightness = [0.4] * 300
        brightness[152] = brightness[153] = 0.01  # 2 s de negro puro: fundido, se corta antes
        clip = self.planner({"jefe"}).plan(self.finisher_signals(brightness=brightness))[0]
        self.assertEqual((clip.start, clip.end), (122, 152))

    def test_single_black_second_is_a_camera_cut_not_the_end(self):
        brightness = [0.4] * 300
        brightness[152] = 0.01  # corte de cámara del remate: el golpe de gracia sigue
        clip = self.planner({"jefe"}).plan(self.finisher_signals(brightness=brightness))[0]
        self.assertEqual((clip.start, clip.end), (132, 162))

    def test_finisher_ends_right_after_the_death_darkening(self):
        brightness = [0.4] * 300
        brightness[156] = brightness[157] = 0.12  # la escena se oscurece al morir el jefe
        brightness[151] = 0.10                    # demasiado pronto: aún es combate
        clip = self.planner({"jefe"}).plan(self.finisher_signals(brightness=brightness))[0]
        self.assertEqual((clip.start, clip.end), (128, 158))  # el oscurecimiento entra

    def test_motion_between_brief_sightings_is_still_the_fight(self):
        # Tras el combate seguro, la barra asoma 2 s, desaparece 3 s (ataque especial,
        # imagen en movimiento) y vuelve 2 s: es el final del combate, no se descarta.
        n = 300
        seen = [2 if 50 <= s < 150 or s in (160, 161, 165, 166) else -1 for s in range(n)]
        builder = BossClipBuilder(DetectionSettings(), 30)
        runs = builder.fight_runs(Interval(50, 167, 2), [50 <= s < 150 for s in range(n)],
                                  self.finisher_signals(seen=seen))
        self.assertEqual(runs, [(50, 150), (160, 167)])

    def test_static_menu_splits_brief_sightings(self):
        n = 300
        seen = [2 if 50 <= s < 150 or s in (160, 161, 165, 166) else -1 for s in range(n)]
        scene = [0.5] * n
        scene[163] = 0.01  # menú de pausa entre los dos avistamientos
        builder = BossClipBuilder(DetectionSettings(), 30)
        runs = builder.fight_runs(Interval(50, 167, 2), [50 <= s < 150 for s in range(n)],
                                  self.finisher_signals(seen=seen, scene=scene))
        self.assertEqual(runs, [(50, 150)])  # los dos trozos de 2 s son demasiado cortos

    def test_short_fragments_are_not_used_to_fill_the_clip(self):
        # Combate largo, menú, 4 s de barra (un menú abriéndose) y el final de 7 s.
        n = 400
        bar = [1.0 if 50 <= s < 150 or 200 <= s < 204 or 300 <= s < 307 else 0.0 for s in range(n)]
        scene = [0.01 if 150 <= s < 200 or 204 <= s < 300 else 0.5 for s in range(n)]
        row = [2 if b else -1 for b in bar]
        signals = VideoSignals(n, [-30.0] * n, scene, [0.0] * n, bar, row, row, [0.4] * n)
        builder = BossClipBuilder(DetectionSettings(), 30)
        clip = builder.build(Interval(50, 307, 2), [b >= 0.5 for b in bar], signals)
        # el trozo de 4 s no entra, y al combate largo se le quitan los 3 s del menú abriéndose
        self.assertEqual(clip.segments, ((136, 147), (300, 319)))

    def test_no_tiny_fragment_to_reach_thirty_seconds(self):
        # Final de 20 s + remate de 6 s: quedan 4 s, menos que un trozo de relleno útil.
        n = 400
        bar = [1.0 if 50 <= s < 150 or 300 <= s < 320 else 0.0 for s in range(n)]
        scene = [0.01 if 150 <= s < 300 else 0.5 for s in range(n)]
        brightness = [0.4] * n
        brightness[326] = 1.0  # fogonazo
        row = [2 if b else -1 for b in bar]
        signals = VideoSignals(n, [-30.0] * n, scene, [0.0] * n, bar, row, row, brightness)
        clip = BossClipBuilder(DetectionSettings(), 30).build(
            Interval(50, 320, 2), [b >= 0.5 for b in bar], signals)
        self.assertEqual(clip.segments, ((300, 326),))  # 26 s, sin un fragmento de 4 s

    def test_cinematic_without_white_fade_at_the_end(self):
        n = 100
        letterbox = [1.0 if 10 <= s < 40 else 0.0 for s in range(n)]
        scene = [0.0 if 37 <= s < 40 else 0.4 for s in range(n)]  # fundido a blanco quieto
        signals = VideoSignals(n, [-30.0] * n, scene, letterbox, [0.0] * n, [-1] * n)
        clips = self.planner({"cine"}).plan(signals)
        self.assertEqual([(c.start, c.end) for c in clips], [(10, 36)])  # sin el fundido

    def test_cinematic_too_short_after_trimming_is_skipped(self):
        n = 100
        letterbox = [1.0 if 10 <= s < 26 else 0.0 for s in range(n)]  # 16 s...
        scene = [0.0 if 23 <= s < 26 else 0.4 for s in range(n)]     # ...con 3 s de menú al final
        signals = VideoSignals(n, [-30.0] * n, scene, letterbox, [0.0] * n, [-1] * n)
        self.assertEqual(self.planner({"cine"}).plan(signals), [])

    def test_dead_seconds_at_the_edges_are_trimmed(self):
        dead = [False] * 100
        dead[11] = dead[38] = True  # negro al principio, aviso al final
        clip = DeadTime(DetectionSettings()).trim_edges(Clip(ClipKind.ACTION, 10, 40), dead)
        self.assertEqual((clip.start, clip.end), (13, 37))  # y sin los segundos de transición

    def test_dead_seconds_in_the_middle_stay(self):
        dead = [False] * 100
        dead[25] = True  # corte a negro en mitad del clip: no se toca
        clip = Clip(ClipKind.ACTION, 10, 40)
        self.assertEqual(DeadTime(DetectionSettings()).trim_edges(clip, dead), clip)

    def test_static_and_black_seconds_are_dead(self):
        signals = VideoSignals(4, [-30.0] * 4, [0.5, 0.01, 0.5, 0.5], [0.0] * 4, brightness=[0.4, 0.4, 0.02, 0.4])
        self.assertEqual(DeadTime(DetectionSettings()).seconds(signals), [False, True, True, False])

    def test_a_fade_to_black_is_an_edge_but_not_dead(self):
        """NTE 1, 1:18:41: el Short empezaba con 1,3 s de negro; la media del segundo no llega a negro."""
        signals = VideoSignals(5, [-30.0] * 5, [0.5] * 5, [0.0] * 5, brightness=[0.3, 0.03, 0.1, 0.3, 0.3],
                               blacks=[[1.2, 2.6], [3.9, 4.1]])
        dead_time = DeadTime(DetectionSettings())
        self.assertEqual(dead_time.seconds(signals), [False] * 5)
        self.assertEqual(dead_time.edge_seconds(signals), [False, True, True, False, False])   # 0,2 s no cuentan

    def test_dark_but_moving_is_not_dead(self):
        # Witcher 1 de noche: una pelea a brillo 0,05 cambia 0,04-0,15; el negro de carga es 0,001
        signals = VideoSignals(4, [-30.0] * 4, [0.04, 0.12, 0.003, 0.01], [0.0] * 4,
                               brightness=[0.05, 0.05, 0.001, 0.15])
        self.assertEqual(DeadTime(DetectionSettings()).seconds(signals), [False, False, True, True])

    def test_dark_fight_is_action_not_calm(self):
        # la misma pelea medida tal cual parecía «parada» (< 0,2) y no salía como acción
        from shorts.planning.dead_time import lit_change
        lit = lit_change([0.1, 0.1, 0.1], [0.05, 0.2, 0.5], 0.2)
        self.assertGreaterEqual(lit[0], 0.2)
        self.assertEqual(lit[1:], [0.1, 0.1])

    def test_short_cinematic_is_skipped(self):
        n = 100
        letterbox = [1.0 if 10 <= s < 22 else 0.0 for s in range(n)]  # 12 s: no compensa
        signals = VideoSignals(n, [-30.0] * n, [0.1] * n, letterbox, [0.0] * n, [-1] * n)
        self.assertEqual(self.planner({"cine"}).plan(signals), [])

    def test_long_cinematic_is_split_at_shot_changes(self):
        n = 300
        letterbox = [1.0 if 20 <= s < 170 else 0.0 for s in range(n)]  # 150 s de cinemática
        scene = [0.1] * n
        scene[72] = scene[123] = 1.0  # cambios de plano cerca de los cortes ideales (70 y 120)
        signals = VideoSignals(n, [-30.0] * n, scene, letterbox, [0.0] * n, [-1] * n)
        clips = self.planner({"cine"}).plan(signals)
        self.assertEqual([(c.start, c.end) for c in clips], [(20, 72), (72, 123), (123, 170)])

    def test_short_cinematic_stays_whole(self):
        n = 100
        letterbox = [1.0 if 10 <= s < 40 else 0.0 for s in range(n)]
        signals = VideoSignals(n, [-30.0] * n, [0.1] * n, letterbox, [0.0] * n, [-1] * n)
        self.assertEqual([(c.start, c.end) for c in self.planner({"cine"}).plan(signals)], [(10, 40)])


class LetterboxTest(unittest.TestCase):
    def cinematic(self) -> np.ndarray:
        frame = np.full((H, W), 120, np.uint8)
        frame[:40] = 0
        frame[-40:] = 0
        frame[-30:-25, 200:440] = 255  # subtítulo dentro de la banda
        frame[-12:-8, 5:60] = 200      # marca de agua
        return frame

    def measure(self, frame: np.ndarray) -> float:
        return LetterboxAnalyzer()._measure(frame)

    def test_real_letterbox(self):
        self.assertEqual(self.measure(self.cinematic()), 1.0)

    def test_letterbox_with_dark_scene_at_one_edge(self):
        frame = self.cinematic()
        frame[40:60] = 26  # escena oscura junto a la banda superior: basta el borde inferior
        self.assertEqual(self.measure(frame), 1.0)

    def test_dimmed_modal_background_is_not_letterbox(self):
        # Menú con el fondo oscurecido: negro arriba y abajo, pero se funde poco a poco.
        frame = np.zeros((H, W), np.uint8)
        ramp = np.clip(np.linspace(-60, 200, H // 2), 0, 200).astype(np.uint8)
        frame[:H // 2] = ramp[:, None]
        frame[H // 2:] = ramp[::-1][:, None]
        frame[150:210, 100:540] = 200  # ventana del menú en el centro
        self.assertEqual(self.measure(frame), 0.0)


def moving_scene(i: int, rng: np.random.Generator) -> np.ndarray:
    """Imagen que cambia en cada fotograma: rectángulos en sitios distintos."""
    frame = np.full((360, 640), 60, np.uint8)
    for _ in range(6):
        y, x = int(rng.integers(20, 300)), int(rng.integers(20, 560))
        frame[y:y + 40, x:x + 60] = 200
    return frame


def with_hud(frame: np.ndarray) -> np.ndarray:
    frame = frame.copy()
    frame[20:80, 20:80] = 230        # minimapa
    frame[300:340, 500:620] = 230    # iconos de habilidades
    frame[330:336, 240:400] = 230    # vida del jugador
    return frame


def with_watermark(frame: np.ndarray) -> np.ndarray:
    frame = frame.copy()
    frame[345:355, 5:90] = 255  # UID / marca de agua: en TODO el vídeo
    return frame


class FixedEdgesTest(unittest.TestCase):
    """Bordes fijos en pantalla: HUD (juego), todo fijo (menú) o casi nada (cinemática)."""

    @classmethod
    def setUpClass(cls):
        # Un "vídeo": 40 s jugando (HUD), 20 s de cinemática (sin HUD) y 15 s de menú quieto.
        # La marca de agua está en todo el vídeo.
        rng = np.random.default_rng(1)
        menu = with_hud(np.full((360, 640), 40, np.uint8))
        menu[150:200, 200:440] = 200
        analyzer = FixedEdgesAnalyzer()
        for i in range(75 * 2):
            second = i // 2
            if second < 40:
                frame = with_hud(moving_scene(i, rng))
            elif second < 60:
                frame = moving_scene(i, rng)
            else:
                frame = menu
            analyzer.feed(with_watermark(frame), i / 2)
        cls.values = analyzer.per_second(75)

    def mean(self, start, end):
        return sum(self.values[start:end]) / (end - start)

    def test_gameplay_hud_stays_fixed(self):
        self.assertGreater(self.mean(3, 40), 0.3)

    def test_cinematic_has_almost_no_fixed_edges(self):
        self.assertLess(self.mean(43, 60), 0.25)

    def test_menu_is_almost_all_fixed(self):
        self.assertGreater(self.mean(63, 75), 0.9)

    def test_watermark_on_the_whole_video_is_ignored(self):
        # Una marca de agua grande, siempre: sin ignorarla, la cinemática parecería tener HUD.
        rng = np.random.default_rng(2)
        analyzer = FixedEdgesAnalyzer()
        for i in range(80):
            frame = moving_scene(i, rng)
            frame[100:260, 100:540] = 255
            analyzer.feed(frame, i / 2)
        values = analyzer.per_second(40)[3:]
        self.assertLess(sum(values) / len(values), 0.25)


def with_dialogue_buttons(frame: np.ndarray) -> np.ndarray:
    """Fila de botones de un diálogo (auto, registro, saltar…) arriba a la derecha."""
    frame = frame.copy()
    for x in range(470, 630, 32):
        frame[10:30, x:x + 20] = 230
    return frame


class CornerUiTest(unittest.TestCase):
    """Botones fijos en una esquina: conversación dentro del juego, no cinemática."""

    def values(self, buttons_from, buttons_to, seconds=40):
        rng = np.random.default_rng(3)
        analyzer = FixedEdgesAnalyzer()
        for i in range(seconds * 2):
            frame = moving_scene(i, rng)
            if buttons_from <= i // 2 < buttons_to:
                frame = with_dialogue_buttons(frame)
            analyzer.feed(frame, i / 2)
        return analyzer.corner_ui_per_second(seconds)

    def test_dialogue_buttons_light_up_a_corner(self):
        values = self.values(10, 30)
        dialogue = sum(values[13:30]) / 17
        cinematic = (sum(values[2:10]) + sum(values[32:40])) / 16
        self.assertGreater(dialogue, DetectionSettings().dialogue_ui_min)
        self.assertLess(cinematic, DetectionSettings().dialogue_ui_min)

    def test_no_frames_gives_zeros(self):
        self.assertEqual(FixedEdgesAnalyzer().corner_ui_per_second(3), [0.0, 0.0, 0.0])


def dark_still_shot(i: int) -> np.ndarray:
    """Cinemática de GTA 3: fondo casi negro, dos personajes quietos y un subtítulo."""
    frame = np.full((360, 640), 12, np.uint8)
    frame[120:300, 100:220] = 70
    frame[110:300, 420:540] = 60
    frame[330:340, 200:440] = 220
    return frame


class HudPresenceTest(unittest.TestCase):
    """`hud`: qué parte del HUD del vídeo se ve. Sin bandas ni cortes, la cinemática se
    nota porque el HUD desaparece."""

    def values(self, scene_from, scene_to, seconds=80):
        rng = np.random.default_rng(5)
        analyzer = FixedEdgesAnalyzer()
        for i in range(seconds * 2):
            inside = scene_from <= i // 2 < scene_to
            analyzer.feed(dark_still_shot(i) if inside else with_hud(moving_scene(i, rng)), i / 2)
        return analyzer.hud_per_second(seconds)

    def test_hud_disappears_in_a_dark_still_cinematic(self):
        values = self.values(30, 45)          # la cinemática: una parte pequeña del vídeo
        playing = (sum(values[2:30]) + sum(values[47:80])) / 61
        scene = sum(values[32:45]) / 13
        self.assertGreater(playing, 0.8)
        self.assertLess(scene, 0.3)

    def test_a_video_without_hud_gives_zeros(self):
        rng = np.random.default_rng(5)
        analyzer = FixedEdgesAnalyzer()
        for i in range(80):
            analyzer.feed(moving_scene(i, rng), i / 2)
        self.assertEqual(set(analyzer.hud_per_second(40)), {0.0})


class SplitByFlagTest(unittest.TestCase):
    def split(self, flags, start=0, end=None, min_part=15):
        end = len(flags) if end is None else end
        return [(f, (i.start, i.end)) for f, i in split_by_flag(Interval(start, end), flags, min_part)]

    def test_single_kind(self):
        self.assertEqual(self.split([False] * 40), [(False, (0, 40))])

    def test_cinematic_then_dialogue(self):
        flags = [False] * 30 + [True] * 50
        self.assertEqual(self.split(flags), [(False, (0, 30)), (True, (30, 80))])

    def test_short_parts_join_the_longer_neighbour(self):
        # Un hueco de 5 s sin botones dentro de una conversación no la parte en dos.
        flags = [True] * 30 + [False] * 5 + [True] * 30
        self.assertEqual(self.split(flags), [(True, (0, 65))])
        # Una cola corta de conversación se queda con la cinemática.
        flags = [False] * 40 + [True] * 8
        self.assertEqual(self.split(flags), [(False, (0, 48))])

    def test_flags_shorter_than_the_interval(self):
        self.assertEqual(self.split([True] * 5, 0, 30), [(False, (0, 30))])


class HudGoneCinematicTest(unittest.TestCase):
    """GTA 3: cinemáticas sin bandas, oscuras y de planos quietos (sin cortes detectables y con
    muchos bordes fijos). Lo que las delata es que el HUD desaparece."""

    def cinematics(self, hud_in_scene=0.05, scene_in_scene=0.08, hud_elsewhere=0.9, black_edges=0,
                   corner_in_scene=0.05):
        n = 300
        inside = lambda s: 100 <= s < 140
        hud = [hud_in_scene if inside(s) else hud_elsewhere for s in range(n)]
        scene = [scene_in_scene if inside(s) else 0.4 for s in range(n)]
        brightness = [0.0 if 100 <= s < 100 + black_edges else 0.08 if inside(s) else 0.3 for s in range(n)]
        signals = VideoSignals(n, [-30.0] * n, scene, [0.0] * n, [0.0] * n, brightness=brightness,
                               fixed_edges=[0.6 if inside(s) else 0.45 for s in range(n)],
                               cuts=[0.0] * n, corner_ui=[corner_in_scene if inside(s) else 0.29 for s in range(n)],
                               hud=hud)
        return [(i.start, i.end) for i in EventDetector(DetectionSettings()).cinematics(signals)]

    def test_hud_gone_is_a_cinematic(self):
        [(start, end)] = self.cinematics()
        self.assertLessEqual(abs(start - 100), 3)
        self.assertLessEqual(abs(end - 140), 3)

    def test_black_at_the_start_is_not_part_of_it(self):
        [(start, _)] = self.cinematics(black_edges=6)
        self.assertGreaterEqual(start, 105)

    def test_a_still_menu_is_not(self):
        self.assertEqual(self.cinematics(scene_in_scene=0.01), [])

    def test_photo_mode_with_a_button_bar_is_not(self):
        self.assertEqual(self.cinematics(corner_in_scene=0.13), [])

    def test_a_video_without_a_clear_hud_is_left_alone(self):
        self.assertEqual(self.cinematics(hud_in_scene=0.0, hud_elsewhere=0.2), [])


class DialogueSecondsTest(unittest.TestCase):
    def test_letterbox_is_never_dialogue(self):
        n = 40
        corner = [0.15] * n
        letterbox = [1.0 if s >= 20 else 0.0 for s in range(n)]
        signals = VideoSignals(n, [-30.0] * n, [0.5] * n, letterbox, corner_ui=corner)
        flags = EventDetector(DetectionSettings()).dialogue_seconds(signals)
        self.assertTrue(all(flags[:15]))
        self.assertFalse(any(flags[20:]))

    def test_old_cache_has_no_dialogue(self):
        signals = VideoSignals(10, [-30.0] * 10)
        self.assertEqual(EventDetector(DetectionSettings()).dialogue_seconds(signals), [False] * 10)


def edited(n, start=0, end=None, every=3):
    """Cortes de plano cada `every` s entre `start` y `end` (una cinemática montada)."""
    end = n if end is None else end
    return [1.0 if start <= s < end and (s - start) % every == 0 else 0.0 for s in range(n)]


class HudlessCinematicTest(unittest.TestCase):
    def signals(self, fixed, scene=None, bar=None, letterbox=None, cuts=None):
        """Por defecto, cortes cada 3 s donde no hay HUD (cinemática) y ninguno donde lo hay."""
        n = len(fixed)
        if cuts is None:
            cuts = [c if fixed[s] < 0.25 else 0.0 for s, c in enumerate(edited(n))]
        return VideoSignals(n, [-30.0] * n, scene or [0.5] * n, letterbox or [0.0] * n,
                            bar or [0.0] * n, [-1] * n, [-1] * n, [0.4] * n, fixed, cuts)

    def found(self, signals):
        return [(c.start, c.end) for c in EventDetector(DetectionSettings()).cinematics(signals)]

    def test_cinematic_without_black_bars_is_found(self):
        fixed = [0.45] * 100
        for s in range(30, 60):
            fixed[s] = 0.08  # sin HUD
        fixed[44] = 0.5      # un plano con algo fijo: la mediana lo ignora
        self.assertEqual(self.found(self.signals(fixed)), [(30, 60)])

    def test_menu_and_gameplay_are_not_cinematics(self):
        fixed = [0.45] * 50 + [0.9] * 50  # juego con HUD y luego un menú
        self.assertEqual(self.found(self.signals(fixed)), [])

    def test_still_hudless_screen_is_not_a_cinematic(self):
        fixed = [0.05] * 100  # sin bordes fijos, pero la imagen no cambia (pantalla en negro)
        self.assertEqual(self.found(self.signals(fixed, scene=[0.02] * 100)), [])

    def test_boss_fight_without_hud_edges_is_not_a_cinematic(self):
        fixed = [0.1] * 100
        bar = [1.0] * 100  # la barra del jefe está a la vista: es el combate
        self.assertEqual(self.found(self.signals(fixed, bar=bar)), [])

    def test_hudless_gameplay_without_cuts_is_not_a_cinematic(self):
        # Explorar o conducir con el HUD escondido: un solo plano continuo, algún salto suelto.
        cuts = [0.0] * 200
        for s in (40, 47, 120):
            cuts[s] = 1.0
        self.assertEqual(self.found(self.signals([0.1] * 200, cuts=cuts)), [])

    def test_gameplay_after_a_hudless_cinematic_is_left_out(self):
        # Cinemática montada (30-60) y después juego sin HUD ni cortes: acaba en el último corte,
        # que es la vuelta al juego.
        n = 150
        fixed = [0.45] * 30 + [0.1] * (n - 30)
        found = self.found(self.signals(fixed, cuts=edited(n, 30, 60)))
        self.assertEqual(found, [(30, 58)])

    def test_hudless_driving_before_a_cinematic_is_left_out(self):
        # Se conduce sin HUD (40-70, sin cortes) y la cinemática empieza en 70 sin transición
        # en el borde del tramo: empieza `cinematic_lead` s antes del primer corte.
        n = 150
        fixed = [0.45] * 40 + [0.1] * 60 + [0.45] * 50
        cuts = edited(n, 70, 100)
        found = self.found(self.signals(fixed, cuts=cuts))
        self.assertEqual(found, [(70 - DetectionSettings().cinematic_lead, 100)])

    def test_cinematic_keeps_its_first_shot_when_the_hud_vanishes_with_a_cut(self):
        # Primer plano largo (40-51) pero el HUD se fue con un corte: la cinemática empieza en 40.
        n = 150
        fixed = [0.45] * 40 + [0.1] * 60 + [0.45] * 50
        cuts = edited(n, 51, 100)
        cuts[40] = 1.0
        self.assertEqual(self.found(self.signals(fixed, cuts=cuts)), [(40, 100)])

    def test_dialogue_scene_with_fixed_subtitles_needs_many_cuts(self):
        # Subtítulos y botones fijos (fixed_edges 0,4, como jugando con HUD): solo cuenta como
        # cinemática si está muy montada (un corte cada 2 s), no con un corte cada 5 s.
        n = 120
        fixed = [0.4] * n
        lead = DetectionSettings().cinematic_lead  # sin transición al borde: 2 s antes del primer corte
        self.assertEqual(self.found(self.signals(fixed, cuts=edited(n, 30, 90, every=2))), [(30 - lead, 89)])
        self.assertEqual(self.found(self.signals(fixed, cuts=edited(n, 30, 90, every=5))), [])

    def test_few_quick_cuts_are_not_a_cinematic(self):
        # Tres cortes seguidos (salir de un menú, un destello) y luego juego sin HUD.
        cuts = [0.0] * 100
        for t in (20, 21, 24):
            cuts[t] = 1.0
        self.assertEqual(self.found(self.signals([0.1] * 100, cuts=cuts)), [])

    def test_cache_without_cuts_uses_only_letterbox(self):
        n = 100
        letterbox = [1.0 if 10 <= s < 30 else 0.0 for s in range(n)]
        signals = VideoSignals(n, [-30.0] * n, [0.5] * n, letterbox, [0.0] * n, [-1] * n, [-1] * n,
                               [0.4] * n, [0.1] * n)  # sin HUD en todo el vídeo, pero sin cortes medidos
        self.assertEqual(self.found(signals), [(10, 30)])


class ShotCutsTest(unittest.TestCase):
    METADATA = """frame:0    pts:338     pts_time:11.2667
lavfi.scd.mafd=21.616
lavfi.scd.score=21.523
lavfi.scd.time=11.2667
frame:1    pts:340     pts_time:11.9
lavfi.scd.score=12.0
frame:2    pts:409     pts_time:13.6333
lavfi.scd.mafd=22.322
lavfi.scd.score=22.311
"""

    def test_reads_ffmpeg_scdet_metadata(self):
        events = parse_scdet_metadata(self.METADATA.splitlines())
        self.assertEqual([round(t, 2) for t, _ in events], [11.27, 11.9, 13.63])
        self.assertAlmostEqual(events[0][1], 21.523)

    def test_close_detections_are_one_cut(self):
        events = parse_scdet_metadata(self.METADATA.splitlines())
        counts = cuts_per_second(events, 20, merge=1.0)
        self.assertEqual(counts[11], 1.0)  # 11.27 y 11.9: un fundido, un solo corte
        self.assertEqual(counts[13], 1.0)
        self.assertEqual(sum(counts), 2.0)

    def test_missing_file_gives_no_cuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(ShotCutSignal().read(Path(tmp), 5), [0.0] * 5)

    def test_filter_branch_writes_a_relative_file(self):
        branch = ShotCutSignal(fps=30, threshold=10).filter_branch()
        self.assertTrue(branch.startswith("[cuts_in]fps=30,"))
        self.assertIn("scdet=threshold=10", branch)
        self.assertIn(f"file={ShotCutSignal.file_name},nullsink", branch)


class AnalysisGraphTest(unittest.TestCase):
    """Bajar a 30 fps una sola vez antes de repartir: mismo resultado y más rápido."""

    def test_fps_is_reduced_once_before_the_split(self):
        from shorts.analysis.video_analyzer import split_graph
        graph = split_graph("fps=2,scale=640:360,format=gray", 2, ShotCutSignal(fps=30, threshold=10))
        self.assertTrue(graph.startswith("[0:v:0]fps=30,split=2"))
        self.assertEqual(graph.count("fps=30"), 1)
        self.assertIn("[cuts_in]scale=160:90", graph)

    def test_keeps_both_rates_when_they_do_not_divide(self):
        from shorts.analysis.video_analyzer import split_graph
        graph = split_graph("fps=7,scale=640:360,format=gray", 7, ShotCutSignal(fps=30, threshold=10))
        self.assertTrue(graph.startswith("[0:v:0]split=2"))
        self.assertIn("[cuts_in]fps=30,", graph)

    def test_decodes_without_deblocking_and_keeps_the_saved_analysis(self):
        """16 dic: −11 % de análisis en el PC de Rezi con los mismos cortes."""
        import dataclasses
        import tempfile
        from pathlib import Path
        from shorts.analysis.video_analyzer import cpu_decoder_args
        from shorts.cache import AnalysisCache
        from shorts.config import AnalysisSettings
        video = Path(tempfile.mkdtemp()) / "v.mkv"
        video.write_bytes(b"x")
        fast, slow = AnalysisSettings(), dataclasses.replace(AnalysisSettings(), skip_deblock=False)
        self.assertIn("-skip_loop_filter", cpu_decoder_args(fast))
        self.assertNotIn("-skip_loop_filter", cpu_decoder_args(slow))
        folder = video.parent / ".cache"
        self.assertEqual(AnalysisCache(folder, fast)._path_for(video), AnalysisCache(folder, slow)._path_for(video))

    def test_filter_threads_never_exceed_the_cores(self):
        from shorts.analysis.video_analyzer import filter_threads
        self.assertGreaterEqual(filter_threads(0), 1)
        self.assertLessEqual(filter_threads(10_000), os.cpu_count() or 1)


class SignalsVersionTest(unittest.TestCase):
    def test_old_cache_is_rejected(self):
        data = VideoSignals(1, [0.0], boss_row=[-1]).to_dict()
        self.assertEqual(data["version"], SIGNALS_VERSION)
        data["version"] = SIGNALS_VERSION - 1
        with self.assertRaises(ValueError):
            VideoSignals.from_dict(data)


if __name__ == "__main__":
    unittest.main()
