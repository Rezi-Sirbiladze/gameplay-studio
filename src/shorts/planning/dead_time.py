"""Segundos "muertos" (menús, avisos, pantallas de carga, negro) y recorte de los bordes de un clip.

Lógica pura, testeable. Reglas genéricas:

* Un segundo está muerto si la imagen se queda quieta (menú, aviso de tutorial o de
  recompensa, pantalla de carga, fundido a blanco) o es negro puro.
* En la penumbra la imagen cambia menos aunque pase lo mismo (una pelea de noche): el cambio
  se mide como si la imagen tuviera el brillo `dark_reference` (`lit_change`). Oscuro pero
  moviéndose no es una pantalla muerta.
* Un Short no debe empezar ni terminar con segundos muertos: si alguno cae en sus primeros
  o últimos `edge_window` segundos, el clip se recorta hasta él, quitando también el
  segundo de transición (`dead_lead`): la animación del menú o el fundido.
"""
from __future__ import annotations

from typing import List, Optional, Sequence

from ..analysis import VideoSignals
from ..config import DetectionSettings
from .models import Clip


class DeadTime:
    def __init__(self, settings: DetectionSettings) -> None:
        self._d = settings

    def seconds(self, signals: VideoSignals) -> List[bool]:
        """True en cada segundo muerto del vídeo."""
        return [self._dead(second, signals) for second in range(signals.duration)]

    def trim_edges(self, clip: Clip, dead: Sequence[bool]) -> Clip:
        """El mismo clip sin los segundos muertos de sus bordes (solo clips de un tramo)."""
        if clip.parts:
            return clip
        window = self._d.edge_window
        start, end = clip.start, clip.end
        head = [s for s in range(start, min(start + window, end)) if _at(dead, s)]
        if head:
            start = head[-1] + 1 + self._d.dead_lead
        tail = [s for s in range(max(end - window, start), end) if _at(dead, s)]
        if tail:
            end = tail[0] - self._d.dead_lead
        if (start, end) == (clip.start, clip.end):
            return clip
        return Clip(clip.kind, start, max(start, end), clip.score)

    def _dead(self, second: int, signals: VideoSignals) -> bool:
        scene = _value(signals.scene, second)
        light = _value(signals.brightness, second)
        if scene is not None and light is not None:
            lit = lit_change([scene], [light], self._d.dark_reference)[0]
            return lit < self._d.dead_scene or light < self._d.dead_pure_black
        return ((scene is not None and scene < self._d.dead_scene)
                or (light is not None and light < self._d.dead_black))


DARKEST = 0.01   # por debajo, negro: no se amplifica más (el ruido del negro no es movimiento)


def lit_change(scene: Sequence[float], brightness: Sequence[float], reference: float) -> List[float]:
    """El cambio de imagen de cada segundo como si tuviera al menos el brillo `reference`:
    en una imagen oscura los píxeles solo pueden cambiar poco (una pelea de noche cambia como
    pasear de día). Sin brillo medido, el cambio tal cual."""
    out = []
    for i, value in enumerate(scene):
        light = brightness[i] if i < len(brightness) else None
        boost = 1.0 if light is None else max(1.0, reference / max(light, DARKEST))
        out.append(min(1.0, value * boost))
    return out


def _value(values: Sequence[float], second: int) -> Optional[float]:
    return values[second] if second < len(values) else None


def _at(flags: Sequence[bool], second: int) -> bool:
    return second < len(flags) and flags[second]
