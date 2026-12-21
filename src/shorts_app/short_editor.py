"""Editor de Shorts: vuelve a cortar un Short ya hecho con otro inicio y fin.

Se ejecuta en un proceso aparte, como el motor (`py -m shorts_app.short_editor vídeo --short
SHORT_1_jefe01_….mp4 --tramo 2462-2480 --tramo 2485-2497 -m blur -z 1`), con el mismo
«idioma» de progreso. Pasos:

1. Guarda una copia del Short tal y como era en `<salida>/.ediciones/` con sus tramos (solo
   la primera vez: siempre se puede volver al original del motor, ver `ShortBackups`).
2. Lo corta otra vez con el `ClipRenderer` del motor, al mismo archivo (atómico).
3. Cambia su fila en los informes CSV (inicio, fin, duración, tramos).

Así Publicar, la lista de Shorts y el montaje ven el Short nuevo sin hacer nada más.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from shorts.config import RenderSettings
from shorts.ffmpeg import FFmpeg, FFmpegError
from shorts.planning import Clip, ClipKind
from shorts.rendering import ENCODER_CHOICES, ClipRenderer, layout_for
from shorts.speech import clip_subtitles, saved_words

from .cli_types import piece_range
from .domain import format_hms
from .domain.chapters import parse_timestamp
from .domain.short_edit import ShortEdit, check
from .services.report_reader import read_all_clips
from .services.report_writer import update_clip_times
from .services.short_backups import ShortBackups
from .services.signals_lookup import audio_track_for


def build_parser() -> argparse.ArgumentParser:
    d = RenderSettings()
    p = argparse.ArgumentParser(prog="editar", description="Vuelve a cortar un Short con otro inicio y fin.")
    p.add_argument("video", type=Path, help="El vídeo original")
    p.add_argument("--short", type=Path, required=True, help="El Short que se sustituye")
    p.add_argument("--tramo", action="append", required=True, type=piece_range,
                   help="inicio-fin en segundos (repetible si el Short se salta trozos)")
    p.add_argument("-m", "--modo", choices=["blur", "crop"], default=d.mode)
    p.add_argument("-z", "--zoom", type=float, default=d.zoom)
    p.add_argument("--codificador", choices=ENCODER_CHOICES, default=d.encoder)
    p.add_argument("--subtitulos", action="store_true",
                   help="Poner lo que dices (si el motor ya lo pasó a texto en esa salida)")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    args = build_parser().parse_args(argv)
    if not args.video.is_file():
        print(f"No existe el vídeo original: {args.video}", file=sys.stderr)
        return 1
    if not args.short.is_file():
        print(f"No existe el Short: {args.short}", file=sys.stderr)
        return 1
    segments: List[Tuple[int, int]] = sorted((p.start, p.end) for p in args.tramo)
    edit = ShortEdit(segments[0][0], segments[-1][1], tuple(segments))

    ffmpeg = FFmpeg()
    try:
        ffmpeg.ensure_available()
        print(f"[1/1] {args.video.name}")
        problem = check(edit, int(ffmpeg.probe_duration(args.video)))
        if problem:
            print(f"\nERROR: {problem}", file=sys.stderr)
            return 1
        backup = ShortBackups().keep_original(args.short, current_segments(args.short))
        if backup:
            print(f"  Copia del Short original en {backup.relative_to(args.short.parent)}")
        print("  Clips: 1 editado")
        settings = RenderSettings(mode=args.modo, zoom=args.zoom, encoder=args.codificador)
        renderer = ClipRenderer(ffmpeg, layout_for(settings), settings)
        print(f"  Codificador: {renderer.encoder.name}")
        clip = Clip.from_segments(ClipKind.ACTION, edit.segments)
        words = saved_words(args.short.parent, args.video) if args.subtitulos else []
        renderer.render(args.video, clip, args.short,
                        clip_subtitles(words, clip.segments, settings.width, settings.height) if words else "",
                        audio_track=audio_track_for(args.video, args.short.parent))
    except FFmpegError as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 1
    except OSError as exc:   # p. ej. el Short abierto en un reproductor: no se puede sustituir
        print(f"\nERROR: no se pudo guardar {args.short.name} ({exc}). Ciérralo si está abierto "
              "y vuelve a intentarlo.", file=sys.stderr)
        return 1
    print(f"  {format_hms(edit.start)} ({edit.duration} s) -> {args.short.name}")
    try:
        changed = update_clip_times(args.short.parent, args.short.name, edit.segments)
    except OSError as exc:   # el CSV abierto en Excel: el Short sí está hecho
        print(f"  AVISO: no se pudo apuntar el cambio en el informe ({exc}); ciérralo y vuelve a guardar.")
        changed = []
    if not changed:
        print("  (Este Short no estaba en ningún informe: solo se ha cambiado el vídeo.)")
    print(f"\nTerminado: {args.short.name} ({edit.duration} s).")
    return 0


def current_segments(short: Path) -> List[Tuple[int, int]]:
    """De qué tramos del vídeo sale ahora el Short, según su informe (para poder volver a ellos)."""
    clip = next((c for c in read_all_clips(short.parent) if c.file.name == short.name), None)
    if clip is None:
        return []
    if clip.parts:
        return list(clip.parts)
    start, end = parse_timestamp(clip.start), parse_timestamp(clip.end)
    return [(start, end)] if start is not None and end is not None and end > start else []


if __name__ == "__main__":
    sys.exit(main())
