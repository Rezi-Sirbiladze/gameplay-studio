"""Cuándo le das a alguien, por un marcador que solo sube (el daño hecho, los puntos).

Lógica pura. Muchos juegos de disparos llevan en una esquina lo que has hecho en la partida; en Apex, el
daño, justo encima del registro de bajas. Sube cada vez que aciertas, también con granadas o con armas cuyo
cargador no se lee. No se pide cuál es: es el número fijo en un sitio que sube y casi nunca baja (al
empezar otra partida vuelve a cero).
"""
from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

from .kill_feed import TextBox

MAX_GAP = 5                # s entre dos lecturas para saber cuándo ha subido
MAX_ICON = 2               # cifras de más que puede dar el dibujo de al lado («✶498» se lee «1498»)
RESET_READINGS = 3         # lecturas seguidas por debajo: es otra partida, no una errata
MIN_RISES = 5              # subidas para fiarse de que un número es un marcador…
RISING = 0.8               # …y de cada cien cambios, los que tienen que ser subidas
SAME_PLACE = 0.6           # altos de letra que se puede mover (va pegado a la derecha)

Box = Tuple[float, TextBox]
Reading = Tuple[float, int]


def hit_seconds(readings: Sequence[Tuple[float, Sequence[TextBox]]]) -> List[int]:
    """Los segundos en que sube el marcador. [] si ningún número de la zona se comporta como uno."""
    best: List[Tuple[Reading, Reading]] = []
    for place in _places(readings):
        values = [(second, _digits(box.text)) for second, box in place]
        rises, drops = _rises(values)
        if len(rises) >= MIN_RISES and len(rises) >= RISING * (len(rises) + drops) and len(rises) > len(best):
            best = rises
    return sorted({s for (before, _), (after, _) in best if after - before <= MAX_GAP
                   for s in range(int(before) + 1, int(after) + 1)})


def _digits(text: str) -> str:
    """Las cifras si el texto es un número, quizá con el dibujo de al lado leído como una letra («￥458»).
    "" en «+112 RP», «0/22» o «12:30», que son otra cosa."""
    found = re.fullmatch(r"[^\d+/:%.,-]{0,2}(\d{1,7})[^\d+/:%.,-]{0,2}", text.strip())
    return found.group(1) if found else ""


def _places(readings: Sequence[Tuple[float, Sequence[TextBox]]]) -> List[List[Box]]:
    """Los números de la zona, agrupados por sitio: misma altura y mismo borde derecho."""
    places: List[List[Box]] = []
    for second, boxes in sorted(readings, key=lambda r: r[0]):
        for box in boxes:
            if not _digits(box.text):
                continue
            place = next((p for p in places if _same_place(p[0][1], box)), None)
            if place is None:
                places.append([(second, box)])
            elif place[-1][0] < second:
                place.append((second, box))
    return places


def _same_place(a: TextBox, b: TextBox) -> bool:
    reach = SAME_PLACE * max(a.height, b.height)
    return abs((a.top + a.bottom) - (b.top + b.bottom)) / 2 <= reach and abs(a.right - b.right) <= reach


def _rises(values: Sequence[Tuple[float, str]]) -> Tuple[List[Tuple[Reading, Reading]], int]:
    """Las subidas `(lectura de antes, la de ahora)` y cuántas veces ha vuelto a empezar."""
    rises: List[Tuple[Reading, Reading]] = []
    drops, last = 0, None      # type: int, Optional[Reading]
    below: List[Tuple[float, str]] = []
    for index, (second, digits) in enumerate(values):
        value = int(digits) if last is None else _reading_of(digits, last[1])
        if value is None:
            below.append((second, digits))
            if len(below) >= RESET_READINGS:
                drops, last, below = drops + 1, (second, int(digits)), []
            continue
        below = []
        if last is not None and value > last[1]:
            following = values[index + 1][1] if index + 1 < len(values) else digits
            if _reading_of(following, value) is None:
                continue                        # la siguiente es menor: un número mal leído
            rises.append((last, (second, value)))
        last = (second, value)
    return rises, drops


def _reading_of(digits: str, floor: int) -> Optional[int]:
    """El número sin las cifras que pone el dibujo: el menor que no baja de `floor`. None: es menor."""
    options = [int(digits[cut:]) for cut in range(min(MAX_ICON, len(digits) - 1) + 1)]
    return min((v for v in options if v >= floor), default=None)
