"""Convierte las líneas que imprime el motor en un `Progress` para la barra.

Se basa en los mensajes de `shorts.pipeline` y `shorts.analysis.video_analyzer` (los
clips se generan en paralelo: cada línea `h:mm:ss (N s) -> archivo` o `ERROR en …` es un clip
TERMINADO, en cualquier orden). Si el
motor cambia sus textos, la barra pasa a indeterminada, pero el log se sigue viendo.
"""
from __future__ import annotations

import re
from typing import Optional

from ..domain import Progress

_VIDEO = re.compile(r"^\[(\d+)/(\d+)\]\s+(.+)$")
_ANALYSIS_PERCENT = re.compile(r"^(\d{1,3}) %$")
_CLIPS = re.compile(r"^Clips:\s+(.+)$")
_CLIP_COUNT = re.compile(r"(\d+)\s+\w+")
_CLIP_LINE = re.compile(r"^\d+:\d{2}:\d{2} \(\d+ s\) -> (.+)$")   # clip terminado
_CLIP_ERROR = re.compile(r"^ERROR en (.+?):")                         # clip fallido (cuenta como hecho)
_ENCODER = re.compile(r"^Codificador:\s+(\S+)")
_STEP = re.compile(r"^Paso: (.+?) \((\d+)/(\d+)\)$")            # paso de un programa por partes (montajes)
_STEP_START = re.compile(r"^Montando (\d+) trozos")


class ProgressParser:
    """Con estado: recuerda el vídeo actual y cuántos clips lleva."""

    def __init__(self) -> None:
        self._video = ""
        self._prefix = ""
        self._total_clips = 0
        self._done_clips = 0
        self._encoder = ""

    def feed(self, line: str) -> Optional[Progress]:
        text = line.strip()
        if not text:
            return None
        if match := _VIDEO.match(text):
            number, total, name = match.groups()
            self._video = name
            self._prefix = f"Vídeo {number} de {total} · " if total != "1" else ""
            self._total_clips = self._done_clips = 0
            self._encoder = ""
            return Progress(f"{self._prefix}Preparando {name}", None)
        if text.startswith("Duración:"):
            return Progress(f"{self._prefix}Analizando el vídeo…", 0)
        if match := _ANALYSIS_PERCENT.match(text):
            return Progress(f"{self._prefix}Analizando el vídeo…", min(int(match.group(1)), 100))
        if text.startswith("Usando el análisis guardado"):
            return Progress(f"{self._prefix}Usando el análisis guardado", 100)
        if match := _CLIPS.match(text):
            self._total_clips = sum(int(n) for n in _CLIP_COUNT.findall(match.group(1)))
            return Progress(f"{self._prefix}{self._total_clips} clips encontrados", 0)
        if match := _ENCODER.match(text):
            self._encoder = match.group(1)
            return Progress(f"{self._prefix}Generando {self._total_clips} clips con {self._encoder}…", 0)
        if _CLIP_LINE.match(text) or _CLIP_ERROR.match(text):
            self._done_clips += 1
            return self._clip_progress()
        if match := _STEP_START.match(text):
            return Progress(f"Montando {match.group(1)} trozos: efectos…", 0)
        if match := _STEP.match(text):
            label, done, total = match.group(1), int(match.group(2)), max(1, int(match.group(3)))
            return Progress(f"Montando: {label.lower()} {done} de {total}", min(100, int(100 * done / total)))
        if text.startswith("Terminado:"):
            return Progress("Terminado", 100)
        return None

    def _clip_progress(self) -> Progress:
        encoder = f" ({self._encoder})" if self._encoder else ""
        stage = f"{self._prefix}{self._done_clips} de {self._total_clips or '?'} clips hechos{encoder}"
        if not self._total_clips:
            return Progress(stage, None)
        return Progress(stage, min(100, int(100 * self._done_clips / self._total_clips)))
