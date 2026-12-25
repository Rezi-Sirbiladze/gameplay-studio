"""Cuándo disparas tú, por el contador de balas.

Lógica pura. Rezi (24 dic): «la munición, que si se gasta entre frame y frame significa que estoy
disparando». El sonido no distingue tus disparos de los de otro y no oye todas las armas: en Apex 77,
12 de las 43 veces que bajó el cargador no había ninguna ráfaga oída.
"""
from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

from .kill_feed import TextBox

MAX_GAP = 5                # s entre dos lecturas para compararlas: con más, pudo recargar o cambiar de arma
MAX_SPENT = 40             # balas que caben en ese rato; una bajada mayor es otra arma
SAME_PLACE = 1.0           # altos de letra que se puede mover el número (al pasar de 10 a 9 se recoloca)


def magazine(boxes: Sequence[TextBox]) -> Optional[TextBox]:
    """El número del cargador: el más grande de la esquina (el de la reserva va más pequeño)."""
    numbers = [b for b in boxes if re.fullmatch(r"\d{1,3}", b.text.strip())]
    return max(numbers, key=lambda b: b.height, default=None)


def firing_seconds(readings: Sequence[Tuple[float, Sequence[TextBox]]]) -> List[int]:
    """Los segundos en que se gastan balas: de una lectura a la siguiente el número baja."""
    found = set()
    last: Optional[Tuple[float, TextBox]] = None
    for second, boxes in sorted(readings, key=lambda r: r[0]):
        now = magazine(boxes)
        if now is None:
            continue
        if last is not None and second - last[0] <= MAX_GAP and _same_counter(last[1], now) \
                and 0 < int(last[1].text) - int(now.text) <= MAX_SPENT:
            found.update(range(int(last[0]) + 1, int(second) + 1))
        last = (second, now)
    return sorted(found)


def still_seconds(readings: Sequence[Tuple[float, Sequence[TextBox]]]) -> List[int]:
    """Los segundos en que seguro que no disparas: el cargador sigue igual de una lectura a la siguiente
    (si sube, estás recargando: eso también es pelea)."""
    found = set()
    last: Optional[Tuple[float, TextBox]] = None
    for second, boxes in sorted(readings, key=lambda r: r[0]):
        now = magazine(boxes)
        if now is None:
            continue
        if last is not None and second - last[0] <= MAX_GAP and _same_counter(last[1], now) \
                and int(last[1].text) == int(now.text):
            found.update(range(int(last[0]) + 1, int(second) + 1))
        last = (second, now)
    return sorted(found)


def _same_counter(a: TextBox, b: TextBox) -> bool:
    height = max(a.height, b.height)
    return abs(a.top - b.top) <= SAME_PLACE * height and min(a.height, b.height) >= 0.7 * height \
        and min(abs(a.left - b.left), abs(a.right - b.right)) <= SAME_PLACE * height
