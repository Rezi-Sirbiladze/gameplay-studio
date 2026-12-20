"""Análisis del vídeo: convierte el archivo en señales por segundo."""
from .signals import VideoSignals
from .video_analyzer import VideoAnalyzer

__all__ = ["VideoAnalyzer", "VideoSignals"]
