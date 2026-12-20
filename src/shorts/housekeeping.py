"""Limpieza de restos PROPIOS que deja un trabajo cancelado (la app mata el proceso y así no
se ejecuta el borrado normal). Autorizado por Rezi (12 dic 2026).

Solo se borra lo que el propio programa creó y lleva un rato sin tocarse:
- carpetas temporales del análisis (`shorts_analisis_*`, o las antiguas `shorts_*` que solo
  tienen nuestros archivos: audio.raw, ffmpeg.log, cortes.txt),
- clips a medias `*.parcial.mp4` en la carpeta de salida.
Nunca vídeos, Shorts terminados ni nada más de la carpeta.
"""
from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path
from typing import List, Optional

ANALYSIS_PREFIX = "shorts_analisis_"
_OLD_PREFIX = "shorts_"
_ANALYSIS_FILES = {"audio.raw", "ffmpeg.log", "cortes.txt"}
PARTIAL_SUFFIX = ".parcial.mp4"
STALE_AFTER = 3600.0      # s sin tocar: un análisis en marcha escribe continuamente; un clip tarda < 5 min


def remove_stale_analysis_dirs(root: Optional[Path] = None, now: Optional[float] = None,
                               stale_after: float = STALE_AFTER) -> List[Path]:
    """Borra carpetas temporales de análisis abandonadas. Devuelve las que borró."""
    root = root or Path(tempfile.gettempdir())
    now = time.time() if now is None else now
    removed = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return removed
    for entry in entries:
        if _is_our_analysis_dir(entry) and _idle(entry, now) > stale_after:
            shutil.rmtree(entry, ignore_errors=True)
            if not entry.exists():
                removed.append(entry)
    return removed


def remove_stale_partials(output_dir: Path, now: Optional[float] = None,
                          stale_after: float = STALE_AFTER) -> List[Path]:
    """Borra clips a medias (`*.parcial.mp4`) abandonados en la carpeta de salida."""
    now = time.time() if now is None else now
    removed = []
    try:
        partials = list(output_dir.glob(f"*{PARTIAL_SUFFIX}"))
    except OSError:
        return removed
    for partial in partials:
        try:
            if partial.is_file() and now - partial.stat().st_mtime > stale_after:
                partial.unlink()
                removed.append(partial)
        except OSError:
            pass   # en uso o sin permiso: se deja
    return removed


def _is_our_analysis_dir(entry: Path) -> bool:
    try:
        if not entry.is_dir() or entry.is_symlink():
            return False
        if entry.name.startswith(ANALYSIS_PREFIX):
            return True
        if not entry.name.startswith(_OLD_PREFIX) or entry.name.startswith("shorts_app"):
            return False
        names = {child.name for child in entry.iterdir()}
    except OSError:
        return False
    return bool(names) and names <= _ANALYSIS_FILES


def _idle(entry: Path, now: float) -> float:
    """Segundos desde lo último que se tocó dentro (o la carpeta misma)."""
    try:
        times = [entry.stat().st_mtime] + [child.stat().st_mtime for child in entry.iterdir()]
    except OSError:
        return 0.0
    return now - max(times)
