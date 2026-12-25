"""Las muertes del jugador: dónde sale el cartel de «has muerto» del juego.

Rezi (19 dic): «que encuentre todos los sitios que mueres… para poner al final». Genérico:
casi todos los juegos ponen un texto grande al morir («Wasted», «You died», «Has muerto»,
«Game over»…). Se lee el texto que aparece (`services.death_reader`) y aquí se decide cuál es
de muerte (con erratas del lector: «Wasced!» es «Wasted») y qué trozo enseñar de cada una.
Lógica pura.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Sequence, Tuple

from .montage import MontagePiece

# Textos de muerte de muchos juegos (en minúsculas, sin signos). Se compara aproximado.
DEATH_TEXTS = ("wasted", "you died", "you are dead", "you have died", "game over", "has muerto",
               "estas muerto", "has sido derrotado", "fin del juego", "mission failed you died")
# Y los de fallar sin morir (Rezi, 19 dic: «muertes o fallos… intento, fallo, intento, fallo»).
FAIL_TEXTS = ("mission failed", "mision fallida", "mision fracasada", "you failed", "has fallado")
MATCH = 0.8                # parecido mínimo (0-1) con uno de los textos de arriba
SAME_DEATH = 20            # s: dos lecturas más cerca que esto son la misma muerte
DEATH_BEFORE = 6           # s antes del cartel (el golpe, la caída, la explosión)…
DEATH_AFTER = 1            # …y después (el cartel)
SIGN_HEIGHT = 0.07         # alto mínimo de la caja (fracción de la imagen): el HUD y los subtítulos
                           # rondan 0,06; «Wasted» de GTA 3, 0,09; «Mission failed», 0,1
SIGN_HISTORY, SIGN_SEEN, SIGN_SAME = 6, 2, 0.03
DEATH_KIND = "fallo"       # va dentro de su acto, con el nombre del acto


def death_text(text: str, targets: Sequence[str] = DEATH_TEXTS + FAIL_TEXTS) -> bool:
    """¿Es un cartel de muerte o de fallo? Aproximado: el lector se equivoca en alguna letra."""
    clean = " ".join(re.sub(r"[^a-zñ ]", " ", text.lower().replace("á", "a").replace("é", "e")
                            .replace("í", "i").replace("ó", "o").replace("ú", "u")).split())
    if len(clean) < 4:
        return False
    for target in targets:
        if target in clean:
            return True
        words, size = clean.split(), len(target.split())
        for k in range(max(1, len(words) - size + 1)):      # «ission faiued you dled»
            window = " ".join(words[k:k + size])
            if SequenceMatcher(None, window, target).ratio() >= MATCH:
                return True
    return False


class SignMemory:
    """¿Ha aparecido un texto GRANDE nuevo? Solo entonces se lee el fotograma (leer es lo
    caro). Una caja en el mismo sitio en `SIGN_SEEN` de los últimos `SIGN_HISTORY` fotogramas
    es algo fijo (HUD, un letrero de la calle): no se vuelve a leer."""

    def __init__(self) -> None:
        self._past: List[List[Tuple[float, float, float, float]]] = []

    def worth_reading(self, boxes: Sequence[Tuple[float, float, float, float]]) -> bool:
        """`boxes`: (izquierda, arriba, derecha, abajo) en fracciones de la imagen."""
        return bool(self.fresh(boxes))

    def fresh(self, boxes: Sequence[Tuple[float, float, float, float]]) -> List[int]:
        """Las posiciones en `boxes` de los textos grandes nuevos (los que hay que leer)."""
        big = [k for k, box in enumerate(boxes) if box[3] - box[1] >= SIGN_HEIGHT]
        new = [k for k in big if sum(self._seen(boxes[k], frame) for frame in self._past) < SIGN_SEEN]
        self._past = (self._past + [[boxes[k] for k in big]])[-SIGN_HISTORY:]
        return new

    @staticmethod
    def _seen(box: Tuple[float, float, float, float], frame: Sequence[Tuple[float, float, float, float]]) -> bool:
        return any(all(abs(a - b) <= SIGN_SAME for a, b in zip(box, other)) for other in frame)


def death_seconds(readings: Iterable[Tuple[float, str]]) -> List[int]:
    """Segundo en que sale cada cartel de muerte o fallo (el primero de cada grupo de lecturas:
    «Wasted» y luego «Mission failed» son una sola vez)."""
    seconds = sorted(int(second) for second, text in readings if death_text(text))
    deaths: List[int] = []
    for second in seconds:
        if not deaths or second - deaths[-1] > SAME_DEATH:
            deaths.append(second)
    return deaths


def all_deaths(*sources: Iterable[int]) -> List[int]:
    """Las muertes de varias fuentes (carteles, reintentos contra un jefe), sin repetir la misma."""
    deaths: List[int] = []
    for second in sorted(int(s) for source in sources for s in source):
        if not deaths or second - deaths[-1] > SAME_DEATH:
            deaths.append(second)
    return deaths


HUD_GONE = 0.35            # tu HUD por debajo de esto: ya no juegas (caído del todo, mirando a otro)
FALL_BACK = 20             # s antes del cartel donde buscarlo


def fall_moments(results: Sequence[int], hud: Sequence[float], level: float = HUD_GONE,
                 back: int = FALL_BACK, watched: Sequence[Tuple[int, int]] = ()) -> Dict[int, int]:
    """Cuándo caes en cada partida perdida: el cartel del puesto sale después, con la cámara
    ya mirando a otro (sin tu HUD). Para cada cartel, el primer segundo del rato sin HUD que
    acaba en él; el mismo cartel si no hay HUD o no se ve ese rato. Rezi (22 dic, Apex): «salen
    los carteles de en qué posición quedaste pero no cuando te noquearon». `watched`: ratos mirando
    a un compañero; si la partida acaba en uno, caíste cuando empezó, aunque durara minutos (Apex 76: 1:45)."""
    falls: Dict[int, int] = {}
    for sign in results:
        seen = next((a for a, b in watched if a < sign <= b + back), None)
        if seen is not None:
            falls[sign] = seen
            continue
        t = min(sign, len(hud))
        while t > 0 and sign - t <= back and hud[t - 1] < level:
            t -= 1
        falls[sign] = t if 0 < sign - t <= back and t < len(hud) else sign
    return falls


RESULT_BEFORE = 10         # s antes del cartel de perder una partida: primero caes y luego lo dice (4-8 s)
SHORT_BEFORE, SHORT_AFTER = 3, 2   # s de cada una en el Short de muertes: el golpe y 2 s de cartel
SHORT_BEFORE_MAX = 7               # …y si son pocas, más de lo de antes (Apex 75: seis partidas)
SHORT_MAX = 59                     # s: hasta aquí se alarga lo de antes de cada una


def deaths_short(deaths: Sequence[int], total: int, dead: Sequence[bool] = (),
                 results: Sequence[int] = ()) -> List[MontagePiece]:
    """Los Shorts de muertes: TODAS seguidas, 5-9 s cada una (cuantas menos, más largas). Si no caben
    en un Short, `montage.split_shorts` las reparte en varios (antes se saltaba algunas: en gta3 10
    salían 11 de 17, y Rezi pide que no falte ninguna). Cada una se corta antes de una pantalla muerta (`dead`: GTA 3 carga la partida justo después de «Mission failed»).
    `results`: partidas perdidas, ya en el segundo en que caes: acaban ahí, sin el cartel del puesto."""
    def end_of(t: int) -> int:
        end = min(total, t + (1 if t in results else SHORT_AFTER))
        return next((s for s in range(t + 1, end) if s < len(dead) and dead[s]), end)
    lead = max(SHORT_BEFORE, min(SHORT_BEFORE_MAX, SHORT_MAX // max(1, len(deaths)) - SHORT_AFTER))
    return [MontagePiece(max(0, t - lead), end_of(t), DEATH_KIND, peak=t) for t in sorted(deaths)]


def death_pieces(deaths: Sequence[int], total: int, results: Sequence[int] = ()) -> List[MontagePiece]:
    """Un trozo por muerte o fallo (lo que pasó justo antes y el cartel), en orden, sin solaparse.
    `results`: los que son perder una partida, con más de lo de antes."""
    pieces: List[MontagePiece] = []
    for second in sorted(deaths):
        start, end = max(0, second - (RESULT_BEFORE if second in results else DEATH_BEFORE)), min(total, second + DEATH_AFTER)
        if pieces and start < pieces[-1].end:
            start = pieces[-1].end
        if end - start >= 3:
            pieces.append(MontagePiece(start, end, DEATH_KIND, peak=second))
    return pieces


MENU_BOXES = 12    # cajas de texto en un fotograma: menú (logros, equipo…); el HUD de juego tiene ~5
MENU_JOIN = 6      # s: dos fotogramas de menú a menos de esto son el mismo menú
MENU_PAD = 2       # s antes y después (abriendo y cerrando el menú)
MENU_SEEN = 2      # fotogramas con mucho texto para ser menú: uno solo suele ser un cartel de la
                   # calle (GTA 3 a 4:16, los carteles de una tienda en NTE)


def menu_ranges(boxes: Sequence[Tuple[int, int]], total: int) -> List[Tuple[int, int]]:
    """Tramos con menús (muchas cajas de texto) a partir de `(segundo, cajas)`: el resumen se
    los salta (NTE, 19 dic: se colaban «Logros» y «Atuendo» como si fueran juego)."""
    seconds = sorted(t for t, n in boxes if n >= MENU_BOXES)
    ranges: List[List[int]] = []      # [desde, hasta, fotogramas]
    for t in seconds:
        if ranges and t - ranges[-1][1] <= MENU_JOIN:
            ranges[-1][1:] = [t, ranges[-1][2] + 1]
        else:
            ranges.append([t, t, 1])
    return [(max(0, a - MENU_PAD), min(total, b + 1 + MENU_PAD)) for a, b, seen in ranges if seen >= MENU_SEEN]

