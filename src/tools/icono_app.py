"""Rehace el icono de la app (`.ico` para Windows) a partir de su SVG.

Uso (desde src/):
    py tools/icono_app.py

Lee `shorts_app/ui/resources/app/icono.svg` y escribe `icono.ico` al lado, con todos los
tamaños que usa Windows (16 a 256 px). Necesita PySide6 y Pillow.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

FOLDER = Path(__file__).resolve().parents[1] / "shorts_app" / "ui" / "resources" / "app"
SIZES = (256, 128, 64, 48, 32, 24, 16)


def render(renderer: QSvgRenderer, side: int) -> Image.Image:
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGBA")


def main() -> int:
    QGuiApplication(sys.argv)
    renderer = QSvgRenderer(str(FOLDER / "icono.svg"))
    images = [render(renderer, side) for side in SIZES]
    images[0].save(FOLDER / "icono.ico", sizes=[(i.width, i.height) for i in images], append_images=images[1:])
    print(f"Listo: {FOLDER / 'icono.ico'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
