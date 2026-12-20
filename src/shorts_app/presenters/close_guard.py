"""Decide si la ventana se puede cerrar, preguntando UNA vez aunque haya varios trabajos."""
from __future__ import annotations

from typing import Callable, Protocol, Sequence


class Closable(Protocol):
    def is_busy(self) -> bool: ...
    def cancel(self) -> None: ...
    def save_preferences(self) -> None: ...


class CloseGuard:
    QUESTION = "Hay trabajos en marcha. ¿Cancelarlos y salir?"

    def __init__(self, confirm: Callable[[str], bool], parts: Sequence[Closable]) -> None:
        self._confirm = confirm
        self._parts = list(parts)

    def can_close(self) -> bool:
        busy = [p for p in self._parts if p.is_busy()]
        if busy and not self._confirm(self.QUESTION):
            return False
        for part in busy:
            part.cancel()
        for part in self._parts:
            part.save_preferences()
        return True
