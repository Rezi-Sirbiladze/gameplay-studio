"""Caché del análisis para no repetir la fase lenta.

Guarda las señales por segundo de cada vídeo en un JSON junto a la salida.
Se invalida sola si cambia el vídeo (tamaño/fecha), los ajustes de análisis
o el formato de las señales.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from .analysis import VideoSignals
from .config import AnalysisSettings


class AnalysisCache:
    def __init__(self, directory: Path, settings: AnalysisSettings) -> None:
        self._dir = directory
        self._settings = settings

    def load(self, video: Path) -> Optional[VideoSignals]:
        path = self._path_for(video)
        if not path.exists():
            return None
        try:
            return VideoSignals.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, TypeError, ValueError):
            return None  # caché corrupta o antigua: se recalcula

    def save(self, video: Path, signals: VideoSignals) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._path_for(video)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(signals.to_dict()), encoding="utf-8")
        os.replace(temporary, path)   # nunca una caché a medio escribir

    def _path_for(self, video: Path) -> Path:
        stat = video.stat()
        relevant = asdict(self._settings)
        relevant.pop("use_hwaccel", None)  # no cambia el resultado
        relevant.pop("filter_threads", None)  # tampoco
        for same in ("skip_deblock", "gpu_decode", "chunk_seconds", "gpu_min_seconds"):
            relevant.pop(same, None)  # casi nada (mismos cortes): no se repiten análisis
        relevant.pop("detect_blacks", None)  # una señal más (opcional): las cachés viejas valen sin ella
        fingerprint = json.dumps([str(video.resolve()), stat.st_size, int(stat.st_mtime), relevant],
                                 sort_keys=True)
        digest = hashlib.sha1(fingerprint.encode("utf-8")).hexdigest()[:12]
        return self._dir / f"{video.stem}.{digest}.json"
