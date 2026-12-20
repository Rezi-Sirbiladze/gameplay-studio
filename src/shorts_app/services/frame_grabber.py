"""Sacar varios fotogramas de un vídeo con UNA sola llamada a ffmpeg.

Cada fotograma es una entrada con búsqueda rápida (`-ss` antes de `-i`) y su propia cadena de
filtros (escalar, recortar…); todos salen en la misma llamada. Lo usan los lectores de texto
(nombres de jefe, quién habla) para no lanzar un ffmpeg por fotograma.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

from shorts.ffmpeg import FFmpeg, FFmpegError


@dataclass(frozen=True)
class Shot:
    second: float
    filters: str          # cadena de filtros de ffmpeg para ese fotograma («scale=1280:-2,…»)


class FrameGrabber:
    def __init__(self, ffmpeg: Optional[FFmpeg] = None) -> None:
        self._ffmpeg = ffmpeg or FFmpeg()

    def grab(self, video: Path, shots: Sequence[Shot], directory: Path) -> List[Optional[Path]]:
        """Un PNG por `shot` en `directory` (None si ese no salió, p. ej. pasado el final)."""
        if not shots:
            return []
        directory.mkdir(parents=True, exist_ok=True)
        inputs: List[str] = []
        filters: List[str] = []
        outputs: List[str] = []
        images = [directory / f"{i}.png" for i in range(len(shots))]
        for i, (shot, image) in enumerate(zip(shots, images)):
            inputs += ["-ss", f"{shot.second:.3f}", "-i", str(video)]
            filters.append(f"[{i}:v]{shot.filters}[o{i}]")
            outputs += ["-map", f"[o{i}]", "-frames:v", "1", str(image)]
        try:
            self._ffmpeg.run([*inputs, "-filter_complex", ";".join(filters), *outputs])
        except FFmpegError:
            return [None] * len(shots)
        return [image if image.is_file() else None for image in images]


def pad_filter(padding: int) -> str:
    """Margen negro alrededor: el lector de texto no ve bien lo que toca el borde."""
    return f"pad=iw+{2 * padding}:ih+{2 * padding}:{padding}:{padding}"
