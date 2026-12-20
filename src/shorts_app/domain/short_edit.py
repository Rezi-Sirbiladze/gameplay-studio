"""Editar un Short ya hecho: moverle el inicio y el fin y volver a cortarlo.

Lógica pura. Un Short de jefe puede estar hecho de varios tramos (el motor se salta los
menús de pausa): al mover el inicio o el fin se conservan los saltos de dentro y solo
cambian el primer y el último tramo (`retime`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from .formatting import format_hms

Range = Tuple[int, int]

MIN_SECONDS = 3            # menos no es un Short
MAX_SECONDS = 180          # YouTube acepta Shorts de hasta 3 min (desde oct. 2024)
LONG_SECONDS = 60          # más de esto se puede, pero se avisa
STEP = 1                   # lo que mueven los botones − / +
_PART = re.compile(r"(\d+(?::\d{2}){0,2})\s*-\s*(\d+(?::\d{2}){0,2})")


@dataclass(frozen=True)
class ShortEdit:
    """El tramo nuevo de un Short. `parts`: los tramos que tenía (vacío = uno seguido)."""

    start: int
    end: int
    parts: Tuple[Range, ...] = ()

    @property
    def segments(self) -> Tuple[Range, ...]:
        return retime(self.parts, self.start, self.end)

    @property
    def duration(self) -> int:
        return sum(end - start for start, end in self.segments)


def retime(parts: Sequence[Range], start: int, end: int) -> Tuple[Range, ...]:
    """Los tramos de dentro de [start, end), con el primero empezando en `start` y el último
    acabando en `end`. Sin tramos (o si ninguno queda dentro), uno solo: (start, end)."""
    inside = [(max(a, start), min(b, end)) for a, b in sorted(parts) if b > start and a < end]
    inside = [(a, b) for a, b in inside if b > a]
    if len(inside) <= 1:
        return ((start, end),)
    inside[0] = (start, inside[0][1])
    inside[-1] = (inside[-1][0], end)
    return tuple(inside)


def check(edit: ShortEdit, video_duration: Optional[int] = None) -> Optional[str]:
    """None si se puede cortar; si no, el motivo en palabras."""
    if edit.start < 0 or edit.end <= edit.start:
        return "El final tiene que ir después del inicio."
    if video_duration is not None and edit.end > video_duration:
        return f"El final pasa del final del vídeo ({format_hms(video_duration)})."
    if edit.duration < MIN_SECONDS:
        return f"Muy corto: al menos {MIN_SECONDS} s."
    if edit.duration > MAX_SECONDS:
        return f"Muy largo: un Short dura como mucho {MAX_SECONDS // 60} min."
    return None


def length_note(edit: ShortEdit) -> str:
    """Lo que se enseña bajo el tramo: duración y, si toca, un aviso."""
    text = f"{format_hms(edit.start)} → {format_hms(edit.end)} · {edit.duration} s"
    if len(edit.segments) > 1:
        text += f" en {len(edit.segments)} tramos (sin los menús de pausa)"
    if LONG_SECONDS < edit.duration <= MAX_SECONDS:
        text += " · más de 1 min: YouTube lo acepta, pero los cortos funcionan mejor"
    return text


def parse_parts(text: str) -> Tuple[Range, ...]:
    """La columna `tramos` del informe («0:41:02-0:41:20 + 0:41:25-0:41:37») en segundos."""
    result = []
    for a, b in _PART.findall(text or ""):
        start, end = _seconds(a), _seconds(b)
        if end > start:
            result.append((start, end))
    return tuple(result)


def format_parts(segments: Sequence[Range]) -> str:
    """Lo contrario de `parse_parts`; un solo tramo no se escribe (como hace el motor)."""
    if len(segments) <= 1:
        return ""
    return " + ".join(f"{format_hms(a)}-{format_hms(b)}" for a, b in segments)


def _seconds(text: str) -> int:
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total
