"""Modo claro u oscuro: lo recuerda entre sesiones y lo cambia cuando lo pide el usuario."""
from __future__ import annotations

from ..services.contracts import PreferencesStore
from .views import ThemeView

PREFS_SECTION = "apariencia"
DARK = "oscuro"


class ThemePresenter:
    def __init__(self, view: ThemeView, preferences: PreferencesStore) -> None:
        self._view = view
        self._prefs = preferences
        self._dark = False

    def start(self) -> None:
        self._dark = self._prefs.load_section(PREFS_SECTION).get(DARK) is True
        self._view.show_theme(self._dark)

    def toggle(self) -> None:
        self._dark = not self._dark
        self._view.show_theme(self._dark)
        self._prefs.save_section(PREFS_SECTION, {DARK: self._dark})
