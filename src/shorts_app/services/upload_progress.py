"""Líneas del subidor (`shorts_app.uploader`) → `Progress` para la barra de la pestaña Publicar."""
from __future__ import annotations

import re
from typing import Optional

from ..domain import Progress

_ITEM = re.compile(r"^\[(\d+)/(\d+)\]\s+(.+)$")
_PERCENT = re.compile(r"^(\d{1,3}) % del total · (\d{1,3}) % de este vídeo$")


class UploadProgressParser:
    """Misma interfaz que `ProgressParser` (`feed(línea) -> Progress | None`)."""

    def __init__(self) -> None:
        self._stage = ""
        self._percent = 0

    def feed(self, line: str) -> Optional[Progress]:
        text = line.strip()
        if match := _ITEM.match(text):
            number, total, title = match.groups()
            draft = title.startswith("Borrador «")        # ya está en el canal: no se sube, se completa
            self._stage = (f"Preparando {number} de {total}: {title[len('Borrador '):]}" if draft
                           else f"Subiendo {number} de {total}: {title}")
            return Progress(self._stage, self._percent)
        if match := _PERCENT.match(text):
            self._percent = min(int(match.group(1)), 100)
            return Progress(f"{self._stage} ({match.group(2)} %)", self._percent)
        if text.startswith("Ya estaba subido"):
            return Progress(f"{self._stage} (ya estaba subido)", self._percent)
        if text.startswith("Esperando a que YouTube procese"):      # hasta varios minutos, ya todo subido
            return Progress(text, None)
        if text.startswith("Terminado:"):
            return Progress(text, 100)
        return None
