"""Escritura atómica de archivos de texto (JSON de la app).

Se escribe en un temporal al lado y se renombra encima: si la app se cierra, se cuelga o se va
la luz a mitad, queda el archivo de antes entero, nunca uno a medias (capítulos escritos a
mano, borradores de subida, el registro de lo subido…).
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

# En Windows no se puede renombrar encima de un archivo que otro proceso tiene abierto en ese
# instante (la app leyendo el registro mientras el subidor lo escribe, el antivirus…): da
# PermissionError aunque un momento después funcione. Se reintenta un poco antes de rendirse.
REPLACE_TRIES = 10
REPLACE_WAIT = 0.05      # segundos entre intentos (medio segundo en total)


def atomic_write_text(path: Path, text: str) -> None:
    """Escribe `text` (UTF-8) en `path` de golpe. Lanza OSError si no se puede."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Un temporal por proceso e hilo: la app, el subidor y las tareas de fondo no se pisan.
    temporary = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        replace_file(temporary, path)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def replace_file(source: Path, target: Path) -> None:
    """`os.replace` que aguanta un momento si otro proceso tiene abierto `target`."""
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(REPLACE_WAIT)
