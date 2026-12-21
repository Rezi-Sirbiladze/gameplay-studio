"""Corta uno o varios tramos del vídeo original y los exporta en vertical."""
from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
import threading
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from ..config import RenderSettings
from ..ffmpeg import FFmpeg, FFmpegError
from ..gpu_decode import GpuDecoder
from ..planning import Clip, ClipKind
from .encoders import CPU_ENCODER, VideoEncoder, build_encoder, choose_encoder
from .layouts import VerticalLayout

SCENE_KINDS = (ClipKind.CINEMATIC, ClipKind.DIALOGUE)   # usan `scene_layout`
SUBTITLE_FONT = Path(__file__).parent / "fonts" / "BarlowCondensed-ExtraBold.ttf"
SUBTITLE_FILE = "voz.ass"


class ClipRenderer:
    """Se puede usar desde varios hilos a la vez (un clip por hilo).

    Si un clip falla con la GPU (decodificar o codificar), se repite con la CPU.
    Se escribe a `<nombre>.parcial.mp4` y se renombra al terminar: si se cancela a mitad
    (la app mata el proceso), nunca queda un clip cortado con el nombre final.

    Hasta `gpu_decode_slots` clips a la vez se decodifican con la GPU (`*_cuvid`) en vez de con
    la CPU, que con varios clips a la vez ya va llena: el resto, como siempre.
    """

    def __init__(self, ffmpeg: FFmpeg, layout: VerticalLayout, settings: RenderSettings,
                 encoder: Optional[VideoEncoder] = None, scene_layout: Optional[VerticalLayout] = None) -> None:
        self._ffmpeg = ffmpeg
        self._layout = layout
        self._scene_layout = scene_layout or layout     # cinemáticas y conversaciones
        self._s = settings
        self._encoder = encoder
        self._lock = threading.Lock()
        self._gpu = GpuDecoder(ffmpeg)
        self._gpu_slots = threading.BoundedSemaphore(max(1, settings.gpu_decode_slots))

    @property
    def encoder(self) -> VideoEncoder:
        """El codificador elegido (con "auto" se prueba la GPU la primera vez)."""
        with self._lock:
            if self._encoder is None:
                self._encoder = choose_encoder(self._s, self._ffmpeg.can_encode)
            return self._encoder

    def render(self, source: Path, clip: Clip, destination: Path, subtitles: str = "",
               audio_track: int = 0) -> None:
        """`audio_track`: la pista de audio que se pone (0 = la mezcla; ver `VideoSignals.audio_track`).
        `subtitles`: un archivo ASS (texto) que se pone encima del vídeo; "" = sin subtítulos."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = partial_path(destination)
        try:
            if subtitles:
                # ffmpeg corre en una carpeta temporal con el ASS y la fuente: en Windows una
                # ruta absoluta en un filtro lleva «C:» y lo rompe.
                with tempfile.TemporaryDirectory(prefix="shorts_subs_") as tmp:
                    (Path(tmp) / SUBTITLE_FILE).write_text(subtitles, encoding="utf-8")
                    shutil.copy(SUBTITLE_FONT, Path(tmp) / SUBTITLE_FONT.name)
                    self._render_to(source, clip, partial.resolve(), Path(tmp), audio_track)
            else:
                self._render_to(source, clip, partial, audio_track=audio_track)
            os.replace(partial, destination)
        except (FFmpegError, OSError):
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)   # el temporal propio, a medias: no sirve para nada
            raise

    def _render_to(self, source: Path, clip: Clip, destination: Path, subtitles_dir: Optional[Path] = None,
                   audio_track: int = 0) -> None:
        with self._gpu_slot() as gpu:
            attempts = self._attempts(source, gpu)
            for number, (encoder, decoder) in enumerate(attempts, start=1):
                try:
                    command = self._command(source.resolve() if subtitles_dir else source, clip, destination,
                                            encoder, decoder, subtitled=subtitles_dir is not None, audio_track=audio_track)
                    if subtitles_dir is None:
                        self._ffmpeg.run(command)
                    else:
                        self._ffmpeg.run(command, cwd=subtitles_dir)
                    return
                except FFmpegError:
                    if number == len(attempts):
                        raise

    @contextlib.contextmanager
    def _gpu_slot(self):
        """True si este clip puede decodificarse con la GPU (hay hueco y está activado)."""
        if self._s.gpu_decode_slots <= 0 or not self._gpu_slots.acquire(blocking=False):
            yield False
            return
        try:
            yield True
        finally:
            self._gpu_slots.release()

    def _attempts(self, source: Path, gpu: bool) -> List[Tuple[VideoEncoder, List[str]]]:
        """(codificador, opciones del decodificador) a probar en orden; el último, todo con la CPU."""
        encoder = self.encoder
        hwaccel = self._s.hwaccel_decode
        if hwaccel is None:
            hwaccel = not encoder.uses_gpu  # ver RenderSettings.hwaccel_decode
        decoder = (self._gpu.args_for(source) if gpu else []) or (["-hwaccel", "auto"] if hwaccel else [])
        primary = (encoder, decoder)
        if primary[0].name == CPU_ENCODER and not decoder:
            return [primary]
        return [primary, (build_encoder(CPU_ENCODER, self._s), [])]  # respaldo: todo en CPU

    def _command(self, source: Path, clip: Clip, destination: Path,
                 encoder: VideoEncoder, decoder: Sequence[str], subtitled: bool = False,
                 audio_track: int = 0) -> List[str]:
        segments = clip.segments
        inputs: List[str] = []
        for start, end in segments:
            # -ss antes de -i: búsqueda rápida (y precisa al recodificar). `decoder`: p. ej.
            # «-c:v h264_cuvid» (GPU) o «-hwaccel auto»; vacío = la CPU.
            inputs += [*decoder, "-ss", str(start), "-t", str(end - start), "-i", str(source)]

        fades = "afade=t=in:d=0.3,afade=t=out:st={}:d=0.5".format(max(clip.duration - 0.5, 0))
        layout = self._scene_layout if clip.kind in SCENE_KINDS else self._layout
        if len(segments) == 1:
            graph = layout.video_filter("[0:v]") + f";[0:a:{audio_track}]{fades}[a]"
        else:
            # Varios tramos (p. ej. combate sin los menús de pausa): se unen con concat.
            streams = "".join(f"[{i}:v][{i}:a:{audio_track}]" for i in range(len(segments)))
            graph = (f"{streams}concat=n={len(segments)}:v=1:a=1[cv][ca];"
                     + layout.video_filter("[cv]") + f";[ca]{fades}[a]")
        video = "[v]"
        if subtitled:
            graph += f";[v]ass={SUBTITLE_FILE}:fontsdir=.[vs]"
            video = "[vs]"
        fade = self._video_fade(clip.duration, video)
        graph += fade

        return [
            *inputs,
            "-filter_complex", graph,
            "-map", "[vf]" if fade else video,
            "-map", "[a]",  # una sola pista de audio (la mezcla, casi siempre)
            *encoder.args(),
            "-c:a", "aac", "-b:a", self._s.audio_bitrate,
            "-movflags", "+faststart",
            str(destination),
        ]


    def _video_fade(self, duration: int, video: str = "[v]") -> str:
        """Fundido a negro al principio y al final (solo si `video_fade` > 0: los montajes)."""
        fade = self._s.video_fade
        if fade <= 0:
            return ""
        fade = min(fade, duration / 4)   # un trozo muy corto no se queda en negro
        return f";{video}fade=t=in:d={fade:g},fade=t=out:st={max(duration - fade, 0):g}:d={fade:g}[vf]"


def partial_path(destination: Path) -> Path:
    """`SHORT_x.mp4` → `SHORT_x.parcial.mp4` (misma extensión: ffmpeg elige el formato por ella)."""
    return destination.with_name(f"{destination.stem}.parcial{destination.suffix}")
