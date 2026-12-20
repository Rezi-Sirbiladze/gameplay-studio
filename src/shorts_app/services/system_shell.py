"""`SystemShell` con QDesktopServices (abre con el programa predeterminado)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from .contracts import SystemShell


class DesktopShell(SystemShell):
    def open_path(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
