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
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .chapters import Chapter, ChapterKind
from .montage import Range

Reading = Tuple[float, str]

LOBBY_MIN = 30             # s de menús seguidos para ser la sala (equipar algo dura mucho menos)
LOBBY_JOIN = 10            # s: dos menús a menos de esto son la misma espera (cargas entre pantallas)
AFTER_RESULT = 60          # s: tras un resultado basta un menú corto (se busca partida desde ahí)
BANNER_BEFORE, BANNER_AFTER = 5, 12     # s alrededor del final de la sala donde sale el cartel
WAITING = 90               # s: la espera a los demás jugadores, con el cartel del modo puesto, también
                           # parece un menú: si al final de la sala no hay cartel, se busca hasta aquí atrás
SIGN_GONE = 30             # s sin leerse: el mismo cartel otra vez es que ha vuelto a salir…
LOGO_AGAIN = 90            # …y si vuelve antes de esto casi siempre, es el logo del juego (carga dos veces
LOGO_TIMES = 4             # por partida), no el modo. Con menos apariciones no se sabe
SAME_START = 120           # s: el cartel del modo otra vez antes de esto es la misma partida
BANNER_LETTERS = 4         # letras de una palabra del cartel (menos: ruido del lector)
HUD_MENU = 0.5             # con el HUD a la vista más de este tanto, no es un menú: es una pelea con
                           # muchos avisos (Apex 75: 60 de 110 «menús»)…
LONG_MENU = 90             # …salvo que dure esto: una sala con dibujos fijos parece HUD
MIN_MATCHES = 2
HUD_AT_START = 0.35        # en el cartel de inicio no se ve tu HUD: por encima de esto es media partida
START_SECONDS = 4
SPACE_SHARE = 0.3
MATCH_ICON = "⚔️"
MENU_ICON, MENU_TITLE = "", "Menú y preparación"

_PLACE = re.compile(r"\b(?:placed|puesto|posicion|top|rank)\s*(?:n\S*\s*)?#?\s*(\d{1,3})\b")
LOST = ("defeat", "derrota", "you lose", "has perdido", "ronda perdida")
WON = ("victory", "victoria", "you win", "has ganado", "you are the champion", "you are the champions",
       "champion", "champions", "campeon", "campeones")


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


def won_seconds(results: Sequence[Result]) -> List[int]:
    return [r.second for r in results if r.won]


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


def find_matches(menus: Sequence[Range], readings: Sequence[Reading], hud: Sequence[float] = ()) -> List[Match]:
    """Las partidas: un cartel grande legible justo al salir de la sala. Con menos de
    `MIN_MATCHES` no es un vídeo por partidas ([]). `hud`: con él a la vista el «cartel» es un texto
    del escenario a media partida (Apex 76: «ANYON» tras mirar a un compañero, «BENBO» en un botín)."""
    results = match_results(readings)
    names = [(s, name) for s, text in sorted(readings) for name in [_banner(text)]
             if name and not result_sign(text)]
    logos = _logos(names)
    names = [(s, name) for s, name in names if name not in logos]
    joined: List[List[int]] = []
    for a, b in sorted(menus):
        if joined and a - joined[-1][1] <= LOBBY_JOIN:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    lobbies: List[List[Tuple[float, str]]] = []       # lo que se lee al acabar cada sala
    waits: List[List[Tuple[float, str]]] = []         # y en lo último de la espera
    for a, b in joined:
        after_result = any(0 <= a - r.second <= AFTER_RESULT for r in results)
        if b - a < LOBBY_MIN and not after_result:
            continue
        lobbies.append([(s, n) for s, n in names if b - BANNER_BEFORE <= s <= b + BANNER_AFTER])
        waits.append([(s, n) for s, n in names if max(a, b - WAITING) <= s <= b])
    repeated = Counter(name for wait in waits for name in {n for _, n in wait})
    for k, wait in enumerate(waits):
        last = next((n for _, n in reversed(wait) if repeated[n] > 1), None)
        if last and last not in {n for _, n in lobbies[k]} and not any(repeated[n] > 1 for _, n in lobbies[k]):
            lobbies[k] = [(s, n) for s, n in wait if n == last]
    lobbies = [banner for banner in lobbies if banner]
    # El modo se repite de una partida a otra; un letrero del mapa, no (Apex 76: «Hammond»).
    shared = Counter(name for banner in lobbies for name in {n for _, n in banner})
    starts: List[Tuple[int, str]] = []
    for banner in lobbies:
        own = Counter(n for _, n in banner)
        name = max(own, key=lambda n: (shared[n], own[n]))
        start = int(min(s for s, n in banner if n == name))
        if not _playing(hud, start):
            starts.append((start, name))
    if len(starts) < MIN_MATCHES or not results:
        return []
    starts = _with_quick_starts(starts, names, {n for n, times in shared.items() if times > 1}, hud)
    ends = [s for s, _ in starts[1:]] + [10 ** 9]
    return [Match(start, name, "", next((r for r in reversed(results) if start < r.second < end), None))
            for (start, name), end in zip(starts, ends)]


def _logos(names: Sequence[Tuple[float, str]]) -> Set[str]:
    """El logo del juego: sale en cada carga, dos veces por partida con poco rato entre ellas. El cartel
    del modo, una. Apex 77: tres partidas se llamaban «Apex · Legends»."""
    times: Dict[str, List[List[float]]] = {}
    for second, name in names:
        seen = times.setdefault(name, [])
        if seen and second - seen[-1][1] <= SIGN_GONE:
            seen[-1][1] = second
        else:
            seen.append([second, second])
    logos = set()
    for name, seen in times.items():
        near = [b[0] - a[1] <= LOGO_AGAIN for a, b in zip(seen, seen[1:])]
        paired = sum(before or after for before, after in zip([False, *near], [*near, False]))
        if len(seen) >= LOGO_TIMES and paired * 2 > len(seen):
            logos.add(name)
    return logos


def _with_quick_starts(starts: Sequence[Tuple[int, str]], names: Sequence[Tuple[float, str]], modes: Set[str],
                       hud: Sequence[float]) -> List[Tuple[int, str]]:
    """También las partidas a las que se entra casi sin pasar por la sala (caes y te vas a otra; Apex 77,
    25:03): el cartel de un modo ya visto, sin tu HUD y lejos de otro comienzo."""
    found = list(starts)
    if hud:
        for second, name in names:
            start = int(second)
            if name in modes and not _playing(hud, start) and all(abs(start - s) > SAME_START for s, _ in found):
                found.append((start, name))
    return sorted(found)


def _playing(hud: Sequence[float], start: int) -> bool:
    near = sorted(hud[start:start + START_SECONDS])
    return bool(near) and near[len(near) // 2] >= HUD_AT_START


def same_spelling(names: Sequence[str]) -> List[str]:
    """El mismo mapa escrito siempre igual: «World'sedge» → «World's Edge» (la forma más repetida y,
    a igualdad, la que tiene más espacios)."""
    forms = Counter(names)
    key = lambda name: name.replace(" ", "").lower()
    return [max((f for f in forms if key(f) == key(name)), key=lambda f: (forms[f], f.count(" "))) for name in names]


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
