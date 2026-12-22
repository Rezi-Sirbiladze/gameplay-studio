"""Recortador de pines: un clip vertical alrededor de cada momento marcado a mano.

Se ejecuta en un proceso aparte, igual que el motor (`py -m shorts_app.pin_cutter ...`), y
habla el mismo "idioma" de progreso (`[1/1] vídeo`, `Clips: …`, `h:mm:ss (N s) -> archivo`)
para que la app lo muestre igual. No toca la detección: usa el corte y el formato vertical
del motor (`ClipRenderer`, `DeadTime`) y, si existe, su análisis guardado para buscar el
momento fuerte cerca de cada pin y ajustar a cortes de plano (ver `domain/pin_planning.py`).
"""
from __future__ import annotations

import argparse
import csv
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional, Tuple

from shorts.analysis import VideoSignals
from shorts.config import DetectionSettings, RenderSettings
from shorts.disk_space import space_problem
from shorts.housekeeping import remove_stale_partials
from shorts.ffmpeg import FFmpeg, FFmpegError
from shorts.planning import Clip, ClipKind
from shorts.planning.action import avoid_cutting_words
from shorts.planning.dead_time import DeadTime
from shorts.speech import clip_subtitles, saved_words
from shorts.rendering import ENCODER_CHOICES, ClipRenderer, layout_for
from shorts.report import CsvReport
from shorts.sources import clip_name

from .domain import SEARCH_SECONDS, PinOptions, PinSignals, PlannedPin, format_hms, merge_segments, pins_outside, plan_pins
from .services.atomic_file import replace_file
from .services.cut_registry import CutRegistry, clip_signature
from .services.report_reader import PINS_REPORT_NAME
from .services.signals_lookup import audio_track_for, find_signals

PIN_KIND = "pin"

PHRASE_SNAP = 5      # s que se puede alargar un pin para no cortar una frase (como los Shorts)


def build_parser() -> argparse.ArgumentParser:
    d_pin, d_render = PinOptions(), RenderSettings()
    p = argparse.ArgumentParser(prog="pines", description="Recorta un Short alrededor de cada pin.")
    p.add_argument("video", type=Path)
    p.add_argument("-o", "--salida", type=Path, required=True)
    p.add_argument("--pin", type=float, action="append", required=True, help="Segundo del vídeo (repetible)")
    p.add_argument("--antes", type=int, default=d_pin.before)
    p.add_argument("--despues", type=int, default=d_pin.after)
    p.add_argument("--sin-ajustar", action="store_true", help="No ajustar a los cortes de plano")
    p.add_argument("--sin-buscar", action="store_true",
                   help=f"No buscar el momento fuerte a ±{SEARCH_SECONDS} s del pin (ventana fija)")
    p.add_argument("-m", "--modo", choices=["blur", "crop"], default=d_render.mode)
    p.add_argument("-z", "--zoom", type=float, default=d_render.zoom)
    p.add_argument("--prefijo", default="SHORT")
    p.add_argument("--rehacer", action="store_true", help="Recortar también los clips que ya estaban hechos")
    p.add_argument("--subtitulos", action="store_true",
                   help="Poner lo que dices (si el motor ya lo pasó a texto en esa salida)")
    p.add_argument("--codificador", choices=ENCODER_CHOICES, default=d_render.encoder,
                   help="auto = GPU si la hay (NVENC, Quick Sync, AMF); si no, libx264")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    args = build_parser().parse_args(argv)
    if not args.video.is_file():
        print(f"No existe: {args.video}", file=sys.stderr)
        return 1
    if not (0 <= args.antes <= 120 and 0 <= args.despues <= 120):
        print("--antes y --despues deben estar entre 0 y 120 s.", file=sys.stderr)
        return 1

    ffmpeg = FFmpeg()
    try:
        ffmpeg.ensure_available()
        remove_stale_partials(args.salida)          # clips a medias de un recorte cancelado
        print(f"[1/1] {args.video.name}")
        duration = int(ffmpeg.probe_duration(args.video))
        segments = _plan(args, duration)
        print(f"  Clips: {len(segments)} {PIN_KIND}")
        problem = space_problem(args.salida, sum(end - start for start, end in segments))
        if problem:
            print(f"\nERROR: {problem}", file=sys.stderr)
            return 1
        render = RenderSettings(mode=args.modo, zoom=args.zoom, encoder=args.codificador)
        renderer = ClipRenderer(ffmpeg, layout_for(render), render)
        rows = _render_all(renderer, args, segments, render.workers) if segments else []
    except FFmpegError as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 1
    except OSError as exc:        # disco lleno, sin permiso en la carpeta…: un aviso, no un traceback
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1

    try:
        _write_report(args.salida / PINS_REPORT_NAME, rows)
    except OSError as exc:   # p. ej. el CSV abierto en Excel: los clips sí están hechos
        print(f"\nERROR: no se pudo escribir el informe {PINS_REPORT_NAME} ({exc}). "
              "Ciérralo si está abierto y vuelve a recortar (lo hecho no se repite).", file=sys.stderr)
        return 1
    if segments and not rows:      # como el motor: si no sale ninguno, que la app lo diga
        print("\nERROR: no se pudo recortar ningún pin (mira los «ERROR en …» de arriba).", file=sys.stderr)
        return 1
    print(f"\nTerminado: {len(rows)} Shorts. Informe: {args.salida / PINS_REPORT_NAME}")
    return 0


def _render_all(renderer: ClipRenderer, args: argparse.Namespace,
                segments: List[Tuple[int, int]], workers: int) -> List[tuple]:
    """Codifica varios clips a la vez, como el motor. Cada línea `h:mm:ss (N s) -> archivo` se
    imprime al TERMINAR su clip; uno que falla (`ERROR en …`) no para los demás.

    Los clips que ya estaban recortados igual (ver `CutRegistry`) no se vuelven a codificar.
    """
    registry = CutRegistry(args.salida)
    jobs = []
    for number, (start, end) in enumerate(segments, start=1):
        output = args.salida / clip_name(args.prefijo, args.video, PIN_KIND, number, start)
        signature = clip_signature(args.video, start, end, args.modo, args.zoom)
        jobs.append((Clip(ClipKind.ACTION, start, end), output, signature))   # el tipo solo lo usa el renderizador
    if not args.rehacer:
        _reuse_previous_cuts(registry, jobs)
    pending = [job for job in jobs if args.rehacer or not registry.is_done(job[1].name, job[2])]
    lock = threading.Lock()
    track = audio_track_for(args.video, args.salida)

    words = saved_words(args.salida, args.video) if getattr(args, "subtitulos", False) else []

    def report(clip: Clip, output: Path, note: str = "") -> None:
        with lock:
            print(f"  {format_hms(clip.start)} ({clip.duration} s) -> {output.name}{note}")

    def render(job: Tuple[Clip, Path, dict]) -> None:
        clip, output, signature = job
        try:
            subtitles = (clip_subtitles(words, clip.segments, RenderSettings().width, RenderSettings().height)
                         if words else "")
            renderer.render(args.video, clip, output, subtitles, audio_track=track)   # atómico: ver ClipRenderer
        except (FFmpegError, OSError) as exc:
            with lock:
                print(f"  ERROR en {output.name}: {exc}")
            return
        registry.mark_done(output.name, signature)
        report(clip, output)

    for clip, output, _ in (job for job in jobs if job not in pending):
        report(clip, output, " (ya estaba recortado)")
    if pending:
        print(f"  Codificador: {renderer.encoder.name}")
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(pending)))) as pool:
            list(pool.map(render, pending))
    return [(args.video.name, out.name, PIN_KIND, format_hms(c.start), format_hms(c.end), c.duration)
            for c, out, signature in jobs if registry.is_done(out.name, signature)]


def _reuse_previous_cuts(registry: CutRegistry, jobs: List[Tuple[Clip, Path, dict]]) -> None:
    """Los clips ya recortados que solo cambian de número toman su nombre nuevo."""
    moves = {}
    for _, output, signature in jobs:
        previous = registry.name_for(signature)
        if previous is not None:
            moves[previous] = output.name
    registry.rename(moves)


def _plan(args: argparse.Namespace, duration: int) -> List[Tuple[int, int]]:
    """Coloca cada pin (buscando el momento y ajustando a cortes si hay análisis) y explica qué hizo."""
    found = find_signals(args.video, args.salida) if not (args.sin_ajustar and args.sin_buscar) else None
    if found:
        print(f"  Análisis guardado: {found[1].name}")
    elif not (args.sin_ajustar and args.sin_buscar):
        print("  Sin análisis guardado de este vídeo: ventana fija alrededor de cada pin.")
    raw = found[0] if found else None
    signals = PinSignals.build(
        loudness_db=raw.loudness_db if raw and not args.sin_buscar else (),
        scene=raw.scene if raw and not args.sin_buscar else (),
        cuts=raw.cuts if raw and not args.sin_ajustar else (),
    )
    for pin in pins_outside(args.pin, duration):
        print(f"  Pin {format_hms(int(pin))} fuera del vídeo (dura {format_hms(duration)}): se ignora")
    planned = plan_pins(args.pin, args.antes, args.despues, duration, signals,
                        search=0 if args.sin_buscar else SEARCH_SECONDS, snap=not args.sin_ajustar)
    for p in planned:
        moved = f" -> momento fuerte en {format_hms(p.moment)}" if p.moment != int(p.pin) else ""
        print(f"  Pin {format_hms(int(p.pin))}{moved}: {format_hms(p.segment[0])}-{format_hms(p.segment[1])}")
    segments = merge_segments(planned)
    if raw is not None:
        segments = _trim_dead_edges(segments, planned, raw)
    return _keep_phrases(segments, args, duration)


def _keep_phrases(segments: List[Tuple[int, int]], args: argparse.Namespace, duration: int) -> List[Tuple[int, int]]:
    """Con tu voz pasada a texto (vídeo comentado), sin empezar ni acabar a media frase: como los
    Shorts del motor (`avoid_cutting_words`). Sin solaparse con el clip de al lado."""
    words = [(w.start, w.end) for w in saved_words(args.salida, args.video)]
    if not words:
        return segments
    result: List[Tuple[int, int]] = []
    for index, (start, end) in enumerate(segments):
        clip = avoid_cutting_words(Clip(ClipKind.ACTION, start, end), words, PHRASE_SNAP, duration)
        low = result[-1][1] if result else 0
        high = segments[index + 1][0] if index + 1 < len(segments) else duration
        moved = (max(clip.start, low), min(clip.end, high))
        if moved != (start, end):
            print(f"  Sin cortar frases: {format_hms(start)}-{format_hms(end)} -> "
                  f"{format_hms(moved[0])}-{format_hms(moved[1])}")
        result.append(moved)
    return result


def _trim_dead_edges(segments: List[Tuple[int, int]], planned: List[PlannedPin],
                     signals: VideoSignals) -> List[Tuple[int, int]]:
    """Sin menús ni negro en los bordes (regla del motor), pero sin perder ningún momento."""
    dead_time = DeadTime(DetectionSettings())
    dead = dead_time.seconds(signals)
    result = []
    for start, end in segments:
        keep = [p.moment for p in planned if start <= p.moment < end] + \
               [int(p.pin) for p in planned if start <= p.pin < end]
        clip = dead_time.trim_edges(Clip(ClipKind.ACTION, start, end), dead)
        if (clip.start, clip.end) != (start, end) and clip.duration >= 5 and \
                all(clip.start <= k < clip.end for k in keep):
            print(f"  Sin menú ni negro en los bordes: {format_hms(start)}-{format_hms(end)} "
                  f"-> {format_hms(clip.start)}-{format_hms(clip.end)}")
            start, end = clip.start, clip.end
        result.append((start, end))
    return result


def _write_report(path: Path, rows: List[tuple]) -> None:
    """Mismas columnas que el informe del motor, para leerlo con el mismo lector."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")      # la app lo lee: nunca a medio escribir
    with temporary.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(CsvReport.HEADERS)
        for video, name, kind, start, end, length in rows:
            writer.writerow([video, name, kind, start, end, length, "", ""])
    replace_file(temporary, path)


if __name__ == "__main__":
    sys.exit(main())
