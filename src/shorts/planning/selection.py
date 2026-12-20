"""Se queda con los mejores Shorts de un vídeo en vez de con todo lo encontrado.

Lógica pura. Orden de prioridad:
  1. Jefes: TODOS, siempre, aunque pasen del máximo (son lo que más interesa).
  2. Cinemáticas y diálogos: los de mejor puntuación, hasta su tope cada uno, separados
     entre sí (dos trozos del mismo momento de la historia sobran).
  3. Acción: solo si aún queda hueco hasta el máximo, la última.
"""
from __future__ import annotations

from typing import Dict, List, Sequence

from ..config import SelectionSettings
from .models import Clip, ClipKind


class ClipSelector:
    def __init__(self, settings: SelectionSettings) -> None:
        self._s = settings

    def room(self, clips: Sequence[Clip]) -> int:
        """Huecos para acción que dejan estos clips (sin máximo: ninguno que rellenar)."""
        if self._s.max_shorts <= 0:
            return 0
        return max(0, self._s.max_shorts - len(self.select([c for c in clips if c.kind is not ClipKind.ACTION])))

    def select(self, clips: Sequence[Clip]) -> List[Clip]:
        if self._s.max_shorts <= 0:
            return list(clips)
        chosen = [c for c in clips if c.kind is ClipKind.BOSS]
        caps: Dict[ClipKind, int] = {ClipKind.CINEMATIC: self._s.max_cinematics,
                                     ClipKind.DIALOGUE: self._s.max_dialogues}
        scenes: List[Clip] = []
        for clip in _best_first(c for c in clips if c.kind in caps):
            if len(chosen) + len(scenes) >= self._s.max_shorts:
                break
            if sum(1 for s in scenes if s.kind is clip.kind) >= caps[clip.kind]:
                continue
            if not any(clip.overlaps(other, self._s.scene_spacing) for other in scenes):
                scenes.append(clip)
        chosen += scenes
        room = self._s.max_shorts - len(chosen)
        if room > 0:
            chosen += _best_first(c for c in clips if c.kind is ClipKind.ACTION)[:room]
        return chosen


def _best_first(clips) -> List[Clip]:
    return sorted(clips, key=lambda c: (-c.score, c.start))
