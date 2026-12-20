"""Localización de vídeos de entrada y nombres de los clips de salida."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List

from .config import VIDEO_EXTENSIONS

# Un número pegado a letras es parte del nombre del juego («gta3 9» es el capítulo 9, no el 3).
_CHAPTER = re.compile(r"(?<![^\W\d_])(\d+(?:[-_]\d+)?)(?![^\W\d_])")


def find_videos(path: Path) -> List[Path]:
    """Acepta un archivo o una carpeta (solo primer nivel) y devuelve los vídeos ordenados."""
    if path.is_file():
        return [path] if path.suffix.lower() in VIDEO_EXTENSIONS else []
    if path.is_dir():
        return sorted(
            (p for p in path.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS),
            key=lambda p: _natural_key(p.stem),
        )
    raise FileNotFoundError(f"No existe: {path}")


def chapter_of(video: Path) -> str:
    """Extrae el número de capítulo del nombre (p. ej. 'LOTF 13-2.mp4' -> '13-2')."""
    matches = _CHAPTER.findall(video.stem)
    return matches[-1].replace("_", "-") if matches else video.stem


def clip_name(prefix: str, video: Path, kind: str, number: int, start_second: int) -> str:
    """LOTF_13-2_jefe01_00h12m30s.mp4: capítulo, tipo + número y minuto original."""
    h, rem = divmod(start_second, 3600)
    m, s = divmod(rem, 60)
    return f"{prefix}_{chapter_of(video)}_{kind}{number:02d}_{h:02d}h{m:02d}m{s:02d}s.mp4"


def _natural_key(text: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text)]
