"""Interfaz de línea de comandos: traduce argumentos a Settings y lanza el pipeline."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from .config import (CLIP_KINDS, AnalysisSettings, DetectionSettings, RenderSettings, SpeechSettings,
                     ScoringSettings, SelectionSettings, Settings)
from .ffmpeg import FFmpegError
from .pipeline import ShortsPipeline
from .rendering import ENCODER_CHOICES
from .sources import find_videos


def build_parser() -> argparse.ArgumentParser:
    d_score, d_det, d_render = ScoringSettings(), DetectionSettings(), RenderSettings()
    d_sel = SelectionSettings()
    p = argparse.ArgumentParser(
        prog="shorts",
        description="Genera Shorts verticales: combates contra jefes, cinemáticas y momentos de acción.",
    )
    p.add_argument("entrada", type=Path, help="Archivo de vídeo o carpeta con vídeos")
    p.add_argument("-o", "--salida", type=Path, default=Path("shorts_salida"),
                   help="Carpeta donde se guardan los Shorts (por defecto: shorts_salida)")
    p.add_argument("-t", "--tipos", default=",".join(CLIP_KINDS),
                   help="Qué sacar, separado por comas: jefe,cine,dialogo,accion (por defecto: todos)")
    p.add_argument("-d", "--duracion", type=int, default=d_score.clip_duration,
                   help=f"Segundos de los Shorts de jefe y acción (por defecto: {d_score.clip_duration})")
    p.add_argument("-n", "--acciones", type=int, default=d_score.action_clips,
                   help=f"Shorts de acción extra por vídeo (por defecto: {d_score.action_clips})")
    p.add_argument("--mejores", type=int, default=d_sel.max_shorts,
                   help="Máximo de Shorts por vídeo, solo los mejores: los jefes siempre, luego las "
                        "mejores cinemáticas y diálogos y, si queda hueco, acción (0 = todos; por defecto: "
                        f"{d_sel.max_shorts})")
    p.add_argument("--max-cinematicas", type=int, default=d_sel.max_cinematics,
                   help=f"Con --mejores: tope de cinemáticas por vídeo (por defecto: {d_sel.max_cinematics})")
    p.add_argument("--max-dialogos", type=int, default=d_sel.max_dialogues,
                   help=f"Con --mejores: tope de diálogos por vídeo (por defecto: {d_sel.max_dialogues})")
    p.add_argument("--max-cine", type=int, default=d_det.cinematic_max_duration,
                   help=f"Duración máxima de una cinemática (por defecto: {d_det.cinematic_max_duration} s)")
    p.add_argument("-m", "--modo", choices=["blur", "crop"], default=d_render.mode,
                   help="blur = vídeo entero con fondo desenfocado; crop = recorte central a pantalla completa")
    p.add_argument("--palabras-reaccion", default=None,
                   help="Vídeo comentado: tus exclamaciones separadas por comas (\"\" = ninguna); "
                        "un tramo donde las dices suelta puntúa más")
    p.add_argument("--subtitulos", action="store_true",
                   help="Vídeo comentado: pone lo que dices (pista aparte del micro) como subtítulos")
    p.add_argument("--modo-escenas", choices=["blur", "crop"], default=None,
                   help="Formato de las cinemáticas y conversaciones (por defecto: el de --modo)")
    p.add_argument("-z", "--zoom", type=float, default=d_render.zoom,
                   help="Solo modo blur: 1.0 = vídeo entero; 1.3-1.6 = acción más grande (recorta laterales)")
    p.add_argument("--prefijo", default="SHORT", help="Prefijo del nombre de los clips (por defecto: SHORT)")
    p.add_argument("--solo-audio", action="store_true",
                   help="No analiza la imagen: mucho más rápido, pero solo saca clips de acción")
    p.add_argument("--sin-gpu", action="store_true",
                   help="No usar la tarjeta gráfica ni para decodificar ni para codificar")
    p.add_argument("--codificador", choices=ENCODER_CHOICES, default=d_render.encoder,
                   help="Codificador de vídeo: auto = GPU si la hay (NVIDIA, Intel, AMD), si no libx264")
    p.add_argument("--hilos", type=int, default=d_render.workers,
                   help=f"Clips que se codifican a la vez (por defecto: {d_render.workers})")
    p.add_argument("--saltar-inicio", type=int, default=d_score.skip_start,
                   help="Segundos iniciales a ignorar en los clips de acción")
    p.add_argument("--saltar-final", type=int, default=d_score.skip_end,
                   help="Segundos finales a ignorar en los clips de acción")
    p.add_argument("--solo-analizar", action="store_true",
                   help="No genera vídeos: solo muestra los clips elegidos y guarda el informe")
    return p


def settings_from_args(args: argparse.Namespace) -> Settings:
    kinds = frozenset(k.strip() for k in args.tipos.split(",") if k.strip())
    if not kinds or not kinds <= set(CLIP_KINDS):
        raise SystemExit(f"--tipos solo admite: {', '.join(CLIP_KINDS)}")
    if not 5 <= args.duracion <= 180:
        raise SystemExit("--duracion debe estar entre 5 y 180 segundos.")
    if not 1.0 <= args.zoom <= 3.2:
        raise SystemExit("--zoom debe estar entre 1.0 y 3.2.")
    if not 1 <= args.hilos <= 16:
        raise SystemExit("--hilos debe estar entre 1 y 16.")
    if args.acciones < 0:
        raise SystemExit("--acciones no puede ser negativo.")
    if min(args.mejores, args.max_cinematicas, args.max_dialogos) < 0:
        raise SystemExit("--mejores, --max-cinematicas y --max-dialogos no pueden ser negativos.")
    if args.solo_audio and kinds - {"accion"}:
        print("Aviso: con --solo-audio solo se pueden detectar clips de acción.")
    return Settings(
        output_dir=args.salida,
        prefix=args.prefijo,
        dry_run=args.solo_analizar,
        kinds=kinds,
        analysis=AnalysisSettings(analyze_frames=not args.solo_audio),
        detection=DetectionSettings(cinematic_max_duration=args.max_cine),
        scoring=ScoringSettings(
            clip_duration=args.duracion,
            action_clips=args.acciones,
            skip_start=args.saltar_inicio,
            skip_end=args.saltar_final,
            **({} if args.palabras_reaccion is None
               else {"reaction_words": tuple(w.strip() for w in args.palabras_reaccion.split(",") if w.strip())}),
        ),
        selection=SelectionSettings(
            max_shorts=args.mejores,
            max_cinematics=args.max_cinematicas,
            max_dialogues=args.max_dialogos,
        ),
        render=RenderSettings(
            mode=args.modo,
            scene_mode=args.modo_escenas or "",
            zoom=args.zoom,
            encoder="libx264" if args.sin_gpu else args.codificador,
            hwaccel_decode=False if args.sin_gpu else None,
            workers=args.hilos,
        ),
        speech=SpeechSettings(subtitles=args.subtitulos),
    )


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # progreso visible al redirigir a un log
    args = build_parser().parse_args(argv)
    settings = settings_from_args(args)
    try:
        videos = find_videos(args.entrada)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    if not videos:
        print("No se encontraron vídeos en la entrada indicada.", file=sys.stderr)
        return 1

    print(f"Vídeos a procesar: {len(videos)}  |  Salida: {settings.output_dir.resolve()}")
    pipeline = ShortsPipeline(settings)
    try:
        records = pipeline.run(videos)
    except FFmpegError as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 1
    if pipeline.failed and len(pipeline.failed) == len(videos):
        print(f"\nNo se pudo con ningún vídeo ({len(videos)}): mira los ERROR de arriba.", file=sys.stderr)
        return 1

    print(f"\nTerminado: {len(records)} Shorts. Informe: {settings.output_dir / 'informe_shorts.csv'}")
    return 0
