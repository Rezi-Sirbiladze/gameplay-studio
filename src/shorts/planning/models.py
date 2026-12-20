"""Modelo de un clip planificado."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Sequence, Tuple

Segment = Tuple[int, int]  # (inicio, fin exclusivo) en segundos del vídeo original


class ClipKind(str, Enum):
    BOSS = "jefe"
    CINEMATIC = "cine"
    DIALOGUE = "dialogo"   # conversación dentro del juego (con los botones del diálogo en pantalla)
    ACTION = "accion"


@dataclass(frozen=True)
class Clip:
    """Un Short. Normalmente es un tramo continuo; si `parts` tiene varios tramos,
    el Short los une seguidos (p. ej. un combate saltándose los menús de pausa)."""

    kind: ClipKind
    start: int          # inicio del primer tramo en el vídeo original
    end: int            # fin del último tramo (exclusivo)
    score: float = 0.0  # 0-1 (solo para los de acción)
    parts: Tuple[Segment, ...] = ()

    @property
    def segments(self) -> Tuple[Segment, ...]:
        return self.parts or ((self.start, self.end),)

    @property
    def duration(self) -> int:
        return sum(end - start for start, end in self.segments)

    def overlaps(self, other: "Clip", gap: int = 0) -> bool:
        return not (self.end + gap <= other.start or other.end + gap <= self.start)

    @classmethod
    def from_segments(cls, kind: ClipKind, segments: Sequence[Segment]) -> "Clip":
        ordered = tuple(sorted(segments))
        parts = ordered if len(ordered) > 1 else ()
        return cls(kind, ordered[0][0], ordered[-1][1], parts=parts)
