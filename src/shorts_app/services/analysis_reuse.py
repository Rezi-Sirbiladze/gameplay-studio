"""`AnalysisReuser` y `AnalysisLocator` sobre la caché del motor (ver `signals_lookup`)."""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from .contracts import AnalysisLocator, AnalysisReuser
from .signals_lookup import find_signals, reuse_analysis


class CacheAnalysisReuser(AnalysisReuser):
    def prepare(self, source: Path, output_dir: Path) -> List[str]:
        try:
            return reuse_analysis(source, output_dir)
        except OSError as exc:   # sin permisos o disco lleno: el motor analizará como siempre
            return [f"No se pudo reutilizar el análisis guardado ({exc}); se analizará el vídeo."]


class CacheAnalysisLocator(AnalysisLocator):
    def locate(self, video: Path, output_dir: Optional[Path]) -> Optional[Path]:
        found = find_signals(video, output_dir)
        return found[1] if found else None
