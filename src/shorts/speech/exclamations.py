"""Exclamaciones: tus palabras de reacción dichas sueltas, segundo a segundo. Lógica pura."""
from __future__ import annotations

import unicodedata
from typing import List, Sequence

from .transcript import Word


def normalize(text: str) -> str:
    """Minúsculas, sin tildes ni signos: «¡Ostras!» = «ostras», «madre mía» = «madre mia»."""
    plain = unicodedata.normalize("NFD", text.lower())
    kept = "".join(c if c.isalnum() else " " for c in plain if unicodedata.category(c) != "Mn")
    return " ".join(kept.split())


SECONDS_PER_LETTER = 0.07   # hablando normal, ~14 letras por segundo…
WORD_EXTRA = 0.25           # …más el arranque de la palabra


def spoken_end(word: Word) -> float:
    """Dónde acaba de verdad la palabra. Whisper a veces estira el final de una palabra hasta
    la siguiente, tapando la pausa (gta3 9, 19 dic: «backflip» de 1616,1 a 1619,2 s, pegado a
    «perfecto me vale por eso…», y dejó de contar como dicho suelto). Una palabra no dura
    más de lo que se tarda en decirla."""
    longest = WORD_EXTRA + SECONDS_PER_LETTER * len(word.text.strip())
    return min(word.end, word.start + longest)


def exclamation_seconds(words: Sequence[Word], phrases: Sequence[str], duration: int,
                        max_words: int = 3, pause: float = 0.6) -> List[bool]:
    """True en el segundo en que empieza una frase corta (hasta `max_words` palabras, separada
    por pausas de `pause` s) que contiene alguna de `phrases`. Dicha dentro de una frase larga
    es comentario, no reacción."""
    flags = [False] * max(duration, 0)
    wanted = [normalize(p) for p in phrases if normalize(p)]
    if not wanted or not words:
        return flags
    groups: List[List[Word]] = [[words[0]]]
    for word in words[1:]:
        if word.start - spoken_end(groups[-1][-1]) > pause:
            groups.append([word])
        else:
            groups[-1].append(word)
    for group in groups:
        said = f" {normalize(' '.join(w.text for w in group))} "
        if len(said.split()) <= max_words and any(f" {p} " in said for p in wanted):
            second = int(group[0].start)
            if 0 <= second < len(flags):
                flags[second] = True
    return flags
