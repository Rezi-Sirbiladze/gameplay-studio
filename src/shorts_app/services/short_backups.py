"""Copias de los Shorts tal y como los hizo el motor, antes de editarlos (`<salida>/.ediciones/`).

La primera vez que se edita un Short se guarda una copia del archivo y, al lado, de qué
tramos del vídeo salía (`<nombre>.json`). Así «Volver al original» deja el Short y su fila
del informe exactamente como estaban, por muchas veces que se haya editado después.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from .contracts import ShortOriginals
from .report_writer import update_clip_times

BACKUP_DIR = ".ediciones"
Range = Tuple[int, int]


class ShortBackups(ShortOriginals):
    def has_original(self, short: Path) -> bool:
        return _backup(short).is_file()

    def keep_original(self, short: Path, segments: Sequence[Range]) -> Optional[Path]:
        """Guarda la copia la primera vez (None si ya había una: se conserva la del motor)."""
        backup = _backup(short)
        if backup.exists():
            return None
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(short, backup)
        _segments_file(short).write_text(json.dumps([list(s) for s in segments]), encoding="utf-8")
        return backup

    def original_segments(self, short: Path) -> List[Range]:
        try:
            data = json.loads(_segments_file(short).read_text(encoding="utf-8"))
            return [(int(a), int(b)) for a, b in data]
        except (OSError, ValueError, TypeError):
            return []

    def restore(self, short: Path) -> List[str]:
        """Vuelve a poner el Short original (y su fila del informe, si se sabe de dónde salía).
        Devuelve los informes cambiados. OSError si no se puede (p. ej. abierto en un reproductor)."""
        backup = _backup(short)
        temporary = short.with_name(f"{short.stem}.parcial{short.suffix}")
        shutil.copy2(backup, temporary)
        os.replace(temporary, short)
        segments = self.original_segments(short)
        return update_clip_times(short.parent, short.name, segments) if segments else []


def _backup(short: Path) -> Path:
    return short.parent / BACKUP_DIR / short.name


def _segments_file(short: Path) -> Path:
    return short.parent / BACKUP_DIR / f"{short.name}.json"
