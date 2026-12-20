"""`SuggestionProvider` (sugerencias y perfil de intensidad) que usa el análisis guardado del motor (sin volver a leer el vídeo)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from ..domain.deaths import all_deaths
from ..domain import MomentsOverview, intensity_profile, kind_segments, suggest_moments, with_kinds
from .chapter_detector import boss_attempts, chapter_labels
from .contracts import DeathReader, SuggestionProvider
from .signals_lookup import find_signals


class CachedSignalsSuggestionProvider(SuggestionProvider):
    def __init__(self, deaths: Optional[DeathReader] = None) -> None:
        self._deaths = deaths      # los carteles de muerte o fallo ya buscados (para el resumen)

    def overview(self, video: Path, output_dir: Optional[Path]) -> Optional[MomentsOverview]:
        found = find_signals(video, output_dir)
        if found is None:
            return None
        signals, _ = found
        labels = chapter_labels(signals)
        kinds = [kind.value for kind, _ in labels]   # jefe, cinemática… (como Capítulos)
        suggestions = with_kinds(suggest_moments(signals.loudness_db, signals.scene), kinds)
        known = (self._deaths.known(video) if self._deaths is not None else None) or []
        deaths = all_deaths(known, (d for attempts in boss_attempts(signals, labels).values() for d in attempts.deaths))
        return MomentsOverview(suggestions=suggestions, deaths=tuple(deaths),
                               segments=tuple(kind_segments(kinds, skip="")),   # todos, también explorar
                               profile=intensity_profile(signals.loudness_db, signals.scene))
