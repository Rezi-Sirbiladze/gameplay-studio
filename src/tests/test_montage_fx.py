"""Montajes «de verdad»: plan de efectos (app) y grafo de ffmpeg (motor)."""
from __future__ import annotations

import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path

from shorts.ffmpeg import FFmpeg, FFmpegError
from shorts.rendering.encoders import build_encoder
from shorts.config import RenderSettings
from shorts.rendering.montage_fx import (MontageComposer, MontageLook, PieceEffects, clamp_slow, effective_duration,
                                         montage_graph, piece_graph, piece_starts, plan_pieces,
                                         transition_length, PUNCH_SECONDS)
from shorts_app.domain.montage import MontageKind, MontagePiece, montage_description
from shorts_app.domain.montage_style import PieceFx, plan_effects, style_for
from shorts_app.domain.highlights import loudest

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


class StyleTest(unittest.TestCase):
    def test_fights_put_effects_only_on_the_best_hits(self):
        pieces = [MontagePiece(100 + 10 * i, 103 + 10 * i, "accion", score=float(i), peak=101 + 10 * i)
                  for i in range(10)]
        fx = plan_effects(pieces, MontageKind.FIGHTS)
        self.assertEqual([i for i, f in enumerate(fx) if f.punch], [6, 7, 8, 9])  # los mejores, con impacto
        self.assertTrue(fx[0].flash and not fx[0].punch)                          # la primera entra con destello
        self.assertEqual(fx[1], PieceFx())                                         # el resto, limpio
        self.assertEqual(style_for(MontageKind.FIGHTS).grade, "intenso")
        self.assertIn("zoomin", style_for(MontageKind.FIGHTS).transitions)

    def test_fight_intro_shots_stay_clean(self):
        pieces = [MontagePiece(50, 52, "cine", score=40.0, peak=51),
                  MontagePiece(100, 105, "accion", score=9.0, peak=102)]
        fx = plan_effects(pieces, MontageKind.FIGHTS)
        self.assertEqual(fx[0], PieceFx())
        self.assertTrue(fx[1].punch and fx[1].flash)

    def test_no_slow_motion_in_any_montage(self):
        """Rezi (13 dic) quitó la cámara lenta: «no funciona»."""
        pieces = [MontagePiece(100 + 10 * i, 105 + 10 * i, k, score=float(i), peak=102 + 10 * i)
                  for i, k in enumerate(("accion", "jefe", "accion", "jefe", "cine"))]
        for kind in MontageKind:
            self.assertFalse(any(hasattr(fx, "slow") and fx.slow for fx in plan_effects(pieces, kind)))

    def test_strong_grade_adds_glow(self):
        graph, _ = montage_graph([4], [PieceEffects()], MontageLook(grade="intenso"), 1280, 720, 30)
        self.assertIn("lut2=c0=", graph)                # resplandor solo en el brillo (Y), con tabla
        self.assertIn("flags=area,gblur", graph)          # calculado en pequeño: rápido
        self.assertNotIn("gbrp", graph)                   # sin pasar a RGB: lo que más tardaba
        self.assertNotIn("colorbalance", graph)
        soft, _ = montage_graph([4], [PieceEffects()], MontageLook(), 1280, 720, 30)
        self.assertNotIn("blend", soft)

    def test_story_is_calm_and_cuts_with_quick_fades(self):
        self.assertEqual(plan_effects([MontagePiece(0, 3, "cine")], MontageKind.STORY), [PieceFx()])
        self.assertTrue(style_for(MontageKind.STORY).transitions)
        self.assertEqual(loudest([-30, -10, -20, -5], 0, 3), 1)
        self.assertEqual(loudest([], 0, 3), -1)


class GraphTest(unittest.TestCase):
    def test_durations_with_slow_motion_and_transitions(self):
        self.assertEqual(clamp_slow((-1, 3), 10), (0.0, 3))
        self.assertIsNone(clamp_slow((9.9, 12), 10))
        self.assertEqual(effective_duration(10, PieceEffects(slow=(2, 4))), 12)
        self.assertEqual(transition_length([12, 3], 1.0), 1.0)
        self.assertEqual(transition_length([12, 1.5], 1.0), 0.5)
        self.assertEqual(transition_length([12], 1.0), 0.0)
        effects = [PieceEffects(), PieceEffects(slow=(2, 4)), PieceEffects()]
        look = MontageLook(transitions=("fade",), transition=0.5)
        self.assertEqual(piece_starts([10, 10, 10], effects, look), [0.0, 9.5, 21.0])

    def test_graph_chains_inputs_with_varied_transitions(self):
        effects = [PieceEffects(punch=True, flash=True), PieceEffects(slow=(2, 4)), PieceEffects()]
        look = MontageLook(transitions=("fadewhite", "slideleft"), transition=0.5, intro_title="PELEAS")
        graph, total = montage_graph([10, 10, 10], effects, look, 1280, 720, 60, ["", "", "r.txt"],
                                     ("t.txt", ""))
        self.assertEqual(total, 31.0)
        self.assertIn("xfade=transition=fadewhite:duration=0.5:offset=0", graph)
        self.assertIn("xfade=transition=slideleft:duration=0.5:offset=0", graph)
        self.assertIn("setpts=2*(PTS-STARTPTS)", graph)     # cámara lenta
        self.assertIn("atempo=0.5", graph)
        self.assertIn("eval=frame", graph)                   # zoom de impacto
        self.assertIn("color=white", graph)                  # destello
        self.assertIn("textfile=r.txt", graph)
        self.assertIn("textfile=t.txt", graph)
        self.assertIn("acrossfade=d=0.5", graph)
        plain, _ = montage_graph([10, 10, 10], effects, look, 1280, 720, 60, ["", "", "r.txt"], ("t.txt", ""),
                                 with_text=False)
        self.assertNotIn("drawtext", plain)

    def test_each_piece_is_cut_into_head_body_and_tail(self):
        effects = [PieceEffects(), PieceEffects(slow=(2, 4)), PieceEffects()]
        plans, t = plan_pieces([10, 10, 10], effects, MontageLook(transition=0.5))
        self.assertEqual(t, 0.5)
        self.assertEqual([p.body for p in plans], [(0.0, 9.5), (0.5, 11.5), (0.5, 10)])
        self.assertEqual([(p.head, p.tail) for p in plans], [(False, True), (True, True), (True, False)])
        graph, outputs = piece_graph(10, effects[1], plans[1], t, MontageLook(), 1280, 720, 60, False, False)
        self.assertEqual(outputs, ["body", "head", "tail"])
        self.assertIn("trim=start=11.5:end=12", graph)

    def test_punch_zooms_only_the_first_moment(self):
        graph, _ = montage_graph([10], [PieceEffects(punch=True)], MontageLook(), 640, 360, 30)
        self.assertIn(f"trim=end={PUNCH_SECONDS}", graph)    # no escala el trozo entero fotograma a fotograma

    def test_hard_cuts_have_no_transitions_and_soft_audio_edges(self):
        effects = [PieceEffects(), PieceEffects(), PieceEffects()]
        graph, total = montage_graph([3, 2, 3], effects, MontageLook(transitions=(), transition=0), 640, 360, 30)
        self.assertEqual(total, 8)
        self.assertNotIn("xfade", graph)
        self.assertIn("afade=t=in:st=0:d=0.03", graph)

    def test_slow_motion_at_the_very_end_skips_empty_parts(self):
        graph, _ = montage_graph([10], [PieceEffects(slow=(8, 10))], MontageLook(), 640, 360, 30)
        self.assertIn("split=2", graph)
        self.assertIn("concat=n=2", graph)


@unittest.skipUnless(HAS_FFMPEG, "hace falta ffmpeg")
class ComposeTest(unittest.TestCase):
    """Un montaje real con ffmpeg (vídeos de prueba de 2 s generados aquí)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.ffmpeg = FFmpeg()
        self.parts = []
        for i, color in enumerate(("red", "blue", "green")):
            part = self.dir / f"p{i}.mp4"
            self.ffmpeg.run(["-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d=2", "-f", "lavfi",
                             "-i", "sine=f=440:d=2", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                             "-c:a", "aac", str(part)])
            self.parts.append(part)

    def tearDown(self):
        self._tmp.cleanup()

    def test_makes_the_montage_and_its_index(self):
        font = Path(__file__).resolve().parents[1] / "shorts_app" / "ui" / "resources" / "fonts" / \
            "BarlowCondensed-ExtraBold.ttf"
        effects = [PieceEffects(punch=True, flash=True, title="Mint"), PieceEffects(slow=(0.5, 1.0)),
                   PieceEffects()]
        look = MontageLook(transitions=("fadeblack", "dissolve"), transition=0.3, intro_title="JEFES")
        encoder = build_encoder("libx264", RenderSettings())
        destination = self.dir / "salida" / "M.mp4"
        steps = []
        total, with_text, starts = MontageComposer(self.ffmpeg, encoder, say=steps.append).compose(
            self.parts, effects, look, destination, self.dir / "trabajo", 320, 180, font)
        self.assertIn("Paso: Efectos (3/3)", steps)
        self.assertIn("Paso: Transiciones (2/2)", steps)
        self.assertEqual(steps[-1], "Paso: Uniendo (1/1)")
        self.assertTrue(destination.is_file())
        self.assertAlmostEqual(self.ffmpeg.probe_duration(destination), total, delta=0.3)
        self.assertEqual(starts, [0.0, 1.7, 3.9])
        pieces = [MontagePiece(0, 2, "jefe", title="Mint"), MontagePiece(10, 12, "jefe"),
                  MontagePiece(20, 22, "cine")]
        self.assertIn("00:03  Cinemática", montage_description(pieces, starts))
        self.assertTrue(with_text or not self.ffmpeg.has_filter("drawtext"))

    def test_unknown_transition_falls_back_to_a_fade(self):
        encoder = build_encoder("libx264", RenderSettings())
        look = MontageLook(transitions=("no_existe",), transition=0.3, grade="intenso")
        destination = self.dir / "M.mp4"
        MontageComposer(self.ffmpeg, encoder).compose(self.parts, [PieceEffects()] * 3, look, destination,
                                                     self.dir / "t", 320, 180)
        self.assertTrue(destination.is_file())

    def test_fails_cleanly(self):
        encoder = build_encoder("libx264", RenderSettings())
        with self.assertRaises((FFmpegError, ValueError)):
            MontageComposer(self.ffmpeg, encoder).compose(self.parts, [PieceEffects()], MontageLook(),
                                                         self.dir / "M.mp4", self.dir / "t", 320, 180)




class BlackTrimTest(unittest.TestCase):
    """Rezi probó el resumen: pantallazos negros (fundidos de las escenas, oscurecimiento tras
    el golpe de gracia). Se quitan al fotograma de los bordes de cada trozo."""

    def test_keeps_the_longest_part_without_black(self):
        from shorts.rendering.montage_fx import black_trim
        self.assertEqual(black_trim(6.0, [(0.0, 0.4), (2.8, 3.1), (5.2, 6.0)]), (0.4, 2.8))
        self.assertEqual(black_trim(4.0, [(1.0, 2.6)]), (2.6, 4.0))     # fundido en medio de una escena
        self.assertEqual(black_trim(4.0, []), (0.0, 4.0))

    def test_keeps_the_part_with_the_important_second(self):
        from shorts.rendering.montage_fx import black_trim
        self.assertEqual(black_trim(13.0, [(6.6, 7.0)]), (0.0, 6.6))            # el más largo
        self.assertEqual(black_trim(13.0, [(6.6, 7.0)], keep=8.5), (7.0, 13.0))  # el del aviso

    def test_never_leaves_almost_nothing(self):
        from shorts.rendering.montage_fx import black_trim
        self.assertEqual(black_trim(2.0, [(0.0, 0.7), (1.2, 2.0)]), (0.0, 2.0))

    def test_reads_blackdetect_log(self):
        from shorts.ffmpeg import parse_black_runs
        log = "[blackdetect @ 0x1] black_start:4.2 black_end:4.85 black_duration:0.65\nother"
        self.assertEqual(parse_black_runs(log), [(4.2, 4.85)])

    def test_slow_motion_moves_with_the_new_start(self):
        from shorts.rendering.montage_fx import PieceEffects, shifted
        self.assertEqual(shifted(PieceEffects(slow=(2.0, 3.0)), 0.5).slow, (1.5, 2.5))
        self.assertIsNone(shifted(PieceEffects(slow=(0.1, 0.3)), 0.5).slow)


@unittest.skipUnless(HAS_FFMPEG, "hace falta ffmpeg")
class FromSourceTest(unittest.TestCase):
    """16 dic: el montaje lee cada trozo directamente del vídeo original (sin recortarlo antes)."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)
        cls.video = cls.dir / "partida.mkv"
        # 4:3 (para ver las bandas), 2 pistas de audio (como OBS) y negro de 5 a 5,6 s.
        FFmpeg().run(["-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=12", "-f", "lavfi", "-i", "sine=f=440:d=12",
                      "-f", "lavfi", "-i", "sine=f=880:d=12", "-vf", "drawbox=c=black:t=fill:enable='between(t,5,5.6)'",
                      "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "libx264", "-preset", "ultrafast",
                      "-c:a", "aac", str(cls.video)])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_composes_pieces_straight_from_the_original(self):
        from shorts.rendering import HorizontalLayout, PieceSource, Prepare
        settings = RenderSettings(mode="horizontal", width=320, height=180, encoder="libx264")
        sources = [PieceSource(self.video, 1, 3), PieceSource(self.video, 5, 3), PieceSource(self.video, 9, 2)]
        steps = []
        destination = self.dir / "M.mp4"
        composer = MontageComposer(FFmpeg(), build_encoder("libx264", settings), say=steps.append,
                                   prepare=Prepare(HorizontalLayout(settings).chain()))
        total, _, starts = composer.compose(sources, [PieceEffects()] * 3, MontageLook(transition=0.3), destination,
                                            self.dir / "trabajo", 320, 180)
        self.assertIn("Paso: Efectos (3/3)", steps)
        self.assertAlmostEqual(FFmpeg().probe_duration(destination), total, delta=0.3)
        self.assertAlmostEqual(total, 3 + 2.4 + 2 - 0.6, delta=0.15)        # sin los 0,6 s de negro
        self.assertEqual(len(starts), 3)

    def test_dark_corners_come_from_a_mask_drawn_once(self):
        """16 dic: `vignette` en cada fotograma era lo que más tardaba de los efectos."""
        from shorts.rendering.montage_fx import PiecePlan, piece_graph
        look = MontageLook(grade="intenso")
        with_mask, _ = piece_graph(3, PieceEffects(), PiecePlan(3, (0, 3), False, False), 0, look, 320, 180, 30,
                                   False, False, vignette="[1:v]")
        without, _ = piece_graph(3, PieceEffects(), PiecePlan(3, (0, 3), False, False), 0, look, 320, 180, 30,
                                 False, False)
        self.assertIn("[1:v]format=yuva420p", with_mask)
        self.assertNotIn("vignette", with_mask)
        self.assertIn("vignette=angle=PI/6", without)
        work = self.dir / "mascara"
        work.mkdir()
        composer = MontageComposer(FFmpeg(), build_encoder("libx264", RenderSettings()))
        self.assertTrue(composer._vignette_mask(look, 320, 180, work))
        self.assertFalse(composer._vignette_mask(MontageLook(grade=""), 320, 180, work))

    def test_pieces_of_the_original_need_to_know_the_size(self):
        from shorts.rendering import PieceSource
        with self.assertRaises(ValueError):
            MontageComposer(FFmpeg(), build_encoder("libx264", RenderSettings())).compose(
                [PieceSource(self.video, 1, 3)], [PieceEffects()], MontageLook(), self.dir / "X.mp4",
                self.dir / "t2", 320, 180)

    def test_the_montage_maker_no_longer_cuts_pieces_first(self):
        from shorts_app import montage_maker
        out = self.dir / "salida"
        out.mkdir()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = montage_maker.main([str(self.video), "-o", str(out), "--nombre", "R.mp4", "--estilo", "resumen",
                                       "--alto", "720", "--codificador", "libx264", "--tramo", "1-4", "--tramo", "6-9"])
        log = buffer.getvalue()
        self.assertEqual(code, 0, log)
        self.assertIn("Paso: Efectos (2/2)", log)
        self.assertNotIn("-> trozo", log)            # ya no se recorta cada trozo a un archivo
        self.assertNotIn("AVISO", log)
        self.assertTrue((out / "R.mp4").is_file())
        self.assertAlmostEqual(FFmpeg().probe_frame_rate(out / "R.mp4"), 30.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
