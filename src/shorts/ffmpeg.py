"""Capa de acceso a ffmpeg/ffprobe.

Es el único módulo que lanza procesos externos. El resto del código
depende de esta clase, lo que facilita sustituirla en tests.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

# En Windows, un programa con ventana (la app) que lanza ffmpeg abre una consola negra por
# cada llamada. Con esta bandera no se abre ninguna (en Linux/macOS vale 0 y no hace nada).
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class FFmpegError(RuntimeError):
    """Error al ejecutar ffmpeg o ffprobe."""


ERROR_LINES = 8          # del final de lo que dice ffmpeg: ahí está el porqué
ERROR_CHARS = 1500


def failure_message(cmd: Sequence[str], stderr: str) -> str:
    """El porqué de un ffmpeg fallido, corto: sale en el registro de la app y en sus avisos.
    Antes llevaba el comando entero y todo stderr (cientos de líneas por un clip)."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    tail = "\n".join(lines[-ERROR_LINES:])[-ERROR_CHARS:]
    program = Path(cmd[0]).stem if cmd else "ffmpeg"
    return f"{program} falló" + (f":\n{tail}" if tail else " sin decir por qué")


class FFmpeg:
    def __init__(self, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe") -> None:
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def ensure_available(self) -> None:
        for binary in (self.ffmpeg_bin, self.ffprobe_bin):
            if shutil.which(binary) is None:
                raise FFmpegError(
                    f"No se encuentra '{binary}' en el PATH. "
                    "Instálalo (ver README.md) y abre una terminal nueva."
                )

    def probe_duration(self, video: Path) -> float:
        result = self._run(
            [self.ffprobe_bin, "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(video)],
        )
        try:
            return float(json.loads(result.stdout)["format"]["duration"])
        except (KeyError, ValueError, json.JSONDecodeError) as exc:
            raise FFmpegError(f"No se pudo leer la duración de {video.name}") from exc

    def popen(self, args: Sequence[str], stderr_file, cwd: Optional[Path] = None) -> subprocess.Popen:
        """Lanza ffmpeg con la salida estándar en un pipe (para leer fotogramas en streaming)."""
        return subprocess.Popen([self.ffmpeg_bin, "-hide_banner", "-v", "error", "-y", *args],
                                stdout=subprocess.PIPE, stderr=stderr_file, cwd=cwd,
                                creationflags=NO_WINDOW)

    def probe_video_codec(self, video: Path) -> str:
        """Códec del primer vídeo del archivo (p. ej. «h264»), o "" si no se sabe."""
        try:
            result = self._run([self.ffprobe_bin, "-v", "error", "-select_streams", "v:0",
                                "-show_entries", "stream=codec_name", "-of", "json", str(video)])
            return str(json.loads(result.stdout)["streams"][0]["codec_name"])
        except (FFmpegError, OSError, KeyError, IndexError, ValueError):
            return ""

    def extract_audio(self, video: Path, track: int, destination: Path, rate: int = 16000) -> None:
        """Una pista de audio a WAV mono (p. ej. el micro, para pasarlo a texto)."""
        self.run(["-i", str(video), "-map", f"0:a:{track}", "-ac", "1", "-ar", str(rate),
                  "-c:a", "pcm_s16le", str(destination)])

    def probe_audio_tracks(self, video: Path) -> int:
        """Cuántas pistas de audio tiene el archivo (OBS puede grabar mezcla, juego y micro aparte)."""
        try:
            result = self._run([self.ffprobe_bin, "-v", "error", "-select_streams", "a",
                                "-show_entries", "stream=index", "-of", "json", str(video)])
            return len(json.loads(result.stdout).get("streams", []))
        except (FFmpegError, OSError, ValueError):
            return 1

    def can_decode(self, decoder_args: Sequence[str], video: Path) -> bool:
        """True si ffmpeg decodifica de verdad un trozo de `video` con esas opciones (p. ej. la
        GPU con `-c:v h264_cuvid`: puede faltar la tarjeta, el driver o el soporte del vídeo)."""
        try:
            self._run([self.ffmpeg_bin, "-hide_banner", "-v", "error", *decoder_args, "-i", str(video),
                       "-map", "0:v:0", "-frames:v", "5", "-f", "null", "-"])
        except (FFmpegError, OSError):
            return False
        return True

    def has_filter(self, name: str) -> bool:
        """True si este ffmpeg trae el filtro `name` (los antiguos no tienen, p. ej., `scdet`)."""
        try:
            result = self._run([self.ffmpeg_bin, "-hide_banner", "-filters"])
        except FFmpegError:
            return False
        return any(line.split()[1:2] == [name] for line in result.stdout.splitlines())

    def can_encode(self, encoder_args: Sequence[str]) -> bool:
        """True si ffmpeg codifica de verdad con esos argumentos (p. ej. hay GPU y driver)."""
        try:
            self._run([self.ffmpeg_bin, "-hide_banner", "-v", "error", "-f", "lavfi",
                       "-i", "color=c=black:s=256x256:d=0.2", "-frames:v", "2",
                       *encoder_args, "-f", "null", "-"])
        except (FFmpegError, OSError):
            return False
        return True

    def run(self, args: Sequence[str], cwd: Optional[Path] = None) -> None:
        """`cwd`: carpeta desde la que se ejecuta (rutas relativas en los filtros, p. ej. la
        fuente de `drawtext`: en Windows una ruta absoluta lleva «C:» y rompe el filtro)."""
        self._run([self.ffmpeg_bin, "-hide_banner", "-v", "error", "-y", *args], cwd)

    def black_runs(self, video: Path, min_seconds: float = 0.2, pixel: float = 0.10, start: float = 0.0,
                   length: Optional[float] = None, decoder: Sequence[str] = ()) -> List[Tuple[float, float]]:
        """Tramos (inicio, fin) en s de pantalla negra del vídeo, al fotograma (`blackdetect`,
        en pequeño: es rápido). Vacío si este ffmpeg no puede. Con `start`/`length`, solo ese
        tramo (los tiempos, desde `start`); `decoder`: p. ej. la GPU (si falla, la CPU)."""
        seek = (["-ss", f"{start:g}"] if start > 0 else []) + (["-t", f"{length:g}"] if length is not None else [])
        # Con la CPU, sin el filtro antibloques: para ver si la imagen es negra en pequeño no
        # cambia nada y decodifica un ~11 % más rápido (ver AnalysisSettings.skip_deblock).
        attempts = ([list(decoder)] if decoder else []) + [["-skip_loop_filter", "all"]]
        for options in attempts:
            try:
                result = self._run([self.ffmpeg_bin, "-hide_banner", "-nostats", *options, *seek, "-i", str(video),
                                    "-an", "-vf", f"scale=320:-2,blackdetect=d={min_seconds:g}:pix_th={pixel:g}",
                                    "-f", "null", "-"])
                return parse_black_runs(result.stderr)
            except (FFmpegError, OSError):
                continue                   # la GPU no pudo: con la CPU; si tampoco, sin negros
        return []

    def probe_size(self, video: Path) -> Tuple[int, int]:
        """(ancho, alto) del primer vídeo del archivo."""
        result = self._run([self.ffprobe_bin, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "json", str(video)])
        try:
            stream = json.loads(result.stdout)["streams"][0]
            return int(stream["width"]), int(stream["height"])
        except (KeyError, IndexError, ValueError) as exc:
            raise FFmpegError(f"No se pudo leer el tamaño de {video.name}") from exc

    def probe_frame_rate(self, video: Path) -> float:
        """Fotogramas por segundo del primer vídeo del archivo (p. ej. 60.0)."""
        result = self._run([self.ffprobe_bin, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=avg_frame_rate", "-of", "json", str(video)])
        try:
            num, _, den = json.loads(result.stdout)["streams"][0]["avg_frame_rate"].partition("/")
            rate = float(num) / float(den or 1)
        except (KeyError, IndexError, ValueError, ZeroDivisionError, json.JSONDecodeError) as exc:
            raise FFmpegError(f"No se pudo leer los fotogramas por segundo de {video.name}") from exc
        if rate <= 0:
            raise FFmpegError(f"No se pudo leer los fotogramas por segundo de {video.name}")
        return rate

    def keyframe_gap(self, video: Path, seconds: float = 120.0) -> float:
        """Separación típica (mediana, en s) entre fotogramas clave en los primeros `seconds`.
        0 si no se sabe. OBS suele poner uno cada 1-2 s; otros programas, cada 4-10 s."""
        try:
            result = self._run([self.ffprobe_bin, "-v", "error", "-read_intervals", f"%+{seconds:g}",
                                "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags",
                                "-of", "csv=p=0", str(video)])     # paquetes: sin decodificar nada
        except (FFmpegError, OSError):
            return 0.0
        times = sorted(float(m) for m in _KEY_PACKET.findall(result.stdout))
        gaps = sorted(b - a for a, b in zip(times, times[1:]) if b > a)
        return gaps[len(gaps) // 2] if gaps else 0.0

    def sample_frames(self, video: Path, directory: Path, start: float, length: float, width: int,
                      keyframes_only: bool, every: float = 1.0,
                      decoder: Sequence[str] = (), crop: str = "",
                      corners: Sequence[str] = ()) -> List[Tuple[float, Path]]:
        """PNGs de un tramo del vídeo, a `width` de ancho, con el segundo de cada uno.

        `keyframes_only`: solo los fotogramas clave (no decodifica el resto: muy rápido).
        Si no, uno cada `every` s (decodifica todo el tramo; `decoder`, p. ej. la GPU).
        `crop`: solo esa parte de la imagen (expresión de `crop`). `corners`: otras partes, una junto
        a otra debajo de esa (entre todas, igual de anchas que ella)."""
        directory.mkdir(parents=True, exist_ok=True)
        pattern = directory / "%06d.png"
        rate = "" if keyframes_only else f"fps=1/{every:g},"
        before = (["-skip_frame", "nokey"] if keyframes_only else list(decoder))
        result = self._run([self.ffmpeg_bin, "-hide_banner", "-nostats", "-y", *before,
                            "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(video), "-an",
                            "-vf", f"{rate}scale={width}:-2,{crop_filter(crop, corners)}showinfo", "-fps_mode", "passthrough",
                            str(pattern)])
        times = [start + float(t) for t in _PTS_TIME.findall(result.stderr)]
        images = sorted(directory.glob("*.png"))
        return [(t, image) for t, image in zip(times, images)]

    @staticmethod
    def _run(cmd: Sequence[str], cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
        result = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW,
                                encoding="utf-8", errors="replace", cwd=cwd)
        if result.returncode != 0:
            raise FFmpegError(failure_message(cmd, result.stderr))
        return result


def crop_filter(crop: str, corners: Sequence[str] = ()) -> str:
    """El filtro que deja solo `crop`, con las `corners` pegadas debajo en una fila ("" = todo)."""
    if not crop:
        return ""
    if not corners:
        return f"crop={crop},"
    names = [f"[c{k}]" for k in range(len(corners))]
    parts = [f"split={len(corners) + 1}[m]{''.join(names)}", f"[m]crop={crop}[main]"]
    parts += [f"{name}crop={corner}[p{k}]" for k, (name, corner) in enumerate(zip(names, corners))]
    row = "".join(f"[p{k}]" for k in range(len(corners)))
    parts += [f"{row}hstack={len(corners)}[row]" if len(corners) > 1 else "[p0]null[row]", "[main][row]vstack,"]
    return ";".join(parts)


_KEY_PACKET = re.compile(r"^\s*(-?[\d.]+)\s*,\s*K", re.MULTILINE)
_PTS_TIME = re.compile(r"\bpts_time:\s*(-?[\d.]+)")
_BLACK = re.compile(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)")


def parse_black_runs(log: str) -> List[Tuple[float, float]]:
    """Los tramos negros que `blackdetect` escribe en el registro de ffmpeg."""
    return [(float(a), float(b)) for a, b in _BLACK.findall(log)]
