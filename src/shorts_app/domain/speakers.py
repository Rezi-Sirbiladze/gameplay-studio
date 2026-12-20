"""Quién habla en un Short de conversación o cinemática (OCR). Lógica pura, sin Qt ni OCR.

Muchos juegos escriben el nombre de quien habla junto al subtítulo, pero cada uno en un sitio:
encima del texto («Mint» / «Esto debe de ser… el nexo»), a su izquierda con dos puntos
(«Mint: Esto debe…») y arriba, abajo o en un lado de la pantalla. Por eso no se mira ninguna
zona fija: se lee la imagen entera y se busca el PATRÓN, venga de donde venga:

- una línea corta con pinta de nombre (1-3 palabras, empieza en mayúscula, sin punto final
  y sin otra línea justo encima: eso sería el final de un subtítulo de varias líneas)…
- …pegada a una frase más larga justo debajo y alineada con ella, o delante con «:».

Lo que se repite igual en todos los fotogramas (menús, botones del HUD) no es un personaje:
un nombre vale si sale en 2 fotogramas o más, salvo que esté en casi todos (≥ 80 %) y
siempre con la MISMA frase. Si no se encuentra nada,
la lista sale vacía y el Short se titula como siempre.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, Iterable, List, Sequence, Set, Tuple

from .boss_names import MIN_CONFIDENCE, TextLine, join_rows, looks_like_name, name_key

SPEAKER_KINDS = ("dialogo", "cine")     # tipos de Short en los que se busca quién habla
SAMPLES_PER_SHORT = 10
MAX_NAME_WORDS = 3
MAX_NAME_LENGTH = 24
MIN_SENTENCE = 12            # letras: la frase tiene que ser claramente más larga que el nombre
MAX_GAP_LINES = 1.5          # hueco máximo nombre→frase, en alturas de la línea del nombre
MAX_SIDE_LINES = 10          # el nombre puede quedar a un lado de la frase (texto que aún se escribe)
MIN_FRAMES = 2
MIN_SENTENCES = 2
STATIC_SHARE = 0.8           # en casi todos los fotogramas y siempre con la misma frase = menú/HUD
MAX_IN_TITLE = 2
MAX_IN_DESCRIPTION = 4
SPEAKERS_PREFIX = "Personajes: "

_END_PUNCTUATION = tuple(".,;:!?¡¿…")
_COLON = re.compile(r"^\s*([^:：]{2,%d})\s*[:：]\s*(.+)$" % MAX_NAME_LENGTH)

Pair = Tuple[str, str]       # (nombre, frase)


@dataclass(frozen=True)
class _Row:
    line: TextLine

    @property
    def text(self) -> str:
        return " ".join(self.line.text.split())

    @property
    def height(self) -> float:
        return max(self.line.bottom - self.line.top, 1.0)

    @property
    def center(self) -> float:
        return (self.line.left + self.line.right) / 2


def sample_seconds(start: float, end: float, count: int = SAMPLES_PER_SHORT) -> List[float]:
    """`count` momentos repartidos por el Short (sin tocar justo el principio ni el final)."""
    length = end - start
    if length <= 0:
        return []
    step = length / count
    return [round(start + step * (i + 0.5), 1) for i in range(count)]


def speaker_pairs(lines: Iterable[TextLine]) -> List[Pair]:
    """Los (nombre, frase) que hay en un fotograma."""
    rows = [_Row(line) for line in join_rows(lines) if line.confidence >= MIN_CONFIDENCE]
    pairs: List[Pair] = []
    for row in rows:
        match = _COLON.match(row.text)             # «Mint: Esto debe de ser…»
        if match and _is_name(match.group(1)) and _is_sentence(match.group(2), match.group(1)):
            pairs.append((match.group(1).strip(), match.group(2).strip()))
            continue
        if not _is_name(row.text) or any(_is_below(other, row) for other in rows if other is not row):
            continue        # con otra línea justo encima es el final de un subtítulo largo, no un nombre
        below = [other for other in rows if other is not row and _is_below(row, other)
                 and _is_sentence(other.text, row.text)]
        if below:
            nearest = min(below, key=lambda other: other.line.top)
            pairs.append((row.text, nearest.text))
    return pairs


def rank_speakers(frames: Sequence[Sequence[Pair]]) -> List[str]:
    """Personajes que hablan, del que más sale al que menos (ver la regla en el docstring)."""
    seen: Dict[str, Set[int]] = {}
    sentences: Dict[str, Set[str]] = {}
    spelled: Dict[str, Counter] = {}
    for index, pairs in enumerate(frames):
        for name, sentence in pairs:
            key = name_key(name)
            seen.setdefault(key, set()).add(index)
            sentences.setdefault(key, set()).add(name_key(sentence))
            spelled.setdefault(key, Counter())[name] += 1
    total = len(frames)
    keep = [k for k in seen if len(seen[k]) >= MIN_FRAMES
            and (len(sentences[k]) >= MIN_SENTENCES or len(seen[k]) < STATIC_SHARE * total)]
    keep.sort(key=lambda k: (-len(seen[k]), min(seen[k])))
    # De cada nombre, la forma más leída (y, a igualdad, la que tiene espacios: el OCR los pega).
    return [max(spelled[k], key=lambda v: (spelled[k][v], v.count(" "))) for k in keep]


def title_names(names: Sequence[str]) -> str:
    """«Mint» o «Mint y Sakiri» (los que más hablan)."""
    shown = list(names[:MAX_IN_TITLE])
    return " y ".join(shown) if len(shown) <= 2 else ", ".join(shown)


def description_line(names: Sequence[str]) -> str:
    return SPEAKERS_PREFIX + ", ".join(names[:MAX_IN_DESCRIPTION]) if names else ""


def _is_name(text: str) -> bool:
    text = text.strip()
    first = next((ch for ch in text if ch.isalpha()), "")
    return (first.isupper() and 0 < len(text.split()) <= MAX_NAME_WORDS and len(text) <= MAX_NAME_LENGTH
            and not text.endswith(_END_PUNCTUATION) and looks_like_name(text))


def _is_sentence(text: str, name: str) -> bool:
    letters = sum(ch.isalpha() for ch in text)
    return letters >= MIN_SENTENCE and letters > 1.5 * sum(ch.isalpha() for ch in name)


def _is_below(name: _Row, other: _Row) -> bool:
    gap = other.line.top - name.line.bottom
    if not -0.3 * name.height <= gap <= MAX_GAP_LINES * name.height:
        return False
    # Encima de la frase o cerca: el texto que va apareciendo letra a letra aún no está centrado.
    outside = max(other.line.left - name.center, name.center - other.line.right, 0.0)
    return outside <= MAX_SIDE_LINES * name.height
