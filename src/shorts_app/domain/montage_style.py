"""Cómo se monta cada tipo de montaje: ritmo, cortes y efectos.

Rezi (13 dic): «montajes de verdad, no pegar clips» y, al ver trozos de 12 s con transiciones
de diapositiva, «los clips no deberían ser más de 3 s». Así que los cortes son cortos
(`domain/highlights.py`) y los efectos van **solo donde pasa algo**, no en todos los trozos:

- **Peleas:** cortes secos, uno detrás de otro, a ritmo. Los golpes más fuertes (los mejores
  de la lista) llevan zoom de impacto y destello.
- **Historia:** fundidos rápidos a negro entre momentos, sin efectos encima.
- **Resumen:** como las peleas pero con el color del vídeo tal cual (Rezi, 23 dic, Apex 76: «tiene
  mucha luz, está distinto»: el color intenso quemaba los escenarios claros); cada jefe entra con su
  nombre y su golpe de gracia lleva zoom y destello. Las escenas, limpias.

Sin cámara lenta: Rezi (13 dic) la quitó al ver el resumen («no funciona»). El motor la
sigue sabiendo hacer (`PieceEffects.slow`), pero los montajes de la app no la piden.

Todo automático y siempre igual para el mismo vídeo (nada al azar): Rezi no edita a mano.
Lógica pura; la parte de ffmpeg está en `shorts/rendering/montage_fx.py`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

from .montage import MontageKind, MontagePiece

IMPACT_SHARE = 0.4                                # peleas: los mejores (este tanto) con zoom y destello
INTRO_TITLE_SECONDS = 3.0                         # lo que tapa el título del montaje al principio


@dataclass(frozen=True)
class PieceFx:
    punch: bool = False
    flash: bool = False
    title: str = ""
    title_delay: float = 0.4


@dataclass(frozen=True)
class MontageStyle:
    title: str                                    # título grande al principio
    transitions: Tuple[str, ...]                  # de `xfade` (todas existen ya en ffmpeg 4.4)
    transition: float                             # s de cada transición
    grade: str = "suave"                          # color: suave | intenso | "" (el del vídeo) (`montage_fx`)


STYLES = {
    # Peleas como el ejemplo de Rezi: transiciones cortas con movimiento (zoom, desenfoque,
    # barrido) y color intenso.
    MontageKind.FIGHTS: MontageStyle("PELEAS", ("zoomin", "hblur", "slideleft", "fadewhite", "smoothright",
                                                "hblur", "zoomin", "slideright"), 0.25, "intenso"),
    MontageKind.STORY: MontageStyle("LA HISTORIA", ("fadeblack", "fade"), 0.3),
    MontageKind.SUMMARY: MontageStyle("RESUMEN", ("zoomin", "hblur", "fadeblack", "slideleft", "smoothright",
                                                  "hblur", "fadewhite", "slideright"), 0.25, ""),
}


def style_for(kind: MontageKind) -> MontageStyle:
    return STYLES[kind]


def plan_effects(pieces: Sequence[MontagePiece], kind: MontageKind, with_intro: bool = True) -> List[PieceFx]:
    """Un `PieceFx` por trozo, en el mismo orden."""
    if kind is MontageKind.FIGHTS:
        effects = _fight_effects(pieces)
    elif kind is MontageKind.SUMMARY:
        effects = _summary_effects(pieces)
    else:
        effects = [PieceFx() for _ in pieces]
    if effects and with_intro and effects[0].title:   # que no se pise con el título del montaje
        first = effects[0]
        effects[0] = PieceFx(first.punch, first.flash, first.title, INTRO_TITLE_SECONDS + 0.4)
    return effects


def _fight_effects(pieces: Sequence[MontagePiece]) -> List[PieceFx]:
    """Los planos de cine del principio, limpios; la primera jugada entra con destello (el
    «drop»); las mejores jugadas, con zoom de impacto y destello."""
    plays = [i for i, p in enumerate(pieces) if p.kind == "accion"]
    ranked = [pieces[i] for i in plays]
    impact = {plays[k] for k in _best(ranked, IMPACT_SHARE)}
    first_play = plays[0] if plays else -1
    return [PieceFx(punch=i in impact, flash=i in impact or i == first_play) for i in range(len(pieces))]


def _summary_effects(pieces: Sequence[MontagePiece]) -> List[PieceFx]:
    """Las peleas, como en su montaje (sin destello forzado en la primera); cada jefe, con su
    nombre al entrar y el golpe de gracia (su última jugada) con zoom y destello."""
    plays = [i for i, p in enumerate(pieces) if p.kind == "accion"]
    ranked = [pieces[i] for i in plays]
    impact = {plays[k] for k in _best(ranked, IMPACT_SHARE)}
    effects = []
    for i, piece in enumerate(pieces):
        if piece.kind == "jefe":
            first = i == 0 or pieces[i - 1].kind != "jefe" or pieces[i - 1].label != piece.label
            finish = i + 1 == len(pieces) or pieces[i + 1].kind != "jefe" or pieces[i + 1].label != piece.label
            effects.append(PieceFx(punch=finish, flash=finish, title=piece.title if first else ""))
        else:
            effects.append(PieceFx(punch=i in impact, flash=i in impact))
    return effects


def _best(pieces: Sequence[MontagePiece], share: float) -> set:
    """Índices de los mejores trozos (por puntuación): el `share` de ellos, al menos uno."""
    if not pieces:
        return set()
    count = max(1, round(len(pieces) * share))
    return set(sorted(range(len(pieces)), key=lambda i: (-pieces[i].score, i))[:count])

