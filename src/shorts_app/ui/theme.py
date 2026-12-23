"""Identidad visual de la app: colores, tipografía e iconos. Solo presentación.

Dirección: «cartel» (Rezi, 23 dic: «algo loco, limpio», con monks.com de referencia). Fondo
piedra claro, tinta casi negra y una letra ancha enorme; todo lo demás, quieto. Lo loco va en
un solo sitio: la pantalla de inicio se inunda de un color según lo que está pasando (ver
`home_look.py`). Botones principales: píldora de tinta (`widgets/pill_button.py`).
Tipografía Archivo (y Archivo Expanded para titulares). Iconos Lucide (SVG, ISC), nunca emojis.

Los colores, en claro y en oscuro, viven en `palette.py`; aquí se elige cuál toca (`color`) y se
llevan a Qt (`apply_colors`).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from .palette import DARK, LIGHT, Tone

RESOURCES = Path(__file__).parent / "resources"
STYLE_SHEET = RESOURCES / "style.qss"
_ICONS = RESOURCES / "icons"
_QSS_ICONS = _ICONS / "qss"          # ya coloreados: la hoja de estilos no sabe de currentColor
_QSS_ICONS_MARK = "@ICONS@"
_FONTS = RESOURCES / "fonts"
APP_ICON = RESOURCES / "app" / "gameplay-studio.ico"   # se dibuja con tools/icono_app.py
APP_NAME = "Gameplay Studio"

BODY_FAMILY = "Archivo"
TITLE_FAMILY = "Archivo Expanded"


_dark = False        # el modo que se está enseñando (lo cambia `apply_colors`)


def is_dark() -> bool:
    return _dark


def color(tone: Tone, alpha: int = 255) -> QColor:
    """El color de ese tono en el modo actual. Pedirlo al pintar, no al importar: puede cambiar."""
    result = QColor((DARK if _dark else LIGHT)[tone])
    if alpha != 255:
        result.setAlpha(alpha)
    return result


def apply_theme(app: QApplication) -> None:
    """Carga las fuentes y pone el estilo, en claro. Si falta algo, Qt usa sus valores por defecto."""
    for font_file in sorted(_FONTS.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(font_file))
    font = QFont(BODY_FAMILY)
    font.setPointSizeF(10.5)
    app.setFont(font)
    app.setStyle("Fusion")           # igual en todos los Windows
    apply_colors(app, dark=False)


def apply_colors(app: QApplication, dark: bool) -> None:
    """Pone toda la app en claro o en oscuro. Los iconos ya puestos los repasa `tinted.retint`."""
    global _dark
    _dark = dark
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):     # Qt 6.8+: la barra de título de Windows va a juego
        hints.setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    app.setPalette(_qt_palette())
    if STYLE_SHEET.is_file():
        app.setStyleSheet(style_sheet())


def _qt_palette() -> QPalette:
    """Para lo que no cubre la hoja de estilos (calendario, diálogos): los mismos colores."""
    palette = QPalette(color(Tone.RAISED), color(Tone.BASE))
    for role, tone in ((QPalette.ColorRole.Base, Tone.PANEL), (QPalette.ColorRole.Text, Tone.TEXT),
                       (QPalette.ColorRole.WindowText, Tone.TEXT), (QPalette.ColorRole.ButtonText, Tone.TEXT),
                       (QPalette.ColorRole.PlaceholderText, Tone.MUTED),
                       (QPalette.ColorRole.Highlight, Tone.SELECTION),
                       (QPalette.ColorRole.HighlightedText, Tone.TEXT)):
        palette.setColor(role, color(tone))
    return palette


def title_font(pixels: float) -> QFont:
    """La letra ancha de los titulares, para los widgets que pintan a mano."""
    font = QFont(TITLE_FAMILY)
    font.setWeight(QFont.Weight.ExtraBold)
    font.setPixelSize(max(int(pixels), 1))
    return font


def app_icon() -> QIcon:
    """El icono propio de la app (todos los tamaños de Windows en un .ico)."""
    return QIcon(str(APP_ICON)) if APP_ICON.is_file() else QIcon()


def style_sheet() -> str:
    """La hoja de estilos con los colores del modo actual y las rutas de sus iconos puestos (url()
    de Qt no admite relativas al archivo .qss, sino al directorio de trabajo, que cambia según cómo
    se abra la app)."""
    icons = _QSS_ICONS / ("dark" if _dark else "light")
    text = STYLE_SHEET.read_text(encoding="utf-8").replace(_QSS_ICONS_MARK, icons.as_posix())
    for tone, value in (DARK if _dark else LIGHT).items():
        text = text.replace(f"@{tone.name}@", value)
    return text


def icon(name: str, tone: Tone = Tone.TEXT, size: int = 18) -> QIcon:
    """Icono Lucide `name` del tono pedido, con el color de ahora. Para uno que se queda puesto en
    un widget, `tinted.set_icon`: sigue al modo claro u oscuro."""
    return _drawn_icon(name, color(tone).name(), size)


def icon_pixmap(name: str, ink: QColor, size: int = 16) -> QPixmap:
    """Para pintarlo a mano (con `ink` a medio camino de dos colores, por ejemplo)."""
    return _drawn_icon(name, ink.name(), size).pixmap(QSize(size, size))


@lru_cache(maxsize=512)
def _drawn_icon(name: str, ink: str, size: int) -> QIcon:
    path = _ICONS / f"{name}.svg"
    if not path.is_file():
        return QIcon()
    svg = path.read_text(encoding="utf-8").replace("currentColor", ink)      # así vienen los Lucide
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
