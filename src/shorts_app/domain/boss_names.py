"""Nombre de cada jefe leído de la pantalla (OCR). Lógica pura, sin Qt ni OCR.

Casi todos los juegos escriben el nombre del jefe pegado a su barra de vida, encima o
debajo («Nv.22 Jinete sin Cabeza»). El análisis del motor ya sabe en qué fila está la barra
cada segundo (`VideoSignals.boss_row`), así que basta leer una franja alrededor de esa fila
en unos cuantos fotogramas del combate y quedarse con el texto que más se repite.

Aquí solo está lo que no depende de cómo se lee: qué momentos mirar, qué trozo de la imagen,
cómo limpiar el texto, cómo votar y cómo poner el nombre en los capítulos. Nada propio de un
juego: la posición sale de la barra detectada y el prefijo de nivel es un patrón general.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .chapters import DEFAULTS, Chapter, ChapterKind

SAMPLES_PER_FIGHT = 8        # fotogramas que se leen por combate
SKIP_START = 3               # s: al empezar el combate el nombre aún puede estar apareciendo
BAND_ABOVE = 0.09            # franja que se lee: este tanto de la altura por encima de la barra…
BAND_BELOW = 0.05            # …y este por debajo (hay juegos que lo escriben debajo)
BAND_MIN_HEIGHT = 0.13       # el lector de texto falla con franjas muy finas
BAND_LEFT, BAND_RIGHT = 0.18, 0.82   # las barras de jefe van centradas (el motor lo exige)
MIN_CONFIDENCE = 0.6
MIN_LETTERS = 3
MAX_LENGTH = 60

# «Nv.22 », «Lv 5», «Nivel 3», «Level 40», «Lvl.12»… delante del nombre.
_LEVEL_PREFIX = re.compile(r"^\s*(?:nv|niv|nivel|lv|lvl|level)\s*\.?\s*\d+\s*[.:·-]?\s*", re.IGNORECASE)
_DEFAULT_BOSS = re.compile(r"^" + re.escape(DEFAULTS[ChapterKind.BOSS][1]).replace(r"\{n\}", r"\d+") + r"$")


@dataclass(frozen=True)
class TextLine:
    """Un trozo de texto que el lector encontró en la imagen (coordenadas en píxeles)."""

    text: str
    confidence: float
    top: float
    bottom: float
    left: float = 0.0
    right: float = 0.0

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass(frozen=True)
class Band:
    """Rectángulo que se recorta, en fracciones de la imagen (0-1)."""

    left: float
    top: float
    right: float
    bottom: float
    bar: float               # dónde está la barra dentro de la franja (0 = arriba, 1 = abajo)


@dataclass(frozen=True)
class FightSample:
    """Un fotograma que leer: segundo del vídeo y franja de la imagen."""

    second: int
    band: Band


def name_band(row: int, buckets: int) -> Band:
    """Franja alrededor de la barra cuya fila (de 0 a `buckets` - 1) dio el análisis."""
    bar = (row + 0.5) / buckets
    top, bottom = max(0.0, bar - BAND_ABOVE), min(1.0, bar + BAND_BELOW)
    missing = BAND_MIN_HEIGHT - (bottom - top)
    if missing > 0:                       # pegada a un borde: se alarga hacia el otro lado
        top, bottom = max(0.0, top - missing), min(1.0, bottom + missing)
    return Band(BAND_LEFT, top, BAND_RIGHT, bottom, (bar - top) / (bottom - top))


def fight_seconds(chapters: Sequence[Chapter], duration: int) -> Dict[int, List[int]]:
    """Nº de combate → segundos en que hay capítulo de ese jefe."""
    ordered = sorted(chapters, key=lambda c: c.start)
    ends = [c.start for c in ordered[1:]] + [duration]
    result: Dict[int, List[int]] = {}
    for chapter, end in zip(ordered, ends):
        if chapter.kind == ChapterKind.BOSS and chapter.group:
            result.setdefault(chapter.group, []).extend(range(chapter.start, end))
    return result


def fight_samples(seconds: Sequence[int], rows: Sequence[int], buckets: int,
                  count: int = SAMPLES_PER_FIGHT) -> List[FightSample]:
    """Hasta `count` momentos repartidos por el combate en los que se ve la barra."""
    with_bar = [s for s in seconds[SKIP_START:] or seconds if 0 <= s < len(rows) and rows[s] >= 0]
    if not with_bar:
        return []
    step = len(with_bar) / min(count, len(with_bar))
    chosen = [with_bar[int(i * step + step / 2)] for i in range(min(count, len(with_bar)))]
    return [FightSample(s, name_band(rows[s], buckets)) for s in chosen]


def clean_name(text: str) -> str:
    """Quita el nivel de delante y espacios sobrantes: «Nv.9Marco de cuadro» → «Marco de cuadro»."""
    name = _LEVEL_PREFIX.sub("", text)
    return " ".join(name.split()).strip(" .:-·|")


def join_rows(lines: Iterable[TextLine]) -> List[TextLine]:
    """Une los trozos que están en la misma línea (el lector a veces da cada palabra suelta),
    de izquierda a derecha. La confianza de la línea es la del peor trozo."""
    rows: List[List[TextLine]] = []
    for line in sorted(lines, key=lambda l: l.middle):
        row = rows[-1] if rows else None
        if row and abs(line.middle - row[0].middle) <= (row[0].bottom - row[0].top) / 2:
            row.append(line)
        else:
            rows.append([line])
    joined = []
    for row in rows:
        row.sort(key=lambda l: l.left)
        joined.append(TextLine(" ".join(l.text for l in row), min(l.confidence for l in row),
                               min(l.top for l in row), max(l.bottom for l in row), row[0].left,
                               max(l.right for l in row)))
    return joined


def pick_line(lines: Iterable[TextLine], bar_y: float) -> Optional[str]:
    """De lo leído en una franja, el texto que parece el nombre: el más cercano a la barra."""
    good = [(line, clean_name(line.text)) for line in join_rows(lines) if line.confidence >= MIN_CONFIDENCE]
    good = [(line, name) for line, name in good if looks_like_name(name)]
    if not good:
        return None
    line, name = min(good, key=lambda pair: (abs(pair[0].middle - bar_y), -pair[0].confidence))
    return name


def vote(names: Iterable[Optional[str]], min_votes: int = 2) -> Optional[str]:
    """El nombre que más se repite (sin mirar mayúsculas ni espacios). De sus versiones se elige
    la que tiene más espacios: el lector a veces pega palabras («Marcode cuadro»)."""
    found = [n for n in names if n]
    if not found:
        return None
    groups: Dict[str, List[str]] = {}
    for name in found:
        groups.setdefault(name_key(name), []).append(name)
    key, versions = max(groups.items(), key=lambda kv: len(kv[1]))
    if len(versions) < min(min_votes, len(found)):
        return None
    spelled = Counter(versions)
    return max(spelled, key=lambda v: (v.count(" "), spelled[v]))


def is_default_boss_title(title: str) -> bool:
    return bool(_DEFAULT_BOSS.match(title.strip()))


def apply_boss_names(chapters: Sequence[Chapter], names: Dict[int, str]) -> Tuple[List[Chapter], List[int]]:
    """Pone el nombre leído en los capítulos de jefe que aún se llaman «Jefe N».
    Lo que el usuario ya escribió no se toca. Devuelve los capítulos y los combates renombrados."""
    renamed = set()
    result = []
    for chapter in chapters:
        name = names.get(chapter.group)
        if chapter.kind == ChapterKind.BOSS and name and is_default_boss_title(chapter.title):
            result.append(replace(chapter, title=name))
            renamed.add(chapter.group)
        else:
            result.append(chapter)
    return result, sorted(renamed)


def unnamed_fights(chapters: Sequence[Chapter]) -> List[int]:
    return sorted({c.group for c in chapters
                   if c.kind == ChapterKind.BOSS and c.group and is_default_boss_title(c.title)})


def looks_like_name(name: str) -> bool:
    letters = sum(ch.isalpha() for ch in name)
    return letters >= MIN_LETTERS and len(name) <= MAX_LENGTH and letters >= len(name.replace(" ", "")) / 2


def name_key(name: str) -> str:
    return "".join(name.split()).casefold()
