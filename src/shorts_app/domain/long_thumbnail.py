"""Miniatura del vídeo largo, automática (Rezi no prepara miniaturas: sube la sesión tal cual).

Lógica pura: qué momento del vídeo se usa y qué texto lleva. La imagen la hace
`services/long_thumbnail_maker.py`.

- **Momento:** el combate de jefe es lo más llamativo de una sesión, y el último jefe del vídeo
  suele ser el más grande: se usa un fotograma de su Short poco antes del golpe de gracia (el
  Short acaba justo ahí). Sin jefes: un pin (lo marcó Rezi), el Short de acción que más
  destaca, el de bajas, una cinemática o cualquier Short. Sin jefe se busca el fotograma más nítido cerca
  (GTA 3, 19 dic: el de la cinemática salía movido y con subtítulos del juego).
- **Texto:** el nombre del jefe, si ya lo tiene (no «Jefe 3»), en mayúsculas y en una o dos
  líneas. Sin nombre no se pone texto: un rótulo genérico queda peor que la imagen sola.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence

from .chapters import Chapter
from .publishing import ShortCandidate, is_unnamed_boss, short_boss, short_moment, short_parts

BEFORE_FINAL_BLOW = 3          # s antes del final del Short de jefe (el golpe de gracia)
MAX_LINE_CHARS = 14            # más largo se parte en dos líneas
_PREFERENCE = ("jefe", "pin", "accion", "bajas", "cine", "dialogo")
SHARPEST_AROUND = 4            # s a cada lado donde se busca el fotograma más nítido (sin jefe)


@dataclass(frozen=True)
class ThumbnailPlan:
    second: int                # segundo del vídeo largo del que sale el fotograma
    caption: str = ""          # texto grande ("" = sin texto)
    around: int = 0            # s a cada lado donde buscar el fotograma más nítido (0: ese mismo)

    @property
    def lines(self) -> List[str]:
        return caption_lines(self.caption)


def plan_thumbnail(shorts: Sequence[ShortCandidate], chapters: Sequence[Chapter]) -> Optional[ThumbnailPlan]:
    """None si no hay ningún Short del que sacarla."""
    if not shorts:
        return None
    bosses = sorted((s for s in shorts if s.kind == "jefe"), key=lambda s: s.start)
    named = [s for s in bosses if _boss_name(chapters, s)]
    if named:
        short = named[-1]
        return ThumbnailPlan(_before_blow(short), _boss_name(chapters, short))
    if bosses:
        return ThumbnailPlan(_before_blow(bosses[-1]))
    for kind in _PREFERENCE[1:]:
        found = [s for s in shorts if s.kind == kind]
        if found:
            best = max(found, key=lambda s: s.score)     # el primero si no hay puntuaciones
            return ThumbnailPlan(_moment(best), around=0 if kind == "pin" else _room(best))
    return ThumbnailPlan(_moment(shorts[0]), around=_room(shorts[0]))


def caption_lines(caption: str) -> List[str]:
    """En mayúsculas; si es largo, en dos líneas lo más iguales posible (sin partir palabras)."""
    words = caption.upper().split()
    text = " ".join(words)
    if len(text) <= MAX_LINE_CHARS or len(words) < 2:
        return [text] if text else []
    best = min(range(1, len(words)),
               key=lambda cut: abs(len(" ".join(words[:cut])) - len(" ".join(words[cut:]))))
    return [" ".join(words[:best]), " ".join(words[best:])]


def thumbnail_file_name(video_stem: str) -> str:
    """«miniatura_nte 1.jpg», en la carpeta de salida junto a los Shorts de ese vídeo."""
    return f"miniatura_{video_stem}.jpg"


def _boss_name(chapters: Sequence[Chapter], short: ShortCandidate) -> str:
    title = short_boss(chapters, short)
    return "" if not title or is_unnamed_boss(title) else title


def _moment(short: ShortCandidate) -> int:
    """La mitad del Short o, si junta trozos (bajas, fails), la mitad de su trozo del medio: la
    mitad de 3:00-78:00 caía entre partidas (Apex 75, 22 dic: la miniatura era el menú del lobby)."""
    parts = short_parts(short)
    if len(parts) == 1:
        return short_moment(short)
    start, end = parts[len(parts) // 2]
    return (start + end) // 2


def _room(short: ShortCandidate) -> int:
    start, end = short_parts(short)[len(short_parts(short)) // 2]
    return max(0, min(SHARPEST_AROUND, (end - start) // 2 - 1))


def _before_blow(short: ShortCandidate) -> int:
    return max(short.start, short.end - BEFORE_FINAL_BLOW)
