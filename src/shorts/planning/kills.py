"""Tus bajas: los avisos de «has derribado a…» que el juego pone en el centro de la pantalla.

Lógica pura. En un juego de disparos el volumen y el cambio de imagen no dicen si has hecho algo
(Apex 75: el tramo con más nota era ver jugar a un compañero); el propio juego sí: casi todos
escriben un aviso con un verbo y el nombre del rival («KNOCKED DOWN Fulano», «ELIMINATED Fulano»,
«Has eliminado a Fulano»). El texto lo lee `analysis.kill_reader`; aquí se decide cuál es una baja
tuya, con erratas del lector.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable, List, Sequence, Tuple

# Verbos con los que un juego anuncia una baja tuya (sin espacios ni tildes; la «o» y el 0, igual).
KILL_VERBS = ("knockeddown", "youknockeddown", "eliminated", "youeliminated", "youkilled", "killed", "youdowned",
              "downed", "haseliminadoa", "hasmatadoa", "hasderribadoa", "hasabatidoa", "eliminado", "derribado",
              "abatido")
# Lo que sigue al verbo cuando NO es una baja tuya («eliminated BY Fulano», «killed AN enemy»: un diálogo).
NOT_A_RIVAL = ("by", "por", "anenemy", "enemy", "enemies", "unenemigo", "squad")
VERB_MATCH = 0.88          # parecido mínimo del verbo (0-1)
MIN_RIVAL = 2              # letras del nombre del rival
SAME_KILL = 60             # s: el mismo rival dentro de esto es la misma baja (derribo y remate)
SAME_NAME = 0.75           # parecido entre dos lecturas del mismo nombre


@dataclass(frozen=True)
class Kill:
    second: int            # cuando sale el aviso
    rival: str = ""


def kill_rival(text: str) -> str:
    """El rival si el texto es un aviso de baja tuya («KNOCKED DOWN Fulano +150» → «fulano»); si no, ""."""
    if ":" in text[:24]:
        return ""                               # «Personaje: Killed an enemy» es un subtítulo
    clean = _compact(re.sub(r"\+\s*\d+.*$", "", text))
    best = ""
    for verb in KILL_VERBS:
        for size in (len(verb), len(verb) - 1, len(verb) + 1):      # el lector se come o añade una letra
            head = clean[:size]
            if len(head) == size and SequenceMatcher(None, head, verb).ratio() >= VERB_MATCH:
                rival = clean[size:]
                if len(verb) > len(best) and len(rival) >= MIN_RIVAL and not rival.startswith(NOT_A_RIVAL):
                    best, found = verb, rival
                break
    return found if best else ""


def kills(readings: Iterable[Tuple[float, Sequence[str]]]) -> List[Kill]:
    """Las bajas a partir de `(segundo, líneas leídas)`: una por rival, en cuanto sale el aviso
    (el derribo y el remate del mismo son una sola)."""
    found: List[Kill] = []
    last: List[float] = []       # última vez que se vio cada una
    for second, lines in sorted(readings, key=lambda r: r[0]):
        for rival in filter(None, map(kill_rival, lines)):
            same = next((i for i in range(len(found) - 1, -1, -1)
                         if second - last[i] <= SAME_KILL and _alike(rival, found[i].rival)), None)
            if same is None:
                found.append(Kill(int(second), rival))
                last.append(second)
            else:
                last[same] = second
    return found


def own_kills(found: Iterable[Kill], hud: Sequence[float], level: float, around: int) -> List[Kill]:
    """Las tuyas: con tu HUD a la vista. Mirando a otro, o en la repetición de cómo caes, el aviso
    también sale, pero tapan el HUD tarjetas y letreros."""
    return [k for k in found if hud_shown(hud, k.second, around) >= level]


def hud_shown(hud: Sequence[float], second: int, around: int) -> float:
    """Cuánto se ve tu HUD alrededor de ese segundo (0-1)."""
    near = hud[max(0, second - around):second + around + 1]
    return sum(near) / len(near) if near else 0.0


def _alike(a: str, b: str) -> bool:
    return a in b or b in a or SequenceMatcher(None, a, b).ratio() >= SAME_NAME


def _compact(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower()).replace("0", "o")
    return "".join(c for c in text if c.isalnum())
