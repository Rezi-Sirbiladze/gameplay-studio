"""Tablas de color (LUT) que dan EXACTAMENTE lo mismo que algunos filtros de ffmpeg, más rápido.

Rezi (16 dic): «más rápido, sin perder calidad». En el color del montaje, `eq` + `lutyuv` y el
`blend` del resplandor eran lo que más tardaba de los efectos. Como cada píxel de salida solo
depende del de entrada (o de los dos de entrada, en el resplandor), se puede calcular el
resultado de antemano para los 256 (o 256x256) valores y aplicarlo con una sola tabla:
`lutyuv`/`lut2` hacen justo eso. Las fórmulas copian las de ffmpeg (`vf_eq.c`,
`blend_modes.c`) y los tests comprueban, valor a valor, que salen los mismos píxeles.
"""
from __future__ import annotations

from fractions import Fraction

# `lutyuv` sin expresión deja cada plano en su rango limitado (`clipval`): el brillo en 16-235.
LUMA_MIN, LUMA_MAX = 16, 235


def eq_luma(value: int, contrast: float, brightness: float, gamma: float) -> int:
    """Lo que hace `eq` al brillo (Y) de un píxel, como `create_lut` de ffmpeg (peso de gamma 1)."""
    v = contrast * (value / 255 - 0.5) + 0.5 + brightness
    if v <= 0.0:
        return 0
    v = pow(v, 1.0 / gamma)
    return 255 if v >= 1.0 else int(256.0 * v)


def eq_chroma(value: int, saturation: float) -> int:
    """Lo que hace `eq` al color (U o V) de un píxel: `process_c` de ffmpeg con la saturación
    como contraste y sin brillo (aritmética entera, igual que ffmpeg)."""
    contrast = int(saturation * 256 * 16)
    offset = (int(100.0 * 0.0 + 100.0) * 511) // 200 - 128 - contrast // 32
    pel = ((value * contrast) >> 12) + offset
    return min(255, max(0, pel))


def grade_expressions(contrast: float, saturation: float, brightness: float, gamma: float,
                      shift_u: int, shift_v: int) -> str:
    """Opciones de UN `lutyuv` igual a `eq=contrast:saturation:brightness:gamma` seguido de
    `lutyuv=u='clip(val+shift_u,0,255)':v='clip(val-shift_v,0,255)'` (el brillo, que ese segundo
    `lutyuv` dejaba en su rango limitado, también)."""
    w = f"({contrast!r}*(val/255-0.5)+0.5+{brightness!r})"
    p = f"pow({w},{1.0 / gamma!r})"
    luma = f"clip(if(lte({w},0),0,if(gte({p},1),255,trunc(256*{p}))),{LUMA_MIN},{LUMA_MAX})"
    gain = int(saturation * 256 * 16)
    offset = (int(100.0 * 0.0 + 100.0) * 511) // 200 - 128 - gain // 32
    chroma = f"clip(trunc(val*{gain}/4096){offset:+d},0,255)"
    return (f"y='{luma}':u='clip({chroma}+{shift_u},0,255)'"
            f":v='clip({chroma}-{shift_v},0,255)'")


def grade_reference(y: int, u: int, v: int, contrast: float, saturation: float, brightness: float,
                    gamma: float, shift_u: int, shift_v: int) -> tuple:
    """El píxel que daban `eq` + `lutyuv` (para los tests)."""
    luma = min(LUMA_MAX, max(LUMA_MIN, eq_luma(y, contrast, brightness, gamma)))
    return (luma, min(255, max(0, eq_chroma(u, saturation) + shift_u)),
            min(255, max(0, eq_chroma(v, saturation) - shift_v)))


def _fraction(opacity: float) -> Fraction:
    return Fraction(opacity).limit_denominator(1000)


def screen_expression(opacity: float) -> str:
    """Opciones de `lut2` iguales a `blend=c0_mode=screen:c0_opacity=<opacity>`: el brillo (Y)
    mezclado en modo «pantalla» y lo demás, el de la primera entrada.

    `blend` da el valor exacto redondeado hacia abajo (comprobado con los 65 536 pares en
    ffmpeg 6.1; ffmpeg 4.4 da 1 menos en 2 de ellos): con la opacidad como fracción (0,35 = 7/20)
    no hay decimales que se pierdan por el camino."""
    share = _fraction(opacity)
    screen = "(255-trunc((255-x)*(255-y)/255))"
    return f"c0='x+trunc(({screen}-x)*{share.numerator}/{share.denominator})':c1=x:c2=x:c3=x"


def screen_reference(top: int, bottom: int, opacity: float) -> int:
    """El brillo que daba `blend` en modo «pantalla» (para los tests)."""
    share = _fraction(opacity)
    screen = 255 - (255 - top) * (255 - bottom) // 255
    return top + (screen - top) * share.numerator // share.denominator
