"""Lee los informes CSV de los trabajos (`informe_shorts.csv`, `informe_pines.csv`)."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List, Optional

from ..domain import GeneratedClip
from ..domain.chapters import parse_timestamp
from ..domain.publishing import ShortCandidate
from ..domain.short_edit import parse_parts

REPORT_NAME = "informe_shorts.csv"      # lo escribe el motor automático
PINS_REPORT_NAME = "informe_pines.csv"  # lo escribe shorts_app.pin_cutter (mismas columnas)
DEATHS_REPORT_NAME = "informe_fails.csv"  # el Short de muertes (shorts_app.montage_maker)


def read_report(output_dir: Path, name: str = REPORT_NAME) -> List[GeneratedClip]:
    path = output_dir / name
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh, delimiter=";"))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []   # sin informe (o a medio escribir/abierto en Excel): no hay nada que enseñar
    return [
        GeneratedClip(
            video=_text(row, "video"),
            file=output_dir / _text(row, "archivo"),
            kind=_text(row, "tipo"),
            start=_text(row, "inicio"),
            end=_text(row, "fin"),
            duration_s=_to_int(_text(row, "duracion_s")),
            parts=parse_parts(_text(row, "tramos")),
            score=_to_float(_text(row, "puntuacion")),
        )
        for row in rows
        if _text(row, "archivo")   # una fila sin archivo no se puede abrir
    ]


def read_all_clips(output_dir: Path) -> List[GeneratedClip]:
    """Los Shorts de los informes de una salida (automáticos, de pines y el de muertes)."""
    return read_report(output_dir) + read_report(output_dir, PINS_REPORT_NAME) + \
        read_report(output_dir, DEATHS_REPORT_NAME)


def _to_float(text: str) -> float:
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return 0.0


def _text(row: Dict[str, Optional[str]], column: str) -> str:
    """En filas cortas `csv` devuelve None en las columnas que faltan."""
    return (row.get(column) or "").strip()


def _to_int(value: str) -> int:
    try:
        return int(float(value))
    except ValueError:
        return 0


def read_short_candidates(output_dir: Path, video: Path) -> List[ShortCandidate]:
    """Los Shorts de `video` que hay en la salida (automáticos y de pines) y existen en disco."""
    clips = read_all_clips(output_dir)
    result = []
    for clip in clips:
        if clip.video not in (video.name, "") or not clip.exists:
            continue
        start, end = parse_timestamp(clip.start), parse_timestamp(clip.end)
        result.append(ShortCandidate(clip.file, clip.kind, start or 0, end or start or 0, clip.score,
                                     tuple(clip.parts)))
    return result
