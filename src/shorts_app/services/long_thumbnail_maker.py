"""`LongThumbnailMaker`: fotograma con ffmpeg (capa del motor) + texto con Qt (QImage, sin ventana).

Estilo de la app: oscurecido abajo, nombre del jefe en Barlow Condensed ExtraBold blanco con
contorno negro y una raya ámbar encima. 1280×720 JPG (YouTube pide ≤ 2 MB: con calidad 90 sale
de ~200-400 KB). Se escribe a un `.parcial.jpg` y se renombra: nunca queda una a medias.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen)

from shorts.ffmpeg import FFmpeg, FFmpegError

from ..domain.long_thumbnail import ThumbnailPlan
from .contracts import LongThumbnailMaker

WIDTH, HEIGHT = 1280, 720
JPEG_QUALITY = 90
FONT_FILE = Path(__file__).resolve().parents[1] / "ui" / "resources" / "fonts" / "BarlowCondensed-ExtraBold.ttf"
FALLBACK_FAMILY = "Arial"
ACCENT = "#f4a62a"            # ámbar de las miniaturas del canal (propio: no cambia con la app)
MARGIN = 56
SEARCH_WIDTH, SEARCH_EVERY = 320, 0.5      # fotogramas pequeños para buscar el más nítido


class QtLongThumbnailMaker(LongThumbnailMaker):
    def __init__(self, ffmpeg: Optional[FFmpeg] = None) -> None:
        """Crearlo en el hilo de la UI (Qt solo deja cargar fuentes ahí); `make` puede ir en otro."""
        self._ffmpeg = ffmpeg or FFmpeg()
        self._family = load_family()

    def make(self, video: Path, plan: ThumbnailPlan, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        frame = destination.with_name(destination.stem + ".fotograma.png")
        partial = destination.with_name(destination.stem + ".parcial.jpg")
        try:
            self._grab(video, self._sharpest(video, plan, destination.parent), frame)
            image = QImage(str(frame))
            if image.isNull():
                raise OSError(f"No se pudo leer el fotograma de {video.name}")
            image = image.convertToFormat(QImage.Format.Format_RGB32)
            self._paint(image, plan)
            if not image.save(str(partial), "JPG", JPEG_QUALITY):
                raise OSError(f"No se pudo guardar {partial.name}")
            os.replace(partial, destination)
        finally:
            for leftover in (frame, partial):
                try:
                    leftover.unlink()
                except OSError:
                    pass
        return destination

    def _sharpest(self, video: Path, plan: ThumbnailPlan, work: Path) -> float:
        """El segundo más nítido a ±`plan.around` del elegido (sin imagen movida)."""
        if plan.around <= 0:
            return plan.second
        start = max(0, plan.second - plan.around)
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            try:
                shots = self._ffmpeg.sample_frames(video, Path(tmp), start, 2 * plan.around, SEARCH_WIDTH,
                                                   False, SEARCH_EVERY)
            except FFmpegError:
                return plan.second
            scored = [(sharpness(QImage(str(path))), second) for second, path in shots]
        scored = [(value, second) for value, second in scored if value > 0]
        return max(scored)[1] if scored else plan.second

    def _grab(self, video: Path, second: float, frame: Path) -> None:
        scale = (f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=bicubic,"
                 f"crop={WIDTH}:{HEIGHT}")
        try:
            self._ffmpeg.run(["-ss", f"{max(0.0, second):.2f}", "-i", str(video), "-frames:v", "1", "-vf", scale,
                              str(frame)])
        except FFmpegError as exc:
            raise OSError(str(exc)) from exc
        if not frame.is_file():
            raise OSError(f"El segundo {second} cae fuera de {video.name}")

    def _paint(self, image: QImage, plan: ThumbnailPlan) -> None:
        lines = plan.lines
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shade = QLinearGradient(0, HEIGHT * 0.45, 0, HEIGHT)   # oscurece abajo: el texto se lee
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 200 if lines else 90))
        painter.fillRect(QRectF(0, 0, WIDTH, HEIGHT), shade)
        if lines:
            self._paint_caption(painter, lines)
        painter.end()

    def _paint_caption(self, painter: QPainter, lines) -> None:
        font = QFont(self._family)
        size = 150 if len(lines) == 1 else 120
        font.setPixelSize(size)
        metrics = QFontMetricsF(font)
        while size > 60 and max(metrics.horizontalAdvance(line) for line in lines) > WIDTH - 2 * MARGIN:
            size -= 6
            font.setPixelSize(size)
            metrics = QFontMetricsF(font)
        line_height = metrics.ascent() * 1.02
        baseline = HEIGHT - MARGIN
        path = QPainterPath()
        for number, line in enumerate(reversed(lines)):
            path.addText(QPointF(MARGIN, baseline - number * line_height), font, line)
        top = baseline - len(lines) * line_height - 18
        painter.fillRect(QRectF(MARGIN, top - 10, 140, 10), QColor(ACCENT))
        painter.setPen(QPen(QColor(0, 0, 0, 230), size * 0.09, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("white"))
        painter.drawPath(path)


def sharpness(image: QImage) -> float:
    """Cuánto detalle fino tiene (varianza del laplaciano en gris): baja si está movida. 0 si
    no se pudo leer."""
    if image.isNull():
        return 0.0
    gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
    width, height, line = gray.width(), gray.height(), gray.bytesPerLine()
    if width < 3 or height < 3:
        return 0.0
    pixels = np.frombuffer(gray.constBits(), np.uint8, line * height).reshape(height, line)[:, :width]
    p = pixels.astype(np.float32)
    lap = p[1:-1, :-2] + p[1:-1, 2:] + p[:-2, 1:-1] + p[2:, 1:-1] - 4 * p[1:-1, 1:-1]
    return float(lap.var())


def load_family() -> str:
    font_id = QFontDatabase.addApplicationFont(str(FONT_FILE)) if FONT_FILE.is_file() else -1
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    return families[0] if families else FALLBACK_FAMILY
