"""Qué va a hacer «Subir todo», para leerlo de un vistazo en la pantalla de inicio. Lógica pura.

Rezi (16 dic) pidió ver lo que se va a subir; con todo en un párrafo no se entendía (23 dic). Ahora
son tres cosas: qué se sube y cuándo (`rows`), lo que pide atención (`warnings`) y lo que solo se
consulta (`details`: títulos, miniaturas, lista, etiquetas), que en inicio va en el «?».
La pregunta de «Subir y programar» de Configuración › Publicar lo dice todo en líneas (`as_lines`).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from typing import List, Optional, Sequence, Tuple

from .publishing import MONTAGE_TITLES, Schedule, UploadItem, UploadKind, format_date, format_day, local_time

ALWAYS = "Todo sin promoción de pago, sin contenido de IA y no es para niños."
NOT_CREATED = "Aún nada: primero pulsa «Crear todo»."
NOTHING_LEFT = "No queda nada por subir de este vídeo."
ALREADY_UP = "Ya está en YouTube"
LONG_VIDEO = "Vídeo completo"


@dataclass(frozen=True)
class PlanContext:
    """Lo que el plan no dice por sí solo."""

    existing_long: str = ""          # título del vídeo completo si ya está en YouTube
    playlist: str = ""               # «NTE» (escrita), «la del vídeo completo», «la de «NTE #1»» o ""
    summary_caption: str = ""        # «RESUMEN #2» si la miniatura del resumen está hecha
    shorts_ready: bool = True        # False = aún no se han creado los Shorts
    stale_montages: Tuple[str, ...] = ()   # tipos de montaje viejos que no se suben («resumen»)
    repeated: Tuple[Tuple[str, str], ...] = ()   # Shorts que enseñan lo mismo (archivos)


@dataclass(frozen=True)
class PlanRow:
    what: str              # «2 Shorts»
    when: str              # «mié 6 y jue 7 ene, 20:00»
    note: str = ""         # «uno al día»


@dataclass(frozen=True)
class PlanOverview:
    rows: Tuple[PlanRow, ...] = ()
    message: str = ""                    # en lugar de las filas, cuando no hay nada que subir
    warnings: Tuple[str, ...] = ()
    details: Tuple[str, ...] = ()

    def as_lines(self) -> List[str]:
        """Todo seguido, una frase por línea (para una pregunta de sí o no)."""
        rows = [f"{row.what}: {row.when}" + (f" ({row.note})" if row.note else "") for row in self.rows]
        return [*([self.message] if self.message else []), *rows, *self.warnings, *self.details]


def plan_overview(items: Sequence[UploadItem], schedule: Schedule,
                  context: PlanContext = PlanContext()) -> PlanOverview:
    if not context.shorts_ready:
        return PlanOverview(message=NOT_CREATED)
    warnings = _warnings(context)
    if not items:
        return PlanOverview(message=NOTHING_LEFT, warnings=warnings)
    return PlanOverview(_rows(items, schedule, context), warnings=warnings, details=_details(items, context))


def _rows(items: Sequence[UploadItem], schedule: Schedule, context: PlanContext) -> Tuple[PlanRow, ...]:
    """Una por cosa que se sube: el vídeo completo, los Shorts juntos y cada montaje."""
    rows = [PlanRow(LONG_VIDEO, format_day(i.publish_at, schedule)) for i in items if i.kind == UploadKind.LONG]
    if context.existing_long:
        rows.append(PlanRow(LONG_VIDEO, ALREADY_UP))
    shorts = [i for i in items if i.kind == UploadKind.SHORT]
    if shorts:
        rows.append(PlanRow(f"{len(shorts)} Short{'' if len(shorts) == 1 else 's'}", *_shorts_dates(shorts, schedule)))
    rows += [PlanRow(_montage_name(i), format_day(i.publish_at, schedule))
             for i in items if i.kind == UploadKind.MONTAGE]
    return tuple(rows)


def _shorts_dates(shorts: Sequence[UploadItem], schedule: Schedule) -> Tuple[str, str]:
    """Cuándo salen («del mar 22 al jue 31 dic, 20:00») y a qué ritmo («uno al día»)."""
    moments: List[datetime] = sorted(local_time(i.publish_at, schedule) for i in shorts if i.publish_at is not None)
    if not moments:
        return format_day(None, schedule), ""
    per_day = Counter(moment.date() for moment in moments)
    days = sorted(per_day)
    hours = {f"{moment:%H:%M}" for moment in moments}
    when = _span(days) + (f", {hours.pop()}" if len(hours) == 1 else "")
    return when, _pace(days, [per_day[day] for day in days])


def _span(days: Sequence[date]) -> str:
    first, last = days[0], days[-1]
    if first == last:
        return format_date(last)
    start = format_date(first, month=(first.year, first.month) != (last.year, last.month))
    return f"{start} y {format_date(last)}" if len(days) == 2 else f"del {start} al {format_date(last)}"


def _pace(days: Sequence[date], loads: Sequence[int]) -> str:
    """El ritmo, solo si añade algo a las fechas: ni con un día, ni con uno cada uno de los dos días,
    ni si se salta alguno (no sería «al día»)."""
    fewest, most = min(loads), max(loads)
    if len(days) == 1 or (len(days) == 2 and most == 1) or (days[-1] - days[0]).days != len(days) - 1:
        return ""
    if fewest == most:
        return "uno al día" if most == 1 else f"{most} al día"
    return f"{fewest} o {most} al día" if most == fewest + 1 else f"de {fewest} a {most} al día"


def _warnings(context: PlanContext) -> Tuple[str, ...]:
    stale = [f"No se sube «{MONTAGE_TITLES.get(kind, kind)}»: es de unos Shorts anteriores "
             "(«Crear todo» rehace el resumen; los otros, en Configuración › Montajes)."
             for kind in context.stale_montages]
    repeated = [f"«{a}» y «{b}» enseñan el mismo momento; quita uno de la lista si no quieres repetirlo."
                for a, b in context.repeated]
    return (*stale, *repeated)


def _details(items: Sequence[UploadItem], context: PlanContext) -> Tuple[str, ...]:
    long_title = next((i.title for i in items if i.kind == UploadKind.LONG), context.existing_long)
    lines = [f"Título: «{long_title}»"] if long_title else []
    covers = _covers(items, context)
    if covers:
        lines.append(f"Con miniatura: {', '.join(covers)}")
    lines.append(f"Lista: {context.playlist}" if context.playlist
                 else "Lista: ninguna (escríbela en Configuración › Publicar)")
    tags, more = _first_tags(items)
    if tags:
        lines.append("Etiquetas: " + ", ".join(tags) + (f" y {more} más" if more else ""))
    return (*lines, ALWAYS)


def _covers(items: Sequence[UploadItem], context: PlanContext) -> List[str]:
    """Qué lleva miniatura: «vídeo completo», «Shorts», «resumen («RESUMEN #2»)»."""
    covered = [i for i in items if i.thumbnail or i.thumbnail_at is not None]
    names = [LONG_VIDEO.lower()] if any(i.kind == UploadKind.LONG for i in covered) else []
    if any(i.kind == UploadKind.SHORT for i in covered):
        names.append("Shorts")
    for item in covered:
        if item.kind == UploadKind.MONTAGE:
            caption = f" («{context.summary_caption}»)" if item.thumbnail and context.summary_caption else ""
            names.append(_montage_name(item).lower() + caption)
    return names


def _montage_name(item: UploadItem) -> str:
    return MONTAGE_TITLES.get(item.clip_kind, "Montaje")


def _first_tags(items: Sequence[UploadItem], shown: int = 5) -> Tuple[List[str], int]:
    """Las etiquetas que llevan todos (las de un vídeo que no es Short o, si solo hay Shorts, las
    que comparten): las del jefe o del personaje de un Short no son «las etiquetas»."""
    source: Optional[UploadItem] = next((i for i in items if i.kind != UploadKind.SHORT), None)
    if source is not None:
        tags = list(source.tags)
    else:
        common = set.intersection(*(set(i.tags) for i in items))
        tags = [t for t in items[0].tags if t in common]
    return tags[:shown], max(len(tags) - shown, 0)
