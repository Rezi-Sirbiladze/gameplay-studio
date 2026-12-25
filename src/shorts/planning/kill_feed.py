"""El registro de bajas (*kill feed*): quién derriba a quién, y tú a un lado o al otro.

Lógica pura. Casi todos los juegos de disparos lo ponen en una esquina: «Tú [arma] Rival». Rezi (24 dic,
Apex 77): «cuando mi nombre está a la izquierda hice nock/kill y cuando está a la derecha es que me
mataron o me noquearon». Tu nombre no se pide: es el que sale a la izquierda del rival justo cuando
el aviso del centro dice que lo has derribado tú.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from .kills import MIN_RIVAL, SAME_DOWN, SAME_KILL, Kill, alike, compact

SAME_LINE = 0.6            # dos textos son de la misma línea si se separan menos que esta parte de su alto
ICON_GAP = 0.25            # entre un nombre y otro va el dibujo del arma: al menos este hueco (en altos de letra;
                           # parte del dibujo se lee a veces como letras y el hueco se queda en nada)
NAME_LENGTH = 3            # letras: un nombre más corto se confunde con cualquier cosa
NAME_VOTES = 2             # veces que tiene que salir tu nombre junto a un aviso de baja tuya
NAME_REACH = 8             # s: la línea sale a la vez que el aviso y dura unos segundos
SAME_NOTICE = 4            # s: una baja del registro y otra del centro con el rival mal leído son la misma. Si
                           # la del centro es de antes, hasta `SAME_KILL`: lo que sale ahora es el remate
STANDING = 2               # lecturas seguidas sin el aviso de estar en el suelo: te han levantado


@dataclass(frozen=True)
class TextBox:
    """Un texto leído y dónde está (en píxeles de la imagen leída)."""
    text: str
    left: float = 0.0
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0

    @property
    def height(self) -> float:
        return max(1.0, self.bottom - self.top)


@dataclass(frozen=True)
class FeedLine:
    left: str              # quién lo hace (compacto)
    right: str             # a quién


FeedReading = Tuple[float, Sequence[FeedLine]]


def feed_lines(boxes: Sequence[TextBox]) -> List[FeedLine]:
    """Las líneas con dos nombres y un hueco (el arma) en medio. «Fulano: gracias» o «Fulano ha
    entrado» son un solo texto seguido y no cuentan."""
    rows: List[List[TextBox]] = []
    for box in sorted(boxes, key=lambda b: b.top + b.height / 2):
        middle = box.top + box.height / 2
        row = next((r for r in rows if abs(r[0].top + r[0].height / 2 - middle) <= SAME_LINE * r[0].height), None)
        if row is None:
            rows.append([box])
        else:
            row.append(box)
    found = []
    for row in rows:
        row.sort(key=lambda b: b.left)
        gaps = [(b.left - a.right, k) for k, (a, b) in enumerate(zip(row, row[1:]), start=1)]
        if not gaps or max(gaps)[0] < ICON_GAP * row[0].height or any(":" in b.text for b in row):
            continue
        cut = max(gaps)[1]
        left = compact("".join(b.text for b in row[:cut]))
        right = compact(re.sub(r"\+\s*\d+.*$", "", "".join(b.text for b in row[cut:])))
        if len(left) >= MIN_RIVAL and len(right) >= MIN_RIVAL:
            found.append(FeedLine(left, right))
    return found


def player_name(readings: Sequence[FeedReading], kills: Sequence[Kill]) -> str:
    """Tu nombre: el que más veces sale a la izquierda de un rival cuando el centro de la pantalla
    dice que lo has derribado tú. "" si no se repite (el juego no tiene registro, o está en otro sitio)."""
    votes: Counter = Counter()
    for kill in kills:
        near = {line.left for second, lines in readings if abs(second - kill.second) <= NAME_REACH
                for line in lines if len(line.left) >= NAME_LENGTH and alike(line.right, kill.rival)}
        votes.update(near)
    if not votes:
        return ""
    # El dibujo del arma se lee a veces como letras pegadas al nombre («reziarp»): esas también le votan.
    total = {name: sum(n for other, n in votes.items() if other.startswith(name)) for name in votes}
    best = max(total, key=lambda name: (votes[name], total[name]))
    return best if total[best] >= NAME_VOTES else ""


def _is(name: str, text: str) -> bool:
    """El nombre, aunque el lector le pegue el dibujo del rango delante o el del arma detrás."""
    return 0 <= text.find(name) <= 1 and len(text) <= len(name) + 4


def feed_kills(readings: Sequence[FeedReading], name: str) -> List[Kill]:
    """Tus bajas según el registro: el derribo y el remate del mismo rival son una."""
    return _once([(s, line.right) for s, lines in readings for line in lines
                  if _is(name, line.left) and not _is(name, line.right)], SAME_KILL)


def feed_falls(readings: Sequence[FeedReading], name: str) -> List[Kill]:
    """Cuándo te tumban y quién."""
    return _once([(s, line.left) for s, lines in readings for line in lines
                  if _is(name, line.right) and not _is(name, line.left)], SAME_KILL)


def _once(found: Sequence[Tuple[float, str]], reach: int) -> List[Kill]:
    kept: List[Kill] = []
    last: List[float] = []
    for second, who in sorted(found, key=lambda f: f[0]):
        same = next((i for i in range(len(kept) - 1, -1, -1)
                     if second - last[i] <= reach and alike(who, kept[i].rival)), None)
        if same is None:
            kept.append(Kill(int(second), who))
            last.append(second)
        else:
            last[same] = second
    return kept


def with_feed_kills(kills: Sequence[Kill], fed: Sequence[Kill]) -> List[Kill]:
    """Las del centro más las que solo salen en el registro (rematar al que tumbó un compañero)."""
    result = list(kills)
    free = [k for k in kills if not any(_same_kill(k, f) for f in fed)]
    for new in fed:
        if any(_same_kill(k, new) for k in kills):
            continue
        misread: Optional[Kill] = next((k for k in free if k.second - SAME_NOTICE <= new.second <= k.second + SAME_KILL),
                                       None)
        if misread is None:
            result.append(new)
        else:
            free.remove(misread)
            result[result.index(misread)] = replace(misread, rival=new.rival)
    return sorted(result, key=lambda k: k.second)


def with_feed_falls(downs: Sequence[int], fed: Sequence[Kill], on_the_floor: Dict[float, bool]) -> List[int]:
    """Las caídas del aviso más las que solo da el registro. Si acabas de caer, otra línea sobre ti
    es que te rematan; salvo que entre las dos ya no estuvieras en el suelo (Apex 77, 2:08:43 y 2:08:55:
    le levantan y le vuelven a tumbar a los 12 s). `on_the_floor`: por segundo leído, si salía el aviso."""
    falls = sorted(downs)
    for fall in fed:
        near = [t for t in falls if abs(t - fall.second) <= SAME_DOWN]
        before = [t for t in near if t <= fall.second - SAME_NOTICE]
        if not near or (len(before) == len(near) and _stood_up(max(before), fall.second, on_the_floor)):
            falls = sorted([*falls, fall.second])
    return falls


def _stood_up(start: int, end: int, on_the_floor: Dict[float, bool]) -> bool:
    quiet, floored = 0, False
    for second in sorted(s for s in on_the_floor if start <= s < end):
        if on_the_floor[second]:
            floored, quiet = True, 0
        elif floored:
            quiet += 1
            if quiet >= STANDING:
                return True
    return False


def _same_kill(a: Kill, b: Kill) -> bool:
    return abs(a.second - b.second) <= SAME_KILL and alike(a.rival, b.rival)
