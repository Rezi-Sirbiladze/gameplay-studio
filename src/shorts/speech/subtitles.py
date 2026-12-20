"""Subtítulos de la voz para un Short: frases cortas (estilo Shorts) en un archivo ASS.

Lógica pura: de las palabras con su tiempo a los trozos que se enseñan. Cada trozo lleva
hasta `max_words` palabras o `max_seconds` s, y se corta en las pausas de la voz.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

from .transcript import Word

Segment = Tuple[int, int]


@dataclass(frozen=True)
class SubtitleStyle:
    font: str = "Barlow Condensed ExtraBold"
    size: int = 84                 # px en un vídeo de 1920 de alto
    outline: int = 6
    margin_bottom: int = 430       # px desde abajo: por debajo del vídeo con fondo desenfocado
                                   # (los subtítulos del juego quedan dentro de la franja)
    max_words: int = 4
    max_seconds: float = 1.8
    pause: float = 0.5             # una pausa así de larga empieza otro trozo
    hold: float = 0.3              # el trozo se queda un poco tras la última palabra
    uppercase: bool = True


def phrases(words: Sequence[Word], style: SubtitleStyle) -> List[Tuple[float, float, str]]:
    """(desde, hasta, texto) de cada trozo, en el tiempo de `words`."""
    groups: List[List[Word]] = []
    for word in words:
        text = word.text.strip()
        if not text:
            continue
        current = groups[-1] if groups else None
        if (current is None or len(current) >= style.max_words
                or word.start - current[-1].end > style.pause
                or word.end - current[0].start > style.max_seconds):
            groups.append([word])
        else:
            current.append(word)
    shown = []
    for i, group in enumerate(groups):
        end = group[-1].end + style.hold
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0].start)
        text = " ".join(w.text.strip() for w in group)
        shown.append((group[0].start, max(end, group[0].start + 0.2), text.upper() if style.uppercase else text))
    return shown


def clip_subtitles(words: Sequence[Word], segments: Sequence[Segment], width: int, height: int,
                   style: SubtitleStyle = SubtitleStyle()) -> str:
    """Un archivo ASS con lo que se dice dentro de los tramos del clip (tiempo del clip), o ""
    si no se dice nada. Las palabras que cruzan el borde de un tramo se quedan fuera."""
    events: List[Tuple[float, float, str]] = []
    offset = 0.0
    for start, end in segments:
        inside = [Word(w.start - start + offset, w.end - start + offset, w.text)
                  for w in words if w.start >= start and w.end <= end]
        events += phrases(inside, style)
        offset += end - start
    if not events:
        return ""
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Voz,{style.font},{style.size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        f"0,0,0,0,100,100,0,0,1,{style.outline},0,2,60,60,{style.margin_bottom},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = [f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Voz,,0,0,0,,{_ass_text(t)}" for a, b, t in events]
    return header + "\n".join(lines) + "\n"


def _ass_time(seconds: float) -> str:
    centis = max(0, int(round(seconds * 100)))
    h, rem = divmod(centis, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _ass_text(text: str) -> str:
    """Sin llaves (son órdenes de ASS) ni saltos de línea."""
    return " ".join(text.replace("{", "(").replace("}", ")").replace("\\", "/").split())
