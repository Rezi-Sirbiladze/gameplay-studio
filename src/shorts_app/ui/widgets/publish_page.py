"""Pestaña Publicar: canal de YouTube, calendario, lista de lo que se sube y la subida.
Cumple el contrato `PublishView`; no decide nada (ver `PublishPresenter`)."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QDate, QLocale, QPoint, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap, QTextCharFormat
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSpinBox, QSplitter, QTableWidgetItem, QVBoxLayout, QWidget)

from ...domain import Progress
from ...domain.publishing import MAX_SHORTS_PER_DAY, LongSource, LongTiming
from ...presenters.views import AccountState, PublishRow, PublishSettings
from ..theme import Tone, icon
from ..tinted import tint_text
from .common import SectionHeader, StatusLine, as_card, editable_table, icon_button, label_with_help, muted_label
from .progress_panel import ProgressPanel

_HEADERS = ("", "", "Título", "Tipo", "Momento", "Día")
_INCLUDE, _IMAGE, _TITLE, _KIND, _MOMENT, _WHEN = range(len(_HEADERS))
_LINK = _WHEN                 # ya subido: doble clic en el día abre el vídeo en YouTube
_THUMB = QSize(45, 80)        # Short vertical en miniatura
_KIND_TONES = {"Vídeo completo": Tone.ACCENT, "Montaje": Tone.ACCENT, "Jefe": Tone.KIND_BOSS,
               "Cinemática": Tone.KIND_CINEMATIC, "Conversación": Tone.KIND_DIALOGUE, "Acción": Tone.KIND_EXPLORE, "Pin": Tone.ACCENT}
_TIMINGS = ((LongTiming.SAME_DAY, "El mismo día que su primer Short"),
            (LongTiming.DAY_BEFORE, "Un día antes que sus Shorts"),
            (LongTiming.IMMEDIATE, "En cuanto se suba (público)"))
_SOURCES = ((LongSource.APP, "Lo sube la app"),
            (LongSource.YOUTUBE, "Ya está en YouTube (lo subí yo)"),
            (LongSource.NONE, "Sin vídeo completo (solo Shorts)"))
_COVER = QSize(224, 126)      # miniatura del vídeo largo (16:9)
COVER_HELP = ("La app la hace sola con un fotograma del último jefe del vídeo (poco antes del golpe de "
              "gracia) y su nombre en grande. Se guarda en la carpeta de salida («miniatura_<vídeo>.jpg») "
              "para subirla a mano si quieres. Si la app sube el vídeo completo, la pone ella (YouTube "
              "solo lo deja en canales verificados con el teléfono). Clic en la imagen para verla grande.")
_TYPING_PAUSE_MS = 600       # el texto largo se guarda al dejar de escribir, no en cada tecla
LEFT_WIDTH = 412

GUIDE = ("Una sola vez: crea un proyecto en Google Cloud, activa «YouTube Data API v3», "
         "configura la pantalla de permisos y crea un «ID de cliente OAuth» de tipo «App de escritorio». "
         "Descarga su JSON y elígelo aquí con «Elegir archivo…». Luego «Conectar con YouTube» abre el "
         "navegador para dar permiso a tu canal. Guía completa: 08-publicar-en-youtube.md.")
CALENDAR_HELP = ("«Shorts al día»: cuántos salen cada día. El último a las 20:00 (hora de Madrid) y los "
                 "demás cada 3 horas antes (3 al día: 14:00, 17:00 y 20:00). Si no llenan el último día, "
                 "se reparten: 10 Shorts a 3 al día salen 4 + 3 + 3.<br><br>Se empieza el día siguiente "
                 "al último Short que ya tienes programado en el canal; puedes elegir otro primer día a mano. "
                 "El vídeo completo sale a la vez que su primer Short.")
DETAILS_HELP = ("Lo que se pone en todo lo que sube la app. Lo normal es dejarlo vacío: el primer "
                "capítulo de cada juego súbelo tú con su lista y sus etiquetas, y en los siguientes («NTE #2», "
                "«NTE #3»…) la app las coge del capítulo anterior del canal (mismo título, otro número).<br><br>"
                "«Lista»: el nombre de una lista de tu canal, si quieres otra. Vacío = la del vídeo completo "
                "(si lo subiste tú y está en una) o la del capítulo anterior.<br><br>"
                "«Etiquetas»: separadas por comas. Se suman a las del vídeo completo y del capítulo anterior; "
                "en cada Short, además, el jefe o quién habla.<br><br>Siempre: sin promoción de pago, sin contenido "
                "alterado o sintético (IA) y no es para niños. Los Shorts y montajes llevan miniatura (un "
                "fotograma), puesta cuando YouTube termina de procesarlos.")
LONG_HELP = ("«Lo sube la app»: con el texto de abajo y los capítulos de la pestaña «Pines y capítulos» "
             "en la descripción.<br><br>«Ya está en YouTube»: si lo subiste tú (suele ir más rápido desde "
             "YouTube Studio), pega su enlace. No se vuelve a subir: los Shorts llevan ese enlace y empiezan "
             "el día que se publica. Los capítulos ponlos tú en su descripción («Copiar»).")
LIST_HELP = ("Marca qué se sube, cambia el título con doble clic y el orden con las flechas. "
             "Los montajes (pestaña Montajes) van al final y se reparten entre los días de los Shorts, "
             "a las 20:00, con sus capítulos y el enlace al vídeo completo. "
             "Doble clic en la imagen o en el momento para ver el Short. "
             "Todo queda privado y YouTube lo publica solo en su día. Lo ya subido no se repite.")


class PublishPage(QWidget):
    client_secret_chosen = Signal(Path)
    connect_requested = Signal()
    disconnect_requested = Signal()
    read_calendar_requested = Signal()
    follow_channel_requested = Signal()     # olvidar el día elegido a mano
    first_day_changed = Signal(object)      # date
    timing_changed = Signal(str)
    long_source_changed = Signal(str)
    existing_link_changed = Signal(str)
    long_title_changed = Signal(str)
    intro_changed = Signal(str)
    tags_changed = Signal(str)
    playlist_changed = Signal(str)
    per_day_changed = Signal(int)
    set_thumbnail_toggled = Signal(bool)
    open_thumbnail_requested = Signal()
    link_toggled = Signal(bool)
    title_edited = Signal(str, str)         # (archivo, título)
    include_toggled = Signal(str, bool)
    move_requested = Signal(str, int)       # (archivo, -1 sube / +1 baja)
    preview_requested = Signal(str)         # ver ese Short (doble clic en la imagen o el momento)
    edit_requested = Signal(str)            # editar su inicio y fin (clic derecho)
    upload_requested = Signal()
    cancel_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._keys: List[str] = []
        self._long_keys: set = set()
        self._build_widgets()
        self._connect_widgets()
        self._build_layout()

    # --- PublishView ---------------------------------------------------------------------
    def show_account(self, state: AccountState, text: str) -> None:
        ok = {AccountState.CONNECTED: True, AccountState.WORKING: None}.get(state, False)
        self._account.show_status(ok, text)
        self._choose_secret.setVisible(state == AccountState.NO_CREDENTIALS)
        self._connect.setVisible(state in (AccountState.DISCONNECTED, AccountState.NO_CREDENTIALS))
        self._connect.setEnabled(state == AccountState.DISCONNECTED)
        self._disconnect.setVisible(state == AccountState.CONNECTED)
        self._read_calendar.setEnabled(state == AccountState.CONNECTED)

    def show_settings(self, settings: PublishSettings) -> None:
        widgets = (self._first_day, self._per_day, self._timing, self._long_source, self._existing_link, self._long_title,
                   self._intro, self._link, self._set_cover, self._tags, self._playlist)
        for widget in widgets:
            widget.blockSignals(True)   # pintar no es editar
        tomorrow = date.today() + timedelta(1)
        self._first_day.setMinimumDate(_qdate(tomorrow))
        self._first_day.setDate(_qdate(settings.first_day or tomorrow))
        self._first_day.setEnabled(settings.has_long_video)
        self._follow.setVisible(not settings.follows_channel)
        self._per_day.setValue(settings.shorts_per_day)
        index = next((i for i, (t, _) in enumerate(_TIMINGS) if t.value == settings.timing), 0)
        self._timing.setCurrentIndex(index)
        source = LongSource(settings.long_source)
        self._long_source.setCurrentIndex(next(i for i, (s, _) in enumerate(_SOURCES) if s == source))
        if self._existing_link.text() != settings.existing_link and not self._existing_link.hasFocus():
            self._existing_link.setText(settings.existing_link)
        self._existing_status.setText(settings.existing_status)
        if self._long_title.text() != settings.long_title:
            self._long_title.setText(settings.long_title)
        if self._intro.toPlainText() != settings.intro and not self._intro.hasFocus():
            self._intro.setPlainText(settings.intro)
        self._link.setChecked(settings.link_in_shorts)
        self._series_note.setText(settings.series_note)
        self._series_note.setVisible(bool(settings.series_note))
        for edit, value in ((self._tags, settings.tags), (self._playlist, settings.playlist)):
            if edit.text() != value and not edit.hasFocus():
                edit.setText(value)
        with_long = settings.has_long_video and source != LongSource.NONE
        self._timing.setEnabled(with_long)
        self._link.setEnabled(with_long)
        self._long_title.setEnabled(settings.has_long_video)
        self._long_source.setEnabled(settings.has_long_video)
        for widget in (self._existing_link, self._existing_status):
            widget.setVisible(source == LongSource.YOUTUBE)
        self._intro.setVisible(source == LongSource.APP)
        self._show_cover(settings, source)
        for widget in widgets:
            widget.blockSignals(False)

    def _show_cover(self, settings: PublishSettings, source: LongSource) -> None:
        if settings.thumbnail and settings.thumbnail.is_file():
            pixmap = QPixmap(str(settings.thumbnail))
            self._cover.setPixmap(pixmap.scaled(_COVER, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
            self._cover.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self._cover.clear()
            self._cover.setText("Sin miniatura todavía")
            self._cover.unsetCursor()
        self._cover_note.setText(settings.thumbnail_note)
        self._set_cover.setChecked(settings.set_thumbnail)
        self._set_cover.setVisible(source == LongSource.APP)

    def show_calendar_note(self, text: str) -> None:
        self._calendar_note.setText(text)

    def show_rows(self, rows: List[PublishRow]) -> None:
        selected = self._selected_key()
        self._keys = [r.key for r in rows]
        self._long_keys = {r.key for r in rows if r.is_long}
        self._table.blockSignals(True)
        self._table.setRowCount(len(rows))
        for row, data in enumerate(rows):
            include = QTableWidgetItem()
            include.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            include.setCheckState(Qt.CheckState.Checked if data.include else Qt.CheckState.Unchecked)
            self._table.setItem(row, _INCLUDE, include)
            when = _read_only(data.when)
            when.setData(Qt.ItemDataRole.UserRole, data.url)
            if data.url:
                tint_text(when, Tone.PROPOSAL)
                when.setToolTip(f"Doble clic para abrirlo en YouTube<br><small>{data.url}</small>")
            self._table.setItem(row, _WHEN, when)
            kind = _read_only(data.kind)
            tint_text(kind, _KIND_TONES.get(data.kind, Tone.TEXT))
            self._table.setItem(row, _KIND, kind)
            image = _read_only("")
            if data.thumbnail:
                image.setData(Qt.ItemDataRole.DecorationRole,
                              QPixmap(str(data.thumbnail)).scaled(_THUMB, Qt.AspectRatioMode.KeepAspectRatio,
                                                                  Qt.TransformationMode.SmoothTransformation))
            image.setToolTip("Doble clic para ver el Short")
            self._table.setItem(row, _IMAGE, image)
            moment = _read_only(data.moment)
            moment.setToolTip("Dónde está en el vídeo completo. Doble clic para ver el Short")
            self._table.setItem(row, _MOMENT, moment)
            title = QTableWidgetItem(data.title)
            title.setToolTip(f"{data.title}<br><small>{data.key}</small>")
            if data.url:   # ya subido: el título ya no se cambia desde aquí
                title.setFlags(title.flags() & ~Qt.ItemFlag.ItemIsEditable)
                include.setFlags(include.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self._table.setItem(row, _TITLE, title)
        self._table.blockSignals(False)
        if selected in self._keys:
            self._table.selectRow(self._keys.index(selected))
        montages = sum(1 for r in rows if r.kind == "Montaje")
        shorts = sum(1 for r in rows if not r.is_long) - montages
        parts = [f"{shorts} Short{'' if shorts == 1 else 's'}"]
        if montages:
            parts.append(f"{montages} montaje{'' if montages == 1 else 's'}")
        self._list_title.setText(f"Qué se sube ({', '.join(parts)})" if rows else "Qué se sube")

    def show_problems(self, problems: List[str]) -> None:
        self._problems.show_status(False if problems else None, " ".join(problems))

    def set_can_upload(self, enabled: bool, label: str) -> None:
        self._upload.setEnabled(enabled)
        self._upload.setText(label)

    def set_running(self, running: bool) -> None:
        self._upload.setVisible(not running)
        self._cancel.setVisible(running)
        for widget in (self._left, self._table, self._up, self._down):
            widget.setEnabled(not running)

    def show_progress(self, progress: Progress) -> None:
        self._progress.show_progress(progress)

    def append_log(self, line: str) -> None:
        self._progress.append_log(line)

    def clear_log(self) -> None:
        self._progress.clear_log()

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, "Publicar en YouTube", message)

    def confirm(self, question: str) -> bool:
        return QMessageBox.question(self, "Publicar en YouTube", question) == QMessageBox.StandardButton.Yes

    # --- construcción --------------------------------------------------------------------
    def _build_widgets(self) -> None:
        self._account = StatusLine()
        self._choose_secret = icon_button("Elegir archivo…", "folder-open",
                                          tooltip="El JSON del «ID de cliente OAuth» descargado de Google Cloud")
        self._connect = icon_button("Conectar con YouTube", "log-in")
        self._disconnect = icon_button("Desconectar", "log-out", tooltip="Olvida el permiso guardado en este PC")

        self._first_day = QDateEdit()
        self._first_day.setCalendarPopup(True)
        self._first_day.setLocale(QLocale(QLocale.Language.Spanish, QLocale.Country.Spain))
        self._first_day.setDisplayFormat("dddd d 'de' MMMM yyyy")
        self._first_day.calendarWidget().setLocale(self._first_day.locale())
        for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):       # de fábrica en rojo puro: en oscuro no se lee
            self._first_day.calendarWidget().setWeekdayTextFormat(day, QTextCharFormat())
        self._read_calendar = icon_button("", "refresh-cw", tooltip="Mirar en el canal qué día toca")
        self._follow = QPushButton("Usar el día del canal")
        self._calendar_note = muted_label("")
        self._calendar_note.setWordWrap(True)
        self._per_day = QSpinBox()
        self._per_day.setRange(1, MAX_SHORTS_PER_DAY)
        self._per_day.setToolTip("Cuántos Shorts se publican cada día")
        self._timing = QComboBox()
        for _, label in _TIMINGS:
            self._timing.addItem(label)

        self._long_source = QComboBox()
        for _, label in _SOURCES:
            self._long_source.addItem(label)
        for box in (self._timing, self._long_source):   # la columna es estrecha: que no manden sus textos largos
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(12)
        self._existing_link = QLineEdit()
        self._existing_link.setPlaceholderText("Enlace del vídeo, p. ej. https://youtu.be/…")
        self._existing_status = muted_label("")
        self._existing_status.setWordWrap(True)
        self._long_title = QLineEdit()
        self._long_title.setPlaceholderText("p. ej. LOTF #13")
        self._intro = QPlainTextEdit()
        self._intro.setPlaceholderText("Texto que va antes de los capítulos (opcional)")
        self._intro.setFixedHeight(90)
        self._intro_timer = QTimer(self)
        self._intro_timer.setSingleShot(True)
        self._intro_timer.setInterval(_TYPING_PAUSE_MS)
        self._link = QCheckBox("Poner el enlace al vídeo completo en cada Short")
        self._playlist = QLineEdit()
        self._playlist.setPlaceholderText("La del vídeo completo o la del capítulo anterior")
        self._series_note = muted_label("")
        self._series_note.setWordWrap(True)
        self._tags = QLineEdit()
        self._tags.setPlaceholderText("Las del capítulo anterior (y estas, si escribes)")
        self._cover = _ClickableLabel()
        self._cover.setObjectName("coverPreview")
        self._cover.setFixedSize(_COVER)
        self._cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cover_note = muted_label("")
        self._cover_note.setWordWrap(True)
        self._set_cover = QCheckBox("Ponerla en YouTube al subir el vídeo completo")

        self._table = editable_table(_HEADERS)
        header = self._table.horizontalHeader()
        self._table.setWordWrap(False)   # títulos en una línea («…» si no caben; el entero en el tooltip)
        self._table.setIconSize(_THUMB)
        self._table.verticalHeader().setDefaultSectionSize(_THUMB.height() + 8)
        for column in (_INCLUDE, _WHEN, _KIND, _MOMENT):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_IMAGE, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(_IMAGE, _THUMB.width() + 12)
        header.setSectionResizeMode(_TITLE, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeaderItem(_INCLUDE).setToolTip("Marcado = se sube")
        self._up = icon_button("", "arrow-up", tooltip="Publicar antes el Short elegido")
        self._down = icon_button("", "arrow-down", tooltip="Publicar después el Short elegido")
        self._problems = StatusLine()
        self._progress = ProgressPanel(title_text="Subida", log_max_height=140)
        self._upload = icon_button("Subir y programar", "upload", primary=True)
        self._cancel = QPushButton("Parar la subida")
        self._cancel.setObjectName("danger")
        self._cancel.setVisible(False)

    def _connect_widgets(self) -> None:
        self._choose_secret.clicked.connect(self._pick_client_secret)
        self._connect.clicked.connect(self.connect_requested)
        self._disconnect.clicked.connect(self.disconnect_requested)
        self._read_calendar.clicked.connect(self.read_calendar_requested)
        self._follow.clicked.connect(self.follow_channel_requested)
        self._first_day.dateChanged.connect(lambda d: self.first_day_changed.emit(d.toPython()))
        self._per_day.valueChanged.connect(self.per_day_changed)
        self._timing.currentIndexChanged.connect(lambda i: self.timing_changed.emit(_TIMINGS[i][0].value))
        self._long_source.currentIndexChanged.connect(lambda i: self.long_source_changed.emit(_SOURCES[i][0].value))
        self._existing_link.editingFinished.connect(lambda: self.existing_link_changed.emit(self._existing_link.text()))
        self._long_title.editingFinished.connect(lambda: self.long_title_changed.emit(self._long_title.text()))
        self._intro.textChanged.connect(self._intro_timer.start)
        self._intro_timer.timeout.connect(lambda: self.intro_changed.emit(self._intro.toPlainText()))
        self._link.toggled.connect(self.link_toggled)
        self._tags.editingFinished.connect(lambda: self.tags_changed.emit(self._tags.text()))
        self._playlist.editingFinished.connect(lambda: self.playlist_changed.emit(self._playlist.text()))
        self._set_cover.toggled.connect(self.set_thumbnail_toggled)
        self._cover.clicked.connect(self.open_thumbnail_requested)
        self._table.itemChanged.connect(self._on_item_changed)
        self._table.cellDoubleClicked.connect(self._on_double_click)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._menu)
        self._up.clicked.connect(lambda: self._move(-1))
        self._down.clicked.connect(lambda: self._move(+1))
        self._upload.clicked.connect(self.upload_requested)
        self._cancel.clicked.connect(self.cancel_requested)

    def _build_layout(self) -> None:
        channel = as_card(QWidget())
        channel_layout = QVBoxLayout(channel)
        channel_layout.addWidget(SectionHeader("Canal de YouTube", GUIDE))
        channel_layout.addWidget(self._account)
        buttons = QHBoxLayout()
        for button in (self._choose_secret, self._connect, self._disconnect):
            buttons.addWidget(button)
        buttons.addStretch()
        channel_layout.addLayout(buttons)

        calendar = as_card(QWidget())
        day_row = QHBoxLayout()
        day_row.addWidget(self._first_day, stretch=1)
        day_row.addWidget(self._read_calendar)
        form = QFormLayout()
        form.addRow("Primer día", day_row)
        form.addRow("Shorts al día", self._per_day)
        form.addRow("Vídeo completo", self._timing)
        calendar_layout = QVBoxLayout(calendar)
        calendar_layout.addWidget(SectionHeader("Calendario", CALENDAR_HELP))
        calendar_layout.addLayout(form)
        calendar_layout.addWidget(self._calendar_note)
        calendar_layout.addWidget(self._follow, alignment=Qt.AlignmentFlag.AlignLeft)

        long_card = as_card(QWidget())
        long_layout = QVBoxLayout(long_card)
        long_layout.addWidget(SectionHeader("Vídeo completo", LONG_HELP))
        long_layout.addWidget(self._long_source)
        long_layout.addWidget(self._existing_link)
        long_layout.addWidget(self._existing_status)
        long_layout.addWidget(label_with_help("Título", "Título del vídeo completo. Los Shorts se numeran a partir "
                                                        "de él («LOTF #13 1»…); los de jefes con nombre llevan su "
                                                        "nombre. Si el vídeo ya está en YouTube, solo sirve para "
                                                        "los Shorts."))
        long_layout.addWidget(self._long_title)
        long_layout.addWidget(self._intro)
        long_layout.addWidget(self._link)
        long_layout.addWidget(label_with_help("Miniatura", COVER_HELP))
        long_layout.addWidget(self._cover)
        long_layout.addWidget(self._cover_note)
        long_layout.addWidget(self._set_cover)

        details = as_card(QWidget())
        details_form = QFormLayout()
        details_form.addRow("Lista", self._playlist)
        details_form.addRow("Etiquetas", self._tags)
        details_layout = QVBoxLayout(details)
        details_layout.addWidget(SectionHeader("En YouTube", DETAILS_HELP))
        details_layout.addLayout(details_form)
        details_layout.addWidget(self._series_note)

        column = QWidget()
        column_layout = QVBoxLayout(column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        for card in (channel, calendar, long_card, details):
            column_layout.addWidget(card)
        column_layout.addStretch()
        self._left = QScrollArea()
        self._left.setWidgetResizable(True)
        self._left.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._left.setWidget(column)
        self._left.setMinimumWidth(LEFT_WIDTH)

        list_card = as_card(QWidget())
        self._list_title = SectionHeader("Qué se sube", LIST_HELP)
        title_row = QHBoxLayout()
        title_row.addWidget(self._list_title, stretch=1)
        title_row.addWidget(self._up)
        title_row.addWidget(self._down)
        list_layout = QVBoxLayout(list_card)
        list_layout.addLayout(title_row)
        list_layout.addWidget(self._table, stretch=1)
        list_layout.addWidget(self._problems)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(self._upload)
        actions.addWidget(self._cancel)
        list_layout.addLayout(actions)

        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(list_card)
        right.addWidget(self._progress)
        right.setSizes([520, 220])

        page = QSplitter(Qt.Orientation.Horizontal)
        page.addWidget(self._left)
        page.addWidget(right)
        page.setStretchFactor(0, 0)
        page.setStretchFactor(1, 1)
        page.setSizes([LEFT_WIDTH + 40, 3000])   # el espacio sobrante, para la lista
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(page)

    # --- eventos -------------------------------------------------------------------------
    def _pick_client_secret(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Credenciales de Google Cloud (ID de cliente OAuth)", "",
                                              "JSON (*.json)")
        if path:
            self.client_secret_chosen.emit(Path(path))

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        key = self._keys[item.row()] if 0 <= item.row() < len(self._keys) else ""
        if not key:
            return
        if item.column() == _INCLUDE:
            self.include_toggled.emit(key, item.checkState() == Qt.CheckState.Checked)
        elif item.column() == _TITLE:
            self.title_edited.emit(key, item.text())

    def _on_double_click(self, row: int, column: int) -> None:
        if column in (_IMAGE, _MOMENT) and 0 <= row < len(self._keys):
            self.preview_requested.emit(self._keys[row])
        elif column == _LINK:
            url = self._table.item(row, _LINK).data(Qt.ItemDataRole.UserRole)
            if url:
                QDesktopServices.openUrl(QUrl(url))

    def _menu(self, point: QPoint) -> None:
        row = self._table.rowAt(point.y())
        if not 0 <= row < len(self._keys):
            return
        key = self._keys[row]
        menu = QMenu(self)
        menu.addAction(icon("play"), "Ver", lambda: self.preview_requested.emit(key))
        if key not in self._long_keys:   # el vídeo completo no se edita
            menu.addAction(icon("scissors"), "Editar inicio y fin…", lambda: self.edit_requested.emit(key))
        menu.exec(self._table.viewport().mapToGlobal(point))

    def _move(self, offset: int) -> None:
        key = self._selected_key()
        if key:
            self.move_requested.emit(key, offset)

    def _selected_key(self) -> str:
        row = self._table.currentRow()
        return self._keys[row] if 0 <= row < len(self._keys) else ""


def _read_only(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def _qdate(day: date) -> QDate:
    return QDate(day.year, day.month, day.day)


class _ClickableLabel(QLabel):
    """La miniatura: un clic la abre en grande."""

    clicked = Signal()

    def mouseReleaseEvent(self, event) -> None:   # noqa: N802 (nombre de Qt)
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

