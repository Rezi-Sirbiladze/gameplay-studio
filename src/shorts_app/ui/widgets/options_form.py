"""Opciones de los Shorts automáticos. Solo lee y escribe `FormValues`.

Arriba lo que se decide casi siempre (qué Shorts y con qué formato), con una línea de
ayuda debajo; lo técnico va plegado en «Avanzado».
"""
from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QLineEdit,
                               QSpinBox, QToolButton, QVBoxLayout, QWidget)

from shorts.config import CLIP_KINDS
from shorts.rendering import ENCODER_CHOICES

from ...presenters import FormValues
from ..theme import Tone
from ..tinted import set_icon
from .common import SectionHeader, as_card, as_tooltip, label_with_help

_KIND_LABELS = {"jefe": "Jefes", "cine": "Cinemáticas", "dialogo": "Conversaciones", "accion": "Acción"}
_KIND_ICONS = {"jefe": "swords", "cine": "clapperboard", "dialogo": "message-square", "accion": "flame"}
_KIND_HELP = {"jefe": "Cada combate contra un jefe, terminando en el golpe final",
              "cine": "Cada cinemática entera (si es larga, en trozos)",
              "dialogo": "Charlas con personajes (botones de diálogo en pantalla)",
              "accion": "Los momentos con más ruido y movimiento"}
_ENCODER_LABELS = {"auto": "Automático (la tarjeta gráfica si se puede)", "libx264": "Procesador (más lento)",
                   "h264_nvenc": "Tarjeta NVIDIA", "h264_qsv": "Gráfica Intel", "h264_amf": "Tarjeta AMD"}
_BEST_HELP = ("Solo salen los mejores, no todo lo que encuentra:<br>"
              "1. <b>Jefes</b>: todos, siempre, aunque pasen del número.<br>"
              "2. <b>Cinemáticas y conversaciones</b>: las que mejor se entienden sin haber visto el "
              "resto del vídeo (escenas enteras, con más sonido y movimiento). Cuántas de cada, en "
              "«Avanzado».<br>"
              "3. <b>Acción</b>: solo si aún queda hueco.<br>"
              "Los pines van aparte y salen siempre. «Todos» = todo lo que encuentre.")
_MODES = (("blur", "Vídeo entero con fondo desenfocado"), ("crop", "Solo el centro, a pantalla completa"))


class OptionsForm(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        as_card(self)

        self._kinds: Dict[str, QCheckBox] = {}
        kinds_grid = QGridLayout()
        for index, kind in enumerate(CLIP_KINDS):
            box = QCheckBox(_KIND_LABELS.get(kind, kind))
            box.setToolTip(as_tooltip(_KIND_HELP.get(kind, "")))
            if kind in _KIND_ICONS:
                set_icon(box, _KIND_ICONS[kind], Tone.MUTED)
                box.setIconSize(QSize(16, 16))
            self._kinds[kind] = box
            kinds_grid.addWidget(box, index // 2, index % 2)

        self._mode = QComboBox()
        for value, label in _MODES:
            self._mode.addItem(label, value)
        self._mode.currentIndexChanged.connect(self._sync_zoom)
        self._scene_mode = QComboBox()
        for value, label in _MODES:
            self._scene_mode.addItem(label, value)
        self._scene_mode.currentIndexChanged.connect(self._sync_zoom)
        self._subtitles = QCheckBox("Subtítulos con lo que dices")
        self._reaction_words = QLineEdit()
        self._reaction_words.setPlaceholderText("ostras, vaya, backflip…")

        self._best = _int(0, 50, " por vídeo")
        self._best.setSpecialValueText("Todos")   # 0 = todo lo que encuentre, como antes
        self._max_cinematics = _int(0, 20, "")
        self._max_dialogues = _int(0, 20, "")
        self._best.valueChanged.connect(self._sync_best)

        self._zoom = _double(1.0, 3.2, 0.1)
        self._duration = _int(5, 180, " s")
        self._actions = _int(0, 20, "")
        self._max_cine = _int(15, 600, " s")
        self._encoder = QComboBox()
        for value in ENCODER_CHOICES:
            self._encoder.addItem(_ENCODER_LABELS.get(value, value), value)
        self._prefix = QLineEdit()
        self._prefix.setMaxLength(40)
        self._audio_only = QCheckBox("Rápido: solo mirar el sonido (solo saca clips de acción)")
        self._use_gpu = QCheckBox("Usar la tarjeta gráfica (más rápido)")
        self._dry_run = False   # «Solo analizar» es ahora el botón «Analizar» de la tarjeta del vídeo

        layout = QVBoxLayout(self)
        kinds_help = "<br>".join(f"<b>{_KIND_LABELS[k]}</b>: {_KIND_HELP[k]}" for k in CLIP_KINDS
                                 if k in _KIND_LABELS and k in _KIND_HELP)
        layout.addWidget(SectionHeader("Qué Shorts quieres", kinds_help))
        layout.addLayout(kinds_grid)
        layout.addSpacing(10)
        layout.addWidget(SectionHeader("Cuántos (los mejores)", _BEST_HELP))
        layout.addWidget(self._best)
        layout.addSpacing(10)
        layout.addWidget(SectionHeader("Formato", "Los Shorts son verticales: o se ve el vídeo entero con un "
                                                  "fondo borroso arriba y abajo, o solo la parte central ampliada."))
        layout.addWidget(self._mode)
        layout.addWidget(label_with_help("Escenas", "Cinemáticas y conversaciones. Con fondo desenfocado se ve "
                                                    "la escena entera: los personajes suelen hablar en los lados "
                                                    "y el recorte central los corta."))
        layout.addWidget(self._scene_mode)
        layout.addSpacing(6)
        layout.addWidget(label_with_help("Tu voz", "Si grabas comentando con el micro en una pista aparte "
                                                   "(OBS), lo que dices sale escrito en los Shorts. Se pasa a "
                                                   "texto en tu PC la primera vez (unos minutos). Sin pista de "
                                                   "micro, no hace nada."))
        layout.addWidget(self._subtitles)
        layout.addWidget(label_with_help("Tus exclamaciones", "Palabras que dices cuando pasa algo, "
                                                              "separadas por comas. Un momento en que "
                                                              "las dices sueltas («¡ostras!») puntúa "
                                                              "más aunque no grites."))
        layout.addWidget(self._reaction_words)
        layout.addSpacing(6)
        layout.addWidget(self._build_advanced())
        layout.addStretch()   # todo arriba, aunque sobre espacio

    def values(self) -> FormValues:
        return FormValues(
            kinds=tuple(k for k, box in self._kinds.items() if box.isChecked()),
            mode=self._mode.currentData(),
            zoom=round(self._zoom.value(), 2),
            clip_duration=self._duration.value(),
            action_clips=self._actions.value(),
            max_cinematic=self._max_cine.value(),
            prefix=self._prefix.text(),
            dry_run=self._dry_run,
            audio_only=self._audio_only.isChecked(),
            use_gpu=self._use_gpu.isChecked(),
            encoder=self._encoder.currentData(),
            best_shorts=self._best.value(),
            max_cinematics=self._max_cinematics.value(),
            max_dialogues=self._max_dialogues.value(),
            scene_mode=self._scene_mode.currentData(),
            subtitles=self._subtitles.isChecked(),
            reaction_words=self._reaction_words.text().strip(),
        )

    def set_values(self, v: FormValues) -> None:
        for kind, box in self._kinds.items():
            box.setChecked(kind in v.kinds)
        self._mode.setCurrentIndex(max(self._mode.findData(v.mode), 0))
        self._scene_mode.setCurrentIndex(max(self._scene_mode.findData(v.scene_mode), 0))
        self._subtitles.setChecked(v.subtitles)
        self._reaction_words.setText(v.reaction_words)
        self._reaction_words.setCursorPosition(0)      # que se lea desde el principio
        self._zoom.setValue(v.zoom)
        self._duration.setValue(v.clip_duration)
        self._actions.setValue(v.action_clips)
        self._max_cine.setValue(v.max_cinematic)
        self._prefix.setText(v.prefix)
        self._audio_only.setChecked(v.audio_only)
        self._use_gpu.setChecked(v.use_gpu)
        self._encoder.setCurrentIndex(max(self._encoder.findData(v.encoder), 0))
        self._best.setValue(v.best_shorts)
        self._max_cinematics.setValue(v.max_cinematics)
        self._max_dialogues.setValue(v.max_dialogues)
        self._sync_zoom()
        self._sync_best()

    # --- privados ------------------------------------------------------------------------
    def _build_advanced(self) -> QWidget:
        """«Avanzado»: plegado por defecto; casi nunca hace falta tocarlo."""
        toggle = QToolButton()
        toggle.setObjectName("disclosure")
        toggle.setText("Avanzado")
        toggle.setCheckable(True)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        set_icon(toggle, "chevron-right", Tone.MUTED)
        body = QWidget()
        body.setObjectName("plain")
        form = QFormLayout(body)
        form.setContentsMargins(0, 4, 0, 0)
        rows = (
            ("Acercar el vídeo", self._zoom, "1.0 = entero; más = se ve más grande y se cortan los lados"),
            ("Duración de cada Short", self._duration, "Jefes y acción (las cinemáticas van enteras)"),
            ("Clips de acción", self._actions, "Cuántos momentos de acción buscar por vídeo (con un "
                                               "máximo, solo entran si queda hueco)"),
            ("Cinemáticas como mucho", self._max_cinematics,
             "Con un máximo de Shorts: cuántas cinemáticas entran, las que mejor se entienden solas"),
            ("Conversaciones como mucho", self._max_dialogues,
             "Con un máximo de Shorts: cuántas conversaciones entran, las mejores"),
            ("Cinemática más larga", self._max_cine, "Si dura más, se parte en varios Shorts"),
            ("Codificar con", self._encoder, ""),
            ("Nombre de los archivos", self._prefix, "Empiezan así: NTE_1_jefe01_00h12m30s.mp4"),
        )
        for label, widget, help_text in rows:
            form.addRow(label_with_help(label, help_text), widget)
        form.addRow(self._use_gpu)
        form.addRow(self._audio_only)
        body.setVisible(False)

        def flip(open_: bool) -> None:
            body.setVisible(open_)
            set_icon(toggle, "chevron-down" if open_ else "chevron-right", Tone.MUTED)

        toggle.toggled.connect(flip)
        box = QWidget()
        box.setObjectName("plain")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(toggle)
        layout.addWidget(body)
        return box

    def _sync_best(self) -> None:
        limited = self._best.value() > 0
        self._max_cinematics.setEnabled(limited)
        self._max_dialogues.setEnabled(limited)

    def _sync_zoom(self) -> None:
        self._zoom.setEnabled("blur" in (self._mode.currentData(), self._scene_mode.currentData()))


def _int(low: int, high: int, suffix: str) -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setSuffix(suffix)
    return box


def _double(low: float, high: float, step: float) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(low, high)
    box.setSingleStep(step)
    box.setDecimals(1)
    return box
