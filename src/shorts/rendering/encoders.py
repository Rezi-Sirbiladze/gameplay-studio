"""Codificadores de vídeo (patrón Strategy): CPU (libx264) o GPU (NVENC, Quick Sync, AMF).

Cada estrategia solo sabe dar sus argumentos de ffmpeg. `choose_encoder` elige el mejor que
funcione de verdad en este PC: que ffmpeg traiga el codificador no basta (puede faltar la
tarjeta o el driver), así que se prueba codificando un fotograma.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, Dict, List

from ..config import RenderSettings

AUTO = "auto"
CPU_ENCODER = "libx264"
GPU_PREFERENCE = ("h264_nvenc", "h264_qsv", "h264_amf")  # orden de preferencia con "auto"


class VideoEncoder(ABC):
    name: str = ""
    uses_gpu: bool = False

    def __init__(self, settings: RenderSettings) -> None:
        self._s = settings

    @abstractmethod
    def args(self) -> List[str]:
        """Argumentos de ffmpeg para el vídeo de salida (H.264, apto para YouTube)."""


class X264Encoder(VideoEncoder):
    name = CPU_ENCODER

    def args(self) -> List[str]:
        return ["-c:v", "libx264", "-preset", self._s.preset, "-crf", str(self._s.crf), "-pix_fmt", "yuv420p"]


class NvencEncoder(VideoEncoder):
    """NVIDIA. Calidad constante (`-cq`) parecida al CRF de x264.

    Preset p4: con 3 clips a la vez el chip NVENC es el límite; p4 tarda un 18 % menos que p5
    con el mismo tamaño y SSIM 0,995 (medido en el PC de Rezi).
    """

    name = "h264_nvenc"
    uses_gpu = True

    def args(self) -> List[str]:
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-profile:v", "high", "-rc", "vbr",
                "-cq", str(self._s.gpu_quality), "-b:v", "0", "-spatial-aq", "1", "-pix_fmt", "yuv420p"]


class QsvEncoder(VideoEncoder):
    """Intel Quick Sync."""

    name = "h264_qsv"
    uses_gpu = True

    def args(self) -> List[str]:
        return ["-c:v", "h264_qsv", "-global_quality", str(self._s.gpu_quality), "-pix_fmt", "nv12"]


class AmfEncoder(VideoEncoder):
    """AMD."""

    name = "h264_amf"
    uses_gpu = True

    def args(self) -> List[str]:
        q = self._s.gpu_quality
        return ["-c:v", "h264_amf", "-rc", "cqp", "-qp_i", str(q - 1), "-qp_p", str(q + 1),
                "-pix_fmt", "yuv420p"]


_ENCODERS: Dict[str, type] = {cls.name: cls for cls in (X264Encoder, NvencEncoder, QsvEncoder, AmfEncoder)}
ENCODER_CHOICES = (AUTO, *_ENCODERS)


def build_encoder(name: str, settings: RenderSettings) -> VideoEncoder:
    try:
        return _ENCODERS[name](settings)
    except KeyError as exc:
        raise ValueError(f"Codificador '{name}' no válido. Usa uno de: {', '.join(ENCODER_CHOICES)}") from exc


def choose_encoder(settings: RenderSettings, works: Callable[[List[str]], bool]) -> VideoEncoder:
    """El codificador pedido; con "auto", la primera GPU que funcione o, si no, libx264.

    `works(args)` dice si ffmpeg puede codificar con esos argumentos (ver `FFmpeg.can_encode`).
    """
    if settings.encoder != AUTO:
        return build_encoder(settings.encoder, settings)
    for name in GPU_PREFERENCE:
        encoder = build_encoder(name, settings)
        if works(encoder.args()):
            return encoder
    return build_encoder(CPU_ENCODER, settings)
