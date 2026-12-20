"""De pines (segundos marcados a mano) a tramos de vídeo. Lógica pura.

Para cada pin:

1. **Buscar el momento** (si hay análisis): el segundo más "fuerte" a ± `search` s del pin
   (pico de volumen respecto a lo normal en su entorno, más el cambio de imagen; ver
   `suggestions.moment_scores`). Así no hace falta clavar el pin en el segundo exacto.
   Si no hay ningún pico claro cerca, manda el pin.
2. **Ventana:** desde `antes` s antes del primero de (pin, momento) hasta `después` s
   después del último.
3. **Reacción:** si tras el final sigue sonando por encima de lo normal (la pelea o la
   carcajada no ha acabado), se alarga hasta `REACTION_EXTRA` s.
4. **Cortes de plano** (si hay análisis): inicio y fin al corte más cercano (± `SNAP_SEARCH` s),
   sin dejar nunca fuera el pin ni el momento.

Las ventanas que se solapan se unen; ningún clip pasa de `MAX_CLIP` s.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from .suggestions import SuggestionSettings, moment_scores

Segment = Tuple[int, int]  # (inicio, fin exclusivo) en segundos

SNAP_SEARCH = 3       # segundos alrededor del borde ideal donde buscar un corte
MIN_CLIP = 5          # un clip más corto no compensa
MAX_CLIP = 60         # ni más largo que esto (límite de un Short)
REACTION_DB = 3.0     # "sigue pasando algo": volumen por encima de lo normal en esto
REACTION_EXTRA = 8    # como mucho se alarga esto el final
UNBOUNDED = 10 ** 9   # "sin final conocido"


@dataclass(frozen=True)
class PinSignals:
    """Lo que el análisis guardado aporta para colocar el clip. Todo es opcional."""

    loudness_db: Sequence[float] = ()
    scene: Sequence[float] = ()
    cuts: Sequence[float] = ()
    scores: List[float] = field(default_factory=list)   # se calcula una vez

    @classmethod
    def build(cls, loudness_db: Sequence[float] = (), scene: Sequence[float] = (),
              cuts: Sequence[float] = ()) -> "PinSignals":
        scores = moment_scores(loudness_db, scene, SuggestionSettings()) if loudness_db else []
        return cls(loudness_db, scene, cuts, scores)


@dataclass(frozen=True)
class PlannedPin:
    pin: float
    moment: int               # segundo del momento elegido (== pin si no se buscó o no había pico)
    segment: Segment


def plan_pins(pins: Sequence[float], before: int, after: int, duration: Optional[int] = None,
              signals: Optional[PinSignals] = None, search: int = 0, snap: bool = True) -> List[PlannedPin]:
    """Un `PlannedPin` por pin (sin unir), para poder explicar qué se hizo con cada uno.

    `duration` None = duración desconocida (vista previa): las ventanas no se recortan al final.
    """
    signals = signals or PinSignals()
    if duration is None:
        duration = UNBOUNDED
    planned = []
    for pin in sorted(pins):
        pin_s = int(pin)
        if pin_s >= duration:
            continue   # fuera del vídeo (ver `pins_outside`)
        moment = _find_moment(pin_s, signals.scores, search) if search and signals.scores else pin_s
        lo, hi = min(pin_s, moment), max(pin_s, moment)
        start, end = max(0, lo - before), min(duration, hi + after + 1)
        if signals.scores:
            end = _extend_reaction(end, signals.scores, duration)
        start, end = _cap(start, end, lo, hi)
        if snap and signals.cuts:
            # Los cortes no pueden alargar el clip por encima de MAX_CLIP.
            if start > 0:
                start = _nearest_cut(signals.cuts, start, low=max(0, end - MAX_CLIP), high=lo)
            if end < duration:
                end = _nearest_cut(signals.cuts, end, low=hi + 1, high=min(duration, start + MAX_CLIP))
        planned.append(PlannedPin(pin, moment, (start, end)))
    return planned


def pins_outside(pins: Sequence[float], duration: int) -> List[float]:
    """Pines que caen después del final del vídeo (no se pueden recortar)."""
    return [p for p in sorted(pins) if int(p) >= duration]


def merge_segments(planned: Sequence[PlannedPin]) -> List[Segment]:
    merged: List[Segment] = []
    for start, end in sorted(p.segment for p in planned):
        if merged and start <= merged[-1][1] and max(merged[-1][1], end) - merged[-1][0] <= MAX_CLIP:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        elif merged and start < merged[-1][1]:
            merged.append((merged[-1][1], end))   # no cabe junto: sigue donde acaba el anterior
        else:
            merged.append((start, end))
    return [(s, e) for s, e in merged if e - s >= MIN_CLIP]


def plan_pin_segments(pins: Sequence[float], before: int, after: int, duration: Optional[int] = None,
                      cuts: Optional[Sequence[float]] = None) -> List[Segment]:
    """Atajo sin búsqueda: ventana fija (+ cortes de plano si se dan)."""
    signals = PinSignals(cuts=cuts or ())
    return merge_segments(plan_pins(pins, before, after, duration, signals))


def _find_moment(pin: int, scores: Sequence[float], search: int) -> int:
    lo, hi = max(0, pin - search), min(len(scores) - 1, pin + search)
    if lo > hi:
        return pin
    best = max(range(lo, hi + 1), key=lambda t: (scores[t], -abs(t - pin)))
    return best if scores[best] >= SuggestionSettings().min_spike_db else pin


def _extend_reaction(end: int, scores: Sequence[float], duration: int) -> int:
    limit = min(duration, end + REACTION_EXTRA, len(scores))
    while end < limit and scores[end - 1] >= REACTION_DB:
        end += 1
    return end


def _cap(start: int, end: int, lo: int, hi: int) -> Segment:
    if end - start <= MAX_CLIP:
        return start, end
    # Se recorta por donde sobra, sin perder el pin ni el momento.
    start = max(start, min(lo, end - MAX_CLIP))
    return start, min(end, start + MAX_CLIP)


def _nearest_cut(cuts: Sequence[float], target: int, low: int, high: int) -> int:
    candidates = [s for s in range(max(low, target - SNAP_SEARCH), min(high, target + SNAP_SEARCH) + 1)
                  if 0 <= s < len(cuts) and cuts[s] > 0]
    return min(candidates, key=lambda s: (abs(s - target), s)) if candidates else target
