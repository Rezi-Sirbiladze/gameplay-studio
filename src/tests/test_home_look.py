"""Aspecto de la pantalla de inicio: titular y color según lo que está pasando, y que la hoja de
estilos tome sus colores de `Palette`."""
from __future__ import annotations

import importlib.util
import os
import re
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen" if os.name != "nt" else "windows")
HAS_QT = importlib.util.find_spec("PySide6") is not None

if HAS_QT:      # `ui/` importa Qt al cargarse
    from PySide6.QtWidgets import QApplication, QLabel

    from shorts_app.domain import Progress
    from shorts_app.domain.plan_overview import PlanOverview, PlanRow
    from shorts_app.presenters.autopilot_presenter import LABELS, SHORTS, SUMMARY, UPLOAD, Step, StepState
    from shorts_app.ui import home_look, theme
    from shorts_app.ui.main_window import OPEN_SIZE, MainWindow
    from shorts_app.ui.widgets.home_page import HomePage
    from shorts_app.ui.widgets.pill_button import HERO_HEIGHT


if HAS_QT:
    _PLAN = PlanOverview((PlanRow("Vídeo completo", "Ya está en YouTube"),
                          PlanRow("10 Shorts", "del mar 22 al jue 31 dic, 20:00", "uno al día"),
                          PlanRow("Resumen", "dom 27 dic, 20:00")),
                         details=("Lista: ninguna (escríbela en Configuración › Publicar)",))


def _steps(**states):
    return [Step(label, states.get(key, StepState.PENDING)) for label, key in zip(LABELS, ("shorts", "summary", "upload"))]


@unittest.skipUnless(HAS_QT, "sin PySide6")
class HomeLookTest(unittest.TestCase):
    def test_idle_depends_on_video_and_last_result(self):
        self.assertIs(home_look.idle_look(False, None, None), home_look.EMPTY)
        self.assertIs(home_look.idle_look(True, None, UPLOAD), home_look.READY)
        self.assertIs(home_look.idle_look(True, True, SUMMARY), home_look.CREATED)
        self.assertIs(home_look.idle_look(True, True, UPLOAD), home_look.UPLOADED)
        self.assertIs(home_look.idle_look(True, False, SHORTS), home_look.STOPPED)

    def test_every_step_has_its_look(self):
        self.assertEqual(set(home_look.RUNNING), set(range(len(LABELS))))
        self.assertEqual(home_look.running_step(_steps(shorts=StepState.DONE, summary=StepState.RUNNING)), SUMMARY)
        self.assertIsNone(home_look.running_step(_steps(shorts=StepState.DONE)))


@unittest.skipUnless(HAS_QT, "sin PySide6")
class StyleSheetTest(unittest.TestCase):
    def test_all_marks_are_resolved(self):
        self.assertEqual(re.findall(r"@\w+@", theme.style_sheet()), [])


@unittest.skipUnless(HAS_QT, "sin PySide6")
class HomePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.page = HomePage()
        self.page.show_video("partida.mkv", "1:00:00")

    def test_look_follows_the_run_in_the_order_the_presenter_calls(self):
        """Entre acabar y saber el resultado no debe asomar «Partida lista»."""
        page = self.page
        self.assertIs(page._look, home_look.READY)
        page.set_running(True)
        page.show_steps(_steps(upload=StepState.RUNNING))
        page.show_progress(Progress("Subiendo", 40))
        self.assertIs(page._look, home_look.RUNNING[UPLOAD])
        page.show_steps(_steps(upload=StepState.DONE))
        page.set_running(False)
        self.assertIs(page._look, home_look.RUNNING[UPLOAD])
        page.show_outcome(True, "Listo")
        self.assertIs(page._look, home_look.UPLOADED)

    def test_new_video_clears_the_result(self):
        self.page.show_outcome(False, "Parado.")
        self.page.show_outcome(None, "")
        self.assertIs(self.page._look, home_look.READY)


@unittest.skipUnless(HAS_QT, "sin PySide6")
class NarrowWindowTest(unittest.TestCase):
    """Rezi, 23 dic: la app se abre a lo estrecho y el doble de alta; ahí tiene que caber."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme.apply_theme(cls.app)

    def setUp(self):
        self.window = MainWindow("Prueba")
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.hide)
        self.window.show()
        self.window.resize(OPEN_SIZE)

    def _settle(self):
        for _ in range(8):
            self.app.processEvents()

    def test_everything_fits_with_a_video_and_its_plan(self):
        home = self.window.home_page
        home.show_video("apex 75.mkv", "1:33:36  ·  57.0 GB")
        home.show_steps(_steps())
        home.show_plan(_PLAN)
        self._settle()
        scroll = self.window._home_screen
        self.assertEqual((scroll.horizontalScrollBar().maximum(), scroll.verticalScrollBar().maximum()), (0, 0))

    def test_the_plan_is_one_row_each_with_the_rest_in_the_help(self):
        home = self.window.home_page
        home.show_steps(_steps())
        home.show_plan(_PLAN)
        self._settle()
        texts = [label.text() for label in home._plan.findChildren(QLabel) if label.isVisible() and label.text()]
        self.assertEqual(texts, ["Qué se publica y cuándo", "Vídeo completo", "Ya está en YouTube", "10 Shorts",
                                 "del mar 22 al jue 31 dic, 20:00\nuno al día", "Resumen", "dom 27 dic, 20:00"])
        self.assertIn("Lista: ninguna", home._plan._help.toolTip())

    def test_low_window_scrolls_instead_of_squashing_the_buttons(self):
        home = self.window.home_page
        self.window.resize(460, 500)
        self._settle()
        self.assertEqual(home._create.height(), HERO_HEIGHT)
        self.assertGreater(self.window._home_screen.verticalScrollBar().maximum(), 0)

    def test_long_file_name_ends_in_dots_and_is_whole_in_the_tooltip(self):
        name = "una partida con un nombre larguísimo que no cabe en la ventana estrecha 75.mkv"
        self.window.home_page.show_video(name, "1:33:36  ·  57.0 GB")
        self._settle()
        label = self.window.home_page._video_name
        self.assertIn("…", label.text())
        self.assertEqual(label.toolTip(), name)

    def test_settings_grow_the_window_and_home_gives_it_back(self):
        self.window.show_settings()
        self._settle()
        self.assertTrue(self.window.isMaximized())
        self.window.show_home()
        self._settle()
        self.assertFalse(self.window.isMaximized())
        self.assertEqual(self.window.size(), OPEN_SIZE)

    def test_home_goes_back_to_one_column_from_any_width(self):
        """Rezi, 23 dic: al volver de Configuración se quedaba con las dos columnas, cortada."""
        home, scroll = self.window.home_page, self.window._home_screen
        home.show_steps(_steps())           # sin vídeo: «Suelta aquí» es el titular más ancho
        for width in (2048, 1300, 920):
            self.window.resize(width, 1100)
            self._settle()
            self.assertTrue(home._wide)
            self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
            self.assertLessEqual(home.layout().minimumSize().width(), home.width())      # nada se corta
            self.window.resize(OPEN_SIZE)
            self.assertFalse(home._wide)            # a la primera: en Windows no hay una segunda
            self._settle()
            self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
            self.assertLessEqual(home.layout().minimumSize().width(), home.width())


if __name__ == "__main__":
    unittest.main()
