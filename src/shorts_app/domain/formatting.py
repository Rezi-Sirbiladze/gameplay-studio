"""Formatos de texto que comparten la app y el recortador (sin Qt)."""
from __future__ import annotations

_UNITS = ("B", "KB", "MB", "GB", "TB")


def format_hms(seconds: float, tenths: bool = False) -> str:
    """1:02:03 (o 1:02:03.4 con `tenths`). Nunca negativo."""
    seconds = max(seconds, 0.0)
    whole = int(seconds)
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    text = f"{h:d}:{m:02d}:{s:02d}"
    return f"{text}.{int((seconds - whole) * 10)}" if tenths else text


def format_size(size: int) -> str:
    """Tamaño legible: 512 B, 89.9 MB, 61.2 GB."""
    value = float(size)
    for unit in _UNITS:
        if value < 1024 or unit == _UNITS[-1]:
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    raise AssertionError("inalcanzable")
