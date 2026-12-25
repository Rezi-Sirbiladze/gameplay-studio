"""Montador: une varios trozos del vídeo en un vídeo HORIZONTAL (peleas o historia).

Se ejecuta en un proceso aparte, como el motor y el recortador de pines
(`py -m shorts_app.montage_maker vídeo -o salida --nombre X.mp4 --tramo 462-474 ...`), y
habla el mismo «idioma» de progreso (`[1/1] vídeo`, `Clips: …`, `h:mm:ss (N s) -> …`).

Cómo:

- con `--estilo` (lo que usa la app): se montan de verdad por partes (`MontageComposer`), cada
  trozo leído directamente del vídeo original (sin recortarlo antes a un archivo):
  transiciones variadas, zoom de impacto, destellos, rótulos con el
  nombre del jefe, color y título al principio (`domain/montage_style.py` decide qué va dónde).
  Si eso falla, se recortan los trozos y se pegan tal cual para no perder el trabajo.
- sin estilo: cada trozo se codifica aparte (varios a la vez, con GPU si la hay) con un
  fundido a negro corto y se pegan sin recodificar (`ClipJoiner`).

Los trozos van a una carpeta temporal propia dentro de la salida, que se borra al terminar.
Junto al montaje queda un .txt con dónde está cada trozo en el montaje y en el vídeo original.
"""
from __future__ import annotations

import argparse
import contextlib
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import List, Optional, Tuple

from shorts.analysis.black_frames import runs_inside
from shorts.config import AnalysisSettings, RenderSettings
from shorts.disk_space import space_problem
from shorts.ffmpeg import FFmpeg, FFmpegError
from shorts.housekeeping import remove_stale_partials
from shorts.planning import Clip, ClipKind
from shorts.rendering import (ENCODER_CHOICES, ClipJoiner, ClipRenderer, HorizontalLayout, MontageComposer, MontageLook,
                              PieceEffects, PieceSource, Prepare, layout_for)

from shorts.speech import clip_subtitles, saved_words

from .cli_types import piece_range
from .services.report_reader import DEATHS_REPORT_NAME
from .services.report_writer import write_deaths_report
from .services.signals_lookup import audio_track_for, find_black_runs
from .domain import format_hms
from .domain.montage import DEFAULT_HEIGHT, HEIGHTS, ORIGINAL_HEIGHT, SHORT_KINDS, MontageKind, MontagePiece, montage_description
from .domain.montage_style import plan_effects, style_for

PIECE_KIND = "trozo"
DEFAULT_FADE = 0.4
WORK_PREFIX = ".montaje_"          # carpeta temporal: <salida>/.montaje_<nombre>/
STALE_SECONDS = 3600               # una carpeta temporal sin tocar desde hace esto es de un cancelado
Piece = MontagePiece
FONT = Path(__file__).resolve().parent / "ui" / "resources" / "fonts" / "BarlowCondensed-ExtraBold.ttf"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="montaje", description="Une trozos de un vídeo en un montaje horizontal.")
    p.add_argument("video", type=Path)
    p.add_argument("-o", "--salida", type=Path, required=True)
    p.add_argument("--nombre", required=True, help="Nombre del archivo del montaje (.mp4)")
    p.add_argument("--tramo", action="append", required=True, type=piece_range,
                   help="inicio-fin[@golpe][:tipo[:nombre]] en segundos (repetible, en el orden en que van; "
                        "golpe = segundo del golpe; tipo = accion, cine, dialogo o jefe; nombre del "
                        "capítulo para el rótulo y el índice)")
    p.add_argument("--estilo", choices=[k.value for k in MontageKind], default="",
                   help="Montaje con transiciones y efectos de ese tipo (sin él: solo fundidos y pegar)")
    p.add_argument("--titulo", default=None, help="Título grande al principio (por defecto, el del estilo)")
    p.add_argument("--alto", type=int, choices=HEIGHTS, default=DEFAULT_HEIGHT, help="Alto del vídeo (16:9); 0 = el del original")
    p.add_argument("--fundido", type=float, default=DEFAULT_FADE, help="Fundido a negro entre trozos (s)")
    p.add_argument("--codificador", choices=ENCODER_CHOICES, default=RenderSettings().encoder)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    args = build_parser().parse_args(argv)
    if not args.video.is_file():
        print(f"No existe: {args.video}", file=sys.stderr)
        return 1
    name = Path(args.nombre).name
    if not name.lower().endswith(".mp4"):
        name += ".mp4"
    destination = args.salida / name
    work_dir = args.salida / f"{WORK_PREFIX}{Path(name).stem}"

    ffmpeg = FFmpeg()
    try:
        ffmpeg.ensure_available()
        remove_stale_partials(args.salida)
        remove_stale_work_dirs(args.salida)
        print(f"[1/1] {args.video.name}")
        duration = int(ffmpeg.probe_duration(args.video))
        ranges = inside_video(args.tramo, duration)
        if not ranges:
            print("Ningún tramo cae dentro del vídeo.", file=sys.stderr)
            return 1
        print(f"  Clips: {len(ranges)} {PIECE_KIND}")
        problem = space_problem(args.salida, 2 * sum(p.end - p.start for p in ranges))   # trozos + montaje
        if problem:
            print(f"\nERROR: {problem}", file=sys.stderr)
            return 1
        style = MontageKind(args.estilo) if args.estilo else None
        if style in SHORT_KINDS:                 # un Short vertical, no un montaje horizontal
            return _deaths_short(ffmpeg, args, ranges, destination, style.value)
        settings = horizontal_settings(_height(ffmpeg, args), args.codificador, 0.0 if style else args.fundido)
        renderer = ClipRenderer(ffmpeg, layout_for(settings), settings)
        _clean(work_dir)
        starts, used = None, ranges
        if style is not None:      # directamente del original: sin recortar antes cada trozo
            print(f"  Codificador: {renderer.encoder.name}")
            starts = _compose(ffmpeg, renderer, settings, style, args.titulo, args.video, ranges, destination,
                              work_dir)
        if starts is None:
            parts = _render_pieces(renderer, args.video, ranges, work_dir, settings.workers,
                                   audio_track_for(args.video, args.salida))
            if not parts:
                print("\nERROR: no se pudo codificar ningún trozo.", file=sys.stderr)
                return 1
            used = [piece for _, piece in parts]
            print(f"  Uniendo {len(parts)} trozos…")
            reencoded = ClipJoiner(ffmpeg, renderer.encoder, settings.audio_bitrate).join(
                [path for path, _ in parts], destination, work_dir)
            if reencoded:
                print("  (Los trozos no casaban: se ha recodificado el montaje entero.)")
    except FFmpegError as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 1
    except OSError as exc:        # disco lleno, sin permiso en la carpeta…: un aviso, no un traceback
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        _clean(work_dir)

    index_file = destination.with_suffix(".txt")
    with contextlib.suppress(OSError):   # el índice es una ayuda: sin él el montaje vale igual
        index_file.write_text(montage_description(used, starts), encoding="utf-8")
    total = sum(piece.duration for piece in used)
    with contextlib.suppress(FFmpegError, OSError):   # con transiciones y sin negros dura otra cosa
        total = int(ffmpeg.probe_duration(destination))
    print(f"\nTerminado: {destination.name} ({format_hms(total)}, {len(used)} trozos). Índice: {index_file.name}")
    return 0


def _height(ffmpeg: FFmpeg, args: argparse.Namespace) -> int:
    if args.alto != ORIGINAL_HEIGHT:
        return args.alto
    width, height = ffmpeg.probe_size(args.video)
    return min(MAX_HEIGHT, max(2, round(max(height, width * 9 / 16) / 2) * 2))    # 21:9: que no pierda ancho


def _deaths_short(ffmpeg: FFmpeg, args: argparse.Namespace, pieces: List[Piece], destination: Path,
                  kind: str = "fails") -> int:
    """El Short con todas tus muertes y fallos seguidos (Rezi, 19 dic), o con tus bajas (`kind`). En vertical con el fondo
    desenfocado: así se ve el cartel entero («Wasted» va en una esquina y con recorte se
    perdía). Con subtítulos si hay transcripción. Se apunta en `informe_fails.csv` para que
    salga en la lista de Shorts y en Publicar."""
    render = RenderSettings(mode="blur", zoom=1.0, encoder=args.codificador)
    renderer = ClipRenderer(ffmpeg, layout_for(render), render)
    print(f"  Codificador: {renderer.encoder.name}")
    clip = Clip.from_segments(ClipKind.ACTION, [(p.start, p.end) for p in pieces])
    words = saved_words(destination.parent, args.video)
    renderer.render(args.video, clip, destination,
                    clip_subtitles(words, clip.segments, render.width, render.height) if words else "",
                    audio_track=audio_track_for(args.video, destination.parent))
    print(f"  {format_hms(clip.start)} ({clip.duration} s) -> {destination.name}")
    try:
        write_deaths_report(destination.parent, args.video.name, destination.name, clip.segments, kind)
    except OSError as exc:
        print(f"  AVISO: no se pudo apuntar en {DEATHS_REPORT_NAME} ({exc}).")
    print(f"\nTerminado: {destination.name} ({format_hms(clip.duration)}, {len(pieces)} trozos).")
    return 0


def _compose(ffmpeg: FFmpeg, renderer: ClipRenderer, settings: RenderSettings, style: MontageKind,
             title: Optional[str], video: Path, pieces: List[Piece], destination: Path,
             work_dir: Path) -> Optional[List[float]]:
    """Monta con transiciones y efectos, cada trozo leído directamente del vídeo original
    (16 dic: antes se recortaba cada trozo a un archivo y luego se volvía a codificar con los
    efectos; ~1/3 del tiempo del resumen). Devuelve dónde empieza cada trozo, o None si no se
    pudo (entonces se recortan y se pegan tal cual)."""
    look_style = style_for(style)
    effects = [PieceEffects(punch=fx.punch, flash=fx.flash, title=fx.title, title_delay=fx.title_delay)
               for fx in plan_effects(pieces, style, with_intro=bool(look_style.title if title is None else title))]
    look = MontageLook(transitions=look_style.transitions, transition=look_style.transition, grade=look_style.grade,
                       intro_title=look_style.title if title is None else title)
    blacks = find_black_runs(video, destination.parent)
    pad = 1.0 / BLACK_FPS
    sources = [PieceSource(video, piece.start, piece.end - piece.start,
                           None if blacks is None else tuple(runs_inside(blacks, piece.start, piece.end - piece.start, pad)),
                           keep=piece.peak - piece.start + 0.5 if piece.start <= piece.peak < piece.end else None)
               for piece in pieces]
    prepare = Prepare(HorizontalLayout(settings).chain(), audio_track=audio_track_for(video, destination.parent))
    print(f"  Montando {len(pieces)} trozos: transiciones, rótulos y color…")
    composer = MontageComposer(ffmpeg, renderer.encoder, workers=settings.workers, say=_say, prepare=prepare,
                               gpu_slots=settings.gpu_decode_slots, transition_workers=settings.transition_workers)
    try:
        total, with_text, starts = composer.compose(sources, effects, look, destination, work_dir,
                                                    settings.width, settings.height, FONT)
    except (FFmpegError, OSError, ValueError) as exc:
        print(f"  AVISO: no se pudo montar con efectos ({str(exc).splitlines()[-1][:300]}); se pegan tal cual.")
        return None
    if not with_text:
        print("  (Este ffmpeg no sabe escribir textos: el montaje va sin rótulos.)")
    print(f"  Montado: {format_hms(int(total))} con transiciones.")
    return starts


MAX_HEIGHT = 2160              # h264 por GPU no admite más de 4096 de ancho
BLACK_FPS = AnalysisSettings().cut_fps   # a cuántos fotogramas/s mide los negros el análisis


def _say(line: str) -> None:
    """Una línea de progreso para la app («Paso: Efectos (3/25)»), al momento."""
    print(f"  {line}", flush=True)


def horizontal_settings(height: int, encoder: str, fade: float) -> RenderSettings:
    """16:9 al alto pedido, con fundido a negro en cada trozo."""
    width = int(round(height * 16 / 9 / 2)) * 2
    return RenderSettings(mode="horizontal", width=width, height=height, encoder=encoder,
                          video_fade=max(0.0, fade))


def inside_video(pieces: List[Piece], duration: int) -> List[Piece]:
    """Los tramos recortados a la duración real; los que quedan fuera (o en nada) se quitan."""
    result = []
    for piece in pieces:
        start, end = max(0, piece.start), min(piece.end, duration)
        if end - start >= 1:
            result.append(replace(piece, start=start, end=end))
    return result


def _render_pieces(renderer: ClipRenderer, video: Path, ranges: List[Piece], work_dir: Path,
                   workers: int, audio_track: int = 0) -> List[Tuple[Path, Piece]]:
    """Codifica cada trozo (varios a la vez). Uno que falla se avisa y el montaje sigue sin él."""
    lock = threading.Lock()
    print(f"  Codificador: {renderer.encoder.name}")

    def render(item: Tuple[int, Piece]) -> Optional[Tuple[Path, Piece]]:
        number, piece = item
        start, end = piece.start, piece.end
        output = work_dir / f"{number:03d}.mp4"
        try:
            renderer.render(video, Clip(ClipKind.ACTION, start, end), output, audio_track=audio_track)
        except (FFmpegError, OSError) as exc:
            with lock:
                print(f"  ERROR en {PIECE_KIND} {number}: {exc}")
            return None
        with lock:
            print(f"  {format_hms(start)} ({end - start} s) -> {PIECE_KIND} {number}")
        return output, piece

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(ranges)))) as pool:
        done = list(pool.map(render, enumerate(ranges, start=1)))
    return [item for item in done if item is not None]   # en el orden pedido


def remove_stale_work_dirs(output_dir: Path, older_than: float = STALE_SECONDS) -> List[Path]:
    """Carpetas temporales de montajes cancelados (la app mata el proceso y no llega a
    borrarlas). Solo las nuestras (`.montaje_*`) y solo si llevan un rato sin tocarse."""
    removed = []
    try:
        candidates = [d for d in output_dir.glob(f"{WORK_PREFIX}*") if d.is_dir()]
    except OSError:
        return removed
    now = time.time()
    for directory in candidates:
        with contextlib.suppress(OSError):
            if now - directory.stat().st_mtime > older_than:
                _clean(directory)
                removed.append(directory)
    return removed


def _clean(work_dir: Path) -> None:
    """Solo la carpeta temporal propia del montaje."""
    if work_dir.name.startswith(WORK_PREFIX):
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
