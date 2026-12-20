"""Avisos del juego que marcan los momentos importantes: misiones y pantallas de carga.

Rezi (20 dic, Witcher 1): «cada vez que se acepta la misión o se completa o se actualiza sale
siempre aquí… deberían ser momentos de importancia» y «el nombre de zona sale abajo a la
izquierda» (en la pantalla de carga). Lógica pura; el texto lo lee `services.zone_name_reader`.
Nada propio de un juego, solo lo que comparten estos avisos:

- **Aviso de misión:** una línea «Cabecera: Nombre» («Quest Updated: The Crown Witness»,
  «New Quest: Suspect: Ramsmeat», «Misión completada: …»). La cabecera es corta y se repite
  en el vídeo; el nombre es un título (sin punto final). Una cabecera es de MISIONES si alguno
  de sus nombres vuelve a salir más tarde (una misión se acepta, se actualiza y se completa);
  así no cuentan las entradas del diario («New entry in Journal: Characters - Thaler»: cada
  personaje sale una vez) ni los subtítulos «Nombre: frase».
- **Nombre de zona en la pantalla de carga:** la imagen se queda quieta, sin HUD, y sale un
  texto corto con forma de nombre de lugar («Dike», «Temple Quarter», «Hairy Bear Inn»). Da
  igual el tamaño de la letra: en una pantalla quieta no hay otra cosa que leer.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .chapters import DEFAULTS, MIN_CHAPTER, Chapter, ChapterKind
from .zone_names import Sighting, ZoneEvent, _best_spelling, looks_like_place

# --- forma del aviso «Cabecera: Nombre» -----------------------------------------------------
HEADER_MAX_WORDS = 4
HEADER_MAX_LETTERS = 30
NAME_MAX_WORDS = 8
NAME_MAX_LENGTH = 50
SAME_NOTICE = 12            # s: la misma cabecera y nombre a menos de esto = el mismo aviso en pantalla
REPEAT_GAP = 30             # s: un nombre que vuelve a salir pasado esto es una misión que avanza
SIMILAR = 0.8               # parecido (0-1) para que dos lecturas sean el mismo texto: el lector
                            # se come letras («Quest Udated», «The Crown Winess»)
ON_SCREEN_SIMILAR = 0.6     # el mismo aviso en pantalla, aunque se lea mal (en una pelea)
CATALOG_SHARE = 0.6         # si tantos nombres de una cabecera empiezan por la misma palabra, es un
                            # catálogo («Characters - Thaler», «Locations - Mage's Tower»), no misiones
MISSION_ICON = "❗"

# --- pantalla de carga --------------------------------------------------------------------
STILL_SCENE = 0.06          # cambio de imagen por debajo de esto: pantalla quieta
NO_HUD = 0.3                # HUD por debajo de esto: no se está jugando (los menús tienen el HUD)
STILL_AROUND = 2            # s: a esta distancia hay algún segundo quieto (la carga entra con fundido)
LOAD_MAX_TEXTS = 2          # textos leídos en ese segundo: una carga enseña uno; un menú, varios
LOAD_MAX_WORDS = 4

_SENTENCE_END = tuple(".!?…,;")
_SPLIT = re.compile(r"\s*:\s*")
_NAME_CHARS = re.compile(r"^[^\W\d_][\w'’.\- ]*$")   # un nombre de lugar: letras, apóstrofo, punto, guion


@dataclass(frozen=True)
class Notice:
    """«Cabecera: Nombre» leído en el segundo `second`."""

    second: float
    header: str
    name: str


@dataclass(frozen=True)
class MissionEvent:
    """En el segundo `second` sale un aviso de la misión `name` (aceptada, actualizada…)."""

    second: int
    name: str


def parse_notice(second: float, text: str) -> Optional[Notice]:
    """La línea como aviso «Cabecera: Nombre», o None si no tiene esa forma."""
    text = " ".join(text.split())
    parts = _SPLIT.split(text, maxsplit=1)
    if len(parts) != 2:
        return None
    header, name = parts[0].strip(), parts[1].strip()
    letters = sum(ch.isalpha() for ch in header)
    if not header[:1].isupper() or not 3 <= letters <= HEADER_MAX_LETTERS:
        return None
    if len(header.split()) > HEADER_MAX_WORDS or letters < 0.8 * len(header.replace(" ", "")):
        return None
    if not _title_like(name):
        return None
    return Notice(second, header, name)


def _title_like(name: str) -> bool:
    words = name.split()
    letters = sum(ch.isalpha() for ch in name)
    return (0 < len(words) <= NAME_MAX_WORDS and len(name) <= NAME_MAX_LENGTH and letters >= 3
            and name[:1].isupper() and not name.endswith(_SENTENCE_END)
            and letters >= 0.7 * len(name.replace(" ", "")))


def key(text: str) -> str:
    """Para comparar: solo letras y números, en minúsculas (el lector a veces pega palabras:
    «QuestUpdated:Vizima Confidential»)."""
    canonical = getattr(text, "canonical", None)
    return canonical if canonical is not None else "".join(ch for ch in text.lower() if ch.isalnum())


def mission_events(notices: Sequence[Notice]) -> List[MissionEvent]:
    """Los avisos de misión, uno por aviso en pantalla, con el nombre mejor escrito."""
    notices = _canonical(notices)
    shown = _merge_on_screen(notices)
    headers = _mission_headers(shown)
    names = _spellings(shown)
    events = [MissionEvent(int(group[0].second), names[key(group[0].name)]) for group in shown
              if key(group[0].header) in headers]
    return sorted(events, key=lambda e: e.second)


def _canonical(notices: Sequence[Notice]) -> List[Notice]:
    """Las lecturas con erratas pasan a la primera forma parecida (cabecera y nombre por separado);
    el texto original se guarda en `name` para votar luego la mejor escritura."""
    headers: List[str] = []
    names: List[str] = []
    result = []
    for n in sorted(notices, key=lambda n: n.second):
        header = _closest(key(n.header), headers)
        name = _closest(key(n.name), names)
        result.append(Notice(n.second, header, n.name if key(n.name) == name else _Tagged(n.name, name)))
    return result


class _Tagged(str):
    """Un nombre tal como se leyó, que compara como su forma canónica."""

    def __new__(cls, text: str, canonical: str) -> "_Tagged":
        obj = super().__new__(cls, text)
        obj.canonical = canonical
        return obj


def _closest(text: str, known: List[str]) -> str:
    """La forma ya vista más parecida, o esta si no se parece a ninguna."""
    best = max(known, key=lambda other: SequenceMatcher(None, text, other).ratio(), default=None)
    if best is not None and SequenceMatcher(None, text, best).ratio() >= SIMILAR:
        return best
    known.append(text)
    return text


def _merge_on_screen(notices: Sequence[Notice]) -> List[List[Notice]]:
    """Las lecturas del mismo aviso mientras está en pantalla, juntas. En pantalla basta un
    parecido menor (`ON_SCREEN_SIMILAR`): en plena pelea el lector lee «ViziaConeal» por
    «Vizima Confidential» (0,76). El grupo se queda con el nombre que más se lee en el vídeo."""
    groups: List[List[Notice]] = []
    for notice in sorted(notices, key=lambda n: n.second):
        same = next((g for g in reversed(groups) if notice.second - g[-1].second <= SAME_NOTICE
                     and key(g[0].header) == key(notice.header)
                     and any(_similar(key(n.name), key(notice.name), ON_SCREEN_SIMILAR) for n in g)), None)
        if same is None:
            groups.append([notice])
        else:
            same.append(notice)
    count = Counter(key(n.name) for n in notices)
    result = []
    for group in groups:
        best = max(group, key=lambda n: count[key(n.name)])
        result.append([Notice(group[0].second, group[0].header, best.name), *group[1:]] if best is not group[0]
                      else group)
    return result


def _similar(a: str, b: str, limit: float) -> bool:
    return a == b or SequenceMatcher(None, a, b).ratio() >= limit


def _mission_headers(groups: Sequence[List[Notice]]) -> Set[str]:
    """Cabeceras con algún nombre que vuelve a salir más tarde (con esa u otra cabecera)."""
    seen: Dict[str, List[float]] = {}
    for group in groups:
        seen.setdefault(key(group[0].name), []).append(group[0].second)
    repeated = {name for name, seconds in seen.items() if max(seconds) - min(seconds) >= REPEAT_GAP}
    headers = {key(g[0].header) for g in groups if key(g[0].name) in repeated}
    return {h for h in headers if not _catalog([g[0].name for g in groups if key(g[0].header) == h])}


def _catalog(names: Sequence[str]) -> bool:
    """¿Casi todos los nombres empiezan por la misma palabra? Entradas de un diario o bestiario."""
    distinct = {key(n): n for n in names}.values()      # la misma misión varias veces no es un catálogo
    names = list(distinct)
    firsts = Counter(str(n).split()[0].lower() for n in names if str(n).split())
    return len(names) >= 2 and max(firsts.values(), default=0) >= CATALOG_SHARE * len(names)


def _spellings(groups: Sequence[List[Notice]]) -> Dict[str, str]:
    """Por cada misión, la escritura que más se repite entre todas sus lecturas."""
    readings: Dict[str, List[Sighting]] = {}
    for group in groups:
        for n in group:
            readings.setdefault(key(n.name), []).append(Sighting(n.second, " ".join(str(n.name).split()), 1.0))
    return {k: _best_spelling(v) for k, v in readings.items()}


# --- pantallas de carga -------------------------------------------------------------------
def loading_zones(readings: Sequence[Tuple[float, str]], scene: Sequence[float],
                  hud: Sequence[float]) -> List[ZoneEvent]:
    """Nombres de lugar leídos en una pantalla de carga (imagen quieta y sin HUD)."""
    events: List[ZoneEvent] = []
    per_second = Counter(int(second) for second, _ in readings)
    for second, text in sorted(readings):
        text = " ".join(text.split())
        if len(text.split()) > LOAD_MAX_WORDS or not looks_like_place(text) or not _NAME_CHARS.match(text):
            continue
        if per_second[int(second)] > LOAD_MAX_TEXTS:
            continue
        if not _loading(int(second), scene, hud):
            continue
        if events and key(events[-1].name) == key(text) and second - events[-1].second <= SAME_NOTICE:
            continue
        events.append(ZoneEvent(int(second), text))
    return events


def _loading(second: int, scene: Sequence[float], hud: Sequence[float]) -> bool:
    around = [s for s in range(second - STILL_AROUND, second + STILL_AROUND + 1) if 0 <= s < len(scene)]
    if not any(scene[s] < STILL_SCENE for s in around):
        return False
    return bool(hud) and 0 <= second < len(hud) and hud[second] < NO_HUD


# --- capítulos ----------------------------------------------------------------------------
def tidy_missions(missions: Sequence[MissionEvent]) -> List[MissionEvent]:
    """Avisos ya leídos (de la caché) con el nombre mal leído junto a otro bien leído: el mismo
    aviso, una vez y con el nombre que más sale (como `mission_events` con las lecturas)."""
    ordered = sorted(missions, key=lambda e: e.second)
    count = Counter(key(e.name) for e in ordered)
    def usual(name: str) -> str:
        close = [e.name for e in ordered if _similar(key(e.name), key(name), ON_SCREEN_SIMILAR)]
        return max(close, key=lambda n: (count[key(n)], len(n)), default=name)
    result: List[MissionEvent] = []
    for event in ordered:
        last = result[-1] if result else None
        if last is not None and event.second - last.second <= SAME_NOTICE and \
                _similar(key(last.name), key(event.name), ON_SCREEN_SIMILAR):
            continue
        result.append(event)
    return [MissionEvent(e.second, usual(e.name)) for e in result]


def apply_missions(chapters: Sequence[Chapter], missions: Sequence[MissionEvent], duration: int,
                   min_length: int = MIN_CHAPTER) -> Tuple[List[Chapter], List[str]]:
    """Un capítulo por misión desde cada aviso: los capítulos de serie (explorar, cinemática
    sin nombre) se parten donde sale el aviso de otra misión y toman su nombre. Los avisos
    seguidos de la misma misión no parten nada. Lo escrito a mano y los jefes no se tocan."""
    if not missions:
        return list(chapters), []
    missions = tidy_missions(missions)
    ordered = sorted(chapters, key=lambda c: c.start)
    ends = [c.start for c in ordered[1:]] + [duration]
    changes = _mission_changes(missions)
    result: List[Chapter] = []
    used: List[str] = []
    for chapter, end in zip(ordered, ends):
        if not _is_default(chapter):
            result.append(chapter)
            continue
        current = _mission_before(changes, chapter.start)
        pieces: List[List] = [[chapter.start, current]]
        for event in (e for e in changes if chapter.start <= e.second < end):
            if event.second - pieces[-1][0] < min_length:
                pieces[-1][1] = event.name
            elif end - event.second >= min_length:
                pieces.append([event.second, event.name])
        for start, name in pieces:
            if name:
                result.append(Chapter(start, MISSION_ICON, name, ChapterKind.EXPLORE))
                used += [name] if name not in used else []
            else:
                result.append(chapter if start == chapter.start else
                              Chapter(start, chapter.icon, chapter.title, chapter.kind))
    return _join_same(result), used


def _mission_changes(missions: Sequence[MissionEvent]) -> List[MissionEvent]:
    changes: List[MissionEvent] = []
    for event in sorted(missions, key=lambda e: e.second):
        if not changes or key(changes[-1].name) != key(event.name):
            changes.append(event)
    return changes


def _mission_before(changes: Sequence[MissionEvent], second: int) -> Optional[str]:
    before = [e for e in changes if e.second < second]
    return before[-1].name if before else None


def _is_default(chapter: Chapter) -> bool:
    return chapter.kind in (ChapterKind.EXPLORE, ChapterKind.CINEMATIC) and \
        chapter.title.strip() == DEFAULTS[chapter.kind][1]


def _join_same(chapters: List[Chapter]) -> List[Chapter]:
    """Dos capítulos seguidos de la misma misión son uno."""
    result: List[Chapter] = []
    for chapter in chapters:
        if result and chapter.icon == MISSION_ICON and result[-1].icon == MISSION_ICON \
                and key(result[-1].title) == key(chapter.title):
            continue
        result.append(chapter)
    return result
