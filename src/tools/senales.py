"""Ver las señales guardadas en la caché y los clips que planificaría el script, sin vídeo.

Sirve para afinar el planificador (jefes, cinemáticas, acción) en segundos: lee el JSON
de `<salida>/.cache`, imprime el plan y, si se pide, las señales segundo a segundo de un
tramo (p. ej. alrededor del final de un jefe).

Uso (desde src/):
    py tools/senales.py "<salida>/.cache/<video>.json"
    py tools/senales.py "<salida>/.cache/<video>.json" --desde 0:43:20 --hasta 0:43:45
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shorts.analysis import VideoSignals  # noqa: E402
from shorts.config import Settings  # noqa: E402
from shorts.planning import ClipPlanner  # noqa: E402


def hms(second: int) -> str:
    return f"{second // 3600}:{second % 3600 // 60:02d}:{second % 60:02d}"


def parse_time(text: str) -> int:
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds


def print_plan(signals: VideoSignals, settings: Settings) -> None:
    planner = ClipPlanner(settings.detection, settings.scoring, settings.kinds, settings.selection)
    for clip in planner.plan(signals):
        parts = " + ".join(f"{hms(a)}-{hms(b)}" for a, b in clip.segments)
        print(f"{clip.kind.value:7s} {parts}  ({clip.duration} s)")


def print_signals(signals: VideoSignals, start: int, end: int) -> None:
    print("tiempo   barra fila visto cambio cine  brillo  dB    fijo esq   cortes")
    for t in range(max(0, start), min(end, signals.duration)):
        fixed = signals.fixed_edges[t] if t < len(signals.fixed_edges) else float("nan")
        cuts = signals.cuts[t] if t < len(signals.cuts) else 0
        corner = signals.corner_ui[t] if t < len(signals.corner_ui) else float("nan")
        print(f"{hms(t)}  {signals.boss_bar[t]:4.2f} {signals.boss_row[t]:4d} {signals.boss_seen_row[t]:5d}"
              f"  {signals.scene[t]:5.3f} {signals.letterbox[t]:4.2f}  {signals.brightness[t]:5.3f}"
              f" {signals.loudness_db[t]:5.1f}  {fixed:4.2f} {corner:5.3f} {'|' * int(cuts)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cache", type=Path, help="JSON de la carpeta .cache de una salida")
    parser.add_argument("--desde", help="inicio del tramo a imprimir (h:mm:ss)")
    parser.add_argument("--hasta", help="fin del tramo a imprimir (h:mm:ss)")
    args = parser.parse_args()

    try:
        signals = VideoSignals.from_dict(json.loads(args.cache.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        print(f"No se puede leer la caché: {error}", file=sys.stderr)
        return 1
    print_plan(signals, Settings())
    if args.desde:
        start = parse_time(args.desde)
        end = parse_time(args.hasta) if args.hasta else start + 60
        print()
        print_signals(signals, start, end)
    return 0


if __name__ == "__main__":
    sys.exit(main())
