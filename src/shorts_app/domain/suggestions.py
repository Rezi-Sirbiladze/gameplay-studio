"""Momentos candidatos para poner pines, a partir de las señales del análisis. Lógica pura.

Sin voz ni transcripción, lo que delata un momento "bueno" (gracioso, épico, un susto) suele
ser un **pico de volumen respecto a lo que suena alrededor** (golpe, explosión, grito, música
que entra), mejor si a la vez **la imagen cambia mucho**. Se mide contra la mediana local para
que un tramo entero de música alta no cuente como pico. Solo es una ayuda para no ver el vídeo
entero: el pin lo sigue poniendo la persona.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from statistics import median
from typing import List, Sequence


@dataclass(frozen=True)
class SuggestionSettings:
    baseline_window: int = 61     # s: la mediana de este entorno es "lo normal" en ese tramo
    peak_window: int = 3          # s: un pico se mide como el máximo de estos segundos
    min_spike_db: float = 4.0     # dB por encima de lo normal para contar como pico
    scene_weight: float = 6.0     # cuánto suma (en "dB") que la imagen cambie más de lo normal
    min_gap: int = 45             # s entre dos sugerencias
    per_minutes: float = 5.0      # una sugerencia por cada estos minutos de vídeo…
    min_count: int = 5            # …al menos estas (si hay picos)…
    max_count: int = 40           # …y como mucho estas
    skip_edges: int = 20          # s del principio y del final que no se sugieren


@dataclass(frozen=True)
class Suggestion:
    second: int
    score: float                  # dB por encima de lo normal (+ aporte de la imagen)
    kind: str = "explorar"        # qué pasa ahí: valor de `ChapterKind` (jefe, cine, dialogo, explorar)


def with_kinds(suggestions: Sequence[Suggestion], kind_per_second: Sequence[str]) -> List[Suggestion]:
    """Pone a cada sugerencia el tipo de momento de su segundo (sin cambiar el resto)."""
    return [replace(s, kind=kind_per_second[s.second]) if s.second < len(kind_per_second) else s
            for s in suggestions]


def suggest_moments(loudness_db: Sequence[float], scene: Sequence[float] = (),
                    settings: SuggestionSettings = SuggestionSettings()) -> List[Suggestion]:
    s = settings
    n = len(loudness_db)
    if n < 2 * s.skip_edges + s.peak_window:
        return []
    scores = moment_scores(loudness_db, scene, s)
    half = s.peak_window // 2
    peak = [max(scores[max(0, t - half):t + half + 1]) for t in range(n)]

    candidates = sorted(
        (t for t in range(s.skip_edges, n - s.skip_edges)
         if peak[t] >= s.min_spike_db and scores[t] == peak[t]),
        key=lambda t: (-scores[t], t))
    wanted = min(s.max_count, max(s.min_count, int(n / 60 / s.per_minutes)))
    chosen: List[int] = []
    for t in candidates:
        if all(abs(t - c) >= s.min_gap for c in chosen):
            chosen.append(t)
            if len(chosen) == wanted:
                break
    return [Suggestion(t, round(scores[t], 1)) for t in sorted(chosen)]


def moment_scores(loudness_db: Sequence[float], scene: Sequence[float] = (),
                  settings: SuggestionSettings = SuggestionSettings()) -> List[float]:
    """Por segundo: dB por encima de lo normal en su entorno (+ aporte del cambio de imagen)."""
    n = len(loudness_db)
    loud_base = _rolling_median(loudness_db, settings.baseline_window)
    scene_base = _rolling_median(scene, settings.baseline_window) if len(scene) == n else None
    scores = []
    for t in range(n):
        spike = loudness_db[t] - loud_base[t]
        if scene_base is not None:
            spike += settings.scene_weight * max(0.0, scene[t] - scene_base[t])
        scores.append(spike)
    return scores


def _rolling_median(values: Sequence[float], window: int) -> List[float]:
    """Mediana de una ventana centrada. Por bloques para ir rápido en vídeos de horas."""
    n, half = len(values), window // 2
    step = max(1, window // 6)   # la mediana de un entorno de 1 min apenas cambia segundo a segundo
    anchors = {}
    out = []
    for t in range(n):
        anchor = (t // step) * step
        if anchor not in anchors:
            anchors[anchor] = median(values[max(0, anchor - half):anchor + half + 1])
        out.append(anchors[anchor])
    return out
