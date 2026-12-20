"""Identidad visual de la app: colores, tipografía e iconos. Solo presentación.

Dirección: «sala de montaje». Grafito azulado como el de los programas de edición (no
compite con el vídeo), ámbar de piloto de grabación / cabezal de la línea de tiempo para
lo que se puede pulsar y lo que marca el usuario, y verde agua para lo que propone el
programa. Tipografía Barlow (estilo HUD de videojuego, muy legible en pantalla) y
Barlow Semi Condensed para los títulos. Iconos Lucide (SVG, licencia ISC), nunca emojis.

Los colores viven aquí y en `resources/style.qss` (que usa los mismos valores); los
widgets que pintan a mano (la línea de tiempo) los toman de `Palette`.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

RESOURCES = Path(__file__).parent / "resources"
STYLE_SHEET = RESOURCES / "style.qss"
_ICONS = RESOURCES / "icons"
_QSS_ICONS = _ICONS / "qss"          # ya coloreados: la hoja de estilos no sabe de currentColor
_QSS_ICONS_MARK = "@ICONS@"
_FONTS = RESOURCES / "fonts"
APP_ICON = RESOURCES / "app" / "icono.ico"   # se rehace desde icono.svg con tools/icono_app.py
APP_NAME = "Gameplay Studio"

BODY_FAMILY = "Barlow"
TITLE_FAMILY = "Barlow Semi Condensed"


class Palette:
    BASE = "#191c24"          # fondo de la ventana
    PANEL = "#21252f"         # zonas de trabajo
    RAISED = "#2a2f3b"        # campos, botones secundarios
    LINE = "#343a48"
    TEXT = "#e8eaef"
    MUTED = "#9ba2b1"
    ACCENT = "#f4a62a"        # ámbar: acciones principales, pines, cabezal
    ON_ACCENT = "#1d1406"
    PROPOSAL = "#5cc8a8"      # verde agua: lo que propone el programa (sugerencias, «listo»)
    WARNING = "#f07a5a"
    # Tipo de momento de cada sugerencia (puntos de la línea de tiempo de Pines).
    KIND_BOSS = "#ef5d6b"         # rojo: combate de jefe
    KIND_CINEMATIC = "#b58cff"    # violeta: cinemática
    KIND_DIALOGUE = "#5aa9ff"     # azul: conversación
    KIND_EXPLORE = PROPOSAL       # verde agua: explorando / juego normal


def apply_theme(app: QApplication) -> None:
    """Carga las fuentes y la hoja de estilos. Si falta algo, Qt usa sus valores por defecto."""
    for font_file in sorted(_FONTS.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(font_file))
    font = QFont(BODY_FAMILY)
    font.setPointSizeF(10.5)
    app.setFont(font)
    if STYLE_SHEET.is_file():
        app.setStyleSheet(style_sheet())


def app_icon() -> QIcon:
    """El icono propio de la app (todos los tamaños de Windows en un .ico)."""
    return QIcon(str(APP_ICON)) if APP_ICON.is_file() else QIcon()


def style_sheet() -> str:
    """La hoja de estilos con las rutas de sus iconos resueltas (url() de Qt no admite relativas
    al archivo .qss, sino al directorio de trabajo, que cambia según cómo se abra la app)."""
    return STYLE_SHEET.read_text(encoding="utf-8").replace(_QSS_ICONS_MARK, _QSS_ICONS.as_posix())


@lru_cache(maxsize=None)
def icon(name: str, color: str = Palette.TEXT, size: int = 18) -> QIcon:
    """Icono Lucide `name` pintado del color pedido (los SVG usan `currentColor`)."""
    path = _ICONS / f"{name}.svg"
    if not path.is_file():
        return QIcon()
    svg = path.read_text(encoding="utf-8").replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    result = QIcon()
    for scale in (1, 2):   # nítido también en pantallas con escalado
        pixmap = QPixmap(QSize(size * scale, size * scale))
        pixmap.fill(QColor(0, 0, 0, 0))
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        result.addPixmap(pixmap)
    return result


def icon_pixmap(name: str, color: str = Palette.TEXT, size: int = 16) -> QPixmap:
    """Para poner un icono dentro de un QLabel."""
    return icon(name, color, size).pixmap(QSize(size, size))
