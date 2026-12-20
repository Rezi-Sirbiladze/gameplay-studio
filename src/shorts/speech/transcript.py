"""Lo que se dice en el vídeo, palabra a palabra (segundos del vídeo original)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


def save_words(path: Path, words: Sequence[Word], meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({**meta, "words": [[w.start, w.end, w.text] for w in words]},
                                    ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)     # nunca a medio escribir


def transcript_path(output_dir: Path, video: Path) -> Path:
    """Dónde guarda el motor lo que dices en `video` (junto a la caché del análisis)."""
    return output_dir / ".cache" / f"{video.stem}.voz.json"


def saved_words(output_dir: Path, video: Path) -> List[Word]:
    """Lo que dices en `video`, si el motor ya lo pasó a texto en esa salida ([] si no): para
    los subtítulos de un Short recortado después (editor, pines)."""
    return load_words(transcript_path(output_dir, video), {})


def load_words(path: Path, meta: dict) -> List[Word]:
    """Las palabras guardadas, o [] si no hay o se hicieron con otros ajustes (`meta`)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if any(data.get(k) != v for k, v in meta.items()):
        return []
    return [Word(float(s), float(e), str(t)) for s, e, t in data.get("words", [])]
