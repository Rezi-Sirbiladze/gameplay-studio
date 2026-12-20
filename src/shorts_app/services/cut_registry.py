"""Registro de los pines ya recortados en una carpeta de salida (`.registro_pines.json`).

Al recortar otra vez (p. ej. tras añadir dos pines a una lista de diez), los clips que
ya existen con el mismo tramo y el mismo formato no se vuelven a codificar. Si un pin
nuevo queda en medio, los de después cambian de número (`pin03` → `pin04`): esos clips
solo se renombran.

Un clip solo cuenta como hecho si su archivo existe y quedó apuntado aquí con la misma
"firma" (vídeo, tramo, modo y zoom). Se apunta cada clip al terminarlo, así que cancelar a mitad
no pierde los ya hechos; y como el recortador escribe primero a un archivo temporal y
luego lo renombra, un archivo con el nombre final siempre está completo.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional

REGISTRY_NAME = ".registro_pines.json"

Signature = Dict[str, Any]


def clip_signature(video: Path, start: int, end: int, mode: str, zoom: float) -> Signature:
    """Lo que cambia el contenido del clip (el codificador no: solo su tamaño/calidad)."""
    return {"video": str(video.resolve()), "inicio": start, "fin": end, "modo": mode, "zoom": round(zoom, 3)}


class CutRegistry:
    """Seguro con varios hilos (los clips se recortan en paralelo)."""

    def __init__(self, output_dir: Path) -> None:
        self._dir = output_dir
        self._path = output_dir / REGISTRY_NAME
        self._lock = threading.Lock()
        self._entries = self._read()

    def is_done(self, file_name: str, signature: Signature) -> bool:
        with self._lock:
            recorded = self._entries.get(file_name)
        return recorded == signature and (self._dir / file_name).is_file()

    def name_for(self, signature: Signature) -> Optional[str]:
        """El archivo ya recortado con esta firma, con el nombre que tenga (o None)."""
        with self._lock:
            names = [name for name, recorded in self._entries.items() if recorded == signature]
        return next((name for name in names if (self._dir / name).is_file()), None)

    def rename(self, moves: Dict[str, str]) -> None:
        """Pone nombre nuevo a clips ya recortados ({actual: nuevo}).

        En dos pasos, porque los nombres pueden cruzarse (el antiguo `pin03` pasa a `pin04`
        mientras el antiguo `pin02` pasa a `pin03`). Si un paso falla (p. ej. el archivo está
        abierto en un reproductor), ese clip deja de constar como hecho y se recorta otra vez.
        """
        staged = []
        with self._lock:
            for old, new in moves.items():
                if old == new:
                    continue
                signature = self._entries.pop(old, None)
                temporary = self._dir / f"{old}.mover"
                try:
                    os.replace(self._dir / old, temporary)
                except OSError:
                    continue
                staged.append((old, temporary, new, signature))
            for old, temporary, new, signature in staged:
                try:
                    os.replace(temporary, self._dir / new)
                except OSError:
                    self._entries.pop(new, None)
                    _put_back(temporary, self._dir / old)
                    continue
                self._entries[new] = signature
            self._write()

    def mark_done(self, file_name: str, signature: Signature) -> None:
        with self._lock:
            self._entries[file_name] = signature
            self._write()

    def _read(self) -> Dict[str, Signature]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}

    def _write(self) -> None:
        """Escritura atómica: un corte a mitad no deja el registro roto."""
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_name(self._path.name + ".tmp")
            temporary.write_text(json.dumps(self._entries, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temporary, self._path)
        except OSError:
            pass   # sin registro solo se pierde el atajo: la próxima vez se recorta todo


def _put_back(temporary: Path, original: Path) -> None:
    """Devuelve un `.mover` a su nombre de antes si el segundo paso falló (no deja huérfanos).
    Si tampoco se puede (ya hay otro archivo con ese nombre), se queda como está: no se borra
    nada de Rezi."""
    try:
        if not original.exists():
            os.replace(temporary, original)
    except OSError:
        pass
