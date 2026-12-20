"""Analizadores de fotogramas (patrón Observer).

El decodificador lee el vídeo UNA sola vez y entrega cada fotograma
(escala de grises, baja resolución) a todos los analizadores registrados.
Cada analizador acumula una señal por segundo con valores entre 0 y 1.

Ninguno depende de un juego concreto: solo usan rasgos visuales comunes
(cambio de imagen, brillo, bandas negras de cine, HUD fijo y barras de vida horizontales).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Set, Tuple

import numpy as np


BarKey = int  # fila de la pantalla, cuantizada en `position_buckets` franjas
BOSS_ROW_BUCKETS = 30  # franjas por defecto: fila de la barra ≈ franja / 30 de la altura


class FrameAnalyzer(ABC):
    """Recibe fotogramas y produce una señal por segundo (media de 0 a 1)."""

    name: str = "base"

    def __init__(self) -> None:
        self._sums: Dict[int, float] = defaultdict(float)
        self._counts: Dict[int, int] = defaultdict(int)

    def feed(self, frame: np.ndarray, timestamp: float) -> None:
        second = int(timestamp)
        self._sums[second] += self._measure(frame)
        self._counts[second] += 1

    def per_second(self, length: int) -> List[float]:
        return [round(self._sums[s] / self._counts[s], 4) if self._counts.get(s) else 0.0
                for s in range(length)]

    def absorb(self, later: "FrameAnalyzer") -> None:
        """Junta lo que vio otro analizador del mismo tipo con el tramo SIGUIENTE del vídeo
        (el análisis se reparte en trozos que se decodifican a la vez)."""
        for second, value in later._sums.items():
            self._sums[second] += value
        for second, count in later._counts.items():
            self._counts[second] += count

    @abstractmethod
    def _measure(self, frame: np.ndarray) -> float:
        """Valor de 0 a 1 para un fotograma."""


class SceneChangeAnalyzer(FrameAnalyzer):
    """Cuánto cambia la imagen respecto al fotograma anterior (0 = igual, 1 = totalmente distinta)."""

    name = "scene"

    def __init__(self) -> None:
        super().__init__()
        self._previous: Optional[np.ndarray] = None
        self._first: Optional[Tuple[float, np.ndarray]] = None   # para unir con el trozo anterior

    def feed(self, frame: np.ndarray, timestamp: float) -> None:
        if self._first is None:
            self._first = (timestamp, frame.astype(np.int16))
        super().feed(frame, timestamp)

    def _measure(self, frame: np.ndarray) -> float:
        current = frame.astype(np.int16)
        previous, self._previous = self._previous, current
        if previous is None:
            return 0.0
        return _change(previous, current)

    def absorb(self, later: "FrameAnalyzer") -> None:
        """El primer fotograma del trozo siguiente contó 0 (no tenía anterior): ahora sí lo tiene."""
        assert isinstance(later, SceneChangeAnalyzer)
        super().absorb(later)
        if self._previous is not None and later._first is not None:
            timestamp, frame = later._first
            self._sums[int(timestamp)] += _change(self._previous, frame)
        if later._previous is not None:
            self._previous = later._previous


def _change(previous: np.ndarray, current: np.ndarray) -> float:
    # Diferencia media de brillo normalizada; x4 para que un cambio fuerte se acerque a 1.
    return float(min(1.0, np.abs(current - previous).mean() / 255.0 * 4))


class BrightnessAnalyzer(FrameAnalyzer):
    """Brillo medio de la imagen (0 = negro, 1 = blanco).

    Sirve para detectar fogonazos blancos y fundidos a negro, que en casi todos
    los juegos marcan el final de un golpe de gracia o un cambio de escena.
    """

    name = "brightness"

    def _measure(self, frame: np.ndarray) -> float:
        return float(frame.mean() / 255.0)


class LetterboxAnalyzer(FrameAnalyzer):
    """Detecta bandas negras arriba y abajo (formato cine), típicas de las cinemáticas.

    Tolera pequeños elementos dentro de las bandas (botón de saltar, marcas de agua)
    exigiendo que casi toda la fila sea negra, no toda.

    Además, para no confundir el fondo oscurecido de un menú o ventana modal:
      - las bandas deben ser negro casi PURO (`pure_ratio` de píxeles <= `pure_level`):
        un fondo oscurecido aún deja ver la imagen de detrás;
      - debe haber un borde NÍTIDO y recto entre al menos una banda y la imagen: las
        bandas de cine son un corte limpio, el fondo de un modal se funde poco a poco.
    """

    name = "letterbox"

    def __init__(self, band: float = 0.06, dark_level: int = 24,
                 dark_ratio: float = 0.97, content_level: int = 30,
                 max_band: float = 0.25, edge_step: int = 8, min_sharpness: float = 0.5,
                 pure_level: int = 6, pure_ratio: float = 0.95) -> None:
        super().__init__()
        self._band = band
        self._dark_level = dark_level
        self._dark_ratio = dark_ratio
        self._content_level = content_level
        self._max_band = max_band
        self._edge_step = edge_step
        self._min_sharpness = min_sharpness
        self._pure_level = pure_level
        self._pure_ratio = pure_ratio

    def _measure(self, frame: np.ndarray) -> float:
        h = frame.shape[0]
        band = max(2, int(h * self._band))
        top, bottom = frame[:band], frame[-band:]
        middle = frame[int(h * 0.3): int(h * 0.7)]
        dark_top = (top < self._dark_level).mean() >= self._dark_ratio
        dark_bottom = (bottom < self._dark_level).mean() >= self._dark_ratio
        # Si el centro también es negro es un fundido a negro, no una cinemática.
        has_content = middle.mean() > self._content_level
        if not (dark_top and dark_bottom and has_content):
            return 0.0
        # Bandas de cine: negro PURO y uniforme. Un fondo oscurecido deja ver algo.
        pure = min((top <= self._pure_level).mean(), (bottom <= self._pure_level).mean())
        if pure < self._pure_ratio:
            return 0.0
        sharp = max(self._edge_sharpness(frame), self._edge_sharpness(frame[::-1]))
        return 1.0 if sharp >= self._min_sharpness else 0.0

    def _edge_sharpness(self, frame: np.ndarray) -> float:
        """Fracción del ancho con un salto brusco de brillo donde termina la banda (desde el borde)."""
        h = frame.shape[0]
        limit = int(h * self._max_band)
        medians = np.median(frame[:limit + 2], axis=1)
        lit = np.flatnonzero(medians > self._dark_level)
        if lit.size == 0:
            return 0.0
        end = int(lit[0])  # primera fila con contenido (la mediana ignora textos y marcas)
        if end < 2 or end > limit:
            return 0.0
        inside = frame[end - 2].astype(np.int16)
        content = frame[min(end + 1, h - 1)].astype(np.int16)
        return float(((content - inside) > self._edge_step).mean())


class FixedEdgesAnalyzer(FrameAnalyzer):
    """Qué parte de los bordes de la imagen sigue en el mismo sitio `lag` segundos después.

    - Jugando, el HUD (mapa, iconos, vida, textos) no se mueve aunque el fondo cambie:
      valor medio (~0,4-0,55 en el vídeo de prueba).
    - En un menú o aviso casi todo está quieto: valor alto (~0,6-0,95).
    - En una cinemática, con o sin bandas negras, no hay HUD y la imagen cambia: valor
      bajo (~0,05-0,2).

    Los píxeles con borde en casi todo el vídeo (≥ 97 %: marcas de agua, UID del jugador)
    se ignoran, porque también están en las cinemáticas. El HUD no llega a tanto: siempre
    hay menús, cargas o cinemáticas (en `nte 1` el HUD más fijo estaba en ~50 %). Por eso el cálculo se hace al final:
    se guardan los bordes de cada fotograma comprimidos (1 bit por bloque de `pool` px).

    De paso mide `corner_ui`: en la esquina con más bordes fijos (cada esquina ocupa
    `corner_width` x `corner_height` de la pantalla), qué parte está fija. En una
    conversación dentro del juego los botones del diálogo (auto, saltar, registro…) se
    quedan quietos en una esquina; en una cinemática no hay nada, o un solo icono.

    Y mide `hud`: qué parte del HUD del vídeo se ve en cada segundo. El HUD son los bloques
    con borde en al menos `hud_ratio` de los fotogramas (y menos de `always_ratio`: eso es
    marca de agua). Jugando se ve casi entero (~0,8-1); en una cinemática no está (~0-0,3),
    aunque sea oscura y de planos quietos (GTA 3: sin bandas, apenas cortes detectables y con
    los bordes fijos altos porque nada se mueve). Un vídeo sin HUD tiene muy pocos bloques así
    y da todo ceros (`hud_min_blocks`).
    """

    name = "fixed_edges"
    corner_name = "corner_ui"
    hud_name = "hud"

    def __init__(self, lag: float = 2.0, edge_step: int = 40, pool: int = 4,
                 always_ratio: float = 0.97, min_edges: int = 20,
                 corner_width: float = 0.30, corner_height: float = 0.12,
                 hud_ratio: float = 0.35, hud_min_blocks: int = 20) -> None:
        super().__init__()
        self._lag = lag
        self._edge_step = edge_step
        self._pool = pool
        self._always_ratio = always_ratio
        self._min_edges = min_edges
        self._corner_width = corner_width
        self._corner_height = corner_height
        self._hud_ratio = hud_ratio
        self._hud_min_blocks = hud_min_blocks
        self._hud_sums: Dict[int, float] = defaultdict(float)
        self._frames: List[Tuple[float, np.ndarray]] = []
        self._shape: Optional[Tuple[int, int]] = None
        self._corner_sums: Dict[int, float] = defaultdict(float)
        self._computed = False

    def feed(self, frame: np.ndarray, timestamp: float) -> None:
        edges = self._edges(frame)
        self._shape = edges.shape
        self._frames.append((timestamp, np.packbits(edges)))

    def _measure(self, frame: np.ndarray) -> float:  # no se usa: feed() está sobrescrito
        raise NotImplementedError

    def absorb(self, later: "FrameAnalyzer") -> None:
        assert isinstance(later, FixedEdgesAnalyzer)
        self._frames.extend(later._frames)      # se calcula al final, con todo el vídeo
        self._shape = self._shape or later._shape
        self._computed = False

    def per_second(self, length: int) -> List[float]:
        if len(self._frames) < 2 or self._shape is None:
            return [0.0] * length
        self._compute()
        return super().per_second(length)

    def corner_ui_per_second(self, length: int) -> List[float]:
        """0-1 por segundo: parte fija de la esquina más "con botones" (ver la clase)."""
        if len(self._frames) < 2 or self._shape is None:
            return [0.0] * length
        self._compute()
        return [round(self._corner_sums[s] / self._counts[s], 4) if self._counts.get(s) else 0.0
                for s in range(length)]

    def hud_per_second(self, length: int) -> List[float]:
        """0-1 por segundo: qué parte del HUD del vídeo se ve (ver la clase)."""
        if len(self._frames) < 2 or self._shape is None:
            return [0.0] * length
        self._compute()
        return [round(self._hud_sums[s] / self._counts[s], 4) if self._counts.get(s) else 0.0
                for s in range(length)]

    def _compute(self) -> None:
        if self._computed:
            return
        self._computed = True
        total = self._edge_totals()
        always = total >= self._always_ratio * len(self._frames)
        hud = (total >= self._hud_ratio * len(self._frames)) & ~always
        hud_blocks = int(hud.sum())
        corners = self._corner_slices()
        step = self._frames[1][0] - self._frames[0][0]
        lag = max(1, round(self._lag / step)) if step > 0 else 1
        for i in range(lag, len(self._frames)):
            timestamp, packed = self._frames[i]
            now = self._unpack(packed) & ~always
            fixed = now & self._unpack(self._frames[i - lag][1])
            count, kept = int(now.sum()), int(fixed.sum())
            second = int(timestamp)
            self._sums[second] += kept / count if count >= self._min_edges else 0.0
            self._corner_sums[second] += max(float(fixed[rows, cols].mean()) for rows, cols in corners)
            if hud_blocks >= self._hud_min_blocks:
                self._hud_sums[second] += int((now & hud).sum()) / hud_blocks
            self._counts[second] += 1

    def _corner_slices(self) -> List[Tuple[slice, slice]]:
        h, w = self._shape
        ch, cw = max(1, round(h * self._corner_height)), max(1, round(w * self._corner_width))
        return [(slice(0, ch), slice(0, cw)), (slice(0, ch), slice(w - cw, w)),
                (slice(h - ch, h), slice(0, cw)), (slice(h - ch, h), slice(w - cw, w))]

    def _edge_totals(self) -> np.ndarray:
        """En cuántos fotogramas tiene borde cada bloque."""
        total = np.zeros(self._shape, np.int32)
        for _, packed in self._frames:
            total += self._unpack(packed)
        return total

    def _unpack(self, packed: np.ndarray) -> np.ndarray:
        size = self._shape[0] * self._shape[1]
        return np.unpackbits(packed, count=size).reshape(self._shape).astype(bool)

    def _edges(self, frame: np.ndarray) -> np.ndarray:
        """Mapa de bordes reducido: un bloque de `pool`x`pool` px tiene borde si alguno de sus píxeles lo tiene."""
        p = self._pool
        h, w = (frame.shape[0] // p) * p, (frame.shape[1] // p) * p
        img = frame[:h, :w].astype(np.int16)
        edges = np.zeros((h, w), bool)
        edges[:, 1:] |= np.abs(np.diff(img, axis=1)) > self._edge_step
        edges[1:, :] |= np.abs(np.diff(img, axis=0)) > self._edge_step
        return edges.reshape(h // p, p, w // p, p).any(axis=(1, 3))


class BossBarAnalyzer(FrameAnalyzer):
    """Detecta una barra de vida larga y horizontal, centrada, arriba o abajo de la pantalla.

    1. En cada fotograma busca, en la franja superior (0-13 %) y la inferior (80-97 %),
       filas con un borde horizontal continuo (fuerte contraste con la fila de encima)
       que ocupe entre `min_width` y `max_width` del ancho y esté centrado. Mide el borde
       del contenedor, así que funciona aunque la barra esté casi vacía.
       - El borde debe ser casi CONTINUO (`min_fill`): el texto también genera bordes
         largos, pero llenos de huecos entre letras.
       - La barra debe ser FINA: a `min_thickness`-`max_thickness` px (a 360p) tiene que
         haber un borde de polaridad opuesta que cubra casi el mismo tramo. Las cajas
         de tutorial, filas de menú o paneles son gruesos, y un borde suelto del
         escenario no tiene pareja.
       - `max_width` deja fuera filas de menú y marcos que cruzan casi toda la pantalla.
    2. PERSISTENCIA: una barra solo cuenta si la misma fila (±1) aparece en al menos
       `persist_ratio` de los fotogramas de una ventana de `persist_window` segundos.
       Un borde que aparece en fotogramas sueltos no es una barra.
    3. HUD: descarta las barras repartidas por casi TODO el vídeo (presentes en más de
       `hud_block_ratio` de los bloques de tiempo; bloques de `hud_block` s, o más
       cortos en vídeos breves para tener al menos `hud_min_blocks`): la vida/estamina
       del jugador.
       Un combate de jefe, aunque sea largo, ocupa solo una parte del vídeo.
    """

    name = "boss_bar"

    def __init__(self, bands: Tuple[Tuple[float, float], ...] = ((0.0, 0.13), (0.80, 0.97)),
                 edge_threshold: int = 22, min_width: float = 0.22, max_width: float = 0.65,
                 center_tolerance: float = 0.12, max_gap: float = 0.015,
                 min_fill: float = 0.85, min_thickness: int = 2, max_thickness: int = 8,
                 pair_coverage: float = 0.6, persist_window: float = 10.0,
                 persist_ratio: float = 0.5, hud_block: float = 600.0, hud_min_blocks: int = 10,
                 hud_block_presence: float = 0.05, hud_block_ratio: float = 0.8,
                 position_buckets: int = BOSS_ROW_BUCKETS) -> None:
        super().__init__()
        self._bands = bands
        self._edge_threshold = edge_threshold
        self._min_width = min_width
        self._max_width = max_width
        self._center_tolerance = center_tolerance
        self._max_gap = max_gap
        self._min_fill = min_fill
        self._min_thickness = min_thickness
        self._max_thickness = max_thickness
        self._pair_coverage = pair_coverage
        self._persist_window = persist_window
        self._persist_ratio = persist_ratio
        self._hud_block = hud_block
        self._hud_min_blocks = hud_min_blocks
        self._hud_block_presence = hud_block_presence
        self._hud_block_ratio = hud_block_ratio
        self._buckets = position_buckets
        self._frames: List[Tuple[float, Set[BarKey]]] = []
        self._result: Optional[List[Tuple[float, Set[BarKey]]]] = None
        self._hud: Set[BarKey] = set()

    # --- entrada -----------------------------------------------------------------
    def feed(self, frame: np.ndarray, timestamp: float) -> None:
        self._frames.append((float(timestamp), self._find_bars(frame)))
        self._result = None

    def _measure(self, frame: np.ndarray) -> float:  # no se usa: feed() está sobrescrito
        return 1.0 if self._find_bars(frame) else 0.0

    def absorb(self, later: "FrameAnalyzer") -> None:
        assert isinstance(later, BossBarAnalyzer)
        self._frames.extend(later._frames)      # los filtros temporales miran el vídeo entero
        self._result = None

    # --- salida ------------------------------------------------------------------
    def per_second(self, length: int) -> List[float]:
        sums: Dict[int, int] = defaultdict(int)
        counts: Dict[int, int] = defaultdict(int)
        for t, bars in self._boss_bars():
            counts[int(t)] += 1
            sums[int(t)] += 1 if bars else 0
        return [round(sums[s] / counts[s], 4) if counts.get(s) else 0.0 for s in range(length)]

    def rows_per_second(self, length: int) -> List[int]:
        """Fila (franja) más frecuente de la barra de jefe en cada segundo; -1 si no hay."""
        votes: Dict[int, Counter] = defaultdict(Counter)
        for t, bars in self._boss_bars():
            votes[int(t)].update(bars)
        return [votes[s].most_common(1)[0][0] if votes.get(s) else -1 for s in range(length)]

    def seen_rows_per_second(self, length: int) -> List[int]:
        """Como `rows_per_second`, pero SIN el filtro de persistencia (sí sin HUD).

        Recoge apariciones breves de la barra (p. ej. entre menús de pausa o en los
        últimos golpes). No sirve para decidir si hay combate, solo para alargar uno
        ya detectado hasta su final real.
        """
        self._boss_bars()  # calcula el HUD
        votes: Dict[int, Counter] = defaultdict(Counter)
        for t, bars in self._frames:
            votes[int(t)].update(bars - self._hud)
        return [votes[s].most_common(1)[0][0] if votes.get(s) else -1 for s in range(length)]

    def _boss_bars(self) -> List[Tuple[float, Set[BarKey]]]:
        if self._result is None:
            persistent = self._persistent()
            self._hud = self._hud_rows(persistent)
            self._result = [(t, bars - self._hud) for t, bars in persistent]
        return self._result

    # --- filtros temporales ------------------------------------------------------
    def _persistent(self) -> List[Tuple[float, Set[BarKey]]]:
        """Conserva solo las filas que se repiten (±1) en buena parte de una ventana.

        Se mira la ventana que termina en el fotograma y la que empieza en él: así el
        primer y el último segundo de un combate (el remate) no se pierden.
        """
        frames = self._frames
        if not frames:
            return []
        times = np.array([t for t, _ in frames])
        presence = np.zeros((len(frames) + 1, self._buckets + 2), np.int32)  # columna = fila + 1
        for i, (_, bars) in enumerate(frames, start=1):
            for r in bars:
                presence[i, max(0, r): min(self._buckets + 2, r + 3)] = 1  # r-1, r, r+1
        cumulative = presence.cumsum(axis=0)
        starts = np.searchsorted(times, times - self._persist_window, side="left")
        ends = np.searchsorted(times, times + self._persist_window, side="right")
        out: List[Tuple[float, Set[BarKey]]] = []
        for i, (t, bars) in enumerate(frames):
            keep = set()
            for r in bars:
                col = r + 1
                before = (cumulative[i + 1, col] - cumulative[starts[i], col]) / (i + 1 - starts[i])
                after = (cumulative[ends[i], col] - cumulative[i, col]) / (ends[i] - i)
                if max(before, after) >= self._persist_ratio:
                    keep.add(r)
            out.append((t, keep))
        return out

    def _hud_rows(self, frames: List[Tuple[float, Set[BarKey]]]) -> Set[BarKey]:
        """Filas presentes en casi todos los bloques de tiempo del vídeo (HUD fijo)."""
        if not frames:
            return set()
        duration = frames[-1][0] + 1
        block = max(self._persist_window, min(self._hud_block, duration / self._hud_min_blocks))
        per_block: Dict[int, Counter] = defaultdict(Counter)
        sizes: Counter = Counter()
        for t, bars in frames:
            b = int(t // block)
            sizes[b] += 1
            per_block[b].update({r + d for r in bars for d in (-1, 0, 1)})
        present: Counter = Counter()
        for b, rows in per_block.items():
            present.update(r for r, n in rows.items() if n >= self._hud_block_presence * sizes[b])
        return {r for r, n in present.items() if n > self._hud_block_ratio * len(sizes)}

    # --- detección por fotograma --------------------------------------------------
    def _find_bars(self, frame: np.ndarray) -> Set[BarKey]:
        h, w = frame.shape
        img = frame.astype(np.int16)
        found: Set[BarKey] = set()
        for start, end in self._bands:
            r0, r1 = max(2, int(h * start)), min(h - 2, int(h * end))
            if r1 <= r0:
                continue
            diffs = img[r0:r1] - img[r0 - 2:r1 - 2]
            for offset, diff in enumerate(diffs):
                run = self._bar_in_row(np.abs(diff) > self._edge_threshold, w)
                if run is None:
                    continue
                s, length = run
                sign = 1 if diff[s:s + length].mean() >= 0 else -1
                if self._is_thin(img, r0 + offset, s, length, sign):
                    found.add((r0 + offset) * self._buckets // h)
        return found

    def _bar_in_row(self, row: np.ndarray, width: int) -> Optional[Tuple[int, int]]:
        if row.sum() < self._min_width * width:
            return None
        start, length = _longest_run(row, int(self._max_gap * width))
        if not self._min_width * width <= length <= self._max_width * width:
            return None
        if row[start:start + length].mean() < self._min_fill:
            return None  # borde con muchos huecos: texto, no una barra
        center = (start + length / 2) / width
        return (start, length) if abs(center - 0.5) <= self._center_tolerance else None

    def _is_thin(self, img: np.ndarray, y: int, start: int, length: int, sign: int) -> bool:
        """¿Hay, a `min_thickness`-`max_thickness` px, el borde contrario de la misma barra?"""
        h = img.shape[0]
        for dy in range(self._min_thickness, self._max_thickness + 1):
            for yy in (y + dy, y - dy):
                if 2 <= yy < h:
                    diff = img[yy, start:start + length] - img[yy - 2, start:start + length]
                    if (diff * -sign > self._edge_threshold).mean() >= self._pair_coverage:
                        return True
        return False


def _longest_run(row: np.ndarray, max_gap: int) -> Tuple[int, int]:
    """Tramo continuo de True más largo, permitiendo huecos de hasta `max_gap` píxeles."""
    idx = np.flatnonzero(row)
    if idx.size == 0:
        return 0, 0
    breaks = np.flatnonzero(np.diff(idx) > max_gap + 1)
    starts = np.concatenate(([idx[0]], idx[breaks + 1]))
    ends = np.concatenate((idx[breaks], [idx[-1]]))
    lengths = ends - starts + 1
    best = int(lengths.argmax())
    return int(starts[best]), int(lengths[best])
