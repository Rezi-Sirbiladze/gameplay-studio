"""Modo claro y oscuro: se recuerda, tiene todos los colores, se lee bien y llega a lo que la hoja
de estilos no pinta. Y el movimiento de los widgets: pasa por los valores de en medio."""
from __future__ import annotations

import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen" if os.name != "nt" else "windows")
HAS_QT = importlib.util.find_spec("PySide6") is not None

from shorts_app.presenters import ThemePresenter
from shorts_app.services.contracts import PreferencesStore

if HAS_QT:      # `ui/` importa Qt al cargarse
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel, QTableWidget, QTableWidgetItem

    from shorts_app.main import build_app
    from shorts_app.ui import theme
    from shorts_app.ui.palette import DARK, LIGHT, Tone
    from shorts_app.ui.tinted import retint, set_icon, tint_text
    from shorts_app.ui.widgets.drop_zone import DropZone


class _MemoryPrefs(PreferencesStore):
    def __init__(self) -> None:
        self.data: Dict[str, Dict[str, Any]] = {}

    def load_section(self, name: str) -> Dict[str, Any]:
        return self.data.get(name, {})

    def save_section(self, name: str, values: Dict[str, Any]) -> None:
        self.data[name] = values


class _View:
    def __init__(self) -> None:
        self.shown: List[bool] = []

    def show_theme(self, dark: bool) -> None:
        self.shown.append(dark)


class ThemePresenterTest(unittest.TestCase):
    def test_starts_light_and_remembers_the_choice(self):
        prefs, view = _MemoryPrefs(), _View()
        presenter = ThemePresenter(view, prefs)
        presenter.start()
        presenter.toggle()
        self.assertEqual(view.shown, [False, True])
        next_time = _View()
        ThemePresenter(next_time, prefs).start()
        self.assertEqual(next_time.shown, [True])

    def test_toggle_goes_back(self):
        prefs, view = _MemoryPrefs(), _View()
        presenter = ThemePresenter(view, prefs)
        presenter.start()
        presenter.toggle()
        presenter.toggle()
        self.assertEqual(view.shown[-1], False)
        next_time = _View()
        ThemePresenter(next_time, prefs).start()
        self.assertEqual(next_time.shown, [False])


@unittest.skipUnless(HAS_QT, "sin PySide6")
class ColorsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        theme.apply_colors(self.app, dark=False)

    def test_both_modes_have_every_tone(self):
        self.assertEqual(set(LIGHT), set(Tone))
        self.assertEqual(set(DARK), set(Tone))

    def test_style_sheet_is_complete_in_both_modes(self):
        for dark in (False, True):
            theme.apply_colors(self.app, dark)
            sheet = theme.style_sheet()
            self.assertEqual(re.findall(r"@\w+@", sheet), [])
            for path in re.findall(r"url\((.+?)\)", sheet):
                self.assertTrue(os.path.isfile(path), path)

    def test_text_is_readable_in_both_modes(self):
        """Contraste AA (4,5) de cada letra sobre los fondos donde sale."""
        on_panel = (Tone.TEXT, Tone.MUTED, Tone.PROPOSAL, Tone.WARNING, Tone.KIND_BOSS, Tone.KIND_CINEMATIC,
                    Tone.KIND_DIALOGUE, Tone.KIND_EXPLORE, Tone.ACCENT)
        pairs = [(ink, Tone.PANEL) for ink in on_panel]
        pairs += [(Tone.TEXT, tone) for tone in Tone if tone.name.startswith("STAGE_")]
        pairs += [(Tone.TEXT, Tone.BASE), (Tone.MUTED, Tone.BASE), (Tone.TEXT, Tone.SELECTION),
                  (Tone.ON_INK, Tone.TEXT), (Tone.ON_BUTTON_HOVER, Tone.BUTTON_HOVER),
                  (Tone.ON_BUTTON_HOVER, Tone.BUTTON_DOWN), (Tone.ON_BLOCK, Tone.BLOCK),
                  (Tone.ON_HIGHLIGHT, Tone.HIGHLIGHT)]
        for name, colors in (("claro", LIGHT), ("oscuro", DARK)):
            for ink, ground in pairs:
                with self.subTest(modo=name, letra=ink.name, fondo=ground.name):
                    self.assertGreaterEqual(_contrast(colors[ink], colors[ground]), 4.5)

    def test_icons_and_cells_follow_the_mode(self):
        label, table = QLabel(), QTableWidget(1, 1)
        set_icon(label, "square", Tone.TEXT)
        cell = QTableWidgetItem("Jefe")
        tint_text(cell, Tone.KIND_BOSS)
        table.setItem(0, 0, cell)
        edited = []
        table.itemChanged.connect(edited.append)
        before = label.pixmap().toImage()
        theme.apply_colors(self.app, dark=True)
        retint([label, table])
        self.assertNotEqual(label.pixmap().toImage(), before)
        self.assertEqual(cell.foreground().color().name(), DARK[Tone.KIND_BOSS])
        self.assertEqual(edited, [])        # cambiar de modo no cuenta como editar la tabla


@unittest.skipUnless(HAS_QT, "sin PySide6")
class DropZoneMotionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_circle_grows_step_by_step(self):
        """Rezi, 23 dic: «no hay animación, son dos frames»."""
        had_effects = QApplication.isEffectEnabled(Qt.UIEffect.UI_General)
        self.addCleanup(QApplication.setEffectEnabled, Qt.UIEffect.UI_General, had_effects)
        QApplication.setEffectEnabled(Qt.UIEffect.UI_General, True)     # sin pantalla vienen quitadas
        zone = DropZone()
        zone.show_empty()
        zone.show()
        seen = []
        zone._swell.valueChanged.connect(seen.append)
        zone.set_dragging(True)
        QTest.qWait(700)
        steps = [v for v in seen if v not in (0.0, 1.0)]     # OutBack se pasa de 1: también son pasos
        self.assertGreater(len(steps), 3)
        self.assertEqual(zone._swell.value, 1.0)
        zone.close()

    def test_disabled_zone_does_not_react(self):
        zone = DropZone()
        zone.set_dragging(True)
        self.assertEqual(zone._swell.value, 1.0)        # sin verse, llega de golpe
        zone.setEnabled(False)
        self.assertEqual(zone._swell.value, 0.0)


@unittest.skipUnless(HAS_QT, "sin PySide6")
class WholeAppTest(unittest.TestCase):
    def test_button_switches_the_app_and_it_is_remembered(self):
        app = QApplication.instance() or QApplication([])
        self.addCleanup(theme.apply_colors, app, False)
        with tempfile.TemporaryDirectory() as folder:
            opened = build_app(Path(folder))
            opened.window.resize(1600, 900)
            opened.window.show()
            headline = opened.window.home_page._headline
            size = headline.font().pixelSize()
            self.assertGreater(size, 0)
            opened.window.home_page.theme_button.click()
            self.assertEqual(headline.font().pixelSize(), size)      # el titular no encoge
            self.assertTrue(theme.is_dark())
            theme.apply_colors(app, dark=False)
            again = build_app(Path(folder))
            self.assertTrue(theme.is_dark())
            ink = again.window.home_page._open.icon().pixmap(16, 16).toImage()      # puesto antes de enseñarla
            solid = {ink.pixelColor(x, y).name() for x in range(16) for y in range(16) if ink.pixelColor(x, y).alpha() == 255}
            self.assertEqual(solid, {DARK[Tone.TEXT]})
            for each in (opened, again):
                each.window.hide()
                each.window.deleteLater()


def _contrast(first: str, second: str) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _luminance(code: str) -> float:
    channels = [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


if __name__ == "__main__":
    unittest.main()
