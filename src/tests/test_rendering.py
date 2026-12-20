"""Tests del renderizado sin ejecutar ffmpeg (se captura el comando)."""
import tempfile
import threading
import unittest
from pathlib import Path

from shorts.analysis import VideoSignals
from shorts.config import RenderSettings, ScoringSettings, Settings
from shorts.ffmpeg import FFmpegError
from shorts.pipeline import ShortsPipeline
from shorts.planning.models import Clip, ClipKind
from shorts.rendering import ClipRenderer, choose_encoder, layout_for

CPU_ONLY = RenderSettings(encoder="libx264", hwaccel_decode=False)


class FakeFFmpeg:
    """Captura los comandos. `gpus`: codificadores que "funcionan"; `fail_when`: texto que, si
    aparece en el comando, lo hace fallar."""

    def __init__(self, gpus=(), fail_when=None, gpu_decodes=False):
        self.calls = []
        self.gpus = set(gpus)
        self.fail_when = fail_when
        self.gpu_decodes = gpu_decodes          # la tarjeta sabe decodificar el vídeo (h264_cuvid)
        self._lock = threading.Lock()

    def can_encode(self, encoder_args):
        return encoder_args[1] in self.gpus

    def probe_video_codec(self, video):
        return "h264"

    def can_decode(self, decoder_args, video):
        return self.gpu_decodes

    def run(self, args):
        with self._lock:
            self.calls.append(list(args))
        output = Path(args[-1])
        if output.suffix == ".mp4" and output.parent.is_dir():
            output.write_bytes(b"mp4")          # como ffmpeg: también cuando falla a medias
        if self.fail_when and any(self.fail_when in str(a) for a in args):
            raise FFmpegError("falla")

    def ensure_available(self):
        pass


class ClipModelTest(unittest.TestCase):
    def test_from_segments_orders_and_sums(self):
        clip = Clip.from_segments(ClipKind.BOSS, [(230, 246), (136, 150)])
        self.assertEqual((clip.start, clip.end, clip.duration), (136, 246, 30))
        self.assertEqual(clip.segments, ((136, 150), (230, 246)))

    def test_single_segment_has_no_parts(self):
        clip = Clip.from_segments(ClipKind.BOSS, [(10, 40)])
        self.assertEqual(clip.parts, ())
        self.assertEqual(clip.segments, ((10, 40),))


class RendererTest(unittest.TestCase):
    def render(self, clip, settings=CPU_ONLY, ffmpeg=None):
        ffmpeg = ffmpeg or FakeFFmpeg()
        with tempfile.TemporaryDirectory() as folder:
            ClipRenderer(ffmpeg, layout_for(settings), settings).render(Path("in.mkv"), clip, Path(folder) / "out.mp4")
        return ffmpeg.calls[0] if len(ffmpeg.calls) == 1 else ffmpeg.calls

    def test_renders_to_a_partial_file_and_renames_it_at_the_end(self):
        with tempfile.TemporaryDirectory() as folder:
            ffmpeg = FakeFFmpeg()
            out = Path(folder) / "out.mp4"
            ClipRenderer(ffmpeg, layout_for(CPU_ONLY), CPU_ONLY).render(Path("in.mkv"), Clip(ClipKind.CINEMATIC, 10, 40), out)
            self.assertEqual(ffmpeg.calls[0][-1], str(Path(folder) / "out.parcial.mp4"))
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["out.mp4"])

    def test_a_failed_render_leaves_no_file_with_the_final_name(self):
        """Cancelar o fallar a mitad no deja un clip cortado con el nombre bueno (ni el parcial)."""
        with tempfile.TemporaryDirectory() as folder:
            renderer = ClipRenderer(FakeFFmpeg(fail_when="in.mkv"), layout_for(CPU_ONLY), CPU_ONLY)
            with self.assertRaises(FFmpegError):
                renderer.render(Path("in.mkv"), Clip(ClipKind.CINEMATIC, 10, 40), Path(folder) / "out.mp4")
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_scenes_can_use_another_format_than_action(self):
        """Rezi (18 dic): acción recortada y escenas con fondo desenfocado (en GTA 3 los personajes
        hablan en los lados y el recorte los cortaba)."""
        crop = RenderSettings(encoder="libx264", hwaccel_decode=False, mode="crop")
        blur = layout_for(RenderSettings(encoder="libx264", hwaccel_decode=False, mode="blur"))
        graphs = {}
        for kind in (ClipKind.ACTION, ClipKind.CINEMATIC, ClipKind.DIALOGUE, ClipKind.BOSS):
            ffmpeg = FakeFFmpeg()
            with tempfile.TemporaryDirectory() as folder:
                ClipRenderer(ffmpeg, layout_for(crop), crop, scene_layout=blur).render(
                    Path("in.mkv"), Clip(kind, 10, 40), Path(folder) / "out.mp4")
            args = ffmpeg.calls[0]
            graphs[kind] = args[args.index("-filter_complex") + 1]
        self.assertIn("boxblur", graphs[ClipKind.CINEMATIC])
        self.assertNotIn("boxblur", graphs[ClipKind.ACTION])
        self.assertEqual(graphs[ClipKind.CINEMATIC], graphs[ClipKind.DIALOGUE])
        self.assertEqual(graphs[ClipKind.ACTION], graphs[ClipKind.BOSS])
        self.assertNotEqual(graphs[ClipKind.ACTION], graphs[ClipKind.CINEMATIC])

    def test_single_segment(self):
        args = self.render(Clip(ClipKind.CINEMATIC, 10, 40))
        self.assertEqual(args[:6], ["-ss", "10", "-t", "30", "-i", "in.mkv"])
        graph = args[args.index("-filter_complex") + 1]
        self.assertTrue(graph.startswith("[0:v]format=yuv420p,split"))
        self.assertNotIn("concat", graph)

    def test_several_segments_are_concatenated(self):
        args = self.render(Clip.from_segments(ClipKind.BOSS, [(136, 150), (230, 246)]))
        self.assertEqual(args.count("-i"), 2)
        graph = args[args.index("-filter_complex") + 1]
        self.assertIn("[0:v][0:a:0][1:v][1:a:0]concat=n=2:v=1:a=1[cv][ca]", graph)
        self.assertIn("[cv]format=yuv420p,split", graph)
        self.assertIn("afade=t=out:st=29.5", graph)

    def test_background_is_blurred_small(self):
        graph = layout_for(RenderSettings()).video_filter()
        self.assertIn("[bg]crop='min(iw,ih*1080/1920)':'min(ih,iw*1920/1080)',scale=270:480,boxblur=6:2,"
                      "scale=1080:1920:flags=bilinear", graph)

    def test_gpu_encoder_decodes_on_the_cpu(self):
        args = self.render(Clip(ClipKind.CINEMATIC, 10, 40), RenderSettings(), FakeFFmpeg(gpus={"h264_nvenc"}))
        self.assertNotIn("-hwaccel", args)
        self.assertEqual(args[args.index("-c:v") + 1], "h264_nvenc")

    def test_cpu_encoder_decodes_on_the_gpu(self):
        args = self.render(Clip(ClipKind.CINEMATIC, 10, 40), RenderSettings(), FakeFFmpeg())
        self.assertEqual(args[:2], ["-hwaccel", "auto"])
        self.assertEqual(args[args.index("-c:v") + 1], "libx264")

    def test_failed_gpu_render_is_repeated_on_the_cpu(self):
        ffmpeg = FakeFFmpeg(gpus={"h264_nvenc"}, fail_when="h264_nvenc")
        first, second = self.render(Clip(ClipKind.CINEMATIC, 10, 40), RenderSettings(), ffmpeg)
        self.assertIn("h264_nvenc", first)
        self.assertEqual(second[second.index("-c:v") + 1], "libx264")
        self.assertNotIn("-hwaccel", second)


class GpuDecodeTest(unittest.TestCase):
    """16 dic: la CPU va llena con 3 clips a la vez; `gpu_decode_slots` (2) los decodifica la
    tarjeta (h264_cuvid)."""

    def _render_together(self, ffmpeg, settings, count=3):
        renderer = ClipRenderer(ffmpeg, layout_for(settings), settings)
        started, release = threading.Barrier(count), threading.Event()
        original = ffmpeg.run

        def slow_run(args):            # todos a la vez: así se ve cuántos usan la GPU
            original(args)
            release.wait(2)
        ffmpeg.run = slow_run
        with tempfile.TemporaryDirectory() as folder:
            def render(i):
                started.wait(2)
                renderer.render(Path("in.mkv"), Clip(ClipKind.CINEMATIC, 10, 40), Path(folder) / f"{i}.mp4")
            threads = [threading.Thread(target=render, args=(i,)) for i in range(count)]
            for thread in threads:
                thread.start()
            threading.Timer(0.5, release.set).start()
            for thread in threads:
                thread.join()
        return ffmpeg.calls

    def test_only_the_gpu_slots_are_decoded_by_the_gpu(self):
        calls = self._render_together(FakeFFmpeg(gpus={"h264_nvenc"}, gpu_decodes=True), RenderSettings())
        self.assertEqual(len(calls), 3)
        self.assertEqual(sum("h264_cuvid" in call for call in calls), RenderSettings().gpu_decode_slots)
        gpu = next(call for call in calls if "h264_cuvid" in call)
        self.assertLess(gpu.index("h264_cuvid"), gpu.index("-i"))

    def test_without_gpu_decoding_all_go_to_the_cpu(self):
        for ffmpeg, settings in ((FakeFFmpeg(gpus={"h264_nvenc"}), RenderSettings()),
                                 (FakeFFmpeg(gpus={"h264_nvenc"}, gpu_decodes=True), RenderSettings(gpu_decode_slots=0))):
            calls = self._render_together(ffmpeg, settings)
            self.assertFalse(any("h264_cuvid" in call for call in calls))

    def test_a_gpu_decode_that_fails_is_redone_on_the_cpu(self):
        ffmpeg = FakeFFmpeg(gpus={"h264_nvenc"}, gpu_decodes=True, fail_when="h264_cuvid")
        with tempfile.TemporaryDirectory() as folder:
            ClipRenderer(ffmpeg, layout_for(RenderSettings()), RenderSettings()).render(
                Path("in.mkv"), Clip(ClipKind.CINEMATIC, 10, 40), Path(folder) / "out.mp4")
        first, second = ffmpeg.calls
        self.assertIn("h264_cuvid", first)
        self.assertNotIn("h264_cuvid", second)


class EncoderChoiceTest(unittest.TestCase):
    def choose(self, gpus, encoder="auto"):
        return choose_encoder(RenderSettings(encoder=encoder), FakeFFmpeg(gpus=gpus).can_encode).name

    def test_auto_prefers_a_working_gpu(self):
        self.assertEqual(self.choose({"h264_nvenc", "h264_qsv"}), "h264_nvenc")
        self.assertEqual(self.choose({"h264_amf"}), "h264_amf")

    def test_auto_without_gpu_uses_x264(self):
        self.assertEqual(self.choose(set()), "libx264")

    def test_explicit_encoder_is_not_probed(self):
        self.assertEqual(self.choose(set(), "h264_qsv"), "h264_qsv")


class ParallelPipelineTest(unittest.TestCase):
    def test_clips_render_in_parallel_and_a_failure_does_not_stop_the_rest(self):
        n = 300
        loud = [-10.0 if 30 <= s < 60 or 150 <= s < 180 or 250 <= s < 280 else -40.0 for s in range(n)]
        signals = VideoSignals(n, loud, [0.5] * n)
        lines = []
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(output_dir=Path(folder), prefix="T", kinds=frozenset({"accion"}),
                                scoring=ScoringSettings(clip_duration=30, action_clips=3, skip_start=0, skip_end=0),
                                render=CPU_ONLY)
            ffmpeg = FakeFFmpeg(fail_when="accion02")
            pipeline = ShortsPipeline(settings, ffmpeg=ffmpeg, log=lines.append)
            pipeline._signals_for = lambda video: signals
            records = pipeline.run([Path("v.mkv")])
        self.assertEqual(len(ffmpeg.calls), 3)
        self.assertEqual(sorted(r.output.name[:10] for r in records), ["T_v_accion"] * 2)
        self.assertTrue(any(l.startswith("  ERROR en T_v_accion02") for l in lines))
        self.assertEqual(sum(" -> T_v_accion" in l for l in lines), 2)


if __name__ == "__main__":
    unittest.main()


class CacheSaveFailureTest(unittest.TestCase):
    def test_analysis_is_used_even_if_it_cannot_be_saved(self):
        from unittest import mock
        from shorts.pipeline import ShortsPipeline
        pipeline = ShortsPipeline.__new__(ShortsPipeline)
        signals = object()
        logs = []
        pipeline._log = logs.append
        pipeline._cache = mock.Mock(load=mock.Mock(return_value=None), save=mock.Mock(side_effect=OSError("disco lleno")))
        pipeline._analyzer = mock.Mock(analyze=mock.Mock(return_value=signals))
        self.assertIs(pipeline._signals_for(Path("v.mkv")), signals)
        self.assertIn("no se pudo guardar el análisis", logs[0])
