"""Análisis en UNA sola lectura del vídeo (o dos a la vez, CPU y GPU, cada una con su trozo).

Un único proceso de ffmpeg decodifica el archivo (con la GPU si puede) y produce
a la vez:
  - el audio en PCM mono a un archivo temporal,
  - fotogramas pequeños en gris por un pipe, que se reparten a los analizadores,
  - los cortes de plano (filtro `scdet` en miniatura, ver `shot_cuts.py`) a otro archivo.
Antes se leía el archivo dos veces (audio y escenas); con vídeos de decenas de GB
eso era la mitad del tiempo.

La CPU ya va al 100 % (dos ffmpeg con la CPU tardan lo mismo que uno), pero la GPU tiene su
propio decodificador: si sabe con el vídeo, ayuda a la CPU con el
resto: el vídeo se parte en trozos de 5 min y cada uno coge el siguiente libre al acabar el
suyo (`chunks`), así los dos acaban a la vez sin saber de antemano cuánto corre cada uno. Al
final se juntan las señales en orden (`FrameAnalyzer.absorb`). Si la GPU falla, su trozo lo
repite la CPU y ella deja de coger más.
"""
from __future__ import annotations

import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from ..config import AnalysisSettings
from ..ffmpeg import FFmpeg, FFmpegError
from ..gpu_decode import cuvid_args
from ..housekeeping import ANALYSIS_PREFIX
from .audio import SILENCE_DB, audio_roles, loudness_per_second, sharpness_per_second, shots_per_second
from .frame_analyzers import (BossBarAnalyzer, BrightnessAnalyzer, FixedEdgesAnalyzer, FrameAnalyzer,
                              LetterboxAnalyzer, SceneChangeAnalyzer)
from .black_frames import BlackFrameSignal, BlackRun, merge_runs
from .shot_cuts import CutEvent, ShotCutSignal
from .signals import VideoSignals

Logger = Callable[[str], None]


@dataclass(frozen=True)
class Lane:
    """Un trozo del vídeo y con qué se decodifica (`decoder` = opciones antes de `-i`)."""

    start: int
    length: Optional[int]            # None = hasta el final
    decoder: Tuple[str, ...]
    uses_gpu: bool = False

    def seek_args(self) -> List[str]:
        return ((["-ss", str(self.start)] if self.start > 0 else [])
                + (["-t", str(self.length)] if self.length is not None else []))


@dataclass
class _LaneResult:
    analyzers: List[FrameAnalyzer]
    loudness: List[List[float]]      # una lista por pista de audio
    cuts: List[CutEvent]
    blacks: Optional[List[BlackRun]] = None   # None = no se buscaron
    by_gpu: bool = True             # False si la GPU falló y lo hizo la CPU
    sharp: List[List[float]] = field(default_factory=list)   # agudos (0-1), una lista por pista
    shots: List[List[int]] = field(default_factory=list)     # golpes secos por segundo, una lista por pista


def chunks(duration: int, size: int) -> List[Lane]:
    """El vídeo en trozos de `size` s (el último, hasta el final); el decodificador lo pone
    quien coja cada uno."""
    starts = list(range(0, max(duration, 1), max(size, 1)))
    return [Lane(start, None if start == starts[-1] else size, ()) for start in starts]


MIN_AUDIO_SHARE = 0.9    # un trozo con menos audio que esto (de sus segundos) se avisa


class VideoAnalyzer:
    def __init__(self, ffmpeg: FFmpeg, settings: AnalysisSettings, log: Logger = print) -> None:
        self._ffmpeg = ffmpeg
        self._s = settings
        self._log = log
        self._progress_lock = threading.Lock()
        self._progress = [0, 1, 0.1]      # fotogramas hechos, total, siguiente aviso
        self._tracks = 1                  # pistas de audio del vídeo que se analiza

    def analyze(self, video: Path) -> VideoSignals:
        duration = int(self._ffmpeg.probe_duration(video))
        self._tracks = max(1, min(self._ffmpeg.probe_audio_tracks(video), self._s.max_audio_tracks))
        cpu = tuple(cpu_decoder_args(self._s))
        gpu = self._gpu_decoder(video, duration)
        lanes = chunks(duration, self._s.chunk_seconds) if gpu else [Lane(0, None, cpu)]
        how = ("una sola lectura del vídeo" if not gpu
               else f"CPU y GPU a la vez, en {len(lanes)} trozos que se van repartiendo")
        self._log(f"  Duración: {duration // 60} min. Analizando ({how})...")
        self._progress = [0, max(duration * self._s.frame_fps, 1), 0.1]
        cuts = self._build_cut_signal(self._s.analyze_frames)
        blacks = BlackFrameSignal(self._s.cut_fps) if cuts and self._s.detect_blacks else None
        results: List[Optional[_LaneResult]] = [None] * len(lanes)
        pending = iter(range(len(lanes)))
        taken = threading.Lock()
        done_by: Counter = Counter()

        def worker(decoder: Tuple[str, ...], uses_gpu: bool, tmp: Path) -> None:
            """Coge el siguiente trozo libre hasta que no quede ninguno: el que va más rápido
            hace más (no hace falta saber de antemano cuánto corre cada uno)."""
            while True:
                with taken:
                    index = next(pending, None)
                if index is None:
                    return
                lane = replace(lanes[index], decoder=decoder, uses_gpu=uses_gpu)
                results[index] = self._run_lane(video, lane, tmp / f"trozo{index}", cuts, blacks)
                done_by["GPU" if uses_gpu and results[index].by_gpu else "CPU"] += 1
                if uses_gpu and not results[index].by_gpu:
                    return           # la GPU falló: lo que queda, para la CPU

        with tempfile.TemporaryDirectory(prefix=ANALYSIS_PREFIX) as tmp:
            workers = [(cpu, False)] + ([(tuple(gpu), True)] if gpu else [])
            with ThreadPoolExecutor(max_workers=len(workers)) as pool:
                for future in [pool.submit(worker, decoder, uses_gpu, Path(tmp)) for decoder, uses_gpu in workers]:
                    future.result()
        if gpu:
            self._log(f"  Trozos hechos: {done_by['CPU']} con la CPU y {done_by['GPU']} con la GPU.")
        return self._merge([r for r in results if r is not None], lanes, duration, cuts)

    # --- reparto ---------------------------------------------------------------------------------
    def _gpu_decoder(self, video: Path, duration: int) -> List[str]:
        """Opciones para que la GPU ayude, o [] si no puede o no compensa (vídeo corto)."""
        s = self._s
        if not (s.gpu_decode and s.analyze_frames and duration >= s.gpu_min_seconds):
            return []
        gpu = gpu_decoder_args(self._ffmpeg.probe_video_codec(video), s)
        return gpu if gpu and self._ffmpeg.can_decode(gpu, video) else []

    def _run_lane(self, video: Path, lane: Lane, workdir: Path, cuts: Optional[ShotCutSignal],
                  blacks: Optional[BlackFrameSignal] = None) -> _LaneResult:
        workdir.mkdir(parents=True, exist_ok=True)
        try:
            return self._decode_lane(video, lane, workdir, cuts, blacks)
        except FFmpegError as exc:
            if not lane.uses_gpu:
                raise
            # La GPU falló (driver, memoria…): ese trozo, otra vez y entero, con la CPU.
            self._log(f"  Aviso: la GPU no pudo con un trozo ({str(exc).splitlines()[-1][:200]}); "
                      "sigue la CPU.")
            result = self._decode_lane(video, replace(lane, decoder=tuple(cpu_decoder_args(self._s)),
                                                      uses_gpu=False), workdir, cuts, blacks)
            result.by_gpu = False
            return result

    def _merge(self, results: List[_LaneResult], lanes: List[Lane], duration: int,
               cuts: Optional[ShotCutSignal]) -> VideoSignals:
        tracks, short_parts = merge_tracks([r.loudness for r in results], [lane.length for lane in lanes],
                                           self._tracks)
        if short_parts:
            self._log(f"  Aviso: en {short_parts} trozo(s) faltaba audio de alguna pista; va como silencio.")
        analyzers = results[0].analyzers
        for result in results[1:]:
            for mine, later in zip(analyzers, result.analyzers):
                mine.absorb(later)
        length = max(len(tracks[0]), duration)
        tracks = [track + [SILENCE_DB] * (length - len(track)) for track in tracks]
        roles = audio_roles(tracks)
        if roles.game is not None or roles.voice is not None:
            self._log(audio_summary(roles.game, roles.voice))
        if roles.foreign is not None:
            self._log(f"  La pista {roles.foreign + 1} no es tu voz (solo suena en un rato suelto: otro vídeo, música…)"
                      + (f"; los Shorts llevan solo el juego (pista {roles.output + 1})." if roles.output else "."))
        loudness = tracks[roles.game if roles.game is not None else 0]
        sharp_tracks, _ = merge_tracks([r.sharp for r in results], [lane.length for lane in lanes],
                                       self._tracks, fill=0.0)
        sharp = sharp_tracks[roles.game if roles.game is not None else 0]
        sharp = (sharp + [0.0] * length)[:length]
        shot_tracks, _ = merge_tracks([r.shots for r in results], [lane.length for lane in lanes],
                                      self._tracks, fill=0)
        shots = shot_tracks[roles.game if roles.game is not None else 0]
        shots = [int(v) for v in (shots + [0] * length)[:length]]
        events = [event for result in results for event in result.cuts]
        found = [r.blacks for r in results]
        blacks = (merge_runs([run for runs in found for run in runs], 1.5 / self._s.cut_fps, length)
                  if found and all(runs is not None for runs in found) else None)
        signals = {a.name: a.per_second(length) for a in analyzers}
        boss = next((a for a in analyzers if isinstance(a, BossBarAnalyzer)), None)
        fixed = next((a for a in analyzers if isinstance(a, FixedEdgesAnalyzer)), None)
        return VideoSignals(
            duration=length,
            loudness_db=loudness,
            scene=signals.get(SceneChangeAnalyzer.name, []),
            letterbox=signals.get(LetterboxAnalyzer.name, []),
            boss_bar=signals.get(BossBarAnalyzer.name, []),
            boss_row=boss.rows_per_second(length) if boss else [],
            boss_seen_row=boss.seen_rows_per_second(length) if boss else [],
            brightness=signals.get(BrightnessAnalyzer.name, []),
            fixed_edges=signals.get(FixedEdgesAnalyzer.name, []),
            cuts=cuts.per_second(events, length) if cuts else [],
            corner_ui=fixed.corner_ui_per_second(length) if fixed else [],
            hud=fixed.hud_per_second(length) if fixed else [],
            voice_db=tracks[roles.voice] if roles.voice is not None else [],
            voice_track=roles.voice if roles.voice is not None else -1,
            blacks=blacks,
            sharp=sharp,
            shots=shots,
            audio_track=roles.output,
        )

    def _build_frame_analyzers(self) -> List[FrameAnalyzer]:
        if not self._s.analyze_frames:
            return []
        return [SceneChangeAnalyzer(), BrightnessAnalyzer(), LetterboxAnalyzer(), BossBarAnalyzer(),
                FixedEdgesAnalyzer()]

    def _build_cut_signal(self, with_frames: bool) -> Optional[ShotCutSignal]:
        if not (with_frames and self._s.detect_cuts):
            return None
        if not self._ffmpeg.has_filter("scdet"):
            self._log("  Aviso: este ffmpeg no tiene el filtro 'scdet' (ffmpeg 4.4 o más nuevo):"
                      " sin cortes de plano, solo se detectan cinemáticas con bandas negras.")
            return None
        return ShotCutSignal(self._s.cut_fps, self._s.cut_threshold, self._s.cut_merge)

    # --- un trozo ----------------------------------------------------------------------------------
    def _decode_lane(self, video: Path, lane: Lane, workdir: Path, cuts: Optional[ShotCutSignal],
                     blacks: Optional[BlackFrameSignal] = None) -> _LaneResult:
        s = self._s
        analyzers = self._build_frame_analyzers()
        err_log = workdir / "ffmpeg.log"
        pcms = [workdir / f"audio{k}.raw" for k in range(self._tracks)]
        args = [*lane.decoder, *lane.seek_args(), "-i", str(video.resolve())]   # ffmpeg corre en workdir
        frames = f"fps={s.frame_fps},scale={s.frame_width}:{s.frame_height},format=gray"
        if analyzers and cuts:
            args += ["-filter_complex_threads", str(filter_threads(s.filter_threads)),
                     "-filter_complex", split_graph(frames, s.frame_fps, cuts, blacks),
                     "-map", "[frames]", "-f", "rawvideo", "pipe:1"]
        elif analyzers:
            args += ["-map", "0:v:0", "-vf", frames, "-f", "rawvideo", "pipe:1"]
        for k, pcm in enumerate(pcms):        # cada pista aparte (mezcla, juego, micro…)
            args += ["-map", f"0:a:{k}?", "-ac", "1", "-ar", str(s.audio_sample_rate), "-f", "s16le", str(pcm)]

        frame_size = s.frame_width * s.frame_height
        with err_log.open("wb") as err:
            process = self._ffmpeg.popen(args, stderr_file=err, cwd=workdir)
            assert process.stdout is not None
            index = 0
            try:
                while analyzers:
                    buffer = process.stdout.read(frame_size)
                    if len(buffer) < frame_size:
                        break
                    frame = np.frombuffer(buffer, np.uint8).reshape(s.frame_height, s.frame_width)
                    timestamp = lane.start + index / s.frame_fps
                    for analyzer in analyzers:
                        analyzer.feed(frame, timestamp)
                    index += 1
                    self._advance()
            finally:
                process.stdout.close()
                code = process.wait()
        if code != 0:
            raise FFmpegError(f"Fallo al analizar {video.name}: "
                              f"{err_log.read_text(errors='replace').strip()[-800:]}")
        loudness = [loudness_per_second(pcm, s.audio_sample_rate) if pcm.exists() else [] for pcm in pcms]
        sharp = [sharpness_per_second(pcm, s.audio_sample_rate, s.sharp_cutoff_hz) if pcm.exists() else []
                 for pcm in pcms]
        shots = [shots_per_second(pcm, s.audio_sample_rate) if pcm.exists() else [] for pcm in pcms]
        return _LaneResult(analyzers, loudness, cuts.events(workdir, lane.start) if cuts else [],
                           blacks.runs(workdir, lane.start, lane.length) if blacks and analyzers else None,
                           sharp=sharp, shots=shots)

    def _advance(self) -> None:
        """Un fotograma más (de cualquier trozo): «    40 %» cada 10 % del total."""
        with self._progress_lock:
            self._progress[0] += 1
            done, total, next_report = self._progress
            if done / total >= next_report:
                self._log(f"    {round(next_report * 100)} %")   # round: 0.1 * 9 da 89,99…
                self._progress[2] = next_report + 0.1


def cpu_decoder_args(settings: AnalysisSettings) -> List[str]:
    """Opciones del decodificador de la CPU (van antes de `-i`)."""
    args: List[str] = []
    if settings.use_hwaccel:
        args += ["-hwaccel", "auto"]  # si no hay GPU compatible, ffmpeg usa la CPU
    if settings.skip_deblock:
        args += ["-skip_loop_filter", "all"]
    return args


def gpu_decoder_args(codec: str, settings: AnalysisSettings) -> List[str]:
    """Decodificador de la GPU para ese códec, que entrega ya el doble del tamaño de análisis:
    bajar de 1440p a 720p en la GPU y el resto como la CPU da los mismos cortes (PC de Rezi,
    16 dic: 55 de 55; a 640x360 directamente salían 65). [] si no hay."""
    return cuvid_args(codec, f"{settings.frame_width * 2}x{settings.frame_height * 2}")


def filter_threads(wanted: int) -> int:
    """Hilos para los filtros: los pedidos, sin pasar de los núcleos del PC (mínimo 1)."""
    return max(1, min(wanted, os.cpu_count() or 1))


def split_graph(frames: str, frame_fps: int, cuts: ShotCutSignal,
                blacks: Optional[BlackFrameSignal] = None) -> str:
    """Grafo que reparte el vídeo entre los fotogramas de análisis y los cortes de plano (y,
    con `blacks`, los negros: salen de la misma miniatura que los cortes, casi gratis).

    Si los fotogramas de análisis salen de los de los cortes (p. ej. 2 de cada 30), se baja a
    `cuts.fps` UNA vez antes de repartir: medido en el PC de Rezi, ~25 % más rápido y con el
    mismo resultado (mismos fotogramas y mismos cortes)."""
    shared = cuts.fps % frame_fps == 0
    head = (f"[0:v:0]fps={cuts.fps},split=2[frames_in][cuts_in]" if shared
            else "[0:v:0]split=2[frames_in][cuts_in]")
    if blacks is None:
        tail = cuts.filter_branch(already_at_fps=shared)
    else:
        tail = (f"[cuts_in]{cuts.shrink(already_at_fps=shared)},split=2[cuts_small][blacks_small];"
                f"{cuts.detect_branch('[cuts_small]')};{blacks.filter_branch('[blacks_small]')}")
    return f"{head};[frames_in]{frames}[frames];{tail}"


def merge_tracks(parts: Sequence[Sequence[Sequence[float]]], lengths: Sequence[Optional[int]],
                 count: int, fill: float = SILENCE_DB) -> Tuple[List[List[float]], int]:
    """Las pistas de audio de cada trozo, una detrás de otra, y cuántos trozos venían cortos.
    Una pista que falta en un trozo se rellena con silencio: si no, todo lo que viene detrás
    se corre de sitio (NTE 1, 19 dic: el juego salía como voz en un análisis y como juego en
    otro). `lengths`: segundos de cada trozo (None = el último, hasta el final)."""
    tracks: List[List[float]] = [[] for _ in range(count)]
    short = 0
    for lane_parts, length in zip(parts, lengths):
        for k, track in enumerate(tracks):
            part = list(lane_parts[k]) if k < len(lane_parts) else []
            if length is not None:              # cada trozo ocupa justo sus segundos
                short += len(part) < length * MIN_AUDIO_SHARE
                part = (part + [fill] * length)[:length]
            track += part
    return tracks, short


def audio_summary(game: Optional[int], voice: Optional[int]) -> str:
    """La línea del registro sobre las pistas de audio. NTE 1 (19 dic): con voz pero sin pista
    de juego reconocida, el texto se armaba con «None + 1» y el vídeo entero se perdía."""
    parts = ([f"juego en la pista {game + 1}"] if game is not None else []) + \
        ([f"voz en la pista {voice + 1}"] if voice is not None else [])
    return "  Audio: " + ", ".join(parts) + (" (los momentos se miden sin la voz)." if game is not None else ".")

