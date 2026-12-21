"""Montaje «de verdad»: efectos por trozo y transiciones entre trozos.

Recibe los trozos ya codificados en horizontal (todos con el mismo tamaño y fps) y los monta
POR PARTES, cada parte con su propio ffmpeg (memoria acotada, varias a la vez y con progreso):

1. Efectos de cada trozo → su «cuerpo» y, aparte, su primer y último medio segundo (lo que
   se come la transición). Un ffmpeg por trozo.
2. Cada transición: el final de un trozo fundido con el principio del siguiente. Un ffmpeg
   corto por transición.
3. Unir cuerpos y transiciones en orden sin recodificar el vídeo (solo el audio, que va en
   PCM en las partes para que no haya chasquidos en las uniones).

(La 0.25.0 lo hacía en UNA pasada con todos los trozos abiertos a la vez: con 25 trozos a
1440p tardaba muchísimo, acumulaba fotogramas en memoria y no se veía ningún progreso.)

Qué lleva:

- Por trozo (`PieceEffects`): cámara lenta en un tramo (vídeo con `setpts`, audio con
  `atempo`), zoom de impacto al entrar (`scale` por fotograma y `crop`), destello blanco
  (`fade` blanco), rótulo con nombre (`drawtext` + raya de color) y retoque de color
  (`eq` + esquinas oscuras: una máscara fija `esquinas.png` encima, ver `_vignette`).
- Entre trozos (`MontageLook`): `xfade` con la transición que toque (varían: barrido,
  deslizar, círculo, fundido a negro…) y `acrossfade` en el audio, para que no haya cortes
  secos ni de imagen ni de sonido.
- Al principio, el título del montaje en grande; al final, fundido a negro.

Los textos van en archivos (`textfile`) y la fuente se copia a la carpeta de trabajo: ffmpeg se
ejecuta desde ahí con rutas relativas (en Windows «C:» rompe la sintaxis de los filtros).
Las funciones que construyen el grafo son puras (se prueban sin ffmpeg).
"""
from __future__ import annotations

import contextlib
import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple, Union

from ..ffmpeg import FFmpeg, FFmpegError
from ..gpu_decode import GpuDecoder
from .color_luts import grade_expressions, screen_expression
from .encoders import VideoEncoder
from .pair_scheduler import PairScheduler
from .renderer import partial_path

FONT_NAME = "fuente.ttf"          # copia de la fuente en la carpeta de trabajo
SLOW_FACTOR = 2.0                 # cámara lenta = a mitad de velocidad
PUNCH_ZOOM = 0.12                 # zoom de impacto: entra un 12 % más cerca y se abre
PUNCH_SECONDS = 0.45
FLASH_SECONDS = 0.22
TITLE_SECONDS = 3.2               # cuánto se ve un rótulo (con su entrada y salida)
INTRO_SECONDS = 2.8               # el título del montaje, al principio
CUT_AUDIO_FADE = 0.03             # s de fundido de audio en cada corte seco
GRADE_SOFT, GRADE_STRONG = "suave", "intenso"
VIGNETTE_ANGLES = {GRADE_SOFT: "PI/5", GRADE_STRONG: "PI/6"}   # esquinas oscuras de cada color
VIGNETTE_FILE = "esquinas.png"    # su máscara, en la carpeta de trabajo
FALLBACK_TRANSITION = "fade"      # si el ffmpeg no tiene la transición pedida
GLOW_OPACITY = 0.35               # brillo (resplandor) del color intenso
GLOW_SCALE = 8                   # el resplandor se calcula a 1/8 del tamaño (es borroso: no se nota)
COOL_U, COOL_V = 7, 5            # cuánto más azul y menos rojo (color frío)
GRADE_CONTRAST, GRADE_SATURATION = 1.12, 1.22   # color intenso: más contraste y saturación
GRADE_BRIGHTNESS, GRADE_GAMMA = 0.03, 1.08      # ...algo más de luz
ACCENT = "0xf4a62a"               # ámbar de la app


@dataclass(frozen=True)
class PieceEffects:
    slow: Optional[Tuple[float, float]] = None   # (desde, hasta) en s del trozo, a cámara lenta
    punch: bool = False                          # zoom de impacto al entrar
    flash: bool = False                          # destello blanco al entrar
    title: str = ""                              # rótulo abajo a la izquierda (p. ej. el jefe)
    title_delay: float = 0.4                     # cuándo aparece (s desde el inicio del trozo)


@dataclass(frozen=True)
class MontageLook:
    transitions: Tuple[str, ...] = ("fade",)     # nombres de `xfade`, se van alternando
    transition: float = 0.5                      # s que dura cada transición
    grade: str = GRADE_SOFT                      # retoque de color: suave | intenso | "" (ninguno)
    intro_title: str = ""                        # título grande al principio
    intro_subtitle: str = ""
    intro_fade: float = 0.4                      # entrada desde negro
    outro_fade: float = 0.8                      # salida a negro


@dataclass(frozen=True)
class PieceSource:
    """De dónde sale un trozo: un archivo ya recortado (entero) o un tramo del vídeo ORIGINAL
    (`start`, `length` en s). Desde el original no hace falta recortar antes cada trozo a un
    archivo (otra codificación entera, ~1/3 del tiempo del resumen) y sale con mejor imagen."""

    path: Path
    start: float = 0.0
    length: Optional[float] = None
    # Negros ya conocidos (del análisis, desde el principio del trozo): entonces no hace falta
    # volver a leer el trozo para buscarlos. None = no se saben.
    blacks: Optional[Tuple[Tuple[float, float], ...]] = None
    # Segundo (desde el principio del trozo) que no se puede perder al quitar negros: el golpe,
    # o el aviso de misión. None = ninguno (se queda el tramo sin negros más largo).
    keep: Optional[float] = None


@dataclass(frozen=True)
class Prepare:
    """Lo que se hace primero a un tramo del original: `video` lo pone al tamaño del montaje
    (cadena de filtros sin etiquetas) y el audio lleva los fundidos de entrada y salida que
    ponía el recorte (`ClipRenderer`)."""

    video: str
    fade_in: float = 0.3
    fade_out: float = 0.5
    audio_track: int = 0      # la pista de audio del original (ver `VideoSignals.audio_track`)

    def audio_for(self, duration: float) -> str:
        fade_out = min(self.fade_out, duration / 2)
        return (f"afade=t=in:d={min(self.fade_in, duration / 2):g},"
                f"afade=t=out:st={max(0.0, round(duration - fade_out, 3)):g}:d={fade_out:g}")


# --- negros ---------------------------------------------------------------------------------------
TRANSITION_BATCH = 3               # transiciones por ffmpeg (3 codificadores NVENC, como un trozo)
BLACK_CHECK_SIZE = "320x180"       # tamaño al que la GPU entrega los fotogramas para buscar negros
BLACK_MIN_KEEP = 1.0              # s: nunca se deja un trozo más corto que esto


def black_trim(duration: float, runs: Sequence[Tuple[float, float]],
               keep: Optional[float] = None) -> Tuple[float, float]:
    """(desde, hasta) del trozo sin pantalla negra: el tramo seguido sin negros más largo.
    Los negros son fundidos de las escenas (entre plano y plano) o el oscurecimiento tras un
    golpe de gracia; en un montaje a cortes parecen un fallo (Rezi lo vio en el resumen).
    Con `keep`, el tramo que lo contiene aunque sea más corto (Witcher 1: un parpadeo negro de
    0,4 s partía el trozo y se quedaba la mitad sin el aviso de misión).
    Si lo que queda es muy corto, el trozo entero."""
    edges = [0.0]
    for black_start, black_end in sorted(runs):
        edges += [max(0.0, black_start), min(duration, black_end)]
    edges.append(duration)
    parts = [(edges[k], edges[k + 1]) for k in range(0, len(edges), 2) if edges[k + 1] > edges[k]]
    holding = [p for p in parts if keep is not None and p[0] <= keep < p[1]]
    start, end = max(holding or parts, key=lambda p: p[1] - p[0], default=(0.0, duration))
    if end - start < BLACK_MIN_KEEP:
        return 0.0, duration
    return round(start, 3), round(end, 3)


def shifted(fx: PieceEffects, offset: float) -> PieceEffects:
    """Los efectos de un trozo al que se le quitan `offset` s del principio."""
    if offset <= 0:
        return fx
    slow = (fx.slow[0] - offset, fx.slow[1] - offset) if fx.slow else None
    return replace(fx, slow=slow if slow and slow[1] > 0 else None)


# --- duraciones ---------------------------------------------------------------------------------
def clamp_slow(slow: Optional[Tuple[float, float]], duration: float) -> Optional[Tuple[float, float]]:
    """El tramo lento dentro del trozo (None si no queda nada razonable)."""
    if slow is None:
        return None
    start, end = max(0.0, slow[0]), min(duration, slow[1])
    return (round(start, 3), round(end, 3)) if end - start >= 0.3 else None


def effective_duration(duration: float, fx: PieceEffects) -> float:
    """Lo que dura el trozo con su cámara lenta."""
    slow = clamp_slow(fx.slow, duration)
    return duration + (slow[1] - slow[0]) * (SLOW_FACTOR - 1) if slow else duration


def transition_length(durations: Sequence[float], wanted: float) -> float:
    """La transición no puede comerse más de un tercio del trozo más corto."""
    if len(durations) < 2:
        return 0.0
    return round(max(0.0, min(wanted, min(durations) / 3)), 3)


def piece_starts(durations: Sequence[float], effects: Sequence[PieceEffects], look: MontageLook) -> List[float]:
    """Dónde empieza cada trozo en el montaje (cada transición se come `t` s del anterior)."""
    lengths = [effective_duration(d, fx) for d, fx in zip(durations, effects)]
    t = transition_length(lengths, look.transition)
    starts, offset = [], 0.0
    for length in lengths:
        starts.append(round(offset, 3))
        offset += length - t
    return starts


# --- grafos (puros) ------------------------------------------------------------------------------
@dataclass(frozen=True)
class PiecePlan:
    """Qué sale de un trozo: el cuerpo y, si hay transición a cada lado, la cabeza y la cola."""

    length: float                 # con su cámara lenta
    body: Tuple[float, float]     # (desde, hasta) dentro del trozo ya con efectos
    head: bool                    # su principio va en la transición con el anterior
    tail: bool                    # su final va en la transición con el siguiente


def plan_pieces(durations: Sequence[float], effects: Sequence[PieceEffects], look: MontageLook
                ) -> Tuple[List[PiecePlan], float]:
    """Cómo se corta cada trozo y cuánto dura cada transición."""
    lengths = [effective_duration(d, fx) for d, fx in zip(durations, effects)]
    t = transition_length(lengths, look.transition)
    last = len(lengths) - 1
    plans = []
    for i, length in enumerate(lengths):
        head, tail = i > 0 and t > 0, i < last and t > 0
        plans.append(PiecePlan(length, (t if head else 0.0, round(length - t, 3) if tail else length), head, tail))
    return plans, t


def piece_graph(duration: float, fx: PieceEffects, plan: PiecePlan, transition: float, look: MontageLook,
                width: int, height: int, fps: float, first: bool, last: bool, title_file: str = "",
                intro_files: Tuple[str, str] = ("", ""), prepare: Optional["Prepare"] = None,
                vignette: str = "") -> Tuple[str, List[str]]:
    """Grafo de UN trozo (entrada 0; `vignette`: la entrada con la máscara de las esquinas, si
    la hay). Devuelve (grafo, salidas): «body», y «head»/«tail» si toca; cada salida tiene
    vídeo [<n>v] y audio [<n>a]."""
    chains = _piece_chains(0, duration, fx, width, height, fps, look.grade, title_file, prepare, vignette)
    video, audio = "[v0]", "[a0]"
    extra_v, extra_a = [], []
    if first and look.intro_fade > 0:
        extra_v.append(f"fade=t=in:st=0:d={look.intro_fade}")
        extra_a.append(f"afade=t=in:st=0:d={look.intro_fade}")
    if first and intro_files[0]:
        extra_v.extend(_intro_text(width, height, *intro_files, seconds=min(INTRO_SECONDS, plan.length)))
    if transition <= 0:          # corte seco: un fundido de audio cortísimo para que no chasquee
        if not (first and look.intro_fade > 0):
            extra_a.append(f"afade=t=in:st=0:d={CUT_AUDIO_FADE}")
        if not (last and look.outro_fade > 0):
            extra_a.append(f"afade=t=out:st={max(0.0, round(plan.length - CUT_AUDIO_FADE, 3))}:d={CUT_AUDIO_FADE}")
    if last and look.outro_fade > 0:
        start = max(0.0, round(plan.length - look.outro_fade, 3))
        extra_v.append(f"fade=t=out:st={start}:d={look.outro_fade}")
        extra_a.append(f"afade=t=out:st={start}:d={look.outro_fade}")
    if extra_v or extra_a:
        chains.append(f"{video}{','.join(extra_v) or 'null'}[vf]")
        chains.append(f"{audio}{','.join(extra_a) or 'anull'}[af]")
        video, audio = "[vf]", "[af]"
    outputs = [("body", plan.body)]
    if plan.head:
        outputs.append(("head", (0.0, transition)))
    if plan.tail:
        outputs.append(("tail", (round(plan.length - transition, 3), plan.length)))
    n = len(outputs)
    if n == 1:
        a, b = plan.body
        chains.append(f"{video}trim=start={a:g}:end={b:g},setpts=PTS-STARTPTS,format=yuv420p[bodyv]")
        chains.append(f"{audio}atrim=start={a:g}:end={b:g},asetpts=PTS-STARTPTS[bodya]")
    else:
        chains.append(f"{video}split={n}" + "".join(f"[{name}vs]" for name, _ in outputs))
        chains.append(f"{audio}asplit={n}" + "".join(f"[{name}as]" for name, _ in outputs))
        for name, (a, b) in outputs:
            chains.append(f"[{name}vs]trim=start={a:g}:end={b:g},setpts=PTS-STARTPTS,format=yuv420p[{name}v]")
            chains.append(f"[{name}as]atrim=start={a:g}:end={b:g},asetpts=PTS-STARTPTS[{name}a]")
    return ";".join(chains), [name for name, _ in outputs]


def transition_graph(name: str, duration: float, first: int = 0, tag: str = "") -> str:
    """Final de un trozo (entrada `first`) fundido con el principio del siguiente (entrada
    `first + 1`); salidas [v<tag>] y [a<tag>] (con `tag`, varias en el mismo ffmpeg)."""
    a, b = first, first + 1
    return (f"[{a}:v]settb=AVTB[t{a}];[{b}:v]settb=AVTB[t{b}];"
            f"[t{a}][t{b}]xfade=transition={name}:duration={duration:g}:offset=0,format=yuv420p[v{tag}];"
            f"[{a}:a][{b}:a]acrossfade=d={duration:g}:c1=tri:c2=tri[a{tag}]")


def transition_name(look: MontageLook, index: int) -> str:
    """La transición número `index` (desde 0): van alternando."""
    return look.transitions[index % len(look.transitions)] if look.transitions else "fade"


def montage_graph(durations: Sequence[float], effects: Sequence[PieceEffects], look: MontageLook,
                  width: int, height: int, fps: float, title_files: Sequence[str] = (),
                  intro_files: Tuple[str, str] = ("", ""), with_text: bool = True) -> Tuple[str, float]:
    """(Para las pruebas y para ver el montaje de un vistazo) los grafos de todas las partes
    juntos, y la duración total."""
    plans, t = plan_pieces(durations, effects, look)
    graphs = []
    for i, (duration, fx, plan) in enumerate(zip(durations, effects, plans)):
        title = title_files[i] if i < len(title_files) and with_text else ""
        graph, _ = piece_graph(duration, fx, plan, t, look, width, height, fps, i == 0, i == len(plans) - 1,
                               title, intro_files if with_text else ("", ""))
        graphs.append(graph)
    if t > 0:
        graphs.extend(transition_graph(transition_name(look, k), t) for k in range(len(plans) - 1))
    total = round(sum(p.length for p in plans) - t * (len(plans) - 1), 3)
    return "\n".join(graphs), total


def _piece_chains(i: int, duration: float, fx: PieceEffects, width: int, height: int, fps: float,
                  grade: str, title_file: str, prepare: Optional["Prepare"] = None, vignette: str = "") -> List[str]:
    """Las cadenas de vídeo y audio de un trozo: [i:v] → [v{i}] y [i:a] → [a{i}].

    `prepare`: el trozo sale directamente del vídeo original (ver `PieceSource`): primero se
    pone a tamaño y se le dan los fundidos de audio que antes daba el recorte."""
    chains = []
    video_in, audio_in = f"[{i}:v]", f"[{i}:a]"
    if prepare is not None:
        chains.append(f"[{i}:v]{prepare.video}[r{i}v]")
        chains.append(f"[{i}:a:{prepare.audio_track}]{prepare.audio_for(duration)}[r{i}a]")
        video_in, audio_in = f"[r{i}v]", f"[r{i}a]"
    slow = clamp_slow(fx.slow, duration)
    if slow:
        chains.extend(_slow_chains(i, duration, slow, video_in, audio_in))
        video_in, audio_in = f"[s{i}v]", f"[s{i}a]"
    chains.append(f"{video_in}fps={fps:g},settb=AVTB[n{i}]")
    video_in = f"[n{i}]"
    if fx.punch and effective_duration(duration, fx) > PUNCH_SECONDS + 0.2:
        # Solo el principio se escala fotograma a fotograma (escalar todo el trozo así es lentísimo).
        z, d = PUNCH_ZOOM, PUNCH_SECONDS
        chains.append(f"{video_in}split=2[p{i}a][p{i}b]")
        chains.append(f"[p{i}a]trim=end={d},setpts=PTS-STARTPTS,"
                      f"scale=w='trunc(iw*(1+{z}*max(0,1-t/{d}))/2)*2':h=-2:eval=frame:flags=bilinear,"
                      f"crop={width}:{height},setsar=1[p{i}h]")
        chains.append(f"[p{i}b]trim=start={d},setpts=PTS-STARTPTS,setsar=1[p{i}r]")
        chains.append(f"[p{i}h][p{i}r]concat=n=2:v=1:a=0[p{i}]")
        video_in = f"[p{i}]"
    if grade == GRADE_STRONG:
        chains.extend(_strong_grade(i, video_in, width, height))
        video_in = f"[g{i}]"
    if grade in VIGNETTE_ANGLES:
        if grade == GRADE_SOFT:
            chains.append(f"{video_in}eq=contrast=1.06:saturation=1.15:brightness=0.01[e{i}]")
            video_in = f"[e{i}]"
        chains.extend(_vignette(i, video_in, grade, vignette))
        video_in = f"[w{i}]"
    steps = []
    if fx.flash:
        steps.append(f"fade=t=in:st=0:d={FLASH_SECONDS}:color=white")
    if title_file:
        steps.extend(_title_text(width, height, title_file, fx.title_delay))
    steps.extend(["format=yuv420p", "setsar=1"])
    chains.append(f"{video_in}{','.join(steps)}[v{i}]")
    chains.append(f"{audio_in}aformat=sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]")
    return chains


def _strong_grade(i: int, video_in: str, width: int, height: int) -> List[str]:
    """Color de montaje (como el ejemplo de Rezi): algo más frío, con más contraste y
    saturación, y un resplandor que hace brillar las luces (las zonas claras desenfocadas,
    sumadas en modo «pantalla»).

    Rápido (Rezi: «el paso de efectos tarda demasiado»): todo en YUV, sin pasar a RGB (pasar
    y volver era lo que más tardaba). El frío se da moviendo el color (U más azul, V menos
    rojo) y el resplandor se calcula a 1/`GLOW_SCALE` del tamaño y solo sobre el brillo (Y):
    mezclar el color en YUV tiñe todo de violeta. ~5 veces más rápido y casi igual.

    16 dic (Rezi: «más rápido, sin perder calidad»): el contraste/saturación/frío (antes
    `eq` + `lutyuv`) y la mezcla del resplandor (antes `blend`) van con tablas que dan
    exactamente los mismos píxeles (`color_luts.py`): ~30 % menos en este paso."""
    small_w, small_h = _even(width / GLOW_SCALE), _even(height / GLOW_SCALE)
    blur = max(1.5, height / 50 / GLOW_SCALE)
    grade = grade_expressions(GRADE_CONTRAST, GRADE_SATURATION, GRADE_BRIGHTNESS, GRADE_GAMMA, COOL_U, COOL_V)
    return [
        f"{video_in}lutyuv={grade},split=2[c{i}a][c{i}b]",
        f"[c{i}b]scale={small_w}:{small_h}:flags=area,gblur=sigma={blur:g},"
        f"lutyuv=y='if(lt(val,128),val*val/320,val*1.6-153)',scale={width}:{height}:flags=bilinear[c{i}g]",
        f"[c{i}a][c{i}g]lut2={screen_expression(GLOW_OPACITY)}[g{i}]",
    ]


def _vignette(i: int, video_in: str, grade: str, mask: str) -> List[str]:
    """Esquinas más oscuras. Con `mask` (la entrada con `vignette_mask_graph` ya hecha, p. ej.
    «[1:v]»): una imagen fija que se pone encima, ~5 veces más rápido que calcular `vignette` en
    cada fotograma (era lo que más tardaba de los efectos) y casi igual (≤8 de 255 en el brillo)."""
    if not mask:
        return [f"{video_in}vignette=angle={VIGNETTE_ANGLES[grade]}[w{i}]"]
    return [f"{mask}format=yuva420p[m{i}]", f"{video_in}[m{i}]overlay=format=yuv420[w{i}]"]


def vignette_mask_graph(width: int, height: int, grade: str) -> str:
    """Grafo de ffmpeg (sin entradas) que dibuja la máscara de las esquinas: negro con la
    transparencia que da `vignette` sobre blanco. Se hace una vez por montaje."""
    return (f"color=c=black:s={width}x{height}:d=1,format=rgb24[b];"
            f"color=c=black:s={width}x{height}:d=1,format=gray,geq=lum=255,"
            f"vignette=angle={VIGNETTE_ANGLES[grade]}:dither=0,negate[a];[b][a]alphamerge,format=rgba")


def _even(value: float) -> int:
    return max(2, int(value) // 2 * 2)


def _slow_chains(i: int, duration: float, slow: Tuple[float, float], video_in: str = "",
                 audio_in: str = "") -> List[str]:
    """Tramos antes / lento / después, unidos. Solo los que tienen duración (concat no admite vacíos)."""
    video_in, audio_in = video_in or f"[{i}:v]", audio_in or f"[{i}:a]"
    start, end = slow
    parts = [(0.0, start, 1.0), (start, end, SLOW_FACTOR), (end, duration, 1.0)]
    parts = [p for p in parts if p[1] - p[0] >= 0.05]
    n = len(parts)
    chains = [f"{video_in}split={n}" + "".join(f"[s{i}v{k}]" for k in range(n)),
              f"{audio_in}asplit={n}" + "".join(f"[s{i}a{k}]" for k in range(n))]
    pairs = ""
    for k, (a, b, factor) in enumerate(parts):
        speed = f"setpts={factor:g}*(PTS-STARTPTS)" if factor != 1 else "setpts=PTS-STARTPTS"
        chains.append(f"[s{i}v{k}]trim=start={a:g}:end={b:g},{speed}[s{i}v{k}o]")
        tempo = f",atempo={1 / factor:g}" if factor != 1 else ""
        chains.append(f"[s{i}a{k}]atrim=start={a:g}:end={b:g},asetpts=PTS-STARTPTS{tempo}[s{i}a{k}o]")
        pairs += f"[s{i}v{k}o][s{i}a{k}o]"
    chains.append(f"{pairs}concat=n={n}:v=1:a=1[s{i}v][s{i}a]")
    return chains


def _title_text(width: int, height: int, text_file: str, delay: float) -> List[str]:
    """Rótulo abajo a la izquierda: raya ámbar y nombre en blanco con borde, entra y sale suave."""
    a, b = delay, delay + TITLE_SECONDS
    alpha = f"if(lt(t,{a}),0,if(lt(t,{a + 0.35:g}),(t-{a:g})/0.35,if(lt(t,{b - 0.5:g}),1,max(0,({b:g}-t)/0.5))))"
    size = max(24, int(height * 0.085))
    x, y = int(width * 0.05), int(height * 0.80)
    return [
        f"drawbox=x={x}:y={y - int(height * 0.035)}:w={int(width * 0.08)}:h={max(4, height // 120)}:"
        f"color={ACCENT}:t=fill:enable='between(t,{a + 0.2:g},{b - 0.3:g})'",
        f"drawtext=fontfile={FONT_NAME}:textfile={text_file}:fontsize={size}:fontcolor=white:"
        f"borderw={max(2, size // 14)}:bordercolor=black@0.85:x={x}:y={y}:alpha='{alpha}'",
    ]


def _intro_text(width: int, height: int, title_file: str, subtitle_file: str,
                seconds: float = INTRO_SECONDS) -> List[str]:
    """Título del montaje centrado en grande al principio (con subtítulo debajo), `seconds` s
    (no más que el primer corte: el título va encima de él)."""
    end = max(1.2, seconds)
    alpha = f"if(lt(t,0.3),t/0.3,if(lt(t,{end - 0.5:g}),1,max(0,({end:g}-t)/0.5)))"
    size = max(32, int(height * 0.13))
    steps = [f"drawtext=fontfile={FONT_NAME}:textfile={title_file}:fontsize={size}:fontcolor=white:"
             f"borderw={max(3, size // 12)}:bordercolor=black@0.85:x=(w-text_w)/2:y=(h-text_h)/2-{size // 3}:"
             f"alpha='{alpha}'"]
    if subtitle_file:
        small = max(20, size // 3)
        steps.append(f"drawtext=fontfile={FONT_NAME}:textfile={subtitle_file}:fontsize={small}:"
                     f"fontcolor={ACCENT}:borderw={max(2, small // 10)}:bordercolor=black@0.85:"
                     f"x=(w-text_w)/2:y=(h/2)+{size // 2}:alpha='{alpha}'")
    return steps


# --- ejecutar -----------------------------------------------------------------------------------
Say = Callable[[str], None]


class MontageComposer:
    """Monta por partes (ver arriba). Si este ffmpeg no puede con los rótulos (sin
    `drawtext`), los quita y lo vuelve a intentar: el montaje sale igual, sin textos.

    `say`: recibe una línea por paso terminado («Paso: Efectos (3/25)») para el progreso."""

    def __init__(self, ffmpeg: FFmpeg, encoder: VideoEncoder, audio_bitrate: str = "192k", workers: int = 3,
                 say: Optional[Say] = None, prepare: Optional[Prepare] = None, gpu_slots: int = 1,
                 transition_workers: Optional[int] = None) -> None:
        """`prepare`: obligatorio si los trozos son tramos del original (`PieceSource` con
        `length`). `gpu_slots`: cuántos trozos a la vez decodifica la GPU (ver gpu_decode.py).
        `transition_workers`: transiciones a la vez (por defecto, como `workers`): son de 0,25 s
        y casi todo su tiempo es arrancar ffmpeg, así que admiten más a la vez."""
        self._ffmpeg = ffmpeg
        self._encoder = encoder
        self._audio_bitrate = audio_bitrate
        self._workers = max(1, workers)
        self._transition_workers = max(1, transition_workers or workers)
        self._say = say or (lambda _line: None)
        self._lock = threading.Lock()
        self._prepare = prepare
        self._gpu = GpuDecoder(ffmpeg)
        self._gpu_on = gpu_slots > 0
        self._gpu_slots = threading.BoundedSemaphore(max(1, gpu_slots))
        self._mask = False

    def compose(self, parts: Sequence[Union[Path, PieceSource]], effects: Sequence[PieceEffects],
                look: MontageLook, destination: Path, work_dir: Path, width: int, height: int,
                font: Optional[Path] = None) -> Tuple[float, bool, List[float]]:
        """Devuelve (duración, con_textos, dónde empieza cada trozo). Lanza FFmpegError si no se pudo."""
        if not parts or len(parts) != len(effects):
            raise ValueError("Hacen falta los trozos y un efecto por trozo.")
        parts = [p if isinstance(p, PieceSource) else PieceSource(p) for p in parts]
        if self._prepare is None and any(p.length is not None for p in parts):
            raise ValueError("Los tramos del original necesitan `prepare` (cómo ponerlos a tamaño).")
        work_dir.mkdir(parents=True, exist_ok=True)
        cuts = self._black_cuts(parts)                 # (desde, hasta) de cada trozo, sin negros en los bordes
        durations = [round(b - a, 3) for a, b in cuts]
        effects = [shifted(fx, a) for fx, (a, _) in zip(effects, cuts)]
        fps = self._ffmpeg.probe_frame_rate(parts[0].path)
        plans, t = plan_pieces(durations, effects, look)
        texts = self._write_texts(effects, look, work_dir, font)
        with_text = texts is not None
        self._mask = self._vignette_mask(look, width, height, work_dir)
        # Las transiciones van saliendo en segundo plano según están sus dos trozos.
        early = (PairScheduler(len(parts), TRANSITION_BATCH, lambda ks: self._transition_group(ks, look, t, work_dir))
                 if len(parts) > 1 and t > 0 else None)
        try:
            self._render_pieces(parts, cuts, effects, plans, t, look, width, height, fps, work_dir, texts,
                                early.ready if early else None)
        except FFmpegError:
            if early:
                early.cancel()                         # se rehacen los trozos: también sus transiciones
                early = None
            if not with_text:
                raise
            with_text = False                          # ¿sin `drawtext`? otra vez, sin textos
            self._render_pieces(parts, cuts, effects, plans, t, look, width, height, fps, work_dir, None)
        if early:
            early.finish(lambda done, total: self._say(f"Paso: Transiciones ({done}/{total})"))
        else:
            self._render_transitions(len(parts), t, look, work_dir)
        self._join(len(parts), work_dir, destination)
        total = round(sum(p.length for p in plans) - t * (len(plans) - 1), 3)
        return total, with_text, piece_starts(durations, effects, look)

    # --- pasos ---------------------------------------------------------------------------------
    def _black_cuts(self, parts: Sequence[PieceSource]) -> List[Tuple[float, float]]:
        """Dónde empieza y acaba cada trozo sin los negros de sus bordes (al fotograma)."""
        cuts: List[Tuple[float, float]] = [(0.0, 0.0)] * len(parts)

        def check(i: int) -> None:
            part = parts[i]
            duration = part.length if part.length is not None else self._ffmpeg.probe_duration(part.path)
            if part.blacks is not None:          # ya los midió el análisis: nada que leer
                cuts[i] = black_trim(duration, part.blacks, part.keep)
                return
            with self._decoder(part) as decoder:
                # La GPU entrega ya los fotogramas en pequeño: para ver negros sobra (y bajar los
                # fotogramas enteros de la tarjeta cuesta más que decodificarlos).
                small = [*decoder, "-resize", BLACK_CHECK_SIZE] if decoder else []
                runs = self._ffmpeg.black_runs(part.path, start=part.start, length=part.length, decoder=small)
            cuts[i] = black_trim(duration, runs, part.keep)

        self._run_all("Quitando negros", check, len(parts))
        return cuts

    @contextlib.contextmanager
    def _decoder(self, part: PieceSource):
        """Opciones del decodificador para este trozo: la GPU si es del original, está libre y
        sabe con el vídeo (la CPU ya va llena con los otros); si no, [] = la CPU."""
        if part.length is None or not self._gpu_on or not self._gpu_slots.acquire(blocking=False):
            yield []
            return
        try:
            yield self._gpu.args_for(part.path)
        finally:
            self._gpu_slots.release()

    def _render_pieces(self, parts, cuts, effects, plans, t, look, width, height, fps, work_dir, texts,
                       on_done: Optional[Callable[[int], None]] = None) -> None:
        titles, intro = texts if texts else ([""] * len(parts), ("", ""))
        last = len(parts) - 1

        def render(i: int) -> None:
            start, end = cuts[i]
            part = parts[i]
            prepare = self._prepare if part.length is not None else None
            graph, outputs = piece_graph(round(end - start, 3), effects[i], plans[i], t, look, width, height, fps,
                                         i == 0, i == last, titles[i], intro, prepare,
                                         "[1:v]" if self._mask else "")
            mask = ["-i", VIGNETTE_FILE] if self._mask else []
            script = work_dir / f"efectos_{i:03d}.txt"
            script.write_text(graph, encoding="utf-8")
            begin = part.start + start
            trim = (["-ss", f"{begin:g}"] if begin > 0 else []) + ["-t", f"{end - start:g}"]
            outputs_args: List[str] = []
            for name in outputs:
                outputs_args += ["-map", f"[{name}v]", "-map", f"[{name}a]", *self._encoder.args(),
                                 "-c:a", "pcm_s16le", _segment(name, i)]
            with self._decoder(part) as decoder:
                attempts = [decoder, []] if decoder else [[]]
                for number, options in enumerate(attempts, start=1):
                    try:
                        self._ffmpeg.run([*options, *trim, "-i", str(part.path.resolve()), *mask,
                                          "-filter_complex_script", script.name, *outputs_args], cwd=work_dir)
                        break
                    except FFmpegError:
                        if number == len(attempts):
                            raise           # con la CPU también: de verdad no se puede

        self._run_all("Efectos", render, len(parts), on_done=on_done)

    def _vignette_mask(self, look: MontageLook, width: int, height: int, work_dir: Path) -> bool:
        """Dibuja una vez la máscara de las esquinas (ver `_vignette`). False = no hace falta o
        este ffmpeg no puede: entonces cada trozo usa el filtro `vignette` de siempre."""
        if look.grade not in VIGNETTE_ANGLES:
            return False
        try:
            self._ffmpeg.run(["-f", "lavfi", "-i", vignette_mask_graph(width, height, look.grade), "-frames:v", "1",
                              VIGNETTE_FILE], cwd=work_dir)
        except (FFmpegError, OSError):
            return False
        return (work_dir / VIGNETTE_FILE).is_file()

    def _render_transitions(self, count: int, t: float, look: MontageLook, work_dir: Path) -> None:
        """Todas las transiciones, con los trozos ya hechos (si hubo que rehacerlos)."""
        if count <= 1 or t <= 0:
            return
        batches = [list(range(k, min(k + TRANSITION_BATCH, count - 1))) for k in range(0, count - 1, TRANSITION_BATCH)]
        self._run_all("Transiciones", lambda b: self._transition_group(batches[b], look, t, work_dir), len(batches),
                      self._transition_workers)

    def _transition_group(self, ks: Sequence[int], look: MontageLook, t: float, work_dir: Path) -> None:
        """Varias transiciones en un ffmpeg (`TRANSITION_BATCH`): duran 0,25 s y casi todo el
        tiempo era arrancar ffmpeg y el codificador (ronda 8, 16 dic). Si el grupo falla, cada
        una por separado y, si su tipo no existe en este ffmpeg, con `FALLBACK_TRANSITION`."""
        try:
            self._transitions([(k, transition_name(look, k)) for k in ks], t, work_dir)
        except FFmpegError:
            for k in ks:
                try:
                    self._transitions([(k, transition_name(look, k))], t, work_dir)
                except FFmpegError:  # un ffmpeg antiguo sin esa transición (p. ej. zoomin en 4.4)
                    self._transitions([(k, FALLBACK_TRANSITION)], t, work_dir)

    def _transitions(self, wanted: Sequence[Tuple[int, str]], t: float, work_dir: Path) -> None:
        """Las transiciones `wanted` ((número, tipo)) en un solo ffmpeg, cada una a su archivo."""
        inputs, graphs, outputs = [], [], []
        for n, (k, name) in enumerate(wanted):
            inputs += ["-i", _segment("tail", k), "-i", _segment("head", k + 1)]
            graphs.append(transition_graph(name, t, first=2 * n, tag=str(n)))
            outputs += ["-map", f"[v{n}]", "-map", f"[a{n}]", *self._encoder.args(), "-c:a", "pcm_s16le",
                        _segment("trans", k)]
        script = work_dir / f"transicion_{wanted[0][0]:03d}.txt"
        script.write_text(";".join(graphs), encoding="utf-8")
        self._ffmpeg.run([*inputs, "-filter_complex_script", script.name, *outputs], cwd=work_dir)

    def _join(self, count: int, work_dir: Path, destination: Path) -> None:
        order = []
        for i in range(count):
            order.append(_segment("body", i))
            if i < count - 1 and (work_dir / _segment("trans", i)).is_file():
                order.append(_segment("trans", i))
        listing = work_dir / "partes.txt"
        listing.write_text("".join(f"file '{name}'\n" for name in order), encoding="utf-8")
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = partial_path(destination)
        audio = ["-c:a", "aac", "-b:a", self._audio_bitrate, "-movflags", "+faststart", str(partial.resolve())]
        base = ["-f", "concat", "-safe", "0", "-i", listing.name]
        try:
            try:
                self._ffmpeg.run([*base, "-c:v", "copy", *audio], cwd=work_dir)
            except FFmpegError:               # partes que no casan: se recodifica el vídeo también
                self._ffmpeg.run([*base, *self._encoder.args(), *audio], cwd=work_dir)
            os.replace(partial, destination)
        except (FFmpegError, OSError):
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
            raise
        self._say("Paso: Uniendo (1/1)")

    def _run_all(self, label: str, work: Callable[[int], None], count: int, workers: Optional[int] = None,
                 on_done: Optional[Callable[[int], None]] = None) -> None:
        """`work(i)` para i en 0..count-1, varios a la vez; el primer fallo para todo.
        `on_done(i)`: al terminar bien cada uno."""
        done = [0]

        def run(i: int) -> None:
            work(i)
            if on_done:
                on_done(i)
            with self._lock:
                done[0] += 1
                self._say(f"Paso: {label} ({done[0]}/{count})")

        with ThreadPoolExecutor(max_workers=min(workers or self._workers, count)) as pool:
            for future in [pool.submit(run, i) for i in range(count)]:
                future.result()

    @staticmethod
    def _write_texts(effects: Sequence[PieceEffects], look: MontageLook, work_dir: Path,
                     font: Optional[Path]) -> Optional[Tuple[List[str], Tuple[str, str]]]:
        """Archivos de texto de los rótulos (None si no hay fuente o ningún texto)."""
        wanted = any(fx.title for fx in effects) or look.intro_title
        if not wanted or font is None or not font.is_file():
            return None
        shutil.copyfile(font, work_dir / FONT_NAME)
        titles = []
        for i, fx in enumerate(effects):
            name = ""
            if fx.title.strip():
                name = f"rotulo_{i:03d}.txt"
                (work_dir / name).write_text(fx.title.strip(), encoding="utf-8")
            titles.append(name)
        intro = ["", ""]
        for k, text in enumerate((look.intro_title, look.intro_subtitle)):
            if text.strip():
                intro[k] = f"titulo_{k}.txt"
                (work_dir / intro[k]).write_text(text.strip(), encoding="utf-8")
        return titles, (intro[0], intro[1])


def _segment(kind: str, index: int) -> str:
    """Nombre de una parte en la carpeta de trabajo (body_003.mkv…). MKV: admite audio PCM."""
    return f"{kind}_{index:03d}.mkv"

