"""Une varios clips ya codificados en un solo vídeo (los montajes).

Primero sin recodificar (concat de ffmpeg con `-c copy`: segundos aunque el vídeo dure
minutos). Si falla, p. ej. porque un trozo salió con otro codificador (respaldo de CPU), se
recodifica todo con el codificador que se le pase. Igual que `ClipRenderer`, escribe a
`<nombre>.parcial.mp4` y renombra al terminar: cancelar no deja un montaje a medias.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Sequence

from ..ffmpeg import FFmpeg, FFmpegError
from .encoders import VideoEncoder
from .renderer import partial_path

LIST_NAME = "lista.txt"


class ClipJoiner:
    def __init__(self, ffmpeg: FFmpeg, encoder: VideoEncoder, audio_bitrate: str = "160k") -> None:
        self._ffmpeg = ffmpeg
        self._encoder = encoder
        self._audio_bitrate = audio_bitrate

    def join(self, parts: Sequence[Path], destination: Path, work_dir: Path) -> bool:
        """Une `parts` en orden. Devuelve True si hizo falta recodificar.

        `work_dir`: carpeta temporal donde dejar la lista de ffmpeg (la borra quien la creó)."""
        if not parts:
            raise ValueError("No hay trozos que unir.")
        work_dir.mkdir(parents=True, exist_ok=True)
        listing = work_dir / LIST_NAME
        listing.write_text("".join(f"file '{_escape(p)}'\n" for p in parts), encoding="utf-8")
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = partial_path(destination)
        reencoded = False
        try:
            try:
                self._ffmpeg.run(self.copy_command(listing, partial))
            except FFmpegError:
                reencoded = True
                self._ffmpeg.run(self.reencode_command(listing, partial))
            os.replace(partial, destination)
        except (FFmpegError, OSError):
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
            raise
        return reencoded

    @staticmethod
    def copy_command(listing: Path, destination: Path) -> list:
        return ["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy",
                "-movflags", "+faststart", str(destination)]

    def reencode_command(self, listing: Path, destination: Path) -> list:
        return ["-f", "concat", "-safe", "0", "-i", str(listing), *self._encoder.args(),
                "-c:a", "aac", "-b:a", self._audio_bitrate, "-movflags", "+faststart", str(destination)]


def _escape(path: Path) -> str:
    """Ruta absoluta para la lista de concat (las comillas simples se escapan así: '\\'')."""
    return str(path.resolve()).replace("\\", "/").replace("'", "'\\''")
