"""Un fotograma de un vídeo como JPG: la miniatura de los Shorts y montajes que se suben."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from shorts.ffmpeg import FFmpeg, FFmpegError

from .contracts import FrameMaker

MAX_WIDTH = 1280       # YouTube recomienda 1280 px de ancho (en vertical, 720×1280): de sobra


class FFmpegFrameMaker(FrameMaker):
    def __init__(self, ffmpeg: Optional[FFmpeg] = None) -> None:
        self._ffmpeg = ffmpeg or FFmpeg()

    def frame(self, video: Path, second: float, destination: Path) -> Optional[Path]:
        """None si no salió (p. ej. `second` pasado el final): la miniatura es un extra."""
        scale = f"scale='min({MAX_WIDTH},iw)':'min({MAX_WIDTH},ih)':force_original_aspect_ratio=decrease"
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            self._ffmpeg.run(["-ss", f"{max(second, 0):.3f}", "-i", str(video), "-frames:v", "1",
                              "-vf", scale, "-q:v", "2", str(destination)])
        except (FFmpegError, OSError):   # sin miniatura, pero la subida de lo demás sigue
            return None
        return destination if destination.is_file() else None
