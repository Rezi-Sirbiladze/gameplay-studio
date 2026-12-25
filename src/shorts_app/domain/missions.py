"""Las misiones de un vídeo a partir de los carteles grandes que ya se leen para los fails.

Lógica pura, genérica. Muchos juegos escriben el título de la misión ENTRE COMILLAS al empezarla y
otra vez en cada reintento; un cartel de la calle o el HUD no llevan comillas. Con eso se sabe:

- dónde empieza cada misión (los reintentos, el mismo título otra vez, son la misma);
- un fallo cuyo cartel no se leyó: el título vuelve sin ningún fallo entre medias;
- dónde buscar el cartel de haberla superado (`search_spans`), más pequeño que los de fallo;
- lo que se empezó y se dejó enseguida (cargar otra partida por error): ni misión ni resumen.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable, List, Sequence, Tuple

from .boss_names import TextLine, join_rows
from .chapters import Chapter
from .deaths import FAIL_TEXTS
from .montage import MontagePiece, Range
from .zone_names import TITLE, ZoneEvent, clean_title, looks_like_place

Reading = Tuple[float, str]

SAME_TITLE = 0.8           # parecido mínimo (0-1) para que dos lecturas sean el mismo título
PIECE_LETTERS = 4          # letras de un título leído a medias para saber que es el mismo
SAME_SHOWING = 15          # s: dos lecturas más cerca que esto son la misma vez que salió
RETRY_LAG = 4              # s entre el cartel de fallo y volver a ver el título
ABANDONED = 120            # s: una misión sin fallo ni final que dura menos se dejó sin jugar
SEARCH_BACK = 300          # s antes de la siguiente misión donde se busca el cartel de superada
PASS_TEXTS = ("mission passed", "mission complete", "mission completed", "mission accomplished",
              "mision superada", "mision cumplida", "mision completada", "mision completa")
PASS_MATCH = 0.8
# Sobre una imagen movida a veces solo se lee la palabra que lo dice («assed!»). Suelta y grande vale:
# solo se busca al final de una misión.
PASS_WORDS = ("passed", "completed", "accomplished", "superada", "cumplida", "completada")
PASS_WORD_MATCH = 0.83
PASS_HEIGHT = 0.04         # alto mínimo del cartel (fracción de la imagen): un subtítulo ronda 0,03
PASS_KIND = "superada"
PASS_BEFORE, PASS_AFTER = 8, 4     # s del resumen alrededor del cartel: cómo la superas y el cartel

_QUOTED = re.compile(r"['\"‘’“”`´]\s*([^'\"‘’“”`´].*?)\s*['\"‘’“”`´]\s*$")


@dataclass(frozen=True)
class Mission:
    start: int
    end: int                       # donde empieza la siguiente (o acaba el vídeo)
    name: str
    shown: Tuple[int, ...] = ()    # cada vez que salió su título: la primera y los reintentos


def quoted_title(text: str) -> str:
    """El título si el cartel lleva comillas a los DOS lados («金 "maRked man'» → «Marked Man»), sin
    lo que el lector pega delante; "" si no. Con una sola comilla suele ser ruido de una matrícula."""
    found = _QUOTED.search(" ".join(text.split()))
    if not found:
        return ""
    quoted = f"'{found.group(1)}'"
    return clean_title(quoted) if looks_like_place(quoted) else ""


def find_missions(signs: Iterable[Reading], duration: int) -> List[Mission]:
    """Las misiones en orden; el mismo título seguido (reintentos) es una sola."""
    groups: List[List[Tuple[int, str]]] = []
    for second, text in sorted(signs):
        name = quoted_title(text) or (groups[-1][0][1] if groups and _piece_of(text, groups[-1][0][1]) else "")
        if not name:
            continue
        if groups and _same(groups[-1][0][1], name):
            groups[-1].append((int(second), name))
        else:
            groups.append([(int(second), name)])
    starts = [group[0][0] for group in groups] + [duration]
    return [Mission(group[0][0], max(end, group[0][0]), Counter(n for _, n in group).most_common(1)[0][0],
                    _showings([s for s, _ in group]))
            for group, end in zip(groups, starts[1:])]


def retry_fails(missions: Sequence[Mission], fails: Sequence[int]) -> List[int]:
    """Los fallos que delata un reintento: el título sale otra vez y entre medias no se leyó ninguno."""
    found = []
    for mission in missions:
        for before, again in zip(mission.shown, mission.shown[1:]):
            if not any(before < f <= again for f in fails):
                found.append(max(before, again - RETRY_LAG))
    return found


def search_spans(missions: Sequence[Mission], fails: Sequence[int]) -> List[Range]:
    """Dónde puede estar el cartel de superada de cada misión: tras su último fallo, al final."""
    spans = []
    for m in missions:
        last = max([s for s in (*m.shown, *fails) if m.start <= s < m.end], default=m.start)
        start = max(last, m.end - SEARCH_BACK)
        if m.end > start:
            spans.append((start, m.end))
    return spans


def passed_text(text: str) -> bool:
    """¿Es el cartel de misión superada? Aproximado y sin contar espacios (el lector los pega);
    tiene que parecerse más a eso que a uno de fallo («passed» y «failed» se parecen)."""
    clean = _letters(text)
    return _likeness(clean, PASS_TEXTS) >= max(PASS_MATCH, _likeness(clean, FAIL_TEXTS) + 0.01)


def passed_sign(lines: Iterable[TextLine], height: float) -> bool:
    """¿Se ve el cartel de misión superada entre lo leído en un fotograma de `height` px de alto?"""
    big = [line for line in lines if height > 0 and (line.bottom - line.top) / height >= PASS_HEIGHT]
    return any(passed_text(row.text) or _likeness(_letters(row.text), PASS_WORDS) >= PASS_WORD_MATCH
               for row in join_rows(big))


def played(missions: Sequence[Mission], fails: Sequence[int], passes: Sequence[int]) -> List[Mission]:
    """Sin las que se dejaron enseguida: ni fallo ni final y menos de `ABANDONED` s."""
    return [m for m in missions if m.end - m.start >= ABANDONED or len(m.shown) > 1
            or any(m.start <= s < m.end for s in (*fails, *passes))]


def skipped_ranges(missions: Sequence[Mission], fails: Sequence[int], passes: Sequence[int]) -> List[Range]:
    """Lo que no se enseña en el resumen: las misiones que quita `played`."""
    kept = played(missions, fails, passes)
    return [(m.start, m.end) for m in missions if m not in kept]


def title_events(missions: Sequence[Mission]) -> List[ZoneEvent]:
    """Las misiones como títulos de capítulo (`zone_names.apply_place_names`)."""
    return [ZoneEvent(m.start, m.name, TITLE, opening=m.start, seen=len(m.shown)) for m in missions]


def without_skipped(chapters: Sequence[Chapter], skipped: Sequence[Range]) -> List[Chapter]:
    """Los capítulos sin los que empiezan en lo que no se enseña: ese rato pasa al capítulo de antes."""
    return [c for c in chapters if c.start == 0 or not any(a <= c.start < b for a, b in skipped)]


def with_passes(pieces: Sequence[MontagePiece], passes: Sequence[int], total: int) -> List[MontagePiece]:
    """El resumen con cómo se supera cada misión: unos segundos antes del cartel y el cartel. El
    relleno que lo pisa se quita; si un trozo que se queda tapa el principio, empieza donde acaba."""
    result = list(pieces)
    for second in sorted(passes):
        if any(p.start <= second and second + 1 < p.end and p.kind != "accion" for p in result):
            continue                                     # ya se ve entero en otro trozo
        start, end = max(0, second - PASS_BEFORE), min(total, second + PASS_AFTER)
        result = [p for p in result if p.kind != "accion" or p.end <= start or p.start >= end]
        start = max([start, *(p.end for p in result if p.start < second < p.end + PASS_BEFORE)])
        end = min([end, *(p.start for p in result if p.start > second)])
        if end - start >= 2:
            result.append(MontagePiece(start, end, PASS_KIND, peak=min(max(second, start), end - 1)))
    return sorted(result, key=lambda p: p.start)


def without(pieces: Sequence[MontagePiece], skipped: Sequence[Range]) -> List[MontagePiece]:
    """Los trozos que no empiezan dentro de lo que no se enseña."""
    return [p for p in pieces if not any(a <= p.start < b for a, b in skipped)]


def _showings(seconds: Sequence[int]) -> Tuple[int, ...]:
    shown: List[int] = []
    last = None
    for s in seconds:
        if last is None or s - last > SAME_SHOWING:
            shown.append(s)
        last = s
    return tuple(shown)


def _piece_of(text: str, title: str) -> bool:
    """El título de antes leído a medias («發 money'» de «Uzi Money»): una comilla y un trozo suyo."""
    text, piece = text.strip(), _letters(text)
    return (len(piece) >= PIECE_LETTERS and piece in _letters(title)
            and any(ch in "'\"‘’“”`´" for ch in (text[:1], text[-1:])))


def _same(a: str, b: str) -> bool:
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() >= SAME_TITLE


def _letters(text: str) -> str:
    plain = text.lower().translate(str.maketrans("áéíóú", "aeiou"))
    return re.sub(r"[^a-zñ]", "", plain)


def _likeness(clean: str, targets: Sequence[str]) -> float:
    return max(SequenceMatcher(None, clean, target.replace(" ", "")).ratio() for target in targets)
