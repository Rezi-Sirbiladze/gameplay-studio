"""Cambia la fila de un Short en los informes CSV de su salida (tras editarlo).

Los informes los escriben el motor (`informe_shorts.csv`) y el recortador de pines
(`informe_pines.csv`) y de ellos leen la lista de Shorts, Publicar y el montaje. Si un Short
se vuelve a cortar con otro inicio y fin, su fila tiene que decirlo. Se reescribe de golpe
(.tmp → renombrar): nunca queda un informe a medias.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import List, Sequence, Tuple

from ..domain import format_hms
from ..domain.short_edit import format_parts
from .atomic_file import replace_file
from .report_reader import DEATHS_REPORT_NAME, PINS_REPORT_NAME, REPORT_NAME

Range = Tuple[int, int]


def update_clip_times(output_dir: Path, file_name: str, segments: Sequence[Range]) -> List[str]:
    """Pone el inicio, el fin, la duración y los tramos nuevos del Short `file_name` en los
    informes donde aparece. Devuelve los informes cambiados (vacío si no estaba en ninguno)."""
    changed = []
    for report in (REPORT_NAME, PINS_REPORT_NAME, DEATHS_REPORT_NAME):
        if _update_one(output_dir / report, file_name, segments):
            changed.append(report)
    return changed


def _update_one(path: Path, file_name: str, segments: Sequence[Range]) -> bool:
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh, delimiter=";"))
    except FileNotFoundError:
        return False
    if not rows:
        return False
    header = rows[0]
    try:
        columns = {name: header.index(name) for name in ("archivo", "inicio", "fin", "duracion_s")}
    except ValueError:
        return False   # no es un informe nuestro
    parts_column = header.index("tramos") if "tramos" in header else None
    found = False
    for row in rows[1:]:
        if len(row) <= columns["archivo"] or row[columns["archivo"]].strip() != file_name:
            continue
        row.extend([""] * (len(header) - len(row)))
        row[columns["inicio"]] = format_hms(segments[0][0])
        row[columns["fin"]] = format_hms(segments[-1][1])
        row[columns["duracion_s"]] = str(sum(b - a for a, b in segments))
        if parts_column is not None:
            row[parts_column] = format_parts(segments)
        found = True
    if found:
        temporary = path.with_name(path.name + ".tmp")
        with temporary.open("w", newline="", encoding="utf-8-sig") as fh:
            csv.writer(fh, delimiter=";").writerows(rows)
        replace_file(temporary, path)   # la app puede estar leyéndolo
    return found


DEATHS_KIND = "fails"
_HEADERS = ["video", "archivo", "tipo", "inicio", "fin", "duracion_s", "puntuacion", "tramos"]


def write_deaths_report(output_dir: Path, video: str, file_name: str, segments: Sequence[Range],
                        kind: str = DEATHS_KIND) -> None:
    """La fila del Short de muertes (o de bajas: `kind`) de `video` en `informe_fails.csv` (las de
    otros vídeos o del otro tipo se quedan). Si son varios Shorts, el primero quita los de la vez
    anterior y los demás se añaden. Mismas columnas que el informe del motor."""
    first = file_name.rsplit(".", 1)[0].endswith(f"_{kind}")
    replaced = lambda row: (row[0], row[2:3]) == (video, [kind]) and (first or row[1] == file_name)
    path = output_dir / DEATHS_REPORT_NAME
    rows: List[List[str]] = []
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            rows = [row for row in list(csv.reader(fh, delimiter=";"))[1:] if row and not replaced(row)]
    except FileNotFoundError:
        pass
    rows.append([video, file_name, kind, format_hms(segments[0][0]), format_hms(segments[-1][1]),
                 str(sum(b - a for a, b in segments)), "", format_parts(segments)])
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(_HEADERS)
        writer.writerows(rows)
    replace_file(temporary, path)   # la app puede estar leyéndolo

