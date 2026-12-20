"""Puntuación de cinemáticas y diálogos: cuál funciona mejor suelto, como Short.

Lógica pura. Un Short se ve sin el resto del vídeo, así que pesa sobre todo el
CONTEXTO: una escena entera se entiende; el primer trozo de una escena larga,
algo; un trozo de en medio, poco. Después, volumen, movimiento y duración.
"""
from __future__ import annotations

from dataclasses import replace
from enum import Enum
from typing import Sequence

from ..config import ScoringSettings
from .models import Clip


class SceneContext(float, Enum):
    """Cuánto se entiende el clip sin haber visto lo de antes."""

    WHOLE = 1.0    # la escena entera
    OPENING = 0.6  # el primer trozo de una escena larga
    MIDDLE = 0.3   # un trozo de en medio o del final


class SceneScorer:
    def __init__(self, settings: ScoringSettings) -> None:
        self._s = settings

    def rate(self, clip: Clip, context: SceneContext,
             loudness_ranks: Sequence[float], motion_ranks: Sequence[float]) -> Clip:
        """El mismo clip con su puntuación (0-1).

        `loudness_ranks` y `motion_ranks` son el percentil de cada segundo dentro del propio
        vídeo (ver `action.percentile_ranks`): así no depende del volumen general del vídeo.
        """
        s = self._s
        score = (s.scene_weight_context * context.value
                 + s.scene_weight_loudness * _mean(loudness_ranks, clip)
                 + s.scene_weight_motion * _mean(motion_ranks, clip)
                 + s.scene_weight_length * self.length_fit(clip.duration))
        return replace(clip, score=round(score, 4))

    def length_fit(self, seconds: int) -> float:
        """1 dentro de la duración cómoda; baja en proporción fuera de ella."""
        if seconds < self._s.scene_ideal_min:
            return max(seconds, 0) / self._s.scene_ideal_min
        if seconds > self._s.scene_ideal_max:
            return self._s.scene_ideal_max / seconds
        return 1.0


def _mean(values: Sequence[float], clip: Clip) -> float:
    picked = [values[i] for start, end in clip.segments for i in range(start, min(end, len(values)))]
    return sum(picked) / len(picked) if picked else 0.0
