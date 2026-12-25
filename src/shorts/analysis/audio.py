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


SHARP_CUTOFF_HZ = 2500.0   # por encima, el «metal» de una pelea (espadas, golpes, gritos)


def sharpness_per_second(pcm_file: Path, sample_rate: int, cutoff_hz: float = SHARP_CUTOFF_HZ,
                         chunk_seconds: int = CHUNK_SECONDS) -> List[float]:
    """Qué parte (0-1) de la energía de cada segundo está por encima de `cutoff_hz`.

    Una pelea suena aguda (choques, golpes, gritos); andar, hablar o la música de fondo, grave.
    Witcher 1 (20 dic, pista del juego a 8 kHz): peleas 0,033-0,043; andar, la taberna o la
    ciudad 0,013-0,021. No depende del volumen: una pelea lejana o bajita también es aguda.
    Un segundo en silencio da 0."""
    result: List[float] = []
    chunk = chunk_seconds * sample_rate
    first_high = int(np.ceil(cutoff_hz))   # con bloques de 1 s, cada bin del espectro es 1 Hz
    with pcm_file.open("rb") as fh:
        while True:
            samples = np.fromfile(fh, dtype="<i2", count=chunk)
            seconds = len(samples) // sample_rate
            if seconds == 0:
                break
            blocks = samples[: seconds * sample_rate].astype(np.float32).reshape(seconds, sample_rate)
            power = np.abs(np.fft.rfft(blocks, axis=1)) ** 2
            total = power[:, 1:].sum(axis=1)
            high = power[:, first_high:].sum(axis=1)
            share = np.where(total > 0, high / np.maximum(total, 1e-12), 0.0)
            result += [round(float(v), 4) for v in share]
            if len(samples) < chunk:
                break
    return result


SHOT_HOP = 0.01           # s: se mira la energía en pasos de 10 ms
SHOT_JUMP_DB = 8.0        # un golpe seco: la energía sube esto de golpe (frente a los 20 ms de antes)
SHOT_OVER_DB = 15.0       # …y suena fuerte: tanto por encima de lo normal del vídeo


def shots_per_second(pcm_file: Path, sample_rate: int, chunk_seconds: int = CHUNK_SECONDS) -> List[int]:
    """Cuántos golpes secos y fuertes (disparos, impactos) suenan en cada segundo.

    Un tiroteo es una ráfaga de golpes; andar, una habilidad que zumba o la música, no.
    Se mira la energía de los agudos (la diferencia entre muestras) cada 10 ms: un golpe es
    un salto brusco (`SHOT_JUMP_DB`) a un nivel fuerte para el propio vídeo (`SHOT_OVER_DB`
    sobre la mediana). Apex 75 (22 dic): antes de cada baja, segundos con 5-13 golpes;
    andando, 0-1. Un segundo en silencio da 0."""
    hop = max(1, int(sample_rate * SHOT_HOP))
    levels: List[np.ndarray] = []
    chunk = chunk_seconds * sample_rate
    previous = 0.0           # última muestra del trozo anterior: sin ella, cada 5 min salía un «golpe» falso
    with pcm_file.open("rb") as fh:
        while True:
            samples = np.fromfile(fh, dtype="<i2", count=chunk)
            if len(samples) < hop:
                break
            frames = len(samples) // hop
            high = np.diff(samples.astype(np.float32), prepend=previous)[: frames * hop].reshape(frames, hop)
            previous = float(samples[-1])
            levels.append(10 * np.log10((high ** 2).mean(axis=1) + 1e-3))
            if len(samples) < chunk:
                break
    if not levels:
        return []
    level = np.concatenate(levels)
    before = np.minimum(np.r_[level[0], level[:-1]], np.r_[level[0], level[0], level[:-2]])
    loud = (level - before > SHOT_JUMP_DB) & (level > float(np.median(level)) + SHOT_OVER_DB)
    hits = loud & ~np.r_[False, loud[:-1]]          # cada golpe una vez (el salto dura 2 pasos)
    per = int(round(1 / SHOT_HOP))
    seconds = len(hits) // per
    return [int(v) for v in hits[: seconds * per].reshape(seconds, per).sum(axis=1)]


# --- varias pistas: mezcla, juego y voz ------------------------------------------------------------
SOUND_DB = -50.0          # un segundo por encima de esto «suena»
COPY_DB, COPY_SHARE = 0.5, 0.98   # dos pistas que suenan igual (± dB) en casi todos sus segundos son la misma
GAME_MIN_SOUND = 0.8      # el juego suena casi siempre (GTA 3: 96 % de los segundos)
VOICE_MIN_SOUND = 0.05    # una voz habla a ratos (Rezi en gta3 9: 38 %); un micro apagado, nunca
VOICE_MAX_SOUND = 0.8
VOICE_BLOCK = 300         # s: quien comenta habla a lo largo de todo el vídeo...
VOICE_MIN_SPREAD = 0.4    # ...en al menos esta parte de los trozos de 5 min. Apex 75: la 3.ª pista eran dos
                          # vídeos de YouTube puestos entre partidas (3 de 19 trozos), no la voz de Rezi.


@dataclass(frozen=True)
class AudioRoles:
    """Qué pista es cada cosa (índices en la lista de pistas; 0 = la primera). None = no hay."""

    game: Optional[int] = None
    voice: Optional[int] = None
    foreign: Optional[int] = None      # suena a ratos pero no es quien comenta (un vídeo del navegador)

    @property
    def output(self) -> int:
        """La pista que se pone en los Shorts y montajes: la mezcla, salvo que lleve dentro audio
        ajeno (de otra persona, con derechos) y el juego vaya aparte."""
        return self.game if self.foreign is not None and self.voice is None and self.game is not None else 0


def audio_roles(tracks: Sequence[Sequence[float]]) -> AudioRoles:
    """Grabando con OBS se pueden separar las pistas: 1.ª la mezcla, y aparte el juego y el micro.

    Sin saber cómo se llamen: una pista aparte (no la primera) que suena casi siempre es el
    juego; una que suena a ratos (se habla y se calla) es la voz. Un micro sin conectar (NTE:
    -91 dB) no cuenta. Con una sola pista no se sabe nada. Una pista igual que la mezcla nunca es
    la voz: es que solo suena el juego (Apex 76: con ratos callados pasaba por voz y Whisper se
    inventaba «¡Suscríbete al canal!»)."""
    def sounding(track: Sequence[float]) -> float:
        return sum(1 for db in track if db > SOUND_DB) / len(track) if track else 0.0

    shares = {i: sounding(t) for i, t in enumerate(tracks) if i > 0}
    copies = {i for i in shares if _same_sound(tracks[0], tracks[i])}
    games = [i for i, share in shares.items() if share >= GAME_MIN_SOUND or i in copies]
    voices = [i for i, share in shares.items() if i not in copies and VOICE_MIN_SOUND <= share < VOICE_MAX_SOUND]
    voice = min(voices, key=lambda i: shares[i]) if voices else None
    if voice is not None and _spread(tracks[voice]) < VOICE_MIN_SPREAD:
        return AudioRoles(game=games[0] if games else None, foreign=voice)
    return AudioRoles(game=games[0] if games else None, voice=voice)


def _same_sound(a: Sequence[float], b: Sequence[float]) -> bool:
    """¿Suenan igual segundo a segundo? (solo cuentan los segundos en que suena alguna)."""
    heard = [abs(x - y) <= COPY_DB for x, y in zip(a, b) if x > SOUND_DB or y > SOUND_DB]
    return bool(heard) and sum(heard) >= COPY_SHARE * len(heard)


def _spread(track: Sequence[float]) -> float:
    """En qué parte de los trozos de `VOICE_BLOCK` s suena algo (al menos 3 s)."""
    blocks = [track[i:i + VOICE_BLOCK] for i in range(0, len(track), VOICE_BLOCK)]
    return sum(1 for b in blocks if sum(1 for db in b if db > SOUND_DB) >= min(3, len(b))) / max(len(blocks), 1)
