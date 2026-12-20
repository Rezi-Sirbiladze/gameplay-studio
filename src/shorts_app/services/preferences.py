"""Preferencias y pines guardados en JSON en la carpeta de datos del usuario."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from datetime import date
from typing import Any, Dict, List, Optional

from ..domain.chapters import Chapter, ChapterKind, VideoChapters
from ..domain.publishing import LongSource, LongTiming, PublishDraft, ShortChoice
from .atomic_file import atomic_write_text
from .contracts import ChapterStore, PinStore, PreferencesStore, PublishDraftStore

APP_DIR_NAME = "ShortsGenerator"


def app_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_DIR_NAME


class JsonPreferencesStore(PreferencesStore):
    def __init__(self, path: Path) -> None:
        self._path = path

    def load_section(self, name: str) -> Dict[str, Any]:
        section = self._read().get(name, {})
        return section if isinstance(section, dict) else {}

    def save_section(self, name: str, values: Dict[str, Any]) -> None:
        data = self._read()
        data[name] = values
        try:
            atomic_write_text(self._path, json.dumps(data, ensure_ascii=False, indent=2))
        except OSError:
            pass  # no poder guardar preferencias no debe romper la app

    def _read(self) -> Dict[str, Any]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}


class _PerVideoJson:
    """Un JSON por vídeo en una carpeta, con nombre según la ruta del vídeo."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def _read(self, video: Path) -> Any:
        try:
            return json.loads(self._path_for(video).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _write(self, video: Path, data: Dict[str, Any]) -> None:
        try:
            data = {"video": str(video), **data}
            atomic_write_text(self._path_for(video), json.dumps(data, ensure_ascii=False, indent=2))
        except OSError:
            pass   # no poder guardar no debe romper la app

    def _path_for(self, video: Path) -> Path:
        digest = hashlib.sha1(str(video.resolve()).lower().encode("utf-8")).hexdigest()[:16]
        return self._dir / f"{digest}.json"


class JsonPinStore(_PerVideoJson, PinStore):
    """`<carpeta de datos>/pines/<huella>.json`."""

    def load(self, video: Path) -> List[float]:
        try:
            return sorted(float(p) for p in self._read(video).get("pines", []))
        except (ValueError, TypeError, AttributeError):
            return []

    def save(self, video: Path, pins: List[float]) -> None:
        self._write(video, {"pines": sorted(pins)})


class JsonChapterStore(_PerVideoJson, ChapterStore):
    """`<carpeta de datos>/capitulos/<huella>.json`."""

    def load(self, video: Path) -> Optional[VideoChapters]:
        data = self._read(video)
        try:
            chapters = [Chapter(int(c["inicio"]), str(c["icono"]), str(c["titulo"]), ChapterKind(c["tipo"]),
                                int(c.get("grupo", 0))) for c in data["capitulos"]]
            return VideoChapters(int(data["duracion"]), tuple(chapters))
        except (KeyError, ValueError, TypeError):
            return None

    def save(self, video: Path, chapters: VideoChapters) -> None:
        self._write(video, {"duracion": chapters.duration, "capitulos": [
            {"inicio": c.start, "icono": c.icon, "titulo": c.title, "tipo": c.kind.value, "grupo": c.group}
            for c in chapters.chapters]})


class JsonPublishDraftStore(_PerVideoJson, PublishDraftStore):
    """`<carpeta de datos>/publicar/<huella>.json`: títulos, orden y opciones de la subida."""

    def load(self, video: Path) -> PublishDraft:
        data = self._read(video)
        if not isinstance(data, dict):
            return PublishDraft()
        try:
            first_day = date.fromisoformat(data["primer_dia"]) if data.get("primer_dia") else None
            choices = {str(name): ShortChoice(str(c.get("titulo", "")), bool(c.get("subir", True)))
                       for name, c in data.get("shorts", {}).items()}
            return PublishDraft(
                long_title=str(data.get("titulo_largo", "")), long_source=_long_source(data),
                existing_long_id=str(data.get("id_largo_en_youtube", "")),
                intro=str(data.get("texto", "")), link_in_shorts=bool(data.get("enlace_en_shorts", True)),
                first_day=first_day, timing=LongTiming(data.get("cuando_largo", LongTiming.SAME_DAY.value)),
                set_thumbnail=bool(data.get("poner_miniatura", True)),
                tags=str(data.get("etiquetas", "")), playlist=str(data.get("lista", "")),
                order=tuple(str(n) for n in data.get("orden", [])), choices=choices)
        except (ValueError, TypeError, AttributeError):
            return PublishDraft()

    def save(self, video: Path, draft: PublishDraft) -> None:
        self._write(video, {
            "titulo_largo": draft.long_title, "origen_largo": draft.long_source.value,
            "id_largo_en_youtube": draft.existing_long_id, "texto": draft.intro,
            "enlace_en_shorts": draft.link_in_shorts,
            "primer_dia": draft.first_day.isoformat() if draft.first_day else None,
            "cuando_largo": draft.timing.value, "orden": list(draft.order),
            "poner_miniatura": draft.set_thumbnail,
            "etiquetas": draft.tags, "lista": draft.playlist,
            "shorts": {name: {"titulo": c.title, "subir": c.include} for name, c in draft.choices.items()},
        })


def _long_source(data: Dict[str, Any]) -> LongSource:
    """Borradores de la 0.17.0 guardaban solo «subir_largo» (sí/no)."""
    if "origen_largo" in data:
        return LongSource(data["origen_largo"])
    return LongSource.APP if data.get("subir_largo", True) else LongSource.NONE
