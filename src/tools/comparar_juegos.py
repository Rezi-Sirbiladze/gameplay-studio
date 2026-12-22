"""Los Shorts que saldrían en varios juegos a la vez, desde sus cachés y sin vídeo.

Para probar un cambio del planificador en TODOS los juegos antes de darlo por bueno (una regla
afinada con un solo juego puede estropear otro: motor 3.30.2). Usa los ajustes por defecto de la
app (`--mejores 10`), tu voz (`<vídeo>.voz.json`) y tus bajas (`<vídeo>.bajas.json`) si están.

Uso (desde src/), con las carpetas de salida de cada vídeo:
    py tools/comparar_juegos.py "<salida>/nte 1" "<salida>/gta3 9" "<salida>/witcher1 11"
    py tools/comparar_juegos.py ... --sin-peleas      # como si no hubiera peleas por el sonido
Para comparar dos versiones: guarda la salida de cada una en un .txt y compáralas.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shorts.analysis import VideoSignals  # noqa: E402
from shorts.cli import build_parser, settings_from_args  # noqa: E402
from shorts.planning import planner as planning  # noqa: E402
from shorts.speech.exclamations import exclamation_seconds  # noqa: E402
from shorts.speech.transcript import Word  # noqa: E402


def load(folder: Path) -> Tuple[VideoSignals, List[Word], List[int]]:
    cache = folder / ".cache"
    signals_file = next(p for p in sorted(cache.glob("*.json"))
                        if not p.name.endswith((".voz.json", ".bajas.json")))
    signals = VideoSignals.from_dict(json.loads(signals_file.read_text(encoding="utf-8")))
    words: List[Word] = []
    for voice in cache.glob("*.voz.json"):
        words = [Word(float(s), float(e), str(t)) for s, e, t in json.loads(voice.read_text(encoding="utf-8"))["words"]]
    kills: List[int] = []
    for found in cache.glob("*.bajas.json"):
        kills = [int(k[0]) for k in json.loads(found.read_text(encoding="utf-8"))["bajas"]]
    return signals, words, kills


def hms(seconds: int) -> str:
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("salidas", nargs="+", type=Path)
    parser.add_argument("--sin-peleas", action="store_true", help="sin la regla de peleas por el sonido")
    args = parser.parse_args()
    settings = settings_from_args(build_parser().parse_args(["x.mkv", "--mejores", "10"]))
    if args.sin_peleas:
        planning.fighting_seconds = lambda *a, **k: []
    for folder in args.salidas:
        signals, words, kills = load(folder)
        s = settings.scoring
        exclaimed = exclamation_seconds(words, s.reaction_words, signals.duration,
                                        s.exclamation_max_words, s.exclamation_pause)
        clips = planning.ClipPlanner(settings.detection, s, settings.kinds, settings.selection).plan(
            signals, exclaimed, kills)
        print(f"{folder.name}: " + ", ".join(f"{c.kind.value} {hms(c.start)} ({c.duration} s)"
                                            for c in sorted(clips, key=lambda c: c.start)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
