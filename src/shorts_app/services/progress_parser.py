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
_KILLS = re.compile(r"^Tus bajas: (\d+)/(\d+) trozos leídos")
_VOICE = re.compile(r"^Tu voz: (\d{1,3}) %$")
# Acaba un paso y lo siguiente no dice nada hasta que termina: se cuenta qué viene ahora, sin
# porcentaje. Un «100 %» quieto parece colgado (Rezi, 25 dic, Apex 78: media hora así).
_CHOOSING = "Eligiendo los mejores momentos…"
_STAGES = (("Buscando tus bajas", "Leyendo tus bajas en pantalla…"), ("Pasando tu voz a texto", "Pasando tu voz a texto…"),
           ("Usando el análisis guardado", "Usando el análisis guardado…"), ("Trozos hechos:", "Terminando el análisis…"),
           ("Voz pasada a texto", _CHOOSING), ("Tus bajas:", _CHOOSING), ("Tu voz: usando", _CHOOSING),
           ("Uniendo ", "Uniendo los trozos…"))
_AFTER_STEP = {"Quitando negros": "Montando: efectos…", "Efectos": "Montando: uniendo los trozos…",
               "Transiciones": "Montando: uniendo los trozos…"}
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
            percent = int(match.group(1))
            return Progress(f"{self._prefix}Analizando el vídeo…", percent) if percent < 100 \
                else Progress(f"{self._prefix}Terminando el análisis…", None)
        if match := _KILLS.match(text):
            done, total = int(match.group(1)), max(1, int(match.group(2)))
            return Progress(f"{self._prefix}Leyendo tus bajas: {done} de {total}", int(100 * done / total)) \
                if done < total else Progress(f"{self._prefix}{_CHOOSING}", None)
        if match := _VOICE.match(text):
            percent = int(match.group(1))
            return Progress(f"{self._prefix}Pasando tu voz a texto…", percent if percent < 100 else None)
        for start, stage in _STAGES:
            if text.startswith(start):
                return Progress(f"{self._prefix}{stage}", None)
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
            if done >= total and label in _AFTER_STEP:
                return Progress(_AFTER_STEP[label], None)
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
