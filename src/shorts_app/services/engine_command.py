"""Traduce las peticiones de la app a trabajos de línea de comandos (`EngineJob`) y
los valida con el propio motor (`shorts.cli`), para no duplicar sus reglas."""
from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from shorts.cli import build_parser, settings_from_args

from ..domain import Engine, EngineJob, GenerationRequest, MontageRequest, PinRequest, RecutRequest

# Cómo se lanza cada programa: módulo (desde el código) y opción del .exe (empaquetada).
# Ver shorts_app/__main__.py.
ENGINE_MODULES = {Engine.AUTO: "shorts", Engine.PINS: "shorts_app.pin_cutter", Engine.UPLOAD: "shorts_app.uploader",
                  Engine.MONTAGE: "shorts_app.montage_maker", Engine.RECUT: "shorts_app.short_editor"}
ENGINE_FLAGS = {Engine.AUTO: "--motor", Engine.PINS: "--pines", Engine.UPLOAD: "--subir",
                Engine.MONTAGE: "--montaje", Engine.RECUT: "--editar"}
SRC_DIR = Path(__file__).resolve().parents[2]  # carpeta que contiene `shorts` y `shorts_app`


def engine_args(request: GenerationRequest) -> List[str]:
    """Argumentos de `py -m shorts` para esta petición."""
    args = [
        str(request.source),
        "-o", str(request.output_dir),
        "-t", ",".join(request.kinds),
        "-d", str(request.clip_duration),
        "-n", str(request.action_clips),
        "--max-cine", str(request.max_cinematic),
        "-m", request.mode,
        "-z", f"{request.zoom:g}",
        "--prefijo", request.prefix,
        "--codificador", request.encoder,
        "--mejores", str(request.best_shorts),
        "--max-cinematicas", str(request.max_cinematics),
        "--max-dialogos", str(request.max_dialogues),
    ]
    if request.scene_mode:
        args += ["--modo-escenas", request.scene_mode]
    if request.subtitles:
        args.append("--subtitulos")
    if request.reaction_words is not None:
        args += ["--palabras-reaccion", request.reaction_words]
    if request.dry_run:
        args.append("--solo-analizar")
    if request.audio_only:
        args.append("--solo-audio")
    if not request.use_gpu:
        args.append("--sin-gpu")
    return args


def engine_job(request: GenerationRequest) -> EngineJob:
    return EngineJob(Engine.AUTO, tuple(engine_args(request)))


def pins_job(request: PinRequest) -> EngineJob:
    """Argumentos de `shorts_app.pin_cutter` para recortar los pines."""
    o = request.options
    args = [
        str(request.video),
        "-o", str(request.output_dir),
        "--antes", str(o.before),
        "--despues", str(o.after),
        "-m", request.mode,
        "-z", f"{request.zoom:g}",
        "--prefijo", request.prefix,
        "--codificador", request.encoder,
    ]
    for pin in sorted(request.pins):
        args += ["--pin", f"{pin:.1f}"]
    if request.subtitles:
        args.append("--subtitulos")
    if not o.snap:
        args.append("--sin-ajustar")
    if not o.search:
        args.append("--sin-buscar")
    return EngineJob(Engine.PINS, tuple(args))


def montage_job(request: MontageRequest) -> EngineJob:
    """Argumentos de `shorts_app.montage_maker`: cada trozo con su golpe, tipo y nombre (para
    los efectos, el índice y los capítulos del .txt) y el estilo del montaje."""
    args = [str(request.video), "-o", str(request.output_dir), "--nombre", request.file_name,
            "--alto", str(request.height), "--codificador", request.encoder]
    if request.style:
        args += ["--estilo", request.style]
    for piece in request.pieces:
        title = " ".join(piece.title.split())
        icon = f"[{piece.icon}]" if piece.icon else ""
        suffix = (f":{piece.kind}{icon}:{title}" if title
                  else (f":{piece.kind}{icon}" if piece.kind or icon else ""))
        peak = f"@{piece.peak}~{piece.score:g}" if piece.start <= piece.peak < piece.end else ""
        args += ["--tramo", f"{piece.start}-{piece.end}{peak}{suffix}"]
    return EngineJob(Engine.MONTAGE, tuple(args))


def recut_job(request: RecutRequest) -> EngineJob:
    """Argumentos de `shorts_app.short_editor` para volver a cortar un Short."""
    args = [str(request.video), "--short", str(request.clip),
            "-m", request.mode, "-z", f"{request.zoom:g}", "--codificador", request.encoder]
    for start, end in request.segments:
        args += ["--tramo", f"{start}-{end}"]
    if request.subtitles:
        args.append("--subtitulos")
    return EngineJob(Engine.RECUT, tuple(args))


def validate(request: GenerationRequest) -> Optional[str]:
    """None si la petición es válida; si no, el mensaje de error del motor."""
    if not request.kinds:
        return "Elige al menos un tipo de clip."
    if not request.prefix.strip():
        return "El prefijo no puede estar vacío."
    if not request.source.exists():
        return f"No existe: {request.source}"
    stderr = io.StringIO()
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            settings_from_args(build_parser().parse_args(engine_args(request)))
    except SystemExit as exc:
        message = exc.code if isinstance(exc.code, str) else stderr.getvalue().strip()
        return message or "Opciones no válidas."
    return None


def engine_program(engine: Engine) -> Tuple[str, List[str]]:
    """(programa, argumentos fijos) para lanzar `engine` en un proceso aparte.

    - Desde el código fuente: el mismo Python, `-m <módulo>`.
    - Empaquetada (.exe de PyInstaller): el propio .exe con su opción (`--motor`, `--pines`, `--subir`…).
    """
    if getattr(sys, "frozen", False):
        return sys.executable, [ENGINE_FLAGS[engine]]
    return _console_python(), ["-u", "-m", ENGINE_MODULES[engine]]


def _console_python() -> str:
    # Con `pythonw.exe` (sin consola) el motor no tendría salida estándar que leer.
    exe = Path(sys.executable)
    if exe.stem.lower() == "pythonw":
        candidate = exe.with_name("python" + exe.suffix)
        if candidate.exists():
            return str(candidate)
    return str(exe)
