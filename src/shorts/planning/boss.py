"""Clip de un combate contra un jefe: los últimos trozos de combate + el golpe de gracia.

Lógica pura (sin ffmpeg), testeable. Reglas genéricas (no dependen del juego):

* **Trozos de combate**: segundos con la barra del jefe a la vista y la imagen en
  movimiento. Huecos cortos SIN barra pero CON movimiento (ataques especiales, la barra
  tapada por efectos) siguen siendo combate; una imagen quieta (menú de pausa) o una
  cinemática parten el trozo. Los trozos muy cortos se descartan (falsos avistamientos),
  y para rellenar hacia atrás solo se usan trozos de varios segundos, sin sus últimos
  segundos (la animación del menú que interrumpió el combate deja ver la barra).
* **Golpe de gracia**: tras la última barra, la animación de muerte. Termina:
  - antes de un menú/aviso (imagen quieta), quitando también el segundo de su animación
    de entrada; o antes de una cinemática o un fogonazo blanco;
  - antes de un fundido a negro de varios segundos (un segundo negro suelto es un corte
    de cámara del propio remate y NO corta);
  - o, si la escena se oscurece pasados unos segundos (la muerte del jefe suele acabar
    en un oscurecimiento), justo DESPUÉS de ese oscurecimiento.
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

from ..analysis import VideoSignals
from ..config import DetectionSettings
from ..detection import Interval
from .models import Clip, ClipKind, Segment


class BossClipBuilder:
    def __init__(self, settings: DetectionSettings, clip_duration: int) -> None:
        self._d = settings
        self._duration = clip_duration

    def build(self, fight: Interval, active: Sequence[bool], signals: VideoSignals) -> Clip:
        """Últimos trozos de combate (saltando menús) + golpe de gracia."""
        runs = self.fight_runs(fight, active, signals)
        if not runs:
            return Clip(ClipKind.BOSS, max(0, fight.end - self._duration), fight.end)
        fight_end = runs[-1][1]
        finisher_end = self.finisher_end(fight_end, signals)
        budget = self._duration - (finisher_end - fight_end)
        fillers = self._fillers(runs[:-1])
        segments: List[Segment] = []
        for start, end in reversed([*fillers, runs[-1]]):
            if budget <= 0 or (segments and budget < self._d.boss_fill_min_part):
                break  # mejor un Short algo más corto que un fragmento de un par de segundos
            take = min(budget, end - start)
            segments.append((end - take, end))
            budget -= take
        # El último trozo se une con el remate (son contiguos).
        segments[0] = (segments[0][0], finisher_end)
        return Clip.from_segments(ClipKind.BOSS, segments)

    def _fillers(self, runs: Sequence[Tuple[int, int]]) -> List[Tuple[int, int]]:
        """Trozos para rellenar hacia atrás: sin sus últimos segundos (un trozo termina porque
        el combate se interrumpió, normalmente al abrir un menú) y solo si siguen siendo largos."""
        trimmed = [(start, end - self._d.boss_fill_trim) for start, end in runs]
        return [(start, end) for start, end in trimmed if end - start >= self._d.boss_fill_min_part]

    # --- trozos de combate -------------------------------------------------------------
    def fight_runs(self, fight: Interval, active: Sequence[bool],
                   signals: VideoSignals) -> List[Tuple[int, int]]:
        """Trozos del combate con la barra a la vista y la imagen en movimiento (no menús)."""
        runs: List[List[int]] = []
        broken = True  # ¿hubo un menú/cinemática desde el último avistamiento?
        for second in range(fight.start, fight.end):
            if not self._moving(second, signals):
                broken = True
                continue
            if not self._bar_seen(second, fight, active, signals):
                continue
            if runs and not broken and second - runs[-1][1] <= self._d.boss_part_gap:
                runs[-1][1] = second + 1
            else:
                runs.append([second, second + 1])
            broken = False
        return [(a, b) for a, b in runs if b - a >= self._d.boss_min_part]

    def _moving(self, second: int, signals: VideoSignals) -> bool:
        return not (self._static(second, signals) or self._in_cinematic(second, signals))

    @staticmethod
    def _bar_seen(second: int, fight: Interval, active: Sequence[bool], signals: VideoSignals) -> bool:
        if second < len(active) and active[second]:
            return True
        seen = signals.boss_seen_row
        return (fight.row is not None and second < len(seen) and seen[second] >= 0
                and abs(seen[second] - fight.row) <= 1)

    # --- golpe de gracia ---------------------------------------------------------------
    def finisher_end(self, fight_end: int, signals: VideoSignals) -> int:
        """Segundo (exclusivo) en que termina el remate, como mucho `boss_tail` s tras la barra."""
        limit = min(fight_end + self._d.boss_tail, signals.duration)
        second = fight_end
        while second < limit:
            if self._static(second, signals):
                # Menú o aviso: su animación de entrada (imagen en movimiento) también fuera.
                return max(fight_end, second - self._d.dead_lead)
            if (self._in_cinematic(second, signals)
                    or self._light(second, signals) > self._d.boss_flash_bright):
                return second
            if self._black_run(second, signals) >= self._d.boss_black_min:
                return second
            if (second - fight_end >= self._d.boss_finisher_min
                    and self._light(second, signals) < self._d.boss_dip_dark):
                return min(limit, self._dip_end(second, signals))
            second += 1
        return limit

    def _black_run(self, second: int, signals: VideoSignals) -> int:
        """Segundos seguidos de negro puro a partir de `second`."""
        run = 0
        while self._light(second + run, signals) < self._d.boss_flash_dark:
            run += 1
        return run

    def _dip_end(self, second: int, signals: VideoSignals) -> int:
        """Fin (exclusivo) del oscurecimiento que empieza en `second`."""
        while self._light(second, signals) < self._d.boss_dip_dark:
            second += 1
        return second

    # --- señales -----------------------------------------------------------------------
    def _static(self, second: int, signals: VideoSignals) -> bool:
        return second < len(signals.scene) and signals.scene[second] < self._d.boss_static_scene

    @staticmethod
    def _in_cinematic(second: int, signals: VideoSignals) -> bool:
        return second < len(signals.letterbox) and signals.letterbox[second] >= 0.5

    @staticmethod
    def _light(second: int, signals: VideoSignals) -> float:
        """Brillo medio 0-1; sin dato se asume normal (0.5) para no cortar nada."""
        return signals.brightness[second] if second < len(signals.brightness) else 0.5
