"""Qué va a hacer «Subir todo», en frases cortas para la pantalla de inicio (Rezi, 16 dic:
«un resumen de lo que va a hacer: el resumen, 10 Shorts, la miniatura…»). Lógica pura.

La misma lista sale en la pregunta de «Subir y programar» de Configuración › Publicar.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Sequence, Tuple

from .publishing import MONTAGE_TITLES, Schedule, UploadItem, UploadKind, format_day

ALWAYS = "Todo sin promoción de pago, sin contenido de IA y no es para niños."


@dataclass(frozen=True)
class PlanContext:
    """Lo que el plan no dice por sí solo."""

    existing_long: str = ""          # título del vídeo completo si ya está en YouTube
    playlist: str = ""               # «NTE» (escrita), «la del vídeo completo», «la de «NTE #1»» o ""
    summary_caption: str = ""        # «RESUMEN #2» si la miniatura del resumen está hecha
    shorts_ready: bool = True        # False = aún no se han creado los Shorts
    stale_montages: Tuple[str, ...] = ()   # tipos de montaje viejos que no se suben («resumen»)
    repeated: Tuple[Tuple[str, str], ...] = ()   # Shorts que enseñan lo mismo (archivos)


def describe_plan(items: Sequence[UploadItem], schedule: Schedule, context: PlanContext = PlanContext()) -> List[str]:
    """Una frase por cosa que se sube, en orden, más la lista, las etiquetas y lo de siempre."""
    if not context.shorts_ready:
        return ["Primero pulsa «Crear todo»: hace los Shorts y el resumen. Aquí verás lo que se va a subir."]
    stale = [f"No se sube «{MONTAGE_TITLES.get(kind, kind)}»: es de unos Shorts anteriores "
             "(«Crear todo» rehace el resumen; los otros, en Configuración › Montajes)."
             for kind in context.stale_montages]
    if not items:
        return ["No queda nada por subir de este vídeo.", *stale]
    lines: List[str] = []
    for item in items:
        if item.kind == UploadKind.LONG:
            lines.append(f"Vídeo completo «{item.title}»: {format_day(item.publish_at, schedule)}"
                         + (", con su miniatura" if item.thumbnail else ""))
    if context.existing_long:
        lines.append(f"Vídeo completo: ya está en YouTube («{context.existing_long}»), no se vuelve a subir.")
    shorts = [i for i in items if i.kind == UploadKind.SHORT]
    if shorts:
        lines.append(f"{len(shorts)} Short{'' if len(shorts) == 1 else 's'}{_cadence(shorts, schedule)} del "
                     f"{format_day(shorts[0].publish_at, schedule)} al {format_day(shorts[-1].publish_at, schedule)}"
                     + (", cada uno con su miniatura" if any(i.thumbnail_at is not None for i in shorts) else ""))
    for item in items:
        if item.kind == UploadKind.MONTAGE:
            label = MONTAGE_TITLES.get(item.clip_kind, "Montaje")
            cover = (f", miniatura «{context.summary_caption}»" if item.thumbnail and context.summary_caption
                     else ", con su miniatura" if item.thumbnail or item.thumbnail_at is not None else "")
            lines.append(f"{label}: {format_day(item.publish_at, schedule)}{cover}")
    lines += stale
    lines += [f"Ojo: «{a}» y «{b}» enseñan el mismo momento; quita uno de la lista si no quieres repetirlo."
              for a, b in context.repeated]
    lines.append(f"Lista: {context.playlist}" if context.playlist
                 else "Lista: ninguna (escríbela en Configuración › Publicar)")
    tags, more = _first_tags(items)
    if tags:
        lines.append("Etiquetas: " + ", ".join(tags) + (f" y {more} más" if more else ""))
    lines.append(ALWAYS)
    return lines


def _cadence(shorts: Sequence[UploadItem], schedule: Schedule) -> str:
    """«, uno al día» o «en 3 días (4 + 3 + 3)»: cuántos salen cada día."""
    per_day: Dict[date, int] = {}
    for item in shorts:
        if item.publish_at is not None:
            day = item.publish_at.astimezone(schedule.tz).date() if schedule.tz else item.publish_at.date()
            per_day[day] = per_day.get(day, 0) + 1
    loads = [per_day[d] for d in sorted(per_day)]
    if len(shorts) == 1 or all(n == 1 for n in loads):
        return ", uno al día"
    if len(loads) == 1:
        return " el mismo día,"
    return f" en {len(loads)} días ({' + '.join(str(n) for n in loads)}),"


def _first_tags(items: Sequence[UploadItem], shown: int = 5) -> Tuple[List[str], int]:
    """Las etiquetas que llevan todos (las de un vídeo que no es Short o, si solo hay Shorts, las
    que comparten): las del jefe o del personaje de un Short no son «las etiquetas»."""
    source: Optional[UploadItem] = next((i for i in items if i.kind != UploadKind.SHORT), None)
    if source is not None:
        tags = list(source.tags)
    else:
        common = set.intersection(*(set(i.tags) for i in items)) if items else set()
        tags = [t for t in items[0].tags if t in common] if items else []
    return tags[:shown], max(len(tags) - shown, 0)
