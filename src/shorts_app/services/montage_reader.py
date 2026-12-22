"""Los montajes ya hechos de un vídeo en la carpeta de salida (para la pestaña Publicar)."""
from __future__ import annotations

from pathlib import Path
from typing import List

from shorts.sources import chapter_of

from ..domain.montage import SHORT_KINDS, chapters_from_description, montage_kind_of
from ..domain.publishing import MontageCandidate
from .report_reader import REPORT_NAME

_ORDER = ("resumen", "peleas", "historia")     # el de peleas primero: es el que más tira


def read_montages(output_dir: Path, video: Path) -> List[MontageCandidate]:
    """Los `*_<capítulo>_montaje_<tipo>.mp4` de ese vídeo, con los capítulos de su .txt.

    Un montaje más viejo que `informe_shorts.csv` es de otros Shorts (otra versión de la app,
    p. ej. con la cámara lenta ya quitada): se marca `stale` y no se sube (Rezi, 16 dic)."""
    found = []
    report = _mtime(output_dir / REPORT_NAME)
    try:
        files = sorted(output_dir.glob(f"*_{chapter_of(video)}_montaje_*.mp4"))
    except OSError:
        return []
    for file in files:
        kind = montage_kind_of(file.name)
        if kind and kind not in {k.value for k in SHORT_KINDS} and file.is_file():   # esos son Shorts
            stale = report is not None and (_mtime(file) or 0.0) < report
            found.append(MontageCandidate(file, kind, _chapters(file.with_suffix(".txt")), stale))
    return sorted(found, key=lambda m: _ORDER.index(m.kind) if m.kind in _ORDER else len(_ORDER))


def _chapters(index_file: Path) -> str:
    try:
        return chapters_from_description(index_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return ""


def _mtime(file: Path):
    try:
        return file.stat().st_mtime
    except OSError:
        return None
