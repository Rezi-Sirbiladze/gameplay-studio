"""Orquesta el proceso para cada vídeo: analizar → planificar → renderizar → informe."""
from __future__ import annotations

import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .analysis import VideoAnalyzer, VideoSignals, kill_reader
from .analysis.kill_reader import KillReader
from .cache import AnalysisCache
from .config import Settings
from .disk_space import space_problem
from .ffmpeg import FFmpeg
from .housekeeping import remove_stale_analysis_dirs, remove_stale_partials
from .planning import Clip, ClipKind, ClipPlanner
from .planning.dead_time import DeadTime
from .planning.fights import playing_seconds
from .planning.kills import Kill, Notices
from .planning.spectating import played_notices, spectating
from .rendering import ClipRenderer, layout_for
from .report import ClipRecord, CsvReport
from .sources import clip_name
from .speech import Word, clip_subtitles, exclamation_seconds, save_words, stored_words, transcript_path
from .speech import transcriber

Logger = Callable[[str], None]


class ShortsPipeline:
    def __init__(self, settings: Settings, ffmpeg: Optional[FFmpeg] = None, log: Logger = print) -> None:
        self._settings = settings
        self._ffmpeg = ffmpeg or FFmpeg()
        self._log = log
        self._analyzer = VideoAnalyzer(self._ffmpeg, settings.analysis, log)
        self._cache = AnalysisCache(settings.output_dir / ".cache", settings.analysis)
        self._planner = ClipPlanner(settings.detection, settings.scoring, settings.kinds, settings.selection)
        render = settings.render
        scenes = layout_for(replace(render, mode=render.scene_mode)) if render.scene_mode else None
        self._renderer = ClipRenderer(self._ffmpeg, layout_for(render), render, scene_layout=scenes)
        self._log_lock = threading.Lock()
        self._words: List[Word] = []
        self._audio_track = 0
        self.failed: List[Path] = []      # vídeos que dieron error en el último `run`

    def run(self, videos: List[Path]) -> List[ClipRecord]:
        self._ffmpeg.ensure_available()
        self._clean_leftovers()
        records: List[ClipRecord] = []
        self.failed = []
        for number, video in enumerate(videos, start=1):
            self._log(f"\n[{number}/{len(videos)}] {video.name}")
            try:
                records.extend(self._process(video))
            except Exception as exc:  # un vídeo roto no debe parar la carpeta entera
                self._log(f"  ERROR: {exc}")
                self.failed.append(video)
        report = self._settings.output_dir / "informe_shorts.csv"
        if records or not self.failed or not report.exists():   # si todo falló, el informe de antes se queda
            CsvReport(report).write(records)
        return records

    def _clean_leftovers(self) -> None:
        """Restos propios de trabajos cancelados (ver `housekeeping`)."""
        removed = remove_stale_analysis_dirs() + remove_stale_partials(self._settings.output_dir)
        if removed:
            self._log(f"Limpieza: {len(removed)} restos de trabajos cancelados borrados.")

    def _process(self, video: Path) -> List[ClipRecord]:
        started = time.monotonic()
        signals = self._signals_for(video)
        self._audio_track = signals.audio_track
        words = self._words_for(video, signals)
        s = self._settings.scoring
        exclaimed = exclamation_seconds(words, s.reaction_words, signals.duration,
                                        s.exclamation_max_words, s.exclamation_pause)
        if any(exclaimed):
            self._log(f"  Tus exclamaciones: {sum(exclaimed)} («{'», «'.join(s.reaction_words[:3])}»…).")
        kills = [k.second for k in self._kills_for(video, signals)]
        clips = sorted(self._planner.plan(signals, exclaimed, kills, [(w.start, w.end) for w in words]),
                       key=lambda c: c.start)
        self._words = words if self._settings.speech.subtitles else []
        if not clips:
            self._log("  No se encontró nada que recortar.")
            return []

        summary = ", ".join(f"{n} {kind.value}" for kind, n in Counter(c.kind for c in clips).items())
        self._log(f"  Clips: {summary}")

        jobs, numbers = [], Counter()
        for clip in clips:
            numbers[clip.kind] += 1
            name = clip_name(self._settings.prefix, video, clip.kind.value, numbers[clip.kind], clip.start)
            jobs.append((clip, self._settings.output_dir / name))

        if self._settings.dry_run:
            for clip, output in jobs:
                self._log_clip(clip, output)
            done = [True] * len(jobs)
        else:
            problem = space_problem(self._settings.output_dir, sum(clip.duration for clip in clips))
            if problem:
                raise RuntimeError(problem)
            self._log(f"  Codificador: {self._renderer.encoder.name}")
            workers = max(1, min(self._settings.render.workers, len(jobs)))
            # Los más largos primero: así al final no queda uno largo solo mientras los demás
            # hilos esperan (16 dic, «más rápido»). El orden de los resultados no cambia.
            longest_first = sorted(range(len(jobs)), key=lambda i: -jobs[i][0].duration)
            done = [False] * len(jobs)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {i: pool.submit(self._render, video, jobs[i]) for i in longest_first}
                for i, future in futures.items():
                    done[i] = future.result()

        self._log(f"  Listo en {_hms(int(time.monotonic() - started))}")
        return [ClipRecord(video, output, clip) for (clip, output), ok in zip(jobs, done) if ok]

    def _render(self, video: Path, job: Tuple[Clip, Path]) -> bool:
        """Un clip (se llama desde varios hilos). Un clip que falla no para los demás."""
        clip, output = job
        render = self._settings.render
        subtitles = clip_subtitles(self._words, clip.segments, render.width, render.height) if self._words else ""
        try:
            self._renderer.render(video, clip, output, subtitles, audio_track=self._audio_track)
        except Exception as exc:
            with self._log_lock:
                self._log(f"  ERROR en {output.name}: {exc}")
            return False
        self._log_clip(clip, output)
        return True

    def _log_clip(self, clip: Clip, output: Path) -> None:
        # Formato fijo: la app de escritorio cuenta el progreso con estas líneas.
        with self._log_lock:
            self._log(f"  {_hms(clip.start)} ({clip.duration} s) -> {output.name}")

    def _signals_for(self, video: Path) -> VideoSignals:
        cached = self._cache.load(video)
        if cached is not None:
            self._log("  Usando el análisis guardado (caché).")
            return cached
        signals = self._analyzer.analyze(video)
        try:
            self._cache.save(video, signals)
        except OSError as exc:   # disco lleno, permisos…: el análisis vale igual, solo no se guarda
            self._log(f"  AVISO: no se pudo guardar el análisis ({exc}); la próxima vez se repetirá.")
        return signals


    # --- tus bajas (juegos que las anuncian) ----------------------------------------------------------
    def _kills_for(self, video: Path, signals: VideoSignals) -> List[Kill]:
        """Tus bajas leídas en pantalla ([] si el vídeo no tiene HUD, no se piden Shorts de acción,
        el juego no las anuncia o falta el lector). Se buscan una vez por vídeo."""
        d, output = self._settings.detection, self._settings.output_dir
        shown = sum(1 for v in signals.hud if v > d.fight_hud)
        if ClipKind.ACTION.value not in self._settings.kinds or not signals.hud \
                or shown < d.video_hud_share * len(signals.hud):
            return []
        found = kill_reader.saved_notices(output, video)
        if found is None or not found.complete:      # incompleto: leído antes de buscar ayudas y caídas
            if not kill_reader.available() or not kill_reader.has_gunfire(signals.shots, self._settings.kills):
                return list(played_notices(found or Notices(), spectating(signals, d)).kills)
            self._log("  Buscando tus bajas en pantalla...")
            started = time.monotonic()
            playing = playing_seconds(DeadTime(d).seconds(signals), signals.hud, d, signals.duration)
            reader = KillReader(self._ffmpeg, self._settings.kills, log=self._log)
            partial = kill_reader.PartialReadings(output, video, self._settings.kills)
            found = reader.read(video, playing, signals.loudness_db, signals.hud, signals.shots, partial)
            found = played_notices(found, spectating(signals, d))
            self._log(f"  Tus bajas: {len(found.kills)} en {_hms(int(time.monotonic() - started))}.")
            try:
                kill_reader.save_notices(output, video, found)
            except OSError:
                pass
            else:
                partial.discard()      # ya está entero en el otro archivo
            return list(found.kills)
        found = played_notices(found, spectating(signals, d))      # leídas antes de saber quién jugaba
        if found.kills:
            self._log(f"  Tus bajas: {len(found.kills)} (ya leídas).")
        return list(found.kills)

    # --- la voz (vídeo comentado) --------------------------------------------------------------------
    def _words_for(self, video: Path, signals: VideoSignals) -> List[Word]:
        """Lo que dices en el vídeo, para los subtítulos y tus exclamaciones ([] si no se usa, no
        hay pista de voz o no está faster-whisper). Se guarda junto a la caché del análisis:
        solo se hace una vez."""
        speech = self._settings.speech
        if not (speech.subtitles or self._settings.scoring.reaction_words):
            return []
        if signals.voice_track < 0:
            if speech.subtitles:
                self._log("  Subtítulos: no hay una pista aparte con tu voz; se hacen sin subtítulos.")
            return []
        stat = video.stat()
        meta = {"video": video.name, "size": stat.st_size, "track": signals.voice_track,
                "model": speech.model, "language": speech.language}
        path = transcript_path(self._settings.output_dir, video)
        saved = stored_words(path, meta)
        if saved is not None:       # también vacía: no dijiste nada y no hay que repetirlo
            self._log(f"  Tu voz: usando la transcripción guardada ({len(saved)} palabras).")
            return saved
        if not transcriber.available():
            self._log("  Tu voz: falta faster-whisper (py -m pip install -r requirements-app.txt).")
            return []
        self._log(f"  Pasando tu voz a texto (pista {signals.voice_track + 1})...")
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="shorts_voz_") as tmp:
                wav = Path(tmp) / "voz.wav"
                self._ffmpeg.extract_audio(video, signals.voice_track, wav)
                words = transcriber.WhisperTranscriber(speech, self._log).transcribe(wav)
        except Exception as exc:     # sin subtítulos, pero los Shorts salen igual
            self._log(f"  AVISO: no se pudo pasar la voz a texto ({str(exc)[:200]}); Shorts sin subtítulos.")
            return []
        self._log(f"  Voz pasada a texto: {len(words)} palabras en {_hms(int(time.monotonic() - started))}.")
        try:
            save_words(path, words, meta)
        except OSError:
            pass
        return words


def _hms(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}"
