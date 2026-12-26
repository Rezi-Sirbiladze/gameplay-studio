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
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

# Verbos con los que un juego anuncia una baja tuya (sin espacios ni tildes; la «o» y el 0, igual).
KILL_VERBS = ("knockeddown", "reknocked", "youknockeddown", "eliminated", "youeliminated", "youkilled", "killed",
              "youdowned", "downed", "haseliminadoa", "hasmatadoa", "hasderribadoa", "hasabatidoa", "eliminado",
              "derribado", "abatido")
# Lo que sigue al verbo cuando NO es una baja tuya («eliminated BY Fulano», «killed AN enemy»: un diálogo).
NOT_A_RIVAL = ("by", "por", "anenemy", "enemy", "enemies", "unenemigo", "squad")
VERB_MATCH = 0.88          # parecido mínimo del verbo (0-1)
MIN_RIVAL = 2              # letras del nombre del rival
SAME_KILL = 60             # s: el mismo rival dentro de esto es la misma baja (derribo y remate)
HUD_BEFORE = 3             # s seguidos con tu HUD justo antes de un aviso: jugabas tú
SAME_NAME = 0.75           # parecido entre dos lecturas del mismo nombre
SAME_FALLEN = 0.65         # basta con esto entre el derribo y su remate: un nombre con cifras se lee cada vez de una forma
                           # (Apex 78, 49:58: contaban dos, como «VERDHRNU52» y «VERDKROJ52», nombres inventados)


# Lo que pone el juego cuando te tumban a ti y aún pueden levantarte (compacto).
DOWN_TEXTS = ("knockdownshield", "youaredown", "youareknockeddown", "youvebeendowned", "escudodederribo",
              "tehanderribado", "hassidoderribado", "estasderribado")
DOWN_MATCH = 0.85
SAME_DOWN = 30             # s: dos lecturas más cerca que esto son la misma vez
DOWN_SEEN_AFTER = 1        # s que tarda en salir


@dataclass(frozen=True)
class Kill:
    second: int            # cuando sale el aviso
    rival: str = ""


@dataclass(frozen=True)
class Notices:
    """Lo que el juego anuncia de ti. `assists`, `downs` y `firing`, None: leído antes de que se buscaran."""
    kills: Tuple[Kill, ...] = ()
    assists: Optional[Tuple[Kill, ...]] = None
    downs: Optional[Tuple[int, ...]] = None
    firing: Optional[Tuple[int, ...]] = None      # segundos en que gastas balas
    still: Tuple[int, ...] = ()                   # y en los que el cargador no se mueve
    hits: Tuple[int, ...] = ()                    # segundos en que sube tu marcador de daño

    @property
    def complete(self) -> bool:
        return None not in (self.assists, self.downs, self.firing)


def kill_rival(text: str) -> str:
    """El rival si el texto es un aviso de baja tuya («KNOCKED DOWN Fulano +150» → «fulano»); si no, ""."""
    if ":" in text[:24]:
        return ""                               # «Personaje: Killed an enemy» es un subtítulo
    clean = compact(re.sub(r"\+\s*\d+.*$", "", text))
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


def assist_rival(text: str) -> str:
    """El rival si es una ayuda tuya («ASSIST, KNOCKED DOWN Fulano +100»); si no, ""."""
    head = re.match(r"\W*(assist|asistencia)\W*", text, re.IGNORECASE)
    return kill_rival(text[head.end():]) if head else ""


def says_down(text: str) -> bool:
    """¿Es el aviso de que te han tumbado? («Fulano: I've been downed» es un compañero que habla)."""
    if ":" in text:
        return False
    clean = compact(text)
    return any(SequenceMatcher(None, clean, target).ratio() >= DOWN_MATCH for target in DOWN_TEXTS)


def downs(readings: Iterable[Tuple[float, Sequence[str]]]) -> List[int]:
    """Los segundos en que te tumban, uno por vez (el aviso sigue ahí mientras estás en el suelo)."""
    found: List[int] = []
    last = -SAME_DOWN - 1.0
    for second, lines in sorted(readings, key=lambda r: r[0]):
        if any(map(says_down, lines)):
            if second - last > SAME_DOWN:
                found.append(max(0, int(second) - DOWN_SEEN_AFTER))
            last = second
    return found


def kills(readings: Iterable[Tuple[float, Sequence[str]]],
          rival_of: Callable[[str], str] = kill_rival) -> List[Kill]:
    """Las bajas a partir de `(segundo, líneas leídas)`: una por rival, en cuanto sale el aviso
    (el derribo y el remate del mismo son una sola)."""
    found: List[Kill] = []
    last: List[float] = []       # última vez que se vio cada una
    for second, lines in sorted(readings, key=lambda r: r[0]):
        for rival in filter(None, map(rival_of, lines)):
            same = next((i for i in range(len(found) - 1, -1, -1)
                         if second - last[i] <= SAME_KILL and alike(rival, found[i].rival, SAME_FALLEN)), None)
            if same is None:
                found.append(Kill(int(second), rival))
                last.append(second)
            else:
                last[same] = second
    return found


def own_kills(found: Iterable[Kill], hud: Sequence[float], level: float, around: int) -> List[Kill]:
    """Las tuyas: con tu HUD a la vista. Mirando a otro, o en la repetición de cómo caes, el aviso
    también sale, pero tapan el HUD tarjetas y letreros. Manda lo de justo antes: el HUD puede irse
    enseguida (Apex 78, 35:29: la tercera baja de la pelea no contaba) o volver (29:19: la baja era de un
    compañero al que miraba, un segundo antes de reaparecer)."""
    def yours(second: int) -> bool:
        before = hud[max(0, second - HUD_BEFORE):second]
        if before and sum(before) / len(before) < level:
            return False
        return hud_shown(hud, second, around) >= level or (len(before) == HUD_BEFORE and min(before) >= level)
    return [k for k in found if yours(k.second)]


def hud_shown(hud: Sequence[float], second: int, around: int) -> float:
    """Cuánto se ve tu HUD alrededor de ese segundo (0-1)."""
    near = hud[max(0, second - around):second + around + 1]
    return sum(near) / len(near) if near else 0.0


def alike(a: str, b: str, level: float = SAME_NAME) -> bool:
    return a in b or b in a or SequenceMatcher(None, a, b).ratio() >= level


def compact(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower()).replace("0", "o")
    return "".join(c for c in text if c.isalnum())
