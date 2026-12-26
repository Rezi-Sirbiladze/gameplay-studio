"""Interfaces de los servicios. El presenter depende de estas, nunca de las
implementaciones (igual que un controlador de Laravel depende de un contrato)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, TypeVar

from ..domain import EngineJob, MomentsOverview, VideoInfo
from ..domain.boss_names import TextLine
from ..domain.chapters import VideoChapters
from ..domain.long_thumbnail import ThumbnailPlan
from ..domain.matches import Match
from ..domain.missions import Mission
from ..domain.montage import MontageOptions, MontagePiece
from ..domain.zone_names import ZoneEvent
from ..domain.publishing import ChannelDraft, ExistingVideo, PlaylistTarget, PublishDraft, ScheduledVideo, UploadItem, UploadRecord

T = TypeVar("T")


class ShortsRunner(ABC):
    """Lanza un trabajo (`EngineJob`) en segundo plano y avisa por callbacks (en el hilo de la UI)."""

    def __init__(self) -> None:
        self.on_output: Callable[[str], None] = lambda line: None
        self.on_finished: Callable[[int], None] = lambda exit_code: None

    @abstractmethod
    def start(self, job: EngineJob) -> None: ...

    @abstractmethod
    def cancel(self) -> None: ...

    @abstractmethod
    def is_running(self) -> bool: ...


class VideoInspector(ABC):
    """Saca la información y una miniatura de un vídeo sin bloquear la UI."""

    @abstractmethod
    def inspect(self, video: Path, on_done: Callable[[Optional[VideoInfo], str], None]) -> None:
        """Llama a `on_done(info, error)`: `info` None y `error` con el motivo si falla."""


class PreferencesStore(ABC):
    """Recuerda opciones entre sesiones, por secciones (cada pantalla la suya)."""

    @abstractmethod
    def load_section(self, name: str) -> Dict[str, Any]: ...

    @abstractmethod
    def save_section(self, name: str, values: Dict[str, Any]) -> None:
        """Sustituye solo esa sección; las demás se conservan."""


class PinStore(ABC):
    """Guarda los pines de cada vídeo para no perderlos al cerrar la app."""

    @abstractmethod
    def load(self, video: Path) -> List[float]: ...

    @abstractmethod
    def save(self, video: Path, pins: List[float]) -> None: ...


class SuggestionProvider(ABC):
    """Momentos candidatos de un vídeo y su perfil de volumen y picos (para dibujarlo).
    None = no hay análisis con el que calcularlos."""

    @abstractmethod
    def overview(self, video: Path, output_dir: Optional[Path]) -> Optional[MomentsOverview]: ...


class ChapterDetector(ABC):
    """Capítulos propuestos para un vídeo. None = no hay análisis con el que calcularlos."""

    @abstractmethod
    def detect(self, video: Path, output_dir: Optional[Path]) -> Optional[VideoChapters]: ...


class MontageSource(ABC):
    """Trozos propuestos para un montaje (peleas o historia) de un vídeo, con lo que ya está en
    los Shorts de `output_dir` fuera si se pide. None = no hay análisis con el que calcularlos."""

    @abstractmethod
    def pieces(self, video: Path, output_dir: Optional[Path], options: MontageOptions,
               chapters: Sequence[int] = (), deaths: Sequence[int] = (),
               menus: Sequence[Tuple[int, int]] = (), notices: Sequence[int] = (),
               results: Sequence[int] = (), wins: Sequence[int] = (), passes: Sequence[int] = (),
               skipped: Sequence[Tuple[int, int]] = ()) -> Optional[List[MontagePiece]]:
        """`chapters`: dónde empieza cada capítulo; el resumen los usa como actos.
        `deaths`: los carteles de muerte o fallo; el resumen los pone en su acto.
        `notices`: los avisos de misión; el resumen enseña cada uno unos segundos.
        `results`: los de `deaths` que son perder una partida (el golpe fue antes).
        `wins`: las partidas ganadas; el resumen enseña cómo acaba cada una.
        `passes`: los carteles de misión superada, igual. `skipped`: lo que el resumen no enseña."""


class ShortOriginals(ABC):
    """La copia de un Short tal y como era antes de editarlo (para volver a él)."""

    @abstractmethod
    def has_original(self, short: Path) -> bool: ...

    @abstractmethod
    def restore(self, short: Path) -> List[str]:
        """Pone otra vez el original. OSError si no se puede (p. ej. abierto en un reproductor)."""


class TextRecognizer(ABC):
    """Lee el texto de una imagen (OCR) sin salir del ordenador."""

    @abstractmethod
    def read(self, image: Path) -> List[TextLine]: ...

    def locate(self, image: Path) -> List[TextLine]:
        """Solo DÓNDE hay texto (cajas sin leer, `text` vacío): mucho más rápido que `read`.
        Sirve para descartar fotogramas sin leerlos. Por defecto, lee y olvida el texto."""
        return [TextLine("", line.confidence, line.top, line.bottom, line.left, line.right)
                for line in self.read(image)]

    def read_boxes(self, image: Path, boxes: Sequence[TextLine]) -> List[str]:
        """El texto de cada caja (las de `locate`), sin volver a buscar dónde hay texto: con
        el lector de RapidOCR, 60 veces más rápido que `read`. Por defecto, lee la imagen
        entera y se queda con lo que cae en cada caja."""
        lines = self.read(image)
        inside = lambda line, box: box.left - 4 <= (line.left + line.right) / 2 <= box.right + 4 and \
            box.top - 4 <= (line.top + line.bottom) / 2 <= box.bottom + 4
        return [" ".join(line.text for line in lines if inside(line, box)) for box in boxes]


class BossNameReader(ABC):
    """Lee de la pantalla el nombre de los jefes que aún se llaman «Jefe N».

    Devuelve nº de combate (el `group` de los capítulos) → nombre; los que no se pudieron
    leer no salen. Es lento (segundos): se llama en segundo plano."""

    @property
    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def read(self, video: Path, output_dir: Optional[Path], chapters: VideoChapters,
             force: bool = False) -> Dict[int, str]:
        """`force`: leer otra vez aunque ya se intentara (lo pide el usuario con el botón)."""


class NameReader(ABC):
    """Nombres leídos de la pantalla en un trozo del vídeo, del que más sale al que menos.
    Lista vacía = no se encontró. Es lento: se llama en segundo plano."""

    @property
    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def read(self, video: Path, start: float, end: float) -> List[str]: ...


class SpeakerReader(NameReader):
    """Quién habla en una conversación o cinemática."""


class EnemyReader(NameReader):
    """Contra quién se lucha en un Short de acción."""


class ReadingStopped(Exception):
    """La lectura se paró a petición (`ZoneNameReader.stop`): no hay resultado que guardar."""


class ZoneNameReader(ABC):
    """Carteles de zona («Necrópolis de Limgrave») que salen en los tramos de explorar.

    Devuelve cuándo se entró en cada zona, en orden. Lista vacía = no se vio ninguno. Es lento
    (minutos en un vídeo de 1 h): se llama en segundo plano."""

    @property
    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def read(self, video: Path, output_dir: Optional[Path], chapters: VideoChapters,
             force: bool = False) -> List[ZoneEvent]:
        """`force`: leer otra vez aunque ya se hiciera (lo pide el usuario con el botón)."""

    def stop(self) -> None:
        """Deja la lectura en marcha (ya no hace falta): `read` acaba con `ReadingStopped`."""

    def notices(self, video: Path) -> List[int]:
        """Segundos de los avisos de misión ya leídos de este vídeo ([] si aún no se leyó)."""
        return []


class ChapterStore(ABC):
    """Guarda los capítulos editados de cada vídeo (None = nunca se guardaron)."""

    @abstractmethod
    def load(self, video: Path) -> Optional[VideoChapters]: ...

    @abstractmethod
    def save(self, video: Path, chapters: VideoChapters) -> None: ...


class AnalysisLocator(ABC):
    """¿Está analizado este vídeo? Devuelve la carpeta de salida con su análisis, o None."""

    @abstractmethod
    def locate(self, video: Path, output_dir: Optional[Path]) -> Optional[Path]: ...


class AnalysisReuser(ABC):
    """Prepara la salida con análisis ya hechos para que el motor no repita la parte lenta."""

    @abstractmethod
    def prepare(self, source: Path, output_dir: Path) -> List[str]:
        """Devuelve mensajes para el registro (uno por vídeo reutilizado)."""


class ThumbnailProvider(ABC):
    """Un fotograma pequeño de un vídeo (para reconocer cada Short en una lista), sin bloquear la UI."""

    @abstractmethod
    def request(self, video: Path, second: float, on_done: Callable[[Path, Optional[Path]], None]) -> None:
        """Llama a `on_done(vídeo, imagen)`; imagen None si no se pudo sacar."""


class LongThumbnailMaker(ABC):
    """Hace la miniatura del vídeo largo (1280×720, JPG). Lento (ffmpeg): llamarlo en segundo plano."""

    @abstractmethod
    def make(self, video: Path, plan: ThumbnailPlan, destination: Path) -> Path:
        """Escribe `destination` y lo devuelve. Lanza `OSError` si no se pudo."""


class SummaryThumbnailMaker(ABC):
    """Miniatura del resumen: la imagen de la serie con un rótulo («RESUMEN #2»). Rápido (Qt)."""

    @abstractmethod
    def make(self, base: Path, caption: str, destination: Path) -> Path:
        """Escribe `destination` (1280×720 JPG) y lo devuelve. Lanza `OSError` si no se pudo."""


class SystemShell(ABC):
    """Abrir archivos y carpetas con el programa predeterminado del sistema."""

    @abstractmethod
    def open_path(self, path: Path) -> None: ...


class DeathReader(ABC):
    """Busca las muertes del jugador en un vídeo (segundo en que sale cada cartel)."""

    @property
    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def known(self, video: Path) -> Optional[List[int]]:
        """Lo ya buscado (rápido); None si aún no se ha buscado."""

    @abstractmethod
    def read(self, video: Path) -> List[int]:
        """Lo busca (lento: llamar fuera del hilo de la UI)."""

    def menus(self, video: Path) -> List[Tuple[int, int]]:
        """Los tramos con menús vistos en la misma búsqueda (rápido; [] si aún no se ha buscado)."""
        return []

    def signs(self, video: Path) -> List[Tuple[float, str]]:
        """Los carteles grandes leídos en la misma búsqueda, `(segundo, texto)` (rápido)."""
        return []

    def results(self, video: Path) -> List[int]:
        """De lo de `known`, lo que es perder una partida: el golpe fue unos segundos antes."""
        return []

    def wins(self, video: Path) -> List[int]:
        """Los carteles de haber ganado una partida (rápido; [] si aún no se ha buscado)."""
        return []


class MissionReader(ABC):
    """Las misiones de un vídeo (título entre comillas al empezarlas). Todo es rápido menos `read`;
    listas vacías si aún no se han buscado los carteles o el juego no los pone así."""

    @abstractmethod
    def ready(self, video: Path) -> bool:
        """¿Está ya todo leído? (`read` no haría nada)."""

    @abstractmethod
    def read(self, video: Path) -> None:
        """Busca dónde se supera cada una (lento: fuera del hilo de la UI)."""

    @abstractmethod
    def missions(self, video: Path) -> List[Mission]: ...

    @abstractmethod
    def fails(self, video: Path) -> List[int]:
        """Fallos cuyo cartel no se leyó pero delata el reintento."""

    @abstractmethod
    def passes(self, video: Path) -> List[int]:
        """Segundos del cartel de misión superada."""

    @abstractmethod
    def skipped(self, video: Path) -> List[Tuple[int, int]]:
        """Lo que se empezó y se dejó enseguida (p. ej. cargar otra partida por error)."""


class MatchReader(ABC):
    """Las partidas de un vídeo de un juego en línea ([] si no va por partidas)."""

    @abstractmethod
    def read(self, video: Path, output_dir: Optional[Path]) -> List[Match]:
        """Lento la primera vez (lee unos fotogramas): fuera del hilo de la UI."""


class BackgroundTasks(ABC):
    """Hace un trabajo lento (red, navegador) fuera del hilo de la UI y avisa al terminar,
    ya en el hilo de la UI: `on_done(resultado, "")` o `on_done(None, mensaje de error)`."""

    @abstractmethod
    def run(self, work: Callable[[], T], on_done: Callable[[Optional[T], str], None]) -> None: ...


# --- YouTube -------------------------------------------------------------------------------
class PublishError(Exception):
    """Fallo al hablar con YouTube, con un mensaje que se puede enseñar tal cual al usuario."""


class PublishStopped(PublishError):
    """Un fallo que afecta a todo lo que queda por subir (cuota del día, permiso): no se sigue."""


class YouTubeAccount(ABC):
    """El canal del usuario. Todo lo que va a la red es lento: la app lo llama en segundo plano
    (`BackgroundTasks`). Los fallos llegan como `PublishError`."""

    @abstractmethod
    def has_client_secret(self) -> bool:
        """¿Está ya el archivo de credenciales de Google Cloud (se pone una sola vez)?"""

    @abstractmethod
    def install_client_secret(self, source: Path) -> None:
        """Copia el archivo de credenciales descargado de Google Cloud a la carpeta de la app."""

    @abstractmethod
    def is_authorized(self) -> bool:
        """¿Hay permiso guardado? (sin red: no comprueba que siga valiendo)."""

    @abstractmethod
    def connect(self) -> str:
        """Abre el navegador para dar permiso y devuelve el nombre del canal."""

    @abstractmethod
    def channel_name(self) -> str:
        """Nombre del canal con el permiso guardado."""

    @abstractmethod
    def disconnect(self) -> None:
        """Retira el permiso en Google y lo borra de este PC."""

    @abstractmethod
    def scheduled_videos(self) -> List[ScheduledVideo]:
        """Los últimos vídeos del canal con su fecha de publicación (para seguir el calendario)."""

    @abstractmethod
    def existing_video(self, video_id: str) -> ExistingVideo:
        """Título y fecha de un vídeo ya subido al canal (el vídeo completo subido a mano)."""

    def missing_videos(self, video_ids: Sequence[str]) -> List[str]:
        """Los de `video_ids` que ya no están en el canal (borrados en YouTube Studio)."""
        return []

    def channel_drafts(self) -> List[ChannelDraft]:
        """Los vídeos privados y sin fecha del canal (subidos a mano y sin terminar)."""
        return []

    @abstractmethod
    def video_thumbnail(self, video_id: str, destination: Path) -> Path:
        """Descarga la miniatura de un vídeo del canal (la más grande). Lanza `PublishError`."""

    @abstractmethod
    def previous_chapter(self, title: str) -> Optional[ExistingVideo]:
        """El capítulo anterior de la serie de `title` en el canal (con sus etiquetas), o None."""


class VideoUploader(ABC):
    """Sube un vídeo y devuelve su id de YouTube. Lo usa el proceso de subida, no la ventana."""

    @abstractmethod
    def upload(self, item: UploadItem, on_progress: Callable[[int, int], None]) -> str:
        """`on_progress(bytes enviados, bytes totales)`."""

    def channel_drafts(self) -> List[ChannelDraft]:
        """Los vídeos privados y sin fecha del canal (subidos a mano y sin terminar)."""
        return []

    def complete_draft(self, item: UploadItem) -> None:
        """Pone título, descripción, etiquetas y fecha a `item.video_id`. Antes comprueba que sigue
        siendo un borrador de ese archivo; si no, lanza `PublishError` sin tocar nada."""
        raise PublishError("Aquí no se pueden completar borradores.")

    @abstractmethod
    def set_thumbnail(self, video_id: str, image: Path) -> None:
        """Pone la miniatura de un vídeo ya subido. Lanza `PublishError` si YouTube no la acepta."""

    @abstractmethod
    def processing_states(self, video_ids: Sequence[str]) -> Dict[str, Optional[bool]]:
        """Por vídeo: True = YouTube ya lo procesó; False = aún no; None = falló (no se procesará).
        Todos en una llamada (1 unidad de cuota hasta 50 vídeos, no 1 por vídeo)."""

    @abstractmethod
    def find_playlists(self, target: PlaylistTarget) -> List[str]:
        """Ids de las listas del canal: la que se llama `target.name` o, sin nombre, las que
        contienen `target.long_id` y, si no está en ninguna, las del capítulo anterior
        (`target.previous_id`). Lanza `PublishError` si se pidió un nombre que no existe."""

    @abstractmethod
    def add_to_playlist(self, playlist_id: str, video_id: str) -> None:
        """Lanza `PublishError` si YouTube no deja (p. ej. permiso antiguo sin listas)."""


class FrameMaker(ABC):
    """Saca un fotograma de un vídeo como JPG (miniatura de Shorts y montajes)."""

    @abstractmethod
    def frame(self, video: Path, second: float, destination: Path) -> Optional[Path]: ...


class UploadRegistry(ABC):
    """Lo que ya se subió (para no subir dos veces lo mismo si se corta o se repite)."""

    @abstractmethod
    def get(self, file: Path) -> Optional[UploadRecord]: ...

    @abstractmethod
    def record(self, file: Path, record: UploadRecord) -> None: ...

    def forget(self, video_ids: Sequence[str]) -> int:
        """Olvida las subidas de esos vídeos (ya no están en YouTube); devuelve cuántas."""
        return 0

    def problem(self) -> str:
        """Por qué no se puede fiar de él ("" = bien). Con un registro ilegible no se sube nada:
        todo parecería sin subir y se subiría dos veces."""
        return ""


class PublishDraftStore(ABC):
    """Lo que el usuario preparó para publicar un vídeo (títulos, orden…), por vídeo."""

    @abstractmethod
    def load(self, video: Path) -> PublishDraft: ...

    @abstractmethod
    def save(self, video: Path, draft: PublishDraft) -> None: ...


class UploadJobFactory(ABC):
    """Convierte un plan de subida en un trabajo para el proceso de fondo."""

    @abstractmethod
    def job_for(self, items: Sequence[UploadItem], long_video: Optional[Path],
                playlist: PlaylistTarget = PlaylistTarget()) -> EngineJob: ...
