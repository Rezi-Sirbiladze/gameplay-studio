"""Transiciones del montaje mientras aún se hacen los trozos (ronda 9, 16 dic).

La transición k funde el final del trozo k con el principio del k+1: se puede hacer en cuanto
esos dos están. Antes se esperaba a tener TODOS los trozos (~15 s más en el resumen de nte 1,
casi todo arrancar ffmpeg y el codificador, poco trabajo para la CPU). Ahora se lanzan en
segundo plano, en grupos, mientras los demás trozos siguen.

No sabe nada de ffmpeg: recibe `work(ks)`, que hace las transiciones `ks`.
"""
from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable, List, Optional, Sequence

Report = Callable[[int, int], None]   # (hechas, total)


class PairScheduler:
    """`ready(i)` cuando el trozo i está; `finish()` al acabar todos los trozos."""

    def __init__(self, count: int, batch: int, work: Callable[[Sequence[int]], None], workers: int = 1) -> None:
        self._total = max(0, count - 1)
        self._batch = max(1, batch)
        self._work = work
        self._lock = threading.Condition()
        self._pieces: set = set()
        self._queued: List[int] = []
        self._futures: List[Future] = []
        self._done = 0
        self._report: Optional[Report] = None
        self._pool = ThreadPoolExecutor(max_workers=max(1, workers))

    @property
    def total(self) -> int:
        return self._total

    def ready(self, piece: int) -> None:
        with self._lock:
            self._pieces.add(piece)
            for k in (piece - 1, piece):
                if 0 <= k < self._total and k in self._pieces and k + 1 in self._pieces:
                    self._queued.append(k)
            while len(self._queued) >= self._batch:
                self._submit()

    def finish(self, report: Optional[Report] = None) -> None:
        """Lanza lo que quede, espera a todas y avisa de cada una que acaba con `report`.
        Lanza el primer error de cualquiera de ellas."""
        with self._lock:
            self._report = report
            if report and self._done:
                report(self._done, self._total)
            while self._queued:
                self._submit()
            futures = list(self._futures)
        try:
            for future in futures:
                future.result()
        finally:
            self._pool.shutdown(wait=True)

    def cancel(self) -> None:
        """Deja de lanzar y espera a las que ya iban (p. ej. hay que rehacer los trozos)."""
        with self._lock:
            self._queued.clear()
        self._pool.shutdown(wait=True, cancel_futures=True)

    def _submit(self) -> None:
        ordered = sorted(self._queued)
        group, self._queued = ordered[:self._batch], ordered[self._batch:]
        self._futures.append(self._pool.submit(self._run, group))

    def _run(self, group: Sequence[int]) -> None:
        self._work(group)
        with self._lock:
            self._done += len(group)
            if self._report:
                self._report(self._done, self._total)
