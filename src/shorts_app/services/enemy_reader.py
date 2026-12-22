"""`EnemyReader`: fotogramas del vídeo completo (una llamada a ffmpeg por Short) + OCR.

Se lee la imagen entera: el nombre del enemigo flota sobre él y puede estar en cualquier sitio.
Cuál de los textos es el enemigo lo decide `domain.enemies`.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Optional

from ..domain.enemies import SAMPLES_PER_SHORT, floating_names, rank_enemies
from ..domain.speakers import sample_seconds
from .cached_name_reader import CachedNameReader
from .contracts import EnemyReader, TextRecognizer
from .frame_grabber import FrameGrabber, Shot

READ_WIDTH, READ_HEIGHT = 1920, 1080     # el nombre es letra pequeña: con 1280 px se pierde
CACHE_VERSION = 1


class OcrEnemyReader(EnemyReader):
    def __init__(self, recognizer: Optional[TextRecognizer], grabber: Optional[FrameGrabber] = None) -> None:
        self._recognizer = recognizer
        self._grabber = grabber or FrameGrabber()

    @property
    def available(self) -> bool:
        return self._recognizer is not None

    def read(self, video: Path, start: float, end: float) -> List[str]:
        if self._recognizer is None:
            return []
        fit = (f"scale={READ_WIDTH}:{READ_HEIGHT}:force_original_aspect_ratio=decrease,"
               f"pad={READ_WIDTH}:{READ_HEIGHT}")
        shots = [Shot(second, fit) for second in sample_seconds(start, end, SAMPLES_PER_SHORT)]
        with tempfile.TemporaryDirectory(prefix="shorts_app_enemigos_") as tmp:
            images = self._grabber.grab(video, shots, Path(tmp))
            frames = [floating_names(self._recognizer.read(image), READ_WIDTH, READ_HEIGHT)
                      for image in images if image is not None]
        return rank_enemies(frames)


class CachedEnemyReader(CachedNameReader, EnemyReader):
    version = CACHE_VERSION
