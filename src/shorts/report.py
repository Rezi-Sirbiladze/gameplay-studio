"""Informe CSV con los clips elegidos, para revisarlos de un vistazo."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .planning import Clip


@dataclass(frozen=True)
class ClipRecord:
    source: Path
    output: Path
    clip: Clip


class CsvReport:
    HEADERS = ["video", "archivo", "tipo", "inicio", "fin", "duracion_s", "puntuacion", "tramos"]

    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, records: Iterable[ClipRecord]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # utf-8-sig para que Excel en Windows muestre bien las tildes.
        with self._path.open("w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow(self.HEADERS)
            for r in records:
                c = r.clip
                writer.writerow([
                    r.source.name, r.output.name, c.kind.value, _hms(c.start), _hms(c.end),
                    c.duration, c.score if c.score else "",
                    " + ".join(f"{_hms(a)}-{_hms(b)}" for a, b in c.parts),
                ])


def _hms(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}"
