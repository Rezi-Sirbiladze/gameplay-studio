"""Caché pequeña en un JSON (clave → valor), escrita de golpe para no dejarla a medias.

La usan los lectores de texto (OCR) para no repetir trabajo lento al volver a abrir la app.
Se usa desde tareas de fondo: un cerrojo evita que dos lecturas a la vez (p. ej. la automática
y el botón) cambien el diccionario mientras la otra lo guarda.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from .atomic_file import atomic_write_text


class JsonCache:
    def __init__(self, file: Path) -> None:
        self._file = file
        self._data: Optional[Dict[str, Any]] = None
        self._lock = threading.RLock()

    def has(self, key: str) -> bool:
        with self._lock:
            return key in self._load()

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._load().get(key, default)

    def keys(self) -> list:
        with self._lock:
            return list(self._load())

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            self._load()[key] = value

    def save(self) -> None:
        with self._lock:
            atomic_write_text(self._file, json.dumps(self._load(), ensure_ascii=False, indent=1))

    def _load(self) -> Dict[str, Any]:
        if self._data is None:
            try:
                data = json.loads(self._file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            self._data = data if isinstance(data, dict) else {}
        return self._data


def file_identity(file: Path) -> str:
    """Ruta + tamaño: si el archivo se regenera (otro tamaño) cuenta como otro."""
    try:
        size = file.stat().st_size
    except OSError:
        size = 0
    return f"{file.resolve()}|{size}"
