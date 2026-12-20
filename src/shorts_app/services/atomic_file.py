"""Escritura atómica de archivos de texto (JSON de la app).

Se escribe en un temporal al lado y se renombra encima: si la app se cierra, se cuelga o se va
la luz a mitad, queda el archivo de antes entero, nunca uno a medias (capítulos escritos a
mano, borradores de subida, el registro de lo subido…).
"""
from __future__ import annotations

import os
import threading
from pathlib import Path


def atomic_write_text(path: Path, text: str) -> None:
    """Escribe `text` (UTF-8) en `path` de golpe. Lanza OSError si no se puede."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Un temporal por proceso e hilo: la app, el subidor y las tareas de fondo no se pisan.
    temporary = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
