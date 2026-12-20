"""Registro de lo ya subido a YouTube: `<carpeta de datos>/subidas/registro.json`.

Clave = ruta del archivo + tamaño: si el archivo se vuelve a generar (otro tamaño), cuenta
como nuevo. Lo escribe el proceso de subida tras CADA vídeo, así un corte a mitad no hace
que se suba dos veces lo que ya estaba.

Si la carpeta de salida se mueve o se renombra (Rezi lo hizo el 12 dic), la ruta ya no
coincide: entonces vale el mismo NOMBRE de archivo con el mismo tamaño exacto en bytes (los
nombres llevan el vídeo y el segundo; dos Shorts distintos no pesan lo mismo al byte).

Si el registro existe pero no se puede leer, no se finge que está vacío: `problem()` lo dice
y el subidor no sube nada (se subiría todo otra vez). Nunca se escribe encima de uno roto.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

from ..domain.publishing import UploadRecord
from .atomic_file import atomic_write_text
from .contracts import UploadRegistry

REGISTRY_FILE = "registro.json"
UNREADABLE = ("No se puede leer el registro de lo ya subido ({path}). Para no subir nada dos veces, "
              "no se sube nada hasta arreglarlo (o moverlo a otra carpeta si se quiere empezar de cero).")


class JsonUploadRegistry(UploadRegistry):
    def __init__(self, path: Path) -> None:
        self._path = path
        self._cached: Optional[Tuple[Tuple[int, int], Dict[str, Any]]] = None   # (mtime, tamaño) → datos

    def get(self, file: Path) -> Optional[UploadRecord]:
        data = self._read()
        entry = data.get(_key(file)) or _by_name(data, file)
        if not isinstance(entry, dict):
            return None
        try:
            when = entry.get("publicacion")
            return UploadRecord(str(entry["id"]), str(entry.get("titulo", "")),
                                datetime.fromisoformat(when) if when else None)
        except (KeyError, ValueError, TypeError):
            return None

    def record(self, file: Path, record: UploadRecord) -> None:
        if self.problem():
            raise OSError(self.problem())       # no se pisa un registro que no se pudo leer
        data = dict(self._read())
        data[_key(file)] = {
            "archivo": str(file), "id": record.video_id, "titulo": record.title,
            "publicacion": record.publish_at.isoformat() if record.publish_at else None,
            "subido": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        atomic_write_text(self._path, json.dumps(data, ensure_ascii=False, indent=2))
        self._cached = None

    def forget(self, video_ids: Sequence[str]) -> int:
        """Quita las subidas de esos vídeos (borrados en YouTube): si no, un Short rehecho igual
        (mismo nombre y tamaño) parecía ya subido y no se volvía a subir (NTE, 20 dic: 1 de 10)."""
        if self.problem() or not video_ids:
            return 0
        gone = set(video_ids)
        data = self._read()
        kept = {k: v for k, v in data.items() if not (isinstance(v, dict) and v.get("id") in gone)}
        if len(kept) == len(data):
            return 0
        atomic_write_text(self._path, json.dumps(kept, ensure_ascii=False, indent=2))
        self._cached = None
        return len(data) - len(kept)

    def problem(self) -> str:
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""                            # aún no se ha subido nada: normal
        except OSError:
            return UNREADABLE.format(path=self._path)
        try:
            return "" if isinstance(json.loads(text), dict) else UNREADABLE.format(path=self._path)
        except ValueError:
            return UNREADABLE.format(path=self._path)

    def _read(self) -> Dict[str, Any]:
        """Leído una vez por versión del archivo: la pestaña Publicar pregunta por cada Short
        cada vez que se pinta (antes, un JSON entero leído por Short y por tecla)."""
        try:
            stat = self._path.stat()
        except OSError:
            return {}
        stamp = (stat.st_mtime_ns, stat.st_size)
        if self._cached and self._cached[0] == stamp:
            return self._cached[1]
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        data = data if isinstance(data, dict) else {}
        self._cached = (stamp, data)
        return data


def _key(file: Path) -> str:
    return f"{str(file.resolve()).lower()}|{_size(file)}"


def _by_name(data: Dict[str, Any], file: Path) -> Optional[Dict[str, Any]]:
    """La misma subida aunque la carpeta haya cambiado de sitio: mismo nombre y mismo tamaño."""
    size = _size(file)
    if size <= 0:
        return None
    name = file.name.lower()
    for key, entry in data.items():
        path, _, entry_size = key.rpartition("|")
        if entry_size == str(size) and path.replace("\\", "/").rsplit("/", 1)[-1] == name and isinstance(entry, dict):
            return entry
    return None


def _size(file: Path) -> int:
    try:
        return file.stat().st_size
    except OSError:
        return -1
