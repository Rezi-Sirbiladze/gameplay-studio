"""`MissionReader`: las misiones con lo que ya leyó `DeathReader`, más el cartel de superada.

Los títulos salen de los carteles guardados, sin volver a mirar el vídeo. El cartel de «misión
superada» es más pequeño que los de fallo y el buscador rápido (640 px) no lo ve: se lee a más
tamaño, pero solo al final de cada misión, de atrás adelante y parando al encontrarlo (segundos o
un par de minutos, no el vídeo entero). Se guarda por vídeo.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Optional

from shorts.ffmpeg import FFmpeg, FFmpegError

from ..domain.missions import (Mission, find_missions, passed_sign, played, retry_fails, search_spans,
                               skipped_ranges)
from ..domain.montage import Range
from .contracts import DeathReader, MissionReader, TextRecognizer
from .json_cache import JsonCache, file_identity
from .zone_name_reader import png_size

PASS_WIDTH = 960
PASS_EVERY = 0.5           # s entre fotogramas: el cartel entra y se va, y bien solo se lee 1-3 s
PASS_CHUNK = 60            # s de vídeo por llamada a ffmpeg
SKIP_FRAMES = ("-skip_frame", "noref", "-skip_loop_filter", "all")


class OcrMissionReader(MissionReader):
    VERSION = 1

    def __init__(self, recognizer: Optional[TextRecognizer], signs: DeathReader, file: Path,
                 ffmpeg: Optional[FFmpeg] = None) -> None:
        self._recognizer = recognizer
        self._signs = signs
        self._store = JsonCache(file)
        self._ffmpeg = ffmpeg or FFmpeg()

    def ready(self, video: Path) -> bool:
        if self._signs.known(video) is None:
            return False
        return self._recognizer is None or not self._titles(video) or self._store.has(self._key(video))

    def read(self, video: Path) -> None:
        if self._recognizer is None or self.ready(video):
            return
        duration = int(self._ffmpeg.probe_duration(video))
        missions = find_missions(self._signs.signs(video), duration)
        passes = []
        with tempfile.TemporaryDirectory(prefix="shorts_app_misiones_") as tmp:
            for index, span in enumerate(search_spans(missions, self._signs.known(video) or [])):
                found = self._passed_in(video, span, Path(tmp) / str(index))
                passes += [found] if found is not None else []
        self._store.put(self._key(video), {"duracion": duration, "superadas": passes})
        self._store.save()

    def missions(self, video: Path) -> List[Mission]:
        found = self._titles(video)
        # Sin haber buscado las superadas no se sabe cuál se dejó a medias: se enseñan todas.
        return played(found, self._every_fail(video), self.passes(video)) if self._store.has(self._key(video)) else found

    def fails(self, video: Path) -> List[int]:
        return retry_fails(self._titles(video), self._signs.known(video) or [])

    def passes(self, video: Path) -> List[int]:
        return [int(s) for s in self._entry(video).get("superadas", [])]

    def skipped(self, video: Path) -> List[Range]:
        if not self._store.has(self._key(video)):
            return []
        return skipped_ranges(self._titles(video), self._every_fail(video), self.passes(video))

    # --- privados -------------------------------------------------------------------------
    def _titles(self, video: Path) -> List[Mission]:
        signs = self._signs.signs(video)
        last = int(max((s for s, _ in signs), default=0)) + 1      # sin la duración: hasta el último cartel
        return find_missions(signs, int(self._entry(video).get("duracion", last)))

    def _every_fail(self, video: Path) -> List[int]:
        return sorted(self.fails(video) + (self._signs.known(video) or []))

    def _passed_in(self, video: Path, span: Range, directory: Path) -> Optional[int]:
        """El primer segundo en que se lee el cartel de superada del tramo, buscando desde el final."""
        start, end = span
        while end > start:
            begin = max(start, end - PASS_CHUNK)
            try:
                shots = self._ffmpeg.sample_frames(video, directory / str(begin), begin, end - begin, PASS_WIDTH,
                                                   False, PASS_EVERY, SKIP_FRAMES)
            except (FFmpegError, OSError):
                shots = []
            seen = None
            for second, image in reversed(shots):
                if passed_sign(self._recognizer.read(image), png_size(image)[1]):
                    seen = int(second)
                elif seen is not None:
                    return seen
            if seen is not None:
                return seen
            for _, image in shots:
                image.unlink(missing_ok=True)
            end = begin
        return None

    def _entry(self, video: Path) -> dict:
        return self._store.get(self._key(video)) or {}

    def _key(self, video: Path) -> str:
        return f"v{self.VERSION}|{file_identity(video)}"
