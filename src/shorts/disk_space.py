"""¿Cabe lo que se va a crear en el disco de la salida?

Sin comprobarlo, un disco lleno a mitad de los Shorts daba un «ERROR en …» por clip con el texto
de ffmpeg («No space left on device») y Shorts a medias. Mejor avisar antes, en castellano.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable, Optional

MB_PER_SECOND = 9.0        # el resumen de Apex 76 a 1440p60: 72 Mbit/s (los Shorts, menos de la mitad)
MARGIN_MB = 1024           # y algo de sobra: temporales de ffmpeg, la caché, el sistema
GB = 1024 ** 3


def space_problem(folder: Path, seconds: float, free_bytes: Optional[Callable[[Path], int]] = None) -> str:
    """"" si caben `seconds` de vídeo nuevo en el disco de `folder`; si no, qué pasa (para el registro).
    Si no se puede saber el espacio libre, no se impide nada."""
    needed = (seconds * MB_PER_SECOND + MARGIN_MB) * 1024 ** 2
    try:
        free = (free_bytes or _free)(_existing(folder))
    except OSError:
        return ""
    if free >= needed:
        return ""
    return (f"Poco espacio en el disco de la salida: quedan {_gb(free)} GB y hacen falta unos "
            f"{_gb(needed)} GB. Libera espacio y vuelve a probar (el análisis ya está guardado).")


def _gb(size: float) -> str:
    return f"{size / GB:.1f}".replace(".", ",")


def _free(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def _existing(folder: Path) -> Path:
    """La propia carpeta o, si aún no existe, la primera de sus padres que sí."""
    for candidate in (folder, *folder.parents):
        if candidate.exists():
            return candidate
    return folder
