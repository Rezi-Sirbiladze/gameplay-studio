"""El plan de subida en un archivo JSON: la ventana lo escribe y el proceso de subida lo lee.

    {"video_largo": "C:/…/nte 1.mkv", "lista": {"nombre": "", "id_largo": "Ab3dEf6hIj9"},
     "videos": [{"archivo": …, "tipo": "short", "titulo": …, "descripcion": …,
                 "publicacion": "2026-12-22T20:00:00+01:00", "clip": "jefe", "inicio": 2410,
                 "etiquetas": ["Taygedo", "nte"], "momento_miniatura": 15.0}]}
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence

from ..domain import Engine, EngineJob
from ..domain.publishing import PlaylistTarget, UploadItem, UploadKind
from .contracts import UploadJobFactory

PLAN_FILE = "plan.json"


@dataclass(frozen=True)
class UploadPlan:
    items: List[UploadItem]
    long_video: Optional[Path] = None
    playlist: PlaylistTarget = field(default_factory=PlaylistTarget)


def save_plan(path: Path, items: Sequence[UploadItem], long_video: Optional[Path],
              playlist: PlaylistTarget = PlaylistTarget()) -> None:
    data = {
        "video_largo": str(long_video) if long_video else None,
        "lista": {"nombre": playlist.name, "id_largo": playlist.long_id},
        "videos": [{"archivo": str(i.file), "tipo": i.kind.value, "titulo": i.title, "descripcion": i.description,
                    "publicacion": i.publish_at.isoformat() if i.publish_at else None,
                    "clip": i.clip_kind, "inicio": i.start,
                    "miniatura": str(i.thumbnail) if i.thumbnail else None,
                    "etiquetas": list(i.tags), "momento_miniatura": i.thumbnail_at,
                    "borrador": i.video_id} for i in items],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_plan(path: Path) -> UploadPlan:
    """Lanza `ValueError` si el archivo no es un plan válido."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = [UploadItem(Path(v["archivo"]), UploadKind(v["tipo"]), str(v["titulo"]), str(v["descripcion"]),
                            datetime.fromisoformat(v["publicacion"]) if v.get("publicacion") else None,
                            str(v.get("clip", "")), int(v.get("inicio", 0)),
                            Path(v["miniatura"]) if v.get("miniatura") else None,
                            tuple(str(t) for t in v.get("etiquetas", [])),
                            float(v["momento_miniatura"]) if v.get("momento_miniatura") is not None else None,
                            str(v.get("borrador", "")))
                 for v in data["videos"]]
        long_video = Path(data["video_largo"]) if data.get("video_largo") else None
        playlist = data.get("lista") or {}
        target = PlaylistTarget(str(playlist.get("nombre", "")), str(playlist.get("id_largo", "")))
    except (OSError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"Plan de subida no válido: {exc}") from exc
    return UploadPlan(items, long_video, target)


class PlanFileJobFactory(UploadJobFactory):
    """Escribe el plan en `<carpeta de datos>/subidas/plan.json` y lanza el subidor con él."""

    def __init__(self, directory: Path, data_dir: Path) -> None:
        self._directory = directory
        self._data_dir = data_dir

    def job_for(self, items: Sequence[UploadItem], long_video: Optional[Path],
                playlist: PlaylistTarget = PlaylistTarget()) -> EngineJob:
        path = self._directory / PLAN_FILE
        save_plan(path, items, long_video, playlist)
        return EngineJob(Engine.UPLOAD, (str(path), "--datos", str(self._data_dir)))
