"""`SpeakerReader`: fotogramas del vídeo completo (una llamada a ffmpeg por Short) + OCR.

Se lee la imagen entera (escalada a un ancho fijo), no una zona: cada juego pone el nombre
en un sitio distinto. El patrón nombre + frase lo busca `domain.speakers`.
`CachedSpeakerReader` guarda lo leído en disco (ver `cached_name_reader`).
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Optional

from ..domain.speakers import rank_speakers, sample_seconds, speaker_pairs
from .cached_name_reader import CachedNameReader
from .contracts import SpeakerReader, TextRecognizer
from .frame_grabber import FrameGrabber, Shot

READ_WIDTH = 1280
CACHE_VERSION = 2     # súbelo si cambia cómo se reconoce a quien habla: lo guardado antes se ignora


class OcrSpeakerReader(SpeakerReader):
    def __init__(self, recognizer: Optional[TextRecognizer], grabber: Optional[FrameGrabber] = None) -> None:
        self._recognizer = recognizer
        self._grabber = grabber or FrameGrabber()

    @property
    def available(self) -> bool:
        return self._recognizer is not None

    def read(self, video: Path, start: float, end: float) -> List[str]:
        if self._recognizer is None:
            return []
        shots = [Shot(second, f"scale={READ_WIDTH}:-2") for second in sample_seconds(start, end)]
        with tempfile.TemporaryDirectory(prefix="shorts_app_personajes_") as tmp:
            images = self._grabber.grab(video, shots, Path(tmp))
            frames = [speaker_pairs(self._recognizer.read(image)) for image in images if image is not None]
        return rank_speakers(frames)


class CachedSpeakerReader(CachedNameReader, SpeakerReader):
    version = CACHE_VERSION
