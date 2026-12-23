"""Iconos y textos con color propio que siguen al modo claro u oscuro.

La hoja de estilos no llega a los iconos ni al color de cada celda. Al ponerlos desde aquí, el
widget (o la celda) recuerda qué tono lleva, y `retint` los repasa todos al cambiar de modo.
"""
from __future__ import annotations

from typing import Iterable, Union

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtWidgets import (QAbstractButton, QLabel, QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem,
                               QWidget)

from .theme import Tone, color, icon

_ICON, _ICON_TONE, _ICON_SIZE = "tintedIcon", "tintedIconTone", "tintedIconSize"      # propiedades del widget
_TEXT_ROLE = Qt.ItemDataRole.UserRole + 50                                             # datos de la celda
_ICON_ROLE = _TEXT_ROLE + 1

Item = Union[QListWidgetItem, QTableWidgetItem]


def set_icon(widget: Union[QAbstractButton, QLabel], name: str, tone: Tone = Tone.TEXT, size: int = 16) -> None:
    for key, value in ((_ICON, name), (_ICON_TONE, tone.name), (_ICON_SIZE, size)):
        widget.setProperty(key, value)
    _draw(widget)


def tint_text(item: Item, tone: Tone) -> None:
    item.setData(_TEXT_ROLE, tone.name)
    item.setForeground(color(tone))


def set_item_icon(item: Item, name: str, tone: Tone) -> None:
    item.setData(_ICON_ROLE, [name, tone.name])
    item.setIcon(icon(name, tone))


def retint(widgets: Iterable[QWidget]) -> None:
    """Vuelve a poner cada icono y cada celda en el color que le toca ahora."""
    for widget in widgets:
        if isinstance(widget, (QAbstractButton, QLabel)) and widget.property(_ICON):
            _draw(widget)
        elif isinstance(widget, (QListWidget, QTableWidget)):
            _retint_items(widget)


def _draw(widget: Union[QAbstractButton, QLabel]) -> None:
    size = int(widget.property(_ICON_SIZE))
    drawn = icon(widget.property(_ICON), Tone[widget.property(_ICON_TONE)], size)
    if isinstance(widget, QLabel):
        widget.setPixmap(drawn.pixmap(QSize(size, size)))
    else:
        widget.setIcon(drawn)


def _retint_items(view: Union[QListWidget, QTableWidget]) -> None:
    with QSignalBlocker(view):      # cambiar el color no es que se haya editado la celda
        for item in _items(view):
            if item.data(_TEXT_ROLE):
                item.setForeground(color(Tone[item.data(_TEXT_ROLE)]))
            if item.data(_ICON_ROLE):
                name, tone = item.data(_ICON_ROLE)
                item.setIcon(icon(name, Tone[tone]))


def _items(view: Union[QListWidget, QTableWidget]) -> Iterable[Item]:
    if isinstance(view, QListWidget):
        return [view.item(row) for row in range(view.count())]
    cells = (view.item(row, column) for row in range(view.rowCount()) for column in range(view.columnCount()))
    return [cell for cell in cells if cell is not None]
