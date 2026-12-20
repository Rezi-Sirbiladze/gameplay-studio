"""Modelos y lógica pura de la app (sin Qt ni procesos)."""
from .formatting import format_hms, format_size
from .intensity import IntensityProfile, MomentsOverview, bucket_max, intensity_profile, kind_segments
from .models import (SEARCH_SECONDS, Engine, EngineJob, GeneratedClip, GenerationRequest, MontageRequest, PinOptions,
                     PinRequest, Progress, RecutRequest, VideoInfo)
from .pin_planning import PinSignals, PlannedPin, merge_segments, pins_outside, plan_pin_segments, plan_pins
from .suggestions import Suggestion, SuggestionSettings, suggest_moments, with_kinds

__all__ = [
    "IntensityProfile", "MomentsOverview", "bucket_max", "intensity_profile", "kind_segments",
    "SEARCH_SECONDS", "Engine", "EngineJob", "GeneratedClip", "GenerationRequest", "MontageRequest", "PinOptions", "PinRequest", "RecutRequest",
    "PinSignals", "PlannedPin", "Progress", "Suggestion", "SuggestionSettings", "VideoInfo",
    "format_hms", "format_size", "merge_segments", "pins_outside", "plan_pin_segments", "plan_pins", "suggest_moments", "with_kinds",
]
