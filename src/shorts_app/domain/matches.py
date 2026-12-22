"""Vídeos por partidas (juegos en línea): dónde empieza cada una, qué se jugó y cómo quedaste.

Lógica pura. En una historia los capítulos son misiones, zonas y jefes; en un juego de partidas
(Apex 75: ocho en hora y media) los carteles de zona son ruido y lo que ordena el vídeo es la
partida. Genérico, con dos cosas que hacen casi todos:

- al salir de los menús (la sala, buscando partida) sale un cartel grande con el modo y debajo,
  más pequeño, el mapa;
- al acabar, un cartel grande con el resultado («PLACED #6», «Derrota»…).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .chapters import Chapter, ChapterKind
from .montage import Range

Reading = Tuple[float, str]

LOBBY_MIN = 30             # s de menús seguidos para ser la sala (equipar algo dura mucho menos)
LOBBY_JOIN = 10            # s: dos menús a menos de esto son la misma espera (cargas entre pantallas)
AFTER_RESULT = 60          # s: tras un resultado basta un menú corto (se busca partida desde ahí)
BANNER_BEFORE, BANNER_AFTER = 5, 12     # s alrededor del final de la sala donde sale el cartel
BANNER_LETTERS = 4         # letras de una palabra del cartel (menos: ruido del lector)
HUD_MENU = 0.5             # con el HUD a la vista más de este tanto, no es un menú: es una pelea con
                           # muchos avisos (Apex 75: 60 de 110 «menús»)…
LONG_MENU = 90             # …salvo que dure esto: una sala con dibujos fijos parece HUD
MIN_MATCHES = 2
SPACE_SHARE = 0.3
MATCH_ICON = "⚔️"
MENU_ICON, MENU_TITLE = "", "Menú y preparación"

_PLACE = re.compile(r"\b(?:placed|puesto|posicion|top|rank)\s*(?:n\S*\s*)?#?\s*(\d{1,3})\b")
LOST = ("defeat", "derrota", "you lose", "has perdido", "ronda perdida")
WON = ("victory", "victoria", "you win", "has ganado", "you are the champion", "you are the champions")


@dataclass(frozen=True)
class Result:
    second: int
    place: int = 0          # 0 = no lo dice
    won: bool = False


@dataclass(frozen=True)
class Match:
    start: int
    mode: str = ""
    place: str = ""         # el mapa
    result: Optional[Result] = None


def result_sign(text: str) -> Optional[Tuple[int, bool]]:
    """`(puesto, ganada)` si el cartel es el resultado de una partida."""
    clean = _plain(text)
    found = _PLACE.search(clean)
    if found and int(found.group(1)) > 0:
        return int(found.group(1)), int(found.group(1)) == 1
    if clean in LOST:
        return 0, False
    return (1, True) if clean in WON else None


def match_results(readings: Sequence[Reading], join: int = 20) -> List[Result]:
    results: List[Result] = []
    for second, text in sorted(readings):
        sign = result_sign(text)
        if sign and (not results or second - results[-1].second > join):
            results.append(Result(int(second), *sign))
    return results


def lost_seconds(results: Sequence[Result]) -> List[int]:
    """Los resultados que son un fallo (perder o quedar por debajo del primero)."""
    return [r.second for r in results if not r.won]


def real_menus(menus: Sequence[Range], hud: Sequence[float], level: float) -> List[Range]:
    """Los menús sin las peleas con muchos avisos en pantalla: ahí se ve el HUD. Sin señal de HUD
    (o si el vídeo no tiene), todos."""
    if not any(v > level for v in hud):
        return list(menus)
    kept = []
    for a, b in menus:
        seen = [v > level for v in hud[a:b]]
        if b - a >= LONG_MENU or not seen or sum(seen) < HUD_MENU * len(seen):
            kept.append((a, b))
    return kept


def find_matches(menus: Sequence[Range], readings: Sequence[Reading]) -> List[Match]:
    """Las partidas: un cartel grande legible justo al salir de la sala. Con menos de
    `MIN_MATCHES` no es un vídeo por partidas ([])."""
    results = match_results(readings)
    joined: List[List[int]] = []
    for a, b in sorted(menus):
        if joined and a - joined[-1][1] <= LOBBY_JOIN:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    starts: List[Tuple[int, str]] = []
    for a, b in joined:
        after_result = any(0 <= a - r.second <= AFTER_RESULT for r in results)
        if b - a < LOBBY_MIN and not after_result:
            continue
        banner = [(s, name) for s, text in readings if b - BANNER_BEFORE <= s <= b + BANNER_AFTER
                  for name in [_banner(text)] if name and not result_sign(text)]
        if not banner:
            continue
        name = Counter(n for _, n in banner).most_common(1)[0][0]
        starts.append((int(min(s for s, n in banner if n == name)), name))
    if len(starts) < MIN_MATCHES or not results:
        return []
    ends = [s for s, _ in starts[1:]] + [10 ** 9]
    return [Match(start, name, "", next((r for r in reversed(results) if start < r.second < end), None))
            for (start, name), end in zip(starts, ends)]


def is_match_video(chapters: Sequence[Chapter]) -> bool:
    """¿Los capítulos son partidas? Entonces los nombres que flotan son de otros jugadores."""
    return sum(chapter.icon == MATCH_ICON for chapter in chapters) >= MIN_MATCHES


def match_chapters(matches: Sequence[Match]) -> List[Chapter]:
    """«Partida 3 · Trios · Storm Point · puesto 6». Lo de antes de la primera, si dura, aparte."""
    if not matches:
        return []
    chapters = []
    if matches[0].start >= LOBBY_MIN:
        chapters.append(Chapter(0, MENU_ICON, MENU_TITLE))
    for number, match in enumerate(matches, start=1):
        parts = [f"Partida {number}", match.mode, match.place, _outcome(match.result)]
        start = 0 if number == 1 and not chapters else match.start
        chapters.append(Chapter(start, MATCH_ICON, " · ".join(p for p in parts if p), ChapterKind.EXPLORE))
    return chapters


def label_below(lines: Sequence[Tuple[str, float, float, float, float]], banner: str) -> List[int]:
    """Las posiciones en `lines` del cartel y, si está, de la línea de debajo. `lines`: (texto,
    izquierda, arriba, derecha, abajo). La línea de debajo empieza casi a la misma altura (izquierda)
    y a menos de dos altos del cartel."""
    top = next((i for i, line in enumerate(lines) if _alike(_banner(line[0]), banner)), None)
    if top is None:
        return []
    title = lines[top]
    height = title[4] - title[2]
    below = [i for i, line in enumerate(lines) if i != top and 0 <= line[2] - title[4] + height * 0.3 <= height * 2
             and abs(line[1] - title[1]) <= height * 2 and len(_plain(line[0])) >= BANNER_LETTERS]
    return [top, *sorted(below, key=lambda i: lines[i][2])[:1]]


def word_spans(ink: Sequence[bool], height: int) -> List[Tuple[int, int]]:
    """Dónde está cada palabra de una línea: `ink` = columnas con letra. Un hueco es un espacio si
    pasa de `SPACE_SHARE` del alto (el lector se come los espacios de los carteles estrechos)."""
    spans: List[List[int]] = []
    for x, filled in enumerate(ink):
        if not filled:
            continue
        if spans and x - spans[-1][1] < max(2, SPACE_SHARE * height):
            spans[-1][1] = x + 1
        else:
            spans.append([x, x + 1])
    return [(a, b) for a, b in spans]


def tidy(text: str) -> str:
    """«A TRIOS» → «Trios», «WORLD'S EDGE» → «World's Edge» (fuera letras sueltas del icono)."""
    words = [w for w in re.sub(r"[^\w' \-]", " ", text).split() if len(w) > 1 or w.isdigit()]
    return " ".join("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")) for w in words)


def _outcome(result: Optional[Result]) -> str:
    if result is None:
        return ""
    return "victoria" if result.won else f"puesto {result.place}" if result.place else "derrota"


def _banner(text: str) -> str:
    """El cartel limpio, o "" si no es legible (sin una palabra de `BANNER_LETTERS` letras)."""
    words = [w for w in _plain(text).split() if len(w) > 1]
    return " ".join(words) if any(len(w) >= BANNER_LETTERS and w.isalpha() for w in words) else ""


def _alike(a: str, b: str) -> bool:
    a, b = a.replace(" ", ""), b.replace(" ", "")
    return bool(a) and bool(b) and (a in b or b in a)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return " ".join("".join(c for c in text if c.isascii() and (c.isalnum() or c in " #'")).split())
