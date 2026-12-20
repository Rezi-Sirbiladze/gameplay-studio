"""Decodificar con la GPU (NVIDIA, `*_cuvid`) a la vez que la CPU.

Medido en el PC de Rezi (RTX 3080, 16 hilos, h264 1440p60, 16 dic 2026): la CPU ya va al
100 % con un solo ffmpeg (dos a la vez tardan lo mismo), pero la tarjeta tiene su propio
decodificador. `-c:v h264_cuvid` entrega los mismos fotogramas que la CPU (diferencia 0,00) a
7,3x tiempo real; repartiendo el trabajo entre las dos se tarda bastante menos.
`-hwaccel auto`/`cuda` (lo que se probó antes) es otra cosa: más lento o falla con este vídeo.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Dict, List, Optional

from .ffmpeg import FFmpeg

GPU_DECODERS = {"h264": "h264_cuvid", "hevc": "hevc_cuvid", "av1": "av1_cuvid", "vp9": "vp9_cuvid"}


def cuvid_args(codec: str, resize: Optional[str] = None) -> List[str]:
    """Opciones (antes de `-i`) para decodificar ese códec con la GPU; [] si no hay decodificador.
    `resize` («1280x720»): la GPU entrega ya los fotogramas a ese tamaño."""
    decoder = GPU_DECODERS.get(codec)
    if not decoder:
        return []
    return ["-c:v", decoder] + (["-resize", resize] if resize else [])


class GpuDecoder:
    """Sabe (y recuerda) si la GPU puede decodificar cada vídeo. Seguro entre hilos."""

    def __init__(self, ffmpeg: FFmpeg) -> None:
        self._ffmpeg = ffmpeg
        self._known: Dict[Path, List[str]] = {}
        self._lock = threading.Lock()

    def args_for(self, video: Path) -> List[str]:
        with self._lock:
            if video not in self._known:
                args = cuvid_args(self._ffmpeg.probe_video_codec(video))
                self._known[video] = args if args and self._ffmpeg.can_decode(args, video) else []
            return list(self._known[video])
