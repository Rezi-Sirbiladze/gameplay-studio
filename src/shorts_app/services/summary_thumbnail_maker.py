"""`SummaryThumbnailMaker` con Qt (QImage, sin ventana): la miniatura de la serie con «RESUMEN #N».

Rezi (16 dic): en los capítulos usa siempre la misma imagen de la serie; el resumen lleva esa
misma con «RESUMEN» grande y en otro color, para reconocer la serie sin confundirlo con el
capítulo. Mismo estilo que la miniatura automática (`long_thumbnail_maker.py`): Barlow
Condensed ExtraBold con contorno negro y oscurecido abajo; «RESUMEN» en ámbar y el número en
blanco, abajo a la izquierda (los logos de serie suelen ir arriba).
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen

from .contracts import SummaryThumbnailMaker
from .long_thumbnail_maker import ACCENT, HEIGHT, JPEG_QUALITY, MARGIN, WIDTH, load_family

TEXT_SIZE = 170            # px: ocupa un buen trozo de la miniatura, como pidió Rezi («grande»)


class QtSummaryThumbnailMaker(SummaryThumbnailMaker):
    def __init__(self, family: Optional[str] = None) -> None:
        """Crearlo en el hilo de la UI (Qt solo deja cargar fuentes ahí); `make` puede ir en otro."""
        self._family = family or load_family()

    def make(self, base: Path, caption: str, destination: Path) -> Path:
        image = QImage(str(base))
        if image.isNull():
            raise OSError(f"No se pudo leer la imagen de la serie ({base.name})")
        image = _cover(image.convertToFormat(QImage.Format.Format_RGB32))
        self._paint(image, caption)
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_name(destination.stem + ".parcial.jpg")
        if not image.save(str(partial), "JPG", JPEG_QUALITY):
            raise OSError(f"No se pudo guardar {partial.name}")
        os.replace(partial, destination)
        return destination

    def _paint(self, image: QImage, caption: str) -> None:
        word, _, number = caption.partition(" ")
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shade = QLinearGradient(0, HEIGHT * 0.4, 0, HEIGHT)
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 210))
        painter.fillRect(QRectF(0, 0, WIDTH, HEIGHT), shade)
        font = QFont(self._family)
        size = TEXT_SIZE
        font.setPixelSize(size)
        metrics = QFontMetricsF(font)
        gap = metrics.horizontalAdvance(" ") * 0.8
        while size > 70 and metrics.horizontalAdvance(word) + gap + metrics.horizontalAdvance(number) > WIDTH - 2 * MARGIN:
            size -= 6
            font.setPixelSize(size)
            metrics = QFontMetricsF(font)
            gap = metrics.horizontalAdvance(" ") * 0.8
        baseline = HEIGHT - MARGIN
        self._text(painter, font, size, QPointF(MARGIN, baseline), word, QColor(ACCENT))
        if number:
            x = MARGIN + metrics.horizontalAdvance(word) + gap
            self._text(painter, font, size, QPointF(x, baseline), number, QColor("white"))
        painter.end()

    @staticmethod
    def _text(painter: QPainter, font: QFont, size: int, at: QPointF, text: str, color: QColor) -> None:
        path = QPainterPath()
        path.addText(at, font, text)
        painter.setPen(QPen(QColor(0, 0, 0, 235), size * 0.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)


def _cover(image: QImage) -> QImage:
    """Escala y recorta al centro a 1280×720 (las miniaturas de YouTube ya son 16:9)."""
    scaled = image.scaled(WIDTH, HEIGHT, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                          Qt.TransformationMode.SmoothTransformation)
    x, y = (scaled.width() - WIDTH) // 2, (scaled.height() - HEIGHT) // 2
    return scaled.copy(x, y, WIDTH, HEIGHT)
