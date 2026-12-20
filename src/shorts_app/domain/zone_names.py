"""Nombre de la zona en los capítulos de explorar (OCR). Lógica pura, sin Qt ni OCR.

Muchos juegos (Elden Ring, Dark Souls, Lords of the Fallen…) escriben en grande el nombre del
lugar al entrar en una zona nueva. Aquí no se mira nada propio de un juego, solo lo que tienen
en común esos carteles:

- **Geometría:** una línea de texto GRANDE (más alta que un subtítulo) y sin muchas más líneas
  en la pantalla (un menú tiene muchas). Da igual DÓNDE: los souls lo ponen en el centro y los
  GTA abajo a la derecha. Lo que no cambia de sitio en varios fotogramas seguidos es HUD
  (dinero, munición…) y no se mira (`BoxMemory`).
- **Forma:** de 1 a 5 palabras, con letras, empieza en mayúscula y sin punto final. Un
  nombre pegado a una frase es quien habla en un subtítulo (`domain.speakers`), no un lugar.
- **Tiempo:** sale unos segundos y se va. Lo que se ve en muchos fotogramas del vídeo es HUD o
  menú, no un cartel. Si justo después la pantalla se va a negro es un «Has muerto», no un lugar.

Con eso salen los «avistamientos» (segundo + texto); los de un mismo cartel se juntan en un
`ZoneEvent` y con ellos se renombran (o parten) los capítulos «Explorando».

Dos casos más, igual de genéricos (pedidos por Rezi pensando en los GTA):
- **Título al empezar una cinemática** (el nombre de la misión en GTA 3): un cartel en los
  primeros segundos de una cinemática es un TÍTULO. La cinemática toma ese nombre y los
  capítulos que vienen detrás (explorar, conversaciones, más cinemáticas) se juntan con ella
  hasta el siguiente título o jefe: un capítulo por misión.
- **Zonas que cambian todo el rato** (conducir por la ciudad): si salen más de
  `NOISY_ZONES_PER_HOUR` carteles de zona por hora de explorar, no dicen nada y se ignoran.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .boss_names import MIN_CONFIDENCE, TextLine, join_rows, name_key
from .speakers import speaker_pairs
from .chapters import DEFAULTS, MIN_CHAPTER, Chapter, ChapterKind

# --- geometría del cartel (fracciones de la imagen) ----------------------------------------
MIN_HEIGHT = 0.04           # alto de la línea: un subtítulo ronda 0,025-0,035; un cartel, 0,045-0,07
MAX_WIDTH = 0.75
MAX_LINES = 6               # más líneas a la vez = menú, mapa o inventario
MAX_BOXES = 12              # lo mismo con las cajas sin leer (antes de pasar el lector)

# --- forma del texto ----------------------------------------------------------------------
MAX_WORDS = 5
MAX_LENGTH = 40
MIN_LETTERS = 3
_END_PUNCTUATION = tuple(".,;:!?¡¿…")
_QUOTES = "'\"*‘’“”`´"      # «*»: así lee a veces el lector unas comillas de adorno
_HYPHEN_GAP = re.compile(r"(?<=\w)- (?=\w)")   # «Waka- gashira»: el lector mete un espacio

# --- tiempo -------------------------------------------------------------------------------
MERGE_GAP = 10              # s: avistamientos parecidos a menos de esto = el mismo cartel
SAME_TEXT = 0.8             # parecido mínimo (0-1) para que dos lecturas cuenten como el mismo texto
STATIC_SHARE = 0.05         # en más de este tanto de los fotogramas leídos = HUD o menú, no un cartel
SURE_CONFIDENCE = 0.9       # un cartel visto en un solo fotograma vale si se leyó con esta confianza
DEATH_WINDOW = 8            # s: si en este rato la pantalla se va a negro, era un «Has muerto»
DARK = 0.05                 # brillo medio (0-1) por debajo del cual la pantalla es negra
DARK_SECONDS = 2

OPENING_BEFORE = 5          # s: un cartel justo antes de la cinemática también es su título…
OPENING_AFTER = 20          # …y uno en sus primeros segundos
NOISY_ZONES_PER_HOUR = 12   # más carteles de zona que esto por hora de explorar = ruido

ZONE = "zona"
TITLE = "titulo"
LOADING = "carga"           # nombre leído en una pantalla de carga (`domain.notices`): más fiable
MISSION = "mision"          # aviso de misión (`domain.notices`): un capítulo por misión
ZONE_ICON = DEFAULTS[ChapterKind.EXPLORE][0]
CINEMATIC_ICON, CINEMATIC_TITLE = DEFAULTS[ChapterKind.CINEMATIC]
MIN_YOUTUBE = 10            # s: YouTube no acepta capítulos más cortos
DEFAULT_TITLE = DEFAULTS[ChapterKind.EXPLORE][1]


@dataclass(frozen=True)
class Sighting:
    """Un posible cartel de zona leído en un fotograma."""

    second: float
    text: str
    confidence: float


@dataclass(frozen=True)
class ZoneEvent:
    """Se vio el cartel `name` en el segundo `second` (el primer fotograma en que se vio).
    `kind`: ZONE (se entró en un sitio) o TITLE (título al empezar una cinemática: misión)."""

    second: int
    name: str
    kind: str = ZONE
    opening: int = -1         # TITLE: segundo en que empieza su cinemática (-1 = no se sabe)
    seen: int = field(default=1, compare=False)   # en cuántos fotogramas se leyó (el título de verdad se lee muchas veces)


# --- un fotograma -------------------------------------------------------------------------
class BoxMemory:
    """Recuerda las cajas de texto grandes de los últimos fotogramas para saber cuáles son NUEVAS.

    Una caja que estaba en el mismo sitio en `STABLE_HITS` de los últimos `HISTORY` fotogramas
    es HUD (dinero, hora, munición): no se lee. Un cartel aparece y se va, así que en sus
    primeros fotogramas es nuevo y se lee (se ve 1-3 veces antes de contar como fijo)."""

    HISTORY = 6
    STABLE_HITS = 3
    SAME_PLACE = 0.02           # fracción de la imagen: misma caja si los bordes se mueven menos

    def __init__(self, min_height: float = MIN_HEIGHT) -> None:
        self._past: List[List[Tuple[float, float, float, float]]] = []
        self._min_height = min_height

    def worth_reading(self, boxes: Sequence[TextLine], width: float, height: float) -> bool:
        """Filtro rápido con las cajas SIN leer: ¿hay una caja grande que no sea HUD fijo?"""
        return bool(self.fresh(boxes, width, height)) and len(boxes) <= MAX_BOXES

    def tall(self, boxes: Sequence[TextLine], width: float, height: float) -> List[TextLine]:
        """Las cajas de al menos `min_height`, fijas o no. Para los avisos: uno nuevo sale en el
        mismo sitio que el anterior (Witcher 1, 36:36: «New Quest: Suspect: Ramsmeat» justo
        tras «Quest Updated: The Crown Witness») y por la posición parecía HUD fijo."""
        return [b for b in boxes if _title_geometry(b, width, height, self._min_height)]

    def fresh(self, boxes: Sequence[TextLine], width: float, height: float) -> List[TextLine]:
        """Las cajas de al menos `min_height` que no son HUD fijo (aún sin leer)."""
        if width <= 0 or height <= 0:
            return []
        tall = [b for b in boxes if _title_geometry(b, width, height, self._min_height)]
        big = [(b.left / width, b.top / height, b.right / width, b.bottom / height) for b in tall]
        fresh = [b for b, box in zip(tall, big) if sum(self._seen(box, past) for past in self._past) < self.STABLE_HITS]
        self._past = (self._past + [big])[-self.HISTORY:]
        return fresh

    def _seen(self, box: Tuple[float, float, float, float], frame: Sequence[Tuple[float, float, float, float]]) -> bool:
        return any(all(abs(a - b) <= self.SAME_PLACE for a, b in zip(box, other)) for other in frame)


def has_title_box(boxes: Sequence[TextLine], width: float, height: float) -> bool:
    """Un solo fotograma, sin memoria: ¿hay alguna caja con tamaño de cartel?"""
    return bool(boxes) and len(boxes) <= MAX_BOXES and any(_title_geometry(b, width, height) for b in boxes)


def title_lines(lines: Iterable[TextLine], width: float, height: float) -> List[TextLine]:
    """Las líneas leídas de un fotograma que tienen pinta de cartel de zona."""
    lines = list(lines)
    rows = [row for row in join_rows(lines) if row.confidence >= MIN_CONFIDENCE]
    if not rows or len(rows) > MAX_LINES:
        return []
    dialogue = {name_key(text) for pair in speaker_pairs(lines) for text in pair}
    return [replace(row, text=clean_title(row.text)) for row in rows
            if _title_geometry(row, width, height) and looks_like_place(row.text)
            and name_key(row.text) not in dialogue]


def looks_like_place(text: str) -> bool:
    """Forma de cartel. Un texto ENTRE COMILLAS es un título (GTA 3: «'Plaster Blaster'»): puede
    empezar en minúscula (el lector no distingue las versalitas) y acabar en «!» o «?»."""
    text = " ".join(text.split())
    inner, quoted = _unquote(text)
    words = inner.split()
    letters = sum(ch.isalpha() for ch in inner)
    first = next((ch for ch in inner if ch.isalpha()), "")
    return (0 < len(words) <= MAX_WORDS and len(inner) <= MAX_LENGTH and letters >= MIN_LETTERS
            and letters >= 0.7 * len(inner.replace(" ", "")) and (first.isupper() or quoted)
            and (quoted or not inner.endswith(_END_PUNCTUATION)))


def clean_title(text: str) -> str:
    """El nombre tal como se enseña: sin las comillas y, si iba entre comillas (letras de adorno
    que el lector lee con mayúsculas al azar: «'grand theFt aeRo'»), en mayúscula cada palabra."""
    text = " ".join(text.split())
    inner, quoted = _unquote(text)
    inner = _HYPHEN_GAP.sub("-", inner)
    if not quoted:
        return inner
    return " ".join(word[:1].upper() + word[1:].lower() for word in inner.split())


def _unquote(text: str) -> Tuple[str, bool]:
    """(texto sin comillas, ¿iba entre comillas?). Basta una al principio o al final: el lector a
    veces se come la otra o la confunde con «*» o «?»."""
    starts, ends = text[:1] in _QUOTES, text[-1:] in _QUOTES
    inner = text.strip(_QUOTES + " ")
    if not (starts or ends):
        return text, False
    return inner, True


# --- todo el vídeo ------------------------------------------------------------------------
def zone_events(sightings: Sequence[Sighting], frames_read: int,
                brightness: Sequence[float] = ()) -> List[ZoneEvent]:
    """Junta los avistamientos en carteles de zona y quita los que no lo son.

    `frames_read`: cuántos fotogramas se miraron en total (para saber qué es HUD fijo).
    `brightness`: brillo medio por segundo del análisis (para descartar las muertes)."""
    common = _static_texts(sightings, frames_read)
    groups: List[List[Sighting]] = []
    for sighting in sorted(sightings, key=lambda s: s.second):
        if name_key(sighting.text) in common:
            continue
        group = next((g for g in reversed(groups) if sighting.second - g[-1].second <= MERGE_GAP
                      and _similar(g[0].text, sighting.text)), None)
        if group is None:
            groups.append([sighting])
        else:
            group.append(sighting)
    events = []
    for group in groups:
        if len(group) < 2 and group[0].confidence < SURE_CONFIDENCE:
            continue
        second = int(group[0].second)
        if _dark_soon(brightness, int(group[-1].second)):
            continue
        events.append(ZoneEvent(second, _best_spelling(group), seen=len(group)))
    return events


def classify_events(events: Sequence[ZoneEvent], chapters: Sequence[Chapter],
                    openings: Sequence[int] = ()) -> List[ZoneEvent]:
    """Marca como TITLE los carteles que salen al empezar una cinemática. `openings`: inicios
    de cinemáticas que no llegaron a capítulo (más cortas que un capítulo)."""
    starts = sorted({c.start for c in chapters if c.kind == ChapterKind.CINEMATIC} | set(openings))
    result = []
    for e in events:
        opening = next((s for s in starts if -OPENING_BEFORE <= e.second - s <= OPENING_AFTER), None)
        result.append(replace(e, kind=TITLE, opening=opening) if opening is not None
                      else replace(e, kind=ZONE, opening=-1))
    return result


def opening_ranges(chapters: Sequence[Chapter], duration: int,
                   openings: Sequence[int] = ()) -> List[Tuple[int, int]]:
    """Los primeros segundos de cada cinemática, donde se busca su título."""
    starts = {c.start for c in chapters if c.kind == ChapterKind.CINEMATIC} | set(openings)
    return [(max(0, s - OPENING_BEFORE), min(duration, s + OPENING_AFTER)) for s in sorted(starts)]


def apply_place_names(chapters: Sequence[Chapter], events: Sequence[ZoneEvent], duration: int,
                      min_length: int = MIN_CHAPTER) -> Tuple[List[Chapter], List[str]]:
    """Primero los títulos (un capítulo por misión) y luego las zonas en lo que queda, salvo
    que cambien tanto que sean ruido. Devuelve los capítulos y los nombres usados."""
    from .notices import MissionEvent, apply_missions     # notices importa este módulo
    # Con avisos de misión, ellos dicen qué misión es; un «título» leído al empezar una escena
    # sobra y puede ser un nombre flotante (Witcher 1: «Cityguard» a 41:26 se quedaba con todo
    # lo que venía detrás y tapaba dos misiones).
    has_missions = any(e.kind == MISSION for e in events)
    titles = [] if has_missions else [e for e in events if e.kind == TITLE]
    loading = [replace(e, kind=ZONE) for e in events if e.kind == LOADING]
    # Con nombres de pantalla de carga, los demás carteles sueltos sobran (Witcher 1: nombres de
    # enemigos y objetos que flotan sobre ellos se colaban como zonas).
    zones = loading or [e for e in events if e.kind == ZONE]
    result, used = _apply_titles(chapters, titles, duration)
    missions = [MissionEvent(e.second, e.name) for e in events if e.kind == MISSION]
    result, mission_names = apply_missions(result, missions, duration, min_length)
    used += [n for n in mission_names if n not in used]
    if _too_many(zones, result, duration):
        return result, used
    result, zone_names = apply_zone_names(result, zones, duration, min_length)
    return result, used + [n for n in zone_names if n not in used]


def apply_zone_names(chapters: Sequence[Chapter], events: Sequence[ZoneEvent], duration: int,
                     min_length: int = MIN_CHAPTER) -> Tuple[List[Chapter], List[str]]:
    """Pone el nombre de la zona en los capítulos que aún se llaman «Explorando».

    - Un cartel dentro del capítulo (o al poco de empezar) le da su nombre.
    - Si el cartel sale a mitad, el capítulo se parte ahí (si los dos trozos duran ≥ `min_length`).
    - Sin cartel dentro, se sigue en la zona del último cartel visto antes (después de una
      cinemática o un jefe vuelves a la misma zona). Antes del primer cartel: «Explorando».
    Lo que el usuario ya escribió no se toca. Devuelve los capítulos y los nombres usados."""
    ordered = sorted(chapters, key=lambda c: c.start)
    ends = [c.start for c in ordered[1:]] + [duration]
    events = sorted(events, key=lambda e: e.second)
    result: List[Chapter] = []
    used: List[str] = []
    for chapter, end in zip(ordered, ends):
        if chapter.kind != ChapterKind.EXPLORE or chapter.title.strip() != DEFAULT_TITLE:
            result.append(chapter)
            continue
        current = _zone_before(events, chapter.start)
        pieces: List[List] = [[chapter.start, current]]
        for event in (e for e in events if chapter.start <= e.second < end):
            if event.second - pieces[-1][0] < min_length:
                pieces[-1][1] = event.name           # al poco de empezar: es el nombre de este trozo
            elif end - event.second >= min_length:
                pieces.append([event.second, event.name])
        for start, name in pieces:
            result.append(replace(chapter, start=start, title=name or DEFAULT_TITLE))
            if name and name not in used:
                used.append(name)
    return result, used


def explore_ranges(chapters: Sequence[Chapter], duration: int) -> List[Tuple[int, int]]:
    """Tramos (inicio, fin) de los capítulos de explorar, con los seguidos ya unidos."""
    ordered = sorted(chapters, key=lambda c: c.start)
    ends = [c.start for c in ordered[1:]] + [duration]
    ranges: List[Tuple[int, int]] = []
    for chapter, end in zip(ordered, ends):
        if chapter.kind != ChapterKind.EXPLORE or end <= chapter.start:
            continue
        if ranges and ranges[-1][1] == chapter.start:
            ranges[-1] = (ranges[-1][0], end)
        else:
            ranges.append((chapter.start, end))
    return ranges


def has_unnamed_explore(chapters: Sequence[Chapter]) -> bool:
    """¿Queda algún capítulo de explorar o cinemática con su título de serie?"""
    return any(c.kind in (ChapterKind.EXPLORE, ChapterKind.CINEMATIC) and _is_default(c) for c in chapters)


def scan_ranges(chapters: Sequence[Chapter], duration: int,
                openings: Sequence[int] = ()) -> List[Tuple[int, int]]:
    """Dónde se buscan carteles: los tramos de explorar y el principio de cada cinemática."""
    ranges = sorted(explore_ranges(chapters, duration) + opening_ranges(chapters, duration, openings))
    merged: List[Tuple[int, int]] = []
    for start, end in ranges:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        elif end > start:
            merged.append((start, end))
    return merged


# --- privados -----------------------------------------------------------------------------
def _is_default(chapter: Chapter) -> bool:
    return chapter.kind != ChapterKind.BOSS and chapter.title.strip() == DEFAULTS[chapter.kind][1]


def _apply_titles(chapters: Sequence[Chapter], titles: Sequence[ZoneEvent],
                  duration: int) -> Tuple[List[Chapter], List[str]]:
    """La cinemática con título se llama así y se queda con los capítulos de serie que la siguen
    (explorar, conversación, cinemática) hasta el siguiente título, jefe o capítulo escrito a mano."""
    ordered = _anchor_titles(sorted(chapters, key=lambda c: c.start), titles)
    ends = [c.start for c in ordered[1:]] + [duration]
    result: List[Chapter] = []
    used: List[str] = []
    mission = False                      # dentro de una misión: los de serie se juntan con ella
    for chapter, end in zip(ordered, ends):
        candidates = [t for t in titles if chapter.kind == ChapterKind.CINEMATIC
                      and -OPENING_BEFORE <= t.second - chapter.start <= OPENING_AFTER]
        # El que más se leyó (un subtítulo o una lectura suelta del HUD salen menos veces).
        title = max(candidates, key=lambda t: (t.seen, -t.second), default=None)
        if title and _is_default(chapter):
            result.append(replace(chapter, title=title.name))
            used += [title.name] if title.name not in used else []
            mission = True
        elif mission and _is_default(chapter):
            continue                     # parte de la misión: el capítulo de antes llega hasta aquí
        else:
            result.append(chapter)
            mission = False
    if result and result[0].start != 0:
        result[0] = replace(result[0], start=0)
    return result, used


def _anchor_titles(chapters: List[Chapter], titles: Sequence[ZoneEvent]) -> List[Chapter]:
    """Un título cuya cinemática no llegó a capítulo (más corta que un capítulo, se quedó dentro
    de «Explorando») abre uno nuevo donde empieza esa cinemática. Solo dentro de capítulos de
    serie: lo escrito a mano y los jefes no se parten. Si ya empieza un capítulo de serie a
    menos de `MIN_YOUTUBE` s, ese pasa a ser la cinemática (YouTube no deja capítulos tan cortos)."""
    result = list(chapters)
    for title in titles:
        start = title.opening
        if start < 0 or any(c.kind == ChapterKind.CINEMATIC and -OPENING_BEFORE <= title.second - c.start <= OPENING_AFTER
                            for c in result):
            continue
        near = [c for c in result if abs(c.start - start) < MIN_YOUTUBE]
        if near:
            if all(_is_default(c) for c in near):
                first = min(near, key=lambda c: c.start)
                result = [c for c in result if c not in near]
                result.append(Chapter(first.start, CINEMATIC_ICON, CINEMATIC_TITLE, ChapterKind.CINEMATIC))
        else:
            host = next((c for c in reversed(result) if c.start <= start), None)
            if host is not None and _is_default(host):
                result.append(Chapter(start, CINEMATIC_ICON, CINEMATIC_TITLE, ChapterKind.CINEMATIC))
        result.sort(key=lambda c: c.start)
    return result


def _too_many(zones: Sequence[ZoneEvent], chapters: Sequence[Chapter], duration: int) -> bool:
    explore = sum(end - start for start, end in explore_ranges(chapters, duration))
    return len(zones) > max(4, NOISY_ZONES_PER_HOUR * explore / 3600)


def _title_geometry(line: TextLine, width: float, height: float, min_height: float = MIN_HEIGHT) -> bool:
    if width <= 0 or height <= 0:
        return False
    tall = (line.bottom - line.top) / height
    wide = (line.right - line.left) / width
    return tall >= min_height and wide <= MAX_WIDTH


def _static_texts(sightings: Sequence[Sighting], frames_read: int) -> set:
    """Textos que se ven en demasiados fotogramas (HUD, menús que vuelven una y otra vez)."""
    seen: Dict[str, set] = {}
    for sighting in sightings:
        seen.setdefault(name_key(sighting.text), set()).add(round(sighting.second, 1))
    limit = max(STATIC_SHARE * frames_read, 6)
    return {key for key, seconds in seen.items() if len(seconds) > limit}


def _similar(a: str, b: str) -> bool:
    return SequenceMatcher(None, name_key(a), name_key(b)).ratio() >= SAME_TEXT


def _best_spelling(group: Sequence[Sighting]) -> str:
    """Palabra a palabra, la lectura que más se repite (a igualdad, la de más confianza): de
    «Grand I Theft Aero», «Grand I Thert Aero», «Grand Gheft Aero» ×2 y «Grand' Theft Aero-»
    (gta3 9, 19 dic) sale «Grand Theft Aero». Si las lecturas no casan palabra a palabra, la
    lectura entera que más se repite; a igualdad, la de más espacios (el lector los pega) y
    luego la de más confianza."""
    texts = [" ".join(s.text.split()) for s in group]
    voted = _word_vote([(_clean_words(t, texts), s.confidence) for t, s in zip(texts, group)])
    if voted:
        return voted
    counts = Counter(texts)
    confidence = {t: max(s.confidence for s in group if " ".join(s.text.split()) == t) for t in counts}
    return max(counts, key=lambda t: (counts[t], t.count(" "), confidence[t]))


_EDGE_NOISE = "'’‘`-_.,"     # restos del borde de las letras animadas («Grand'», «Aero-»)


def _clean_words(text: str, texts: Sequence[str]) -> List[str]:
    """Las palabras de una lectura sin el ruido del lector: comillas o guiones pegados al borde
    y letras sueltas que no salen en la mitad de las lecturas («Grand I Theft»; «A Drop In The
    Ocean» sí guarda su «A»)."""
    words = [w.strip(_EDGE_NOISE) or w for w in text.split()]
    def usual(word: str) -> bool:
        return sum(word in other.split() for other in texts) * 2 >= len(texts)
    return [w for w in words if len(w) > 1 or usual(w)]


def _word_vote(readings: Sequence[Tuple[List[str], float]]) -> str:
    """"" con menos de 2 lecturas o si las de más votos no tienen las mismas palabras."""
    if len(readings) < 2:
        return ""
    sizes = Counter(len(words) for words, _ in readings if words)
    if not sizes:
        return ""
    size = max(sizes, key=lambda n: (sizes[n], n))
    if sizes[size] * 2 < len(readings):
        return ""
    same = [(words, confidence) for words, confidence in readings if len(words) == size]
    chosen = []
    for i in range(size):
        votes: Counter = Counter()
        weight: Counter = Counter()
        for words, confidence in same:
            votes[words[i]] += 1
            weight[words[i]] += confidence
        chosen.append(max(votes, key=lambda w: (votes[w], weight[w])))
    return " ".join(chosen)


def _dark_soon(brightness: Sequence[float], second: int) -> bool:
    run = 0
    for value in brightness[second:second + DEATH_WINDOW + DARK_SECONDS]:
        run = run + 1 if value < DARK else 0
        if run >= DARK_SECONDS:
            return True
    return False


def _zone_before(events: Sequence[ZoneEvent], second: int) -> Optional[str]:
    before = [e for e in events if e.second < second]
    return before[-1].name if before else None
