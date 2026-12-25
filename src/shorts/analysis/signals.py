"""Resultado del análisis: señales por segundo de un vídeo."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

SIGNALS_VERSION = 12  # súbelo si cambia el formato o la detección, para invalidar cachés antiguas


@dataclass(frozen=True)
class VideoSignals:
    duration: int
    loudness_db: List[float]                       # volumen (dBFS) por segundo: el del juego si
                                                   # viene en una pista aparte, si no la mezcla
    scene: List[float] = field(default_factory=list)       # 0-1 cambio de imagen
    letterbox: List[float] = field(default_factory=list)   # 0-1 bandas de cine
    boss_bar: List[float] = field(default_factory=list)    # 0-1 barra de jefe visible
    boss_row: List[int] = field(default_factory=list)      # fila de la barra (-1 = ninguna)
    boss_seen_row: List[int] = field(default_factory=list)  # fila vista aunque sea de pasada (-1 = ninguna)
    brightness: List[float] = field(default_factory=list)  # 0-1 brillo medio (fogonazos/negros)
    fixed_edges: List[float] = field(default_factory=list)  # 0-1 bordes que no se mueven (HUD/menú)
    cuts: List[float] = field(default_factory=list)         # cortes de plano que empiezan en cada segundo
    corner_ui: List[float] = field(default_factory=list)    # 0-1 botones fijos en una esquina (diálogo)
    hud: List[float] = field(default_factory=list)          # 0-1 parte del HUD del vídeo que se ve
    voice_db: List[float] = field(default_factory=list)     # volumen de la voz (pista del micro); [] = no hay
    voice_track: int = -1                                    # qué pista de audio es la voz (0 = la 1.ª; -1 = ninguna)
    # Pantallas negras [desde, hasta] en s (al fotograma, a 30 fps). None = este análisis no las
    # buscó (cachés de antes del 16 dic: siguen valiendo, los montajes las buscan trozo a trozo).
    blacks: Optional[List[List[float]]] = None
    # 0-1 por segundo: parte de la energía del juego que es aguda (choques, golpes: una pelea).
    sharp: List[float] = field(default_factory=list)
    # Golpes secos y fuertes del juego en cada segundo (disparos, impactos): un tiroteo es una
    # ráfaga. Opcional: las cachés de antes no lo tienen ([]) y valen igual.
    shots: List[int] = field(default_factory=list)
    # Pista de audio de los Shorts y montajes (0 = la mezcla). Solo cambia si la mezcla lleva audio
    # ajeno y el juego va aparte (`AudioRoles.output`). Opcional: las cachés de antes valen (0).
    audio_track: int = 0

    def to_dict(self) -> Dict:
        return {"version": SIGNALS_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data: Dict) -> "VideoSignals":
        if data.get("version") != SIGNALS_VERSION:
            raise ValueError("Versión de caché antigua")
        data = {k: v for k, v in data.items() if k != "version"}
        if data.get("voice_db") and data["voice_db"] == data["loudness_db"]:
            # Análisis de antes de la 3.34: una copia de la mezcla pasaba por tu voz.
            data.update(voice_db=[], voice_track=-1)
        return cls(**data)
