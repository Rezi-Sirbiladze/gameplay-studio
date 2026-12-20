"""Lo que se dibuja encima de la línea de tiempo de Pines: volumen y picos. Lógica pura.

- **Volumen**: lo fuerte que suena cada segundo, de 0 (lo más bajo habitual) a 1 (lo más alto).
- **Picos**: cuánto sobresale ese segundo de lo que suena alrededor (lo mismo que usan las
  sugerencias, ver `suggestions.moment_scores`). Una pelea entera con música alta tiene mucho
  volumen pero pocos picos; un golpe o un grito en un tramo tranquilo es un pico.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

from .suggestions import Suggestion, SuggestionSettings, moment_scores

QUIET_PERCENTILE = 0.05     # por debajo de esto cuenta como silencio (0)
LOUD_PERCENTILE = 0.995     # por encima, tope (1): un único estruendo no aplasta el resto


@dataclass(frozen=True)
class IntensityProfile:
    volume: Tuple[float, ...]     # 0..1 por segundo
    peaks: Tuple[float, ...]      # 0..1 por segundo

    @property
    def seconds(self) -> int:
        return len(self.volume)


@dataclass(frozen=True)
class MomentsOverview:
    """Lo que el análisis dice de los momentos del vídeo: sugerencias, perfil de intensidad y
    los segundos en que se murió contra un jefe (para marcarlos en la línea de tiempo)."""
    suggestions: List[Suggestion]
    profile: IntensityProfile
    deaths: Tuple[int, ...] = ()
    segments: Tuple[Tuple[int, int, str], ...] = ()   # (inicio, fin, tipo) de jefes, cinemáticas…


def intensity_profile(loudness_db: Sequence[float], scene: Sequence[float] = (),
                      settings: SuggestionSettings = SuggestionSettings()) -> IntensityProfile:
    if not loudness_db:
        return IntensityProfile((), ())
    ordered = sorted(loudness_db)
    quiet = _percentile(ordered, QUIET_PERCENTILE)
    loud = _percentile(ordered, LOUD_PERCENTILE)
    span = max(loud - quiet, 1e-6)
    volume = tuple(_clamp((db - quiet) / span) for db in loudness_db)
    # Desde el umbral de sugerencia (por debajo es el vaivén normal del sonido) hasta 3 umbrales.
    low, high = settings.min_spike_db, settings.min_spike_db * 3
    peaks = tuple(_clamp((s - low) / (high - low)) for s in moment_scores(loudness_db, scene, settings))
    return IntensityProfile(volume, peaks)


def kind_segments(kinds: Sequence[str], skip: str = "explorar") -> List[Tuple[int, int, str]]:
    """Tramos seguidos del mismo tipo (sin los de `skip`, que es «lo normal» y no se pinta)."""
    out: List[Tuple[int, int, str]] = []
    start = 0
    for second in range(1, len(kinds) + 1):
        if second == len(kinds) or kinds[second] != kinds[start]:
            if kinds[start] != skip:
                out.append((start, second, kinds[start]))
            start = second
    return out


def bucket_max(values: Sequence[float], buckets: int) -> List[float]:
    """Reduce la serie a `buckets` columnas quedándose con el máximo de cada una (así un pico
    de un segundo no desaparece al dibujar dos horas en 800 píxeles)."""
    n = len(values)
    if n == 0 or buckets <= 0:
        return []
    out = []
    for b in range(buckets):
        start = b * n // buckets
        end = max((b + 1) * n // buckets, start + 1)
        out.append(max(values[start:min(end, n)]))
    return out


def _percentile(ordered: Sequence[float], q: float) -> float:
    return ordered[min(int(q * (len(ordered) - 1)), len(ordered) - 1)]


def _clamp(value: float) -> float:
    return min(max(value, 0.0), 1.0)
