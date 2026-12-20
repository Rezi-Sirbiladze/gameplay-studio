"""Selección de clips a partir de las señales del vídeo."""
from .action import ActionScorer
from .boss import BossClipBuilder
from .models import Clip, ClipKind
from .planner import ClipPlanner

__all__ = ["ActionScorer", "BossClipBuilder", "Clip", "ClipKind", "ClipPlanner"]
