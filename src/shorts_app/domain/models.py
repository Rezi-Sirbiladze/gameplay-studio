"""Modelos de la app: objetos de valor inmutables, sin Qt ni procesos."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from enum import Enum
from typing import TYPE_CHECKING, Optional, Tuple

if TYPE_CHECKING:
    from .montage import MontagePiece


@dataclass(frozen=True)
class GenerationRequest:
    """Lo que el usuario pide en la pantalla. Se traduce a argumentos del motor."""

    source: Path                       # vídeo o carpeta con vídeos
    output_dir: Path
    kinds: Tuple[str, ...]             # subconjunto de shorts.config.CLIP_KINDS
    mode: str                          # "blur" | "crop"
    zoom: float
    clip_duration: int
    action_clips: int
    max_cinematic: int
    prefix: str
    dry_run: bool = False              # solo analizar, sin generar vídeos
    encoder: str = "auto"              # "auto" = GPU si la hay (ver shorts.rendering.ENCODER_CHOICES)
    audio_only: bool = False
    use_gpu: bool = True
    best_shorts: int = 0               # máximo por vídeo, solo los mejores (0 = todos)
    max_cinematics: int = 2            # con `best_shorts`: tope de cinemáticas...
    max_dialogues: int = 3             # ...y de diálogos
    scene_mode: str = ""               # formato de cinemáticas y conversaciones ("" = `mode`)
    subtitles: bool = False            # subtítulos con tu voz (si el vídeo trae el micro aparte)
    reaction_words: Optional[str] = None   # tus exclamaciones, por comas (None = las de serie)


@dataclass(frozen=True)
class VideoInfo:
    """Datos para enseñar el vídeo elegido."""

    path: Path
    duration_s: int
    size_bytes: int
    thumbnail: Optional[Path] = None   # imagen de un fotograma; None si no se pudo sacar


@dataclass(frozen=True)
class Progress:
    """Estado del trabajo en curso. `percent` None = progreso indeterminado."""

    stage: str
    percent: Optional[int] = None


@dataclass(frozen=True)
class GeneratedClip:
    """Una fila del informe del motor (`informe_shorts.csv`)."""

    video: str
    file: Path
    kind: str
    start: str
    end: str
    duration_s: int
    parts: Tuple[Tuple[int, int], ...] = ()   # si el Short une varios tramos (jefe sin menús)
    score: float = 0.0                 # puntuación del motor (cuánto destaca)

    @property
    def exists(self) -> bool:
        return self.file.is_file()


class Engine(str, Enum):
    """Qué programa de línea de comandos se lanza en segundo plano."""

    AUTO = "auto"   # el motor de detección automática (`shorts`)
    PINS = "pines"  # el recortador de pines de la app (`shorts_app.pin_cutter`)
    UPLOAD = "subir"  # el subidor a YouTube (`shorts_app.uploader`)
    MONTAGE = "montaje"  # el montador de vídeos horizontales (`shorts_app.montage_maker`)
    RECUT = "editar"  # vuelve a cortar un Short con otro inicio/fin (`shorts_app.short_editor`)


@dataclass(frozen=True)
class EngineJob:
    """Un trabajo para el proceso de fondo: qué programa y con qué argumentos."""

    engine: Engine
    args: Tuple[str, ...]


SEARCH_SECONDS = 15                    # dónde buscar el momento alrededor de un pin


@dataclass(frozen=True)
class PinOptions:
    """Cómo convertir un pin en un clip."""

    before: int = 20                   # segundos antes del pin (el contexto del momento)
    after: int = 10                    # segundos después (la reacción)
    snap: bool = True                  # ajustar inicio y fin al corte de plano más cercano
    search: bool = True                # buscar el momento fuerte a ± SEARCH_SECONDS del pin


@dataclass(frozen=True)
class PinRequest:
    """Recortar un clip en cada pin de un vídeo."""

    video: Path
    output_dir: Path
    pins: Tuple[float, ...]            # segundos del vídeo
    options: PinOptions
    mode: str
    zoom: float
    prefix: str
    encoder: str = "auto"
    subtitles: bool = False            # lo que dices, si el motor ya lo pasó a texto


@dataclass(frozen=True)
class MontageRequest:
    """Unir varios trozos del vídeo en un montaje horizontal."""

    video: Path
    output_dir: Path
    file_name: str                     # p. ej. SHORT_1_montaje_peleas.mp4
    pieces: Tuple["MontagePiece", ...]    # en orden (con su tipo, nombre y golpe)
    height: int = 0                    # 0 = el del original (el ancho sale de 16:9)
    encoder: str = "auto"
    style: str = ""                    # peleas | jefes | historia: transiciones y efectos ("" = solo unir)


@dataclass(frozen=True)
class RecutRequest:
    """Volver a cortar un Short ya hecho con otro inicio y fin (mismo archivo, mismo formato)."""

    video: Path
    clip: Path                         # el Short que se sustituye
    segments: Tuple[Tuple[int, int], ...]   # tramos nuevos (varios si se salta menús de pausa)
    mode: str
    zoom: float
    encoder: str = "auto"
    subtitles: bool = False            # lo que dices, si el motor ya lo pasó a texto
