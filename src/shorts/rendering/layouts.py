"""Estrategias de composición vertical (patrón Strategy).

Cada layout solo sabe construir el filtro de vídeo de ffmpeg. Añadir un
nuevo estilo (p. ej. con marco o texto) es crear otra clase, sin tocar
el renderizador.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..config import RenderSettings


class VerticalLayout(ABC):
    def __init__(self, settings: RenderSettings) -> None:
        self._s = settings

    @abstractmethod
    def video_filter(self, source: str = "[0:v]") -> str:
        """Filtergraph (-filter_complex) que lee de `source` y deja la salida en [v]."""


class CenterCropLayout(VerticalLayout):
    """Recorta el centro del vídeo horizontal. Pantalla completa, pero pierde los laterales."""

    def video_filter(self, source: str = "[0:v]") -> str:
        w, h = self._s.width, self._s.height
        return (
            f"{source}crop='min(iw,ih*{w}/{h})':ih,"
            f"scale={w}:{h},setsar=1[v]"
        )


class BlurBackgroundLayout(VerticalLayout):
    """Vídeo en el centro con el mismo vídeo desenfocado de fondo.

    Con zoom > 1 el vídeo central se amplía y se recortan los laterales,
    para que la acción se vea más grande sin llegar al recorte total.
    """

    def video_filter(self, source: str = "[0:v]") -> str:
        w, h = self._s.width, self._s.height
        zoomed_w = _even(w * self._s.zoom)
        # El fondo se desenfoca en pequeño y se amplía: mismo aspecto, mucho menos cálculo.
        # format=yuv420p: con decodificación por GPU llegan fotogramas NV12 y boxblur los
        # estropeaba (fondo verde y con colores falsos en v19).
        scale = max(1, self._s.blur_scale)
        bw, bh = _even(w / scale), _even(h / scale)
        blur = max(1, round(self._s.blur_strength / scale))
        return (
            f"{source}format=yuv420p,split=2[bg][fg];"
            f"[bg]crop='min(iw,ih*{w}/{h})':'min(ih,iw*{h}/{w})',"  # recortar antes de reducir
            f"scale={bw}:{bh},boxblur={blur}:2,scale={w}:{h}:flags=bilinear[bgb];"
            f"[fg]scale={zoomed_w}:-2,crop={w}:'min(ih,{h})'[fgs];"
            "[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1[v]"
        )


class HorizontalLayout(VerticalLayout):
    """Horizontal (16:9) para vídeos largos como los montajes: el vídeo entero, escalado al
    tamaño de salida sin deformarlo (bandas negras si su forma no coincide). `format=yuv420p`
    primero, como el fondo desenfocado: con decodificación por GPU llegan fotogramas NV12."""

    def video_filter(self, source: str = "[0:v]") -> str:
        return f"{source}{self.chain()}[v]"

    def chain(self) -> str:
        """Los filtros, sin etiquetas (para meterlos en otro grafo, p. ej. el de un montaje)."""
        w, h = self._s.width, self._s.height
        return (f"format=yuv420p,scale={w}:{h}:force_original_aspect_ratio=decrease:flags=bicubic,"
                f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")


def _even(value: float) -> int:
    """x264 exige dimensiones pares."""
    return int(round(value / 2)) * 2


_LAYOUTS = {
    "blur": BlurBackgroundLayout,
    "crop": CenterCropLayout,
    "horizontal": HorizontalLayout,
}


def layout_for(settings: RenderSettings) -> VerticalLayout:
    try:
        return _LAYOUTS[settings.mode](settings)
    except KeyError as exc:
        valid = ", ".join(_LAYOUTS)
        raise ValueError(f"Modo '{settings.mode}' no válido. Usa uno de: {valid}") from exc
