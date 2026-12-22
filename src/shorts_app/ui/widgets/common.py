"""Piezas pequeñas de UI que comparten varios widgets."""
from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, QPushButton, QTableWidget, QWidget

from ..theme import Palette, icon, icon_pixmap

ICON_SIZE = 16


def as_card(widget: QWidget) -> QWidget:
    """Convierte el widget en una zona de trabajo (estilo `QWidget#card`). Sin WA_StyledBackground
    las subclases de QWidget no pintan el fondo de la hoja de estilos."""
    widget.setObjectName("card")
    widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    return widget


def section_label(text: str) -> QLabel:
    """Título de una tarjeta (estilo `QLabel#section` en style.qss)."""
    label = QLabel(text)
    label.setObjectName("section")
    return label


def help_icon(text: str) -> QLabel:
    """Icono «?»: las explicaciones no ocupan pantalla, salen al pasar el ratón por encima."""
    label = QLabel()
    label.setObjectName("icon")
    label.setPixmap(icon_pixmap("circle-help", Palette.MUTED, ICON_SIZE))
    label.setToolTip(as_tooltip(text))
    label.setCursor(Qt.CursorShape.WhatsThisCursor)
    return label


def as_tooltip(text: str) -> str:
    """Texto enriquecido: así Qt parte las líneas largas en vez de hacer un tooltip kilométrico."""
    return text if text.startswith("<p") else f"<p style='max-width: 360px'>{text}</p>"


class SectionHeader(QWidget):
    """Título de tarjeta con, opcionalmente, su número de paso delante y su icono de ayuda
    detrás. `setText` cambia el título (p. ej. «Pines (3)»)."""

    def __init__(self, text: str, help_text: str = "", step: Optional[int] = None) -> None:
        super().__init__()
        self.setObjectName("plain")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        if step is not None:
            badge = QLabel(str(step))
            badge.setObjectName("step")
            layout.addWidget(badge)
        self._title = section_label(text)
        layout.addWidget(self._title)
        if help_text:
            layout.addWidget(help_icon(help_text))
        layout.addStretch()

    def setText(self, text: str) -> None:  # noqa: N802 (mismo nombre que QLabel)
        self._title.setText(text)


def step_header(number: int, text: str, help_text: str = "") -> SectionHeader:
    """Título con su número de paso en un círculo ámbar: el orden en que se usa la app."""
    return SectionHeader(text, help_text, step=number)


def label_with_help(text: str, help_text: str) -> QWidget:
    """Etiqueta de un campo con su icono de ayuda al lado."""
    box = QWidget()
    box.setObjectName("plain")
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(QLabel(text))
    if help_text:
        layout.addWidget(help_icon(help_text))
    layout.addStretch()
    return box


def muted_label(text: str = "") -> QLabel:
    """Texto secundario (estilo `QLabel#muted`)."""
    label = QLabel(text)
    label.setObjectName("muted")
    return label


def icon_label(text: str, icon_name: str, color: str = Palette.MUTED) -> QWidget:
    """Texto secundario con un icono delante (p. ej. «Atajos de teclado», con tooltip)."""
    box = QWidget()
    box.setObjectName("plain")
    image = QLabel()
    image.setObjectName("icon")
    image.setPixmap(icon_pixmap(icon_name, color, ICON_SIZE))
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(image)
    layout.addWidget(muted_label(text))
    return box


def icon_button(text: str, icon_name: str, primary: bool = False, tooltip: str = "") -> QPushButton:
    """Botón con icono SVG. El principal (ámbar) lleva el icono oscuro para que contraste."""
    button = QPushButton(text)
    if primary:
        button.setObjectName("primary")
    color = Palette.ON_ACCENT if primary else Palette.TEXT
    button.setIcon(icon(icon_name, color, ICON_SIZE))
    button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
    if not text:
        button.setObjectName(button.objectName() or "iconButton")
    if tooltip:
        button.setToolTip(tooltip)
    return button


def set_button_icon(button: QPushButton, icon_name: str, color: str = Palette.TEXT) -> None:
    """Cambia el icono de un botón ya creado (p. ej. reproducir ↔ pausa)."""
    button.setIcon(icon(icon_name, color, ICON_SIZE))


class StatusLine(QWidget):
    """Una línea de estado con icono: bien (verde agua), aviso (coral) o neutra (gris).
    El texto lo decide el presenter; el icono y el color, el tipo de estado."""

    _LOOK = {True: ("circle-check", Palette.PROPOSAL, "ok"),
             False: ("triangle-alert", Palette.WARNING, "warning"),
             None: ("", Palette.MUTED, "muted")}

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("plain")
        self._icon = QLabel()
        self._icon.setObjectName("icon")
        self._icon.setFixedWidth(ICON_SIZE + 2)
        self._text = QLabel()
        self._text.setWordWrap(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self._icon, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self._text, stretch=1)

    def show_status(self, ready: Optional[bool], text: str) -> None:
        """ready: True = bien, False = aviso, None = neutro."""
        icon_name, color, style = self._LOOK[ready]
        visible = bool(icon_name and text)
        if visible:
            self._icon.setPixmap(icon_pixmap(icon_name, color, ICON_SIZE))
        self._icon.setVisible(visible)
        self._text.setText(text)
        self._text.setObjectName(style)
        self._text.style().polish(self._text)


def editable_table(headers: Sequence[str]) -> QTableWidget:
    """Tabla de filas que se eligen de una en una y se editan con doble clic o F2 (Capítulos y Publicar)."""
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(list(headers))
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
    return table
