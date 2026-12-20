"""Capítulos de YouTube ("marcas de tiempo" en la descripción). Lógica pura.

    00:00 [🗺️] Explorando
    04:35 [🎬] Cinemática
    05:10 Jefe 1
    09:40 [❌] Jefe 1          ← el último intento, el que lo vence (formato de Rezi)

Se parte de una etiqueta por segundo (qué está pasando: explorar, cinemática, diálogo o el
combate N contra un jefe; la pone `services/chapter_detector.py` con la detección del motor).
Los tramos seguidos con la misma etiqueta son un capítulo; los demasiado cortos se unen al
vecino más largo, para que no salga un capítulo de 8 s por un menú.

Reglas de YouTube (https://support.google.com/youtube/answer/9884579): el primero en 00:00,
al menos 3, en orden y cada uno de 10 s o más.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import Enum
from typing import List, Mapping, Optional, Sequence, Tuple

MIN_CHAPTER = 30          # s: un capítulo más corto se une al vecino (YouTube exige ≥ 10)
YOUTUBE_MIN_LENGTH = 10
YOUTUBE_MIN_COUNT = 3

# Iconos que se pueden elegir por capítulo ("" = sin icono, como los jefes).
ICONS = ("", "🗺️", "🎬", "🎭", "💬", "❌", "❗", "🎇", "⚔️", "🏆")


class ChapterKind(str, Enum):
    EXPLORE = "explorar"
    CINEMATIC = "cine"
    DIALOGUE = "dialogo"
    BOSS = "jefe"


# Icono y título con los que nace cada tipo (luego se editan a mano).
DEFAULTS = {
    ChapterKind.EXPLORE: ("🗺️", "Explorando"),
    ChapterKind.CINEMATIC: ("🎬", "Cinemática"),
    ChapterKind.DIALOGUE: ("💬", "Conversación"),
    ChapterKind.BOSS: ("", "Jefe {n}"),
}

FINAL_ATTEMPT_ICON = "❌"   # Rezi marca así el último intento contra un jefe (el que lo vence)

Label = Tuple[ChapterKind, int]   # (tipo, nº de combate; 0 si no es un jefe)


@dataclass(frozen=True)
class Chapter:
    start: int                 # segundo del vídeo
    icon: str
    title: str
    kind: ChapterKind = ChapterKind.EXPLORE
    group: int = 0             # combates: los capítulos del mismo jefe comparten número

    @property
    def line(self) -> str:
        icon = f"[{self.icon}] " if self.icon else ""
        return f"{format_timestamp(self.start)} {icon}{self.title.strip()}"


@dataclass(frozen=True)
class VideoChapters:
    """Los capítulos de un vídeo y lo que dura (para el formato y las reglas de YouTube)."""

    duration: int
    chapters: Tuple[Chapter, ...]

    @property
    def text(self) -> str:
        return to_youtube_text(self.chapters)

    @property
    def problems(self) -> List[str]:
        return youtube_problems(self.chapters, self.duration)

    def with_chapters(self, chapters: Sequence[Chapter]) -> "VideoChapters":
        return VideoChapters(self.duration, tuple(sorted(chapters, key=lambda c: c.start)))


def build_chapters(labels: Sequence[Label], min_length: int = MIN_CHAPTER,
                   final_attempts: Optional[Mapping[int, int]] = None) -> List[Chapter]:
    """Un capítulo por cada tramo con la misma etiqueta, sin tramos cortos.

    `final_attempts`: nº de combate (el de las etiquetas) → segundo en que empieza el último
    intento. Ese intento sale como capítulo aparte con [❌]; si es el único intento (o queda
    muy pegado al principio del tramo), el [❌] va en el capítulo del jefe.
    """
    runs = _split_final_attempts(_absorb_short(_runs(labels), min_length), final_attempts or {}, min_length)
    numbers = _boss_numbers(runs)
    chapters = []
    for kind, group, start, _, final in runs:
        icon, title = DEFAULTS[kind]
        number = numbers.get(group, 0)
        chapters.append(Chapter(start, FINAL_ATTEMPT_ICON if final else icon, title.format(n=number), kind, number))
    if chapters:
        chapters[0] = replace(chapters[0], start=0)   # YouTube: el primero en 00:00
    return chapters


def to_youtube_text(chapters: Sequence[Chapter]) -> str:
    return "\n".join(c.line for c in sorted(chapters, key=lambda c: c.start))


def youtube_problems(chapters: Sequence[Chapter], duration: int) -> List[str]:
    """Por qué YouTube no mostraría estos capítulos (lista vacía = todo bien)."""
    problems = []
    ordered = sorted(chapters, key=lambda c: c.start)
    if len(ordered) < YOUTUBE_MIN_COUNT:
        problems.append(f"Hacen falta al menos {YOUTUBE_MIN_COUNT} capítulos.")
    if ordered and ordered[0].start != 0:
        problems.append("El primer capítulo tiene que empezar en 00:00.")
    ends = [c.start for c in ordered[1:]] + [duration]
    for chapter, end in zip(ordered, ends):
        if end - chapter.start < YOUTUBE_MIN_LENGTH:
            problems.append(f"«{chapter.title}» ({format_timestamp(chapter.start)}) "
                            f"dura menos de {YOUTUBE_MIN_LENGTH} s.")
    if any(not c.title.strip() for c in ordered):
        problems.append("Hay capítulos sin título.")
    return problems


def rename_boss(chapters: Sequence[Chapter], index: int, title: str) -> List[Chapter]:
    """Cambia el título del capítulo `index`; si es un jefe, también el de los demás capítulos
    del MISMO combate que aún tenían el mismo título (el combate partido por una cinemática)."""
    target = chapters[index]
    result = []
    for i, chapter in enumerate(chapters):
        same_fight = (target.kind == ChapterKind.BOSS and chapter.kind == ChapterKind.BOSS
                      and chapter.group == target.group and chapter.title == target.title)
        result.append(replace(chapter, title=title) if i == index or same_fight else chapter)
    return result


def format_timestamp(seconds: int) -> str:
    """04:35 y, a partir de la primera hora, 01:05:58 (YouTube entiende las dos)."""
    h, rem = divmod(max(int(seconds), 0), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


_TIMESTAMP = re.compile(r"^\s*(?:(\d+):)?(\d{1,2}):(\d{2})\s*$")


def parse_timestamp(text: str) -> Optional[int]:
    """'4:35', '04:35' o '1:05:58' → segundos. None si no se entiende."""
    match = _TIMESTAMP.match(text)
    if not match:
        return None
    h, m, s = (int(g) if g else 0 for g in match.groups())
    if s >= 60 or (match.group(1) and m >= 60):
        return None
    return h * 3600 + m * 60 + s


# --- privados -----------------------------------------------------------------------------
_Run = List   # [tipo, grupo, inicio, fin]


def _runs(labels: Sequence[Label]) -> List[_Run]:
    runs: List[_Run] = []
    for second, (kind, group) in enumerate(labels):
        if runs and runs[-1][0] == kind and runs[-1][1] == group:
            runs[-1][3] = second + 1
        else:
            runs.append([kind, group, second, second + 1])
    return runs


def _absorb_short(runs: List[_Run], min_length: int) -> List[_Run]:
    """El tramo más corto se une a su vecino más largo hasta que no quede ninguno corto."""
    runs = [list(r) for r in runs]
    while len(runs) > 1:
        index = min(range(len(runs)), key=lambda i: runs[i][3] - runs[i][2])
        if runs[index][3] - runs[index][2] >= min_length:
            break
        neighbours = [i for i in (index - 1, index + 1) if 0 <= i < len(runs)]
        host = max(neighbours, key=lambda i: runs[i][3] - runs[i][2])
        first, last = sorted((index, host))
        runs[first:last + 1] = [[runs[host][0], runs[host][1], runs[first][2], runs[last][3]]]
        runs = _join_equal(runs)
    return runs


def _join_equal(runs: List[_Run]) -> List[_Run]:
    joined: List[_Run] = []
    for run in runs:
        if joined and joined[-1][:2] == run[:2]:
            joined[-1][3] = run[3]
        else:
            joined.append(list(run))
    return joined


def _split_final_attempts(runs: List[_Run], final_attempts: Mapping[int, int], min_length: int) -> List[_Run]:
    """Añade a cada tramo una 5.ª columna «es el último intento» y parte el tramo del jefe
    donde empieza ese intento. Columnas: [tipo, grupo, inicio, fin, último]."""
    out: List[_Run] = [list(r) + [False] for r in runs]
    for group, second in final_attempts.items():
        fight = [r for r in out if r[0] == ChapterKind.BOSS and r[1] == group]
        if not fight:
            continue
        # El tramo donde cae el inicio del último intento (o el último del combate si cae fuera).
        host = next((r for r in fight if r[2] <= second < r[3]), fight[-1])
        if second - host[2] < min_length or host[3] - second < YOUTUBE_MIN_LENGTH:
            host[4] = True                          # único intento o demasiado pegado: el mismo capítulo
            continue
        index = out.index(host)
        out[index:index + 1] = [[host[0], group, host[2], second, False], [host[0], group, second, host[3], True]]
    return out


def _boss_numbers(runs: Sequence[_Run]) -> dict:
    """Jefe 1, Jefe 2… por orden de aparición (los trozos del mismo combate, mismo número)."""
    numbers: dict = {}
    for kind, group, *_ in runs:
        if kind == ChapterKind.BOSS and group not in numbers:
            numbers[group] = len(numbers) + 1
    return numbers
