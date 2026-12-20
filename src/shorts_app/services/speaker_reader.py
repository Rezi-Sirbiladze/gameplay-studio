"""`SpeakerReader`: fotogramas del vídeo completo (una llamada a ffmpeg por Short) + OCR.

Se lee la imagen entera (escalada a un ancho fijo), no una zona: cada juego pone el nombre
en un sitio distinto. El patrón nombre + frase lo busca `domain.speakers`.
`CachedSpeakerReader` guarda lo leído en disco para no repetirlo al volver a abrir la app.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Optional

from ..domain.speakers import rank_speakers, sample_seconds, speaker_pairs
from .contracts import SpeakerReader, TextRecognizer
from .frame_grabber import FrameGrabber, Shot
from .json_cache import JsonCache, file_identity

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


class CachedSpeakerReader(SpeakerReader):
    """Decorador: lo leído se guarda en un JSON (vídeo + tamaño + tramo → nombres)."""

    def __init__(self, inner: SpeakerReader, file: Path) -> None:
        self._inner = inner
        self._store = JsonCache(file)

    @property
    def available(self) -> bool:
        return self._inner.available

    def read(self, video: Path, start: float, end: float) -> List[str]:
        key = f"v{CACHE_VERSION}|{file_identity(video)}|{start:g}|{end:g}"
        if not self._store.has(key):
            self._store.put(key, self._inner.read(video, start, end))
            self._store.save()
        return list(self._store.get(key))
