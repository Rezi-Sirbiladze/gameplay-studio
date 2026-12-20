"""Medición de la energía de audio (volumen) segundo a segundo."""
from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass
from typing import List, Optional, Sequence

import numpy as np

SILENCE_DB = -90.0


CHUNK_SECONDS = 300       # se lee de 5 en 5 min: memoria fija (~20 MB) aunque el vídeo dure horas


def loudness_per_second(pcm_file: Path, sample_rate: int, chunk_seconds: int = CHUNK_SECONDS) -> List[float]:
    """Lee PCM mono s16le y devuelve el nivel RMS (dBFS) de cada segundo.

    Por trozos: antes cargaba todo y lo pasaba a float64 (~1,3 GB de pico con 2,5 h de vídeo).
    El resultado es el mismo (cada segundo se calcula igual, solo cambia cuántos a la vez)."""
    result: List[float] = []
    chunk = chunk_seconds * sample_rate
    with pcm_file.open("rb") as fh:
        while True:
            samples = np.fromfile(fh, dtype="<i2", count=chunk)
            seconds = len(samples) // sample_rate
            if seconds == 0:
                break
            blocks = samples[: seconds * sample_rate].astype(np.float64).reshape(seconds, sample_rate)
            rms = np.sqrt((blocks ** 2).mean(axis=1)) / 32768.0
            with np.errstate(divide="ignore"):
                db = 20 * np.log10(rms)
            result += [round(float(v), 2) for v in np.maximum(db, SILENCE_DB)]
            if len(samples) < chunk:
                break
    return result


# --- varias pistas: mezcla, juego y voz ------------------------------------------------------------
SOUND_DB = -50.0          # un segundo por encima de esto «suena»
GAME_MIN_SOUND = 0.8      # el juego suena casi siempre (GTA 3: 96 % de los segundos)
VOICE_MIN_SOUND = 0.05    # una voz habla a ratos (Rezi en gta3 9: 38 %); un micro apagado, nunca
VOICE_MAX_SOUND = 0.8


@dataclass(frozen=True)
class AudioRoles:
    """Qué pista es cada cosa (índices en la lista de pistas; 0 = la primera). None = no hay."""

    game: Optional[int] = None
    voice: Optional[int] = None


def audio_roles(tracks: Sequence[Sequence[float]]) -> AudioRoles:
    """Grabando con OBS se pueden separar las pistas: 1.ª la mezcla, y aparte el juego y el micro.

    Sin saber cómo se llamen: una pista aparte (no la primera) que suena casi siempre es el
    juego; una que suena a ratos (se habla y se calla) es la voz. Un micro sin conectar (NTE:
    -91 dB) no cuenta. Con una sola pista no se sabe nada."""
    def sounding(track: Sequence[float]) -> float:
        return sum(1 for db in track if db > SOUND_DB) / len(track) if track else 0.0

    shares = {i: sounding(t) for i, t in enumerate(tracks) if i > 0}
    games = [i for i, share in shares.items() if share >= GAME_MIN_SOUND]
    voices = [i for i, share in shares.items() if VOICE_MIN_SOUND <= share < VOICE_MAX_SOUND]
    return AudioRoles(game=games[0] if games else None,
                      voice=min(voices, key=lambda i: shares[i]) if voices else None)
