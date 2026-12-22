"""Decorador de los lectores de nombres: guarda lo leído en un JSON para no repetirlo al volver
a abrir la app (vídeo + tamaño + tramo → nombres). Vale para cualquier `NameReader`.
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from .contracts import NameReader
from .json_cache import JsonCache, file_identity


class CachedNameReader(NameReader):
    version = 1     # súbelo en cada lector si cambia cómo reconoce los nombres: lo guardado antes se ignora

    def __init__(self, inner: NameReader, file: Path) -> None:
        self._inner = inner
        self._store = JsonCache(file)

    @property
    def available(self) -> bool:
        return self._inner.available

    def read(self, video: Path, start: float, end: float) -> List[str]:
        key = f"v{self.version}|{file_identity(video)}|{start:g}|{end:g}"
        if not self._store.has(key):
            self._store.put(key, self._inner.read(video, start, end))
            self._store.save()
        return list(self._store.get(key))
