"""Subidor a YouTube: proceso aparte que lanza la app (pestaña «Publicar»).

    py -m shorts_app.uploader <plan.json> --datos <carpeta de datos de la app>

Sube en orden lo que hay en el plan (`services/upload_plan.py`): primero el vídeo largo, para
poder poner su enlace en la descripción de los Shorts. Cada vídeo nuevo entra en la lista de
reproducción que toca; al final, cuando YouTube los procesa, se ponen las miniaturas de los
Shorts y montajes (un fotograma; antes de procesarse YouTube puede no aplicarla a un Short). Cada vídeo subido se apunta en el
registro (`services/upload_registry.py`) en cuanto termina: si se cancela o se va internet,
volver a pulsar «Subir» sigue por donde iba y nunca sube dos veces lo mismo.

Mismo estilo de progreso que el motor, para que la app lo pinte:
    [1/11] «LOTF #13»
      37 % del total · 52 % de este vídeo
      Subido: https://youtu.be/abc · programado mar 22 dic, 20:00
    Terminado: 11 subidos.
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, List, Optional, Sequence, TextIO

from .domain.publishing import (PlaylistTarget, Schedule, UploadItem, UploadKind, UploadRecord, fill_long_link,
                                format_day, match_drafts)
from .services.contracts import FrameMaker, PublishError, PublishStopped, UploadRegistry, VideoUploader
from .services.upload_plan import load_plan
from .services.upload_registry import REGISTRY_FILE, JsonUploadRegistry

UPLOADS_DIR = "subidas"      # dentro de la carpeta de datos: plan y registro
YOUTUBE_DIR = "youtube"      # dentro de la carpeta de datos: credenciales y permiso
THUMBNAILS_DIR = "miniaturas"   # dentro de `subidas`: fotogramas de los Shorts y montajes
PROCESSING_WAIT_S = 20 * 60  # cuánto se espera, como mucho, a que YouTube procese para la miniatura
PROCESSING_POLL_S = 20
# Los Shorts llevan el enlace del vídeo completo y salen con él: sin él saldrían sin enlace (para
# siempre) y quizá antes que él. Mejor parar y que el mismo botón lo reintente todo.
LONG_FAILED = ("Se para la subida: sin el vídeo completo no se suben sus Shorts ni montajes. "
               "Pulsa otra vez el botón para reintentarlo.")


@dataclass(frozen=True)
class Extras:
    """Lo que acompaña a la subida: listas y miniaturas por fotograma."""

    playlist: PlaylistTarget = PlaylistTarget()
    frames: Optional[FrameMaker] = None
    thumbnails_dir: Optional[Path] = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="shorts_app.uploader", description="Sube y programa vídeos en YouTube.")
    parser.add_argument("plan", type=Path, help="plan de subida (JSON) que escribe la app")
    parser.add_argument("--datos", type=Path, required=True, help="carpeta de datos de la app")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        plan = load_plan(args.plan)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    registry = JsonUploadRegistry(args.datos / UPLOADS_DIR / REGISTRY_FILE)
    try:
        from .services.youtube.account import uploader_for   # librerías de Google: solo aquí
        uploader = uploader_for(args.datos / YOUTUBE_DIR)
    except (PublishError, ImportError) as exc:
        print(f"ERROR: {exc}")
        return 1
    from .services.frame_maker import FFmpegFrameMaker
    extras = Extras(plan.playlist, FFmpegFrameMaker(), args.datos / UPLOADS_DIR / THUMBNAILS_DIR)
    return upload_all(plan.items, plan.long_video, uploader, registry, extras=extras)


def upload_all(items: Sequence[UploadItem], long_video: Optional[Path], uploader: VideoUploader,
               registry: UploadRegistry, out: TextIO = sys.stdout, extras: Extras = Extras()) -> int:
    """Sube todo lo que falte. 0 = todo subido; 1 = algún vídeo falló o se paró antes."""
    say: Callable[[str], None] = lambda text: print(text, file=out, flush=True)
    problem = registry.problem()
    if problem:
        say(f"ERROR: {problem}")
        return 1
    try:
        items = _with_drafts(items, uploader, registry)
    except PublishError as exc:         # sin saberlo, se subiría otra vez lo que ya se subió a mano
        say(f"ERROR: No se pudo mirar si hay borradores en el canal: {exc}")
        return 1
    playlists = _playlists(uploader, extras.playlist, say) if any(registry.get(i.file) is None for i in items) else []
    run = _Run(uploader, registry, extras, playlists, say, _known_url(registry, long_video))
    total_bytes = sum(_size(item.file) for item in items) or 1
    done_bytes = 0
    uploaded, completed, skipped, failed = 0, 0, 0, 0
    for number, item in enumerate(items, start=1):
        say(f"[{number}/{len(items)}] {DRAFT_MARK if item.video_id else ''}«{item.title}»")
        previous = registry.get(item.file)
        if previous:
            say(f"  Ya estaba subido: {previous.url}")
            skipped += 1
        else:
            outcome = run.upload(item, _progress_printer(say, done_bytes, total_bytes))
            if outcome == _DONE and item.video_id:
                completed += 1
            elif outcome == _DONE:
                uploaded += 1
            else:
                failed += 1
                if outcome == _STOP:
                    break
                if item.kind == UploadKind.LONG:
                    say(LONG_FAILED)
                    break
        done_bytes += _size(item.file)
    if run.pending:
        _put_when_processed(uploader, run.pending, say, extras)
    summary = (f"{uploaded} subidos" if uploaded or not completed else "") + \
              (", " if uploaded and completed else "") + \
              (f"{completed} borradores completados" if completed else "") + (f", {skipped} ya estaban" if skipped else "") + \
              (f", {failed} con error" if failed else "")
    say(f"\nTerminado: {summary}.")
    return 1 if failed else 0


_DONE, _FAILED, _STOP = "subido", "error", "parar"     # cómo acabó un vídeo (_STOP: no seguir con ninguno)


class _Run:
    """Lo que dura una tanda de subidas: el enlace del vídeo completo (en cuanto se sube, los
    Shorts siguientes lo llevan), las listas y las miniaturas que esperan a que YouTube procese."""

    def __init__(self, uploader: VideoUploader, registry: UploadRegistry, extras: Extras,
                 playlists: List[str], say: Callable[[str], None], long_url: str) -> None:
        self._uploader, self._registry, self._extras = uploader, registry, extras
        self._playlists, self._say, self._long_url = playlists, say, long_url
        self.pending: List[tuple] = []     # (id, imagen, título): miniaturas a poner cuando se procesen
        self._schedule = Schedule()

    def upload(self, item: UploadItem, on_progress: Callable[[int, int], None]) -> str:
        say = self._say
        if not item.file.is_file():
            say(f"  ERROR en «{item.title}»: no existe {item.file}")
            return _FAILED
        if item.kind in (UploadKind.SHORT, UploadKind.MONTAGE):   # llevan el enlace al vídeo completo
            item = _with_description(item, fill_long_link(item.description, self._long_url))
        try:
            if item.video_id == REPEATED_DRAFT:
                raise PublishError("está más de una vez en borrador en el canal: borra las copias en YouTube Studio.")
            if item.video_id:
                self._uploader.complete_draft(item)
                on_progress(_size(item.file), _size(item.file))
            video_id = item.video_id or self._uploader.upload(item, on_progress)
        except PublishError as exc:
            say(f"  ERROR en «{item.title}»: {exc}")
            if isinstance(exc, PublishStopped):
                say("Se para la subida: lo que falta se puede subir más tarde con el mismo botón.")
                return _STOP
            return _FAILED
        record = UploadRecord(video_id, item.title, item.publish_at)
        try:
            self._registry.record(item.file, record)
        except OSError as exc:
            # Subido pero sin apuntar: seguir subiría luego todo dos veces. Se para y se dice.
            say(f"  Subido: {record.url}, pero no se pudo apuntar en el registro ({exc}).")
            say("Se para la subida para no repetir vídeos. Apunta ese enlace antes de volver a subir.")
            return _STOP
        when = f"programado {format_day(item.publish_at, self._schedule)}" if item.publish_at else "público"
        say(f"  {'Completado' if item.video_id else 'Subido'}: {record.url} · {when}")
        if item.kind == UploadKind.LONG:
            self._long_url = record.url
        self._thumbnail(item, video_id)
        _add_to_playlists(self._uploader, self._playlists, video_id, say)
        return _DONE

    def _thumbnail(self, item: UploadItem, video_id: str) -> None:
        extras = self._extras
        if item.thumbnail:
            _put_thumbnail(self._uploader, video_id, item.thumbnail, self._say)
        elif item.thumbnail_at is not None and extras.frames and extras.thumbnails_dir:
            image = extras.frames.frame(item.file, item.thumbnail_at, extras.thumbnails_dir / f"{item.file.stem}.jpg")
            if image:
                self.pending.append((video_id, image, item.title))


DRAFT_MARK = "Borrador "        # «[1/3] Borrador «título»»: la barra dice «Preparando», no «Subiendo»
REPEATED_DRAFT = "repetido"     # en vez del id: hay varios iguales y no se sabe cuál completar


def _with_drafts(items: Sequence[UploadItem], uploader: VideoUploader, registry: UploadRegistry) -> List[UploadItem]:
    """Lo que ya está en el canal en borrador (subido a mano) se completa, no se sube otra vez."""
    pending = [i for i in items if not i.video_id and registry.get(i.file) is None and i.file.is_file()]
    if not pending:
        return list(items)
    matches = match_drafts({i.file: _size(i.file) for i in pending}, uploader.channel_drafts())
    ids = {**{file: draft.video_id for file, draft in matches.found.items()},
           **{file: REPEATED_DRAFT for file in matches.repeated}}
    return [replace(i, video_id=ids[i.file]) if i in pending and i.file in ids else i for i in items]


def _put_thumbnail(uploader: VideoUploader, video_id: str, image: Path, say: Callable[[str], None]) -> None:
    """La miniatura es un extra: si YouTube no la acepta, el vídeo sigue subido y se avisa."""
    if not image.is_file():
        say(f"  Miniatura no puesta: no existe {image.name}")
        return
    try:
        uploader.set_thumbnail(video_id, image)
    except PublishError as exc:
        say(f"  Miniatura no puesta: {exc}")
    else:
        say(f"  Miniatura puesta: {image.name}")


def _playlists(uploader: VideoUploader, target: PlaylistTarget, say: Callable[[str], None]) -> List[str]:
    """Las listas a las que va lo que se suba ahora. No encontrarlas no para la subida."""
    try:
        found = uploader.find_playlists(target)
    except PublishError as exc:
        say(f"Sin lista de reproducción: {exc}")
        return []
    if not found:
        say("Sin lista de reproducción: ni el vídeo completo ni el capítulo anterior están en ninguna "
            "(escribe una en Configuración › Publicar › En YouTube).")
    return found


def _add_to_playlists(uploader: VideoUploader, playlists: List[str], video_id: str,
                      say: Callable[[str], None]) -> None:
    for playlist in list(playlists):
        try:
            uploader.add_to_playlist(playlist, video_id)
        except PublishError as exc:
            say(f"  No se añadió a la lista: {exc}")
            playlists.clear()            # el mismo fallo saldría en todos: se avisa una vez
            return
        say("  Añadido a la lista de reproducción")


def _put_when_processed(uploader: VideoUploader, pending: List[tuple], say: Callable[[str], None],
                        extras: Extras) -> None:
    """Miniaturas de Shorts y montajes: YouTube solo las aplica bien a un Short ya procesado.
    Se espera (como mucho `PROCESSING_WAIT_S`) y se pone cada una en cuanto está listo."""
    say(f"Esperando a que YouTube procese {len(pending)} vídeos para ponerles la miniatura…")
    deadline = extras.clock() + PROCESSING_WAIT_S
    while pending:
        try:
            states = uploader.processing_states([video_id for video_id, _, _ in pending])   # 1 llamada para todos
        except PublishError as exc:
            say(f"  Miniaturas no puestas: {exc}")
            for _, left, _ in pending:
                _discard(left)
            return
        for entry in list(pending):
            video_id, image, title = entry
            done = states.get(video_id)
            if done is False:
                continue
            pending.remove(entry)
            if done is None:
                say(f"  Miniatura de «{title}» no puesta: YouTube no lo procesó.")
                _discard(image)
                continue
            try:
                uploader.set_thumbnail(video_id, image)
            except PublishError as exc:
                say(f"  Miniatura no puesta: {exc}")
                for _, left, _ in [entry, *pending]:
                    _discard(left)
                return                    # p. ej. canal sin verificar: fallarían todas igual
            finally:
                _discard(image)
            say(f"  Miniatura puesta: «{title}»")
        if pending and extras.clock() >= deadline:
            names = ", ".join(f"«{title}»" for _, _, title in pending)
            say(f"  Sin miniatura (YouTube aún los procesa): {names}. Ponla a mano en YouTube Studio.")
            for _, left, _ in pending:
                _discard(left)
            return
        if pending:
            extras.sleep(PROCESSING_POLL_S)


def _discard(image: Path) -> None:
    """Los fotogramas son temporales de la subida (no son de Rezi): se quitan al usarlos."""
    try:
        image.unlink()
    except OSError:
        pass


def _progress_printer(say: Callable[[str], None], done_before: int, total: int) -> Callable[[int, int], None]:
    last = {"percent": -1}

    def on_progress(sent: int, size: int) -> None:
        overall = int(100 * (done_before + sent) / total)
        if overall != last["percent"]:
            last["percent"] = overall
            say(f"  {min(overall, 100)} % del total · {int(100 * sent / max(size, 1))} % de este vídeo")
    return on_progress


def _known_url(registry: UploadRegistry, long_video: Optional[Path]) -> str:
    record = registry.get(long_video) if long_video else None
    return record.url if record else ""


def _with_description(item: UploadItem, description: str) -> UploadItem:
    return replace(item, description=description)


def _size(file: Path) -> int:
    try:
        return file.stat().st_size
    except OSError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
