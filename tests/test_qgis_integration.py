# -*- coding: utf-8 -*-
"""Integration tests with QGIS: two polygon layers that share a boundary, a
real map canvas, mouse events into the selection tool, a topological vertex move
with topological editing and snapping, and plugin load/unload.

Run with the Python of QGIS (skipped without QGIS), from the plugin folder:

    "C:\\Program Files\\QGIS 3.44.x\\bin\\python-qgis-ltr.bat" -m unittest discover -s tests
    "C:\\Program Files\\QGIS 4.x\\bin\\python-qgis.bat" -m unittest discover -s tests
"""

import importlib
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from qgis.core import (
        Qgis,
        QgsApplication,
        QgsCoordinateReferenceSystem,
        QgsFeature,
        QgsGeometry,
        QgsPointXY,
        QgsProject,
        QgsRectangle,
        QgsSnappingConfig,
        QgsTolerance,
        QgsVectorLayer,
    )
    from qgis.gui import (
        QgsAdvancedDigitizingDockWidget,
        QgsMapCanvas,
        QgsMapMouseEvent,
    )
    from qgis.PyQt.QtCore import QCoreApplication, QEvent, QPoint, Qt
    from qgis.PyQt.QtWidgets import QMainWindow, QMessageBox
    HAVE_QGIS = True
except ImportError:
    HAVE_QGIS = False

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = None
CRS = "EPSG:3857"
A = "Polygon((0 0, 10 0, 10 10, 0 10, 0 0))"
B = "Polygon((10 0, 20 0, 20 10, 10 10, 10 0))"
FAR = "Polygon((40 0, 50 0, 50 10, 40 10, 40 0))"
NO_MOD = None
MENU = ["Start editing", "Stop editing", "Undo", "Redo", "Layer properties", "Attribute table",
        "Edit attributes", "Zoom to feature", "Zoom to layer"]


def plugin_package():
    sys.path.insert(0, os.path.dirname(PLUGIN_DIR))
    try:
        return importlib.import_module(os.path.basename(PLUGIN_DIR))
    finally:
        sys.path.pop(0)


def polygon_layer(name, wkts):
    lyr = QgsVectorLayer("Polygon?crs={}".format(CRS), name, "memory")
    feats = []
    for wkt in wkts:
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromWkt(wkt))
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(lyr)
    return lyr


def wkt(lyr):
    return [f.geometry().asWkt() for f in sorted(lyr.getFeatures(), key=lambda f: f.id())]


def process_events():
    for _ in range(3):
        QCoreApplication.processEvents()


if HAVE_QGIS:
    class MessageBar:
        def __init__(self):
            self.messages = []

        def pushMessage(self, title, text, level=Qgis.MessageLevel.Info, duration=-1):  # noqa
            self.messages.append((text, level))

    class Iface:
        def __init__(self):
            self.window = QMainWindow()
            self.canvas = QgsMapCanvas(self.window)
            self.window.setCentralWidget(self.canvas)
            self.window.resize(800, 400)
            self.window.show()      # the canvas gets its real size (search radius in pixels)
            process_events()
            self.canvas.setDestinationCrs(QgsCoordinateReferenceSystem(CRS))
            self.canvas.setExtent(QgsRectangle(-5, -5, 55, 15))
            self.cad = QgsAdvancedDigitizingDockWidget(self.canvas, self.window)
            self.bar = MessageBar()
            self.calls = []

        def mapCanvas(self):  # noqa: N802
            return self.canvas

        def mainWindow(self):  # noqa: N802
            return self.window

        def messageBar(self):  # noqa: N802
            return self.bar

        def addToolBar(self, name):  # noqa: N802
            return self.window.addToolBar(name)

        # layer actions: recorded as (method, layer name, extra)
        def showLayerProperties(self, layer, page=""):  # noqa: N802
            self.calls.append(("properties", layer.name(), None))

        def showAttributeTable(self, layer, filter_expression=""):  # noqa: N802
            self.calls.append(("table", layer.name(), filter_expression))

        def openFeatureForm(self, layer, feature, update_only=False, modal=True):  # noqa
            self.calls.append(("form", layer.name(), (feature.id(), modal)))
            return True


@unittest.skipUnless(HAVE_QGIS, "QGIS is not available")
class Integration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        global APP  # pylint: disable=global-statement
        if QgsApplication.instance() is None:
            APP = QgsApplication([], True)
            APP.initQgis()
        cls.pkg = plugin_package()
        cls.session_mod = importlib.import_module(cls.pkg.__name__ + ".session")

    def setUp(self):
        QgsProject.instance().clear()
        self.iface = Iface()
        self.plugin = self.pkg.classFactory(self.iface)
        self.plugin.initGui()
        self.la = polygon_layer("parcels", [A])
        self.lb = polygon_layer("landuse", [B])
        self.lc = polygon_layer("other", [FAR])
        self.canvas = self.iface.canvas
        self.canvas.setLayers([self.la, self.lb, self.lc])
        self.canvas.setExtent(QgsRectangle(-5, -5, 55, 15))
        self.canvas.refresh()

    def tearDown(self):
        self.plugin.unload()
        QgsProject.instance().clear()

    # ------------------------------------------------------------ helpers
    def pixel(self, x, y):
        pt = self.canvas.getCoordinateTransform().transform(QgsPointXY(x, y))
        return QPoint(int(round(pt.x())), int(round(pt.y())))

    def mouse(self, tool, kind, x, y, button=Qt.MouseButton.LeftButton, mods=NO_MOD):
        mods = Qt.KeyboardModifier.NoModifier if mods is None else mods
        if kind == QEvent.Type.MouseMove:
            button = Qt.MouseButton.NoButton
        ev = QgsMapMouseEvent(self.canvas, kind, self.pixel(x, y), button, button, mods)
        {QEvent.Type.MouseButtonPress: tool.canvasPressEvent,
         QEvent.Type.MouseMove: tool.canvasMoveEvent,
         QEvent.Type.MouseButtonRelease: tool.canvasReleaseEvent}[kind](ev)

    def click(self, x, y, mods=NO_MOD):
        self.mouse(self.plugin.tool, QEvent.Type.MouseButtonPress, x, y, mods=mods)
        self.mouse(self.plugin.tool, QEvent.Type.MouseButtonRelease, x, y, mods=mods)

    def drag(self, x1, y1, x2, y2, mods=NO_MOD):
        tool = self.plugin.tool
        self.mouse(tool, QEvent.Type.MouseButtonPress, x1, y1, mods=mods)
        self.mouse(tool, QEvent.Type.MouseMove, (x1 + x2) / 2, (y1 + y2) / 2, mods=mods)
        self.mouse(tool, QEvent.Type.MouseMove, x2, y2, mods=mods)
        self.mouse(tool, QEvent.Type.MouseButtonRelease, x2, y2, mods=mods)

    def use(self, action):
        """Open the menu (it updates which actions are enabled) and click `action`."""
        self.plugin.menu.aboutToShow.emit()
        self.assertTrue(action.isEnabled(), action.text())
        action.trigger()

    def counts(self):
        return [lyr.selectedFeatureCount() for lyr in (self.la, self.lb, self.lc)]

    def select_both(self):
        self.drag(2, 2, 18, 8)
        self.assertEqual(self.counts(), [1, 1, 0])

    def messages(self):
        return [text for text, _level in self.iface.bar.messages]

    def stop(self, answer):
        with mock.patch.object(self.session_mod.QMessageBox, "question",
                               return_value=answer) as asked:
            self.use(self.plugin.act_stop)
        return asked

    def move_shared_vertex(self, src, dst):
        """A topological vertex move as the QGIS vertex tool does it (the tool
        itself is not available to Python): with snapping and topological
        editing on, snap to the vertex near `src` and move it, and the vertices
        on the same spot in every editable layer, to `dst`. One edit command
        per changed layer, all in one user action. Like the real tool, it then
        opens a 'Topological points added' command in every changed layer and,
        as no point is added, takes it back (destroyEditCommand), twice."""
        project = QgsProject.instance()
        project.setTopologicalEditing(True)
        cfg = QgsSnappingConfig(project)
        cfg.setEnabled(True)
        cfg.setMode(Qgis.SnappingMode.AllLayers)
        cfg.setTypeFlag(Qgis.SnappingType.Vertex)
        cfg.setTolerance(12)
        cfg.setUnits(QgsTolerance.UnitType.Pixels)
        project.setSnappingConfig(cfg)
        utils = self.canvas.snappingUtils()
        utils.setConfig(cfg)
        match = utils.snapToMap(self.pixel(src[0] + 0.3, src[1] - 0.2))  # a bit off: snaps
        self.assertTrue(match.isValid() and match.hasVertex())
        at = match.point()

        changed = []
        for lyr in (self.la, self.lb, self.lc):
            if not lyr.isEditable():
                continue
            moves = []
            for f in lyr.getFeatures(QgsRectangle(at.x() - 1e-6, at.y() - 1e-6,
                                                  at.x() + 1e-6, at.y() + 1e-6)):
                _pt, idx, _before, _after, dist = f.geometry().closestVertex(at)
                if dist < 1e-12:
                    moves.append((f.id(), idx))
            if moves:
                lyr.beginEditCommand("Moved vertex")
                for fid, idx in moves:
                    lyr.moveVertex(dst[0], dst[1], fid, idx)
                lyr.endEditCommand()
                changed.append(lyr)
        for _ in range(2):          # the order the QGIS 4.2 Vertex Tool uses
            for lyr in reversed(changed):
                lyr.beginEditCommand("Topological points added by 'Vertex Tool'")
                lyr.destroyEditCommand()
        process_events()  # the user action ends: control returns to the event loop

    # ------------------------------------------------------------ UI
    def menu_texts(self, menu=None):
        menu = menu or self.plugin.menu
        menu.aboutToShow.emit()
        return [a.text() for a in menu.actions() if not a.isSeparator()]

    def entry(self, *path):
        """The menu action at `path`, e.g. ('Attribute table', 'landuse')."""
        menu = self.plugin.menu
        menu.aboutToShow.emit()
        for text in path:
            action = next(a for a in menu.actions() if a.text() == text)
            menu = action.menu()
        return action

    def test_one_icon_with_the_menu_actions(self):
        self.assertEqual(len(self.plugin.toolbar.actions()), 1)
        self.assertEqual(self.menu_texts(), MENU)
        self.plugin.action.trigger()
        self.assertIs(self.canvas.mapTool(), self.plugin.tool)
        self.plugin.action.trigger()
        self.assertIsNot(self.canvas.mapTool(), self.plugin.tool)

    def test_right_click_on_map_opens_menu(self):
        with mock.patch.object(self.plugin.menu, "exec") as exec_:
            self.mouse(self.plugin.tool, QEvent.Type.MouseButtonPress, 5, 5,
                       button=Qt.MouseButton.RightButton)
            self.mouse(self.plugin.tool, QEvent.Type.MouseButtonRelease, 5, 5,
                       button=Qt.MouseButton.RightButton)
        exec_.assert_called_once()
        self.assertEqual(self.counts(), [0, 0, 0])   # right click does not select

    # ------------------------------------------------------------ layer actions
    def test_layer_actions_disabled_without_selection(self):
        for text in MENU[4:]:
            self.assertFalse(self.entry(text).isEnabled(), text)

    def test_one_layer_plain_actions(self):
        self.click(5, 5)                             # one feature in parcels
        for text in MENU[4:]:
            action = self.entry(text)
            self.assertTrue(action.isEnabled(), text)
            self.assertIsNone(action.menu(), text)
        fid = next(self.la.getFeatures()).id()
        self.entry("Layer properties").trigger()
        self.entry("Attribute table").trigger()
        self.entry("Edit attributes").trigger()
        self.assertEqual(self.iface.calls, [
            ("properties", "parcels", None),
            ("table", "parcels", "$id IN ({})".format(fid)),
            ("form", "parcels", (fid, False))])  # not modal: the map stays usable

    def test_several_layers_are_listed_to_choose_from(self):
        self.select_both()
        for text in ("Layer properties", "Attribute table", "Edit attributes", "Zoom to layer"):
            sub = self.entry(text).menu()
            self.assertIsNotNone(sub, text)
            self.assertEqual([a.text() for a in sub.actions()], ["landuse", "parcels"], text)  # panel order
        self.assertIsNone(self.entry("Zoom to feature").menu())   # all selected features
        self.entry("Attribute table", "landuse").trigger()
        self.entry("Edit attributes", "parcels").trigger()
        self.entry("Layer properties", "landuse").trigger()
        self.assertEqual([c[:2] for c in self.iface.calls],
                         [("table", "landuse"), ("form", "parcels"), ("properties", "landuse")])

    def test_edit_attributes_lists_the_features_of_a_layer(self):
        extra = QgsFeature(self.lb.fields())
        extra.setGeometry(QgsGeometry.fromWkt("Polygon((20 0, 30 0, 30 10, 20 10, 20 0))"))
        self.lb.dataProvider().addFeatures([extra])
        self.lb.setDisplayExpression("'part ' || to_string($id)")
        self.drag(2, 2, 28, 8)                       # 1 in parcels, 2 in landuse
        self.assertEqual(self.counts(), [1, 2, 0])
        sub = self.entry("Edit attributes", "landuse").menu()
        self.assertIsNotNone(sub)
        ids = sorted(self.lb.selectedFeatureIds())
        self.assertEqual([a.text() for a in sub.actions()], ["part {}".format(i) for i in ids])
        sub.actions()[1].trigger()
        self.assertEqual(self.iface.calls, [("form", "landuse", (ids[1], False))])

    def test_zoom_to_feature_and_layer(self):
        self.select_both()
        self.canvas.setExtent(QgsRectangle(100, 100, 200, 150))
        self.entry("Zoom to feature").trigger()
        self.assertTrue(self.canvas.extent().contains(QgsRectangle(0, 0, 20, 10)))
        self.assertLess(self.canvas.extent().width(), 40)
        self.canvas.setExtent(QgsRectangle(100, 100, 200, 150))
        self.entry("Zoom to layer", "landuse").trigger()
        extent = self.canvas.extent()
        self.assertTrue(extent.contains(QgsRectangle(10, 0, 20, 10)))
        self.assertFalse(extent.contains(QgsRectangle(-5, 0, 0, 10)), extent.toString())

    def test_layer_actions_follow_the_selection(self):
        self.select_both()
        self.assertEqual(len(self.entry("Attribute table").menu().actions()), 2)
        self.click(15, 5)                            # now only landuse
        action = self.entry("Attribute table")
        self.assertIsNone(action.menu())
        action.trigger()
        self.assertEqual(self.iface.calls[-1][:2], ("table", "landuse"))

    # ------------------------------------------------------------ a) selection
    def test_click_selects_in_every_layer_under_the_cursor(self):
        self.click(10, 5)                            # on the shared boundary
        self.assertEqual(self.counts(), [1, 1, 0])
        self.click(5, 5)                             # inside A only: replaces
        self.assertEqual(self.counts(), [1, 0, 0])

    def test_shift_adds_and_ctrl_removes(self):
        self.click(5, 5)
        self.click(15, 5, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.counts(), [1, 1, 0])
        self.click(5, 5, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.counts(), [0, 1, 0])

    def test_drag_rectangle_selects_in_all_layers(self):
        self.drag(2, 2, 45, 8)
        self.assertEqual(self.counts(), [1, 1, 1])
        self.drag(38, -2, 52, 12, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.counts(), [1, 1, 0])
        self.click(30, 5)                            # empty space clears
        self.assertEqual(self.counts(), [0, 0, 0])

    def test_hidden_layer_is_not_selected(self):
        self.canvas.setLayers([self.la, self.lc])
        self.click(10, 5)
        self.assertEqual(self.counts(), [1, 0, 0])

    # ------------------------------------------------------------ b) start / stop
    def test_start_and_stop_editing_the_selected_layers(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.assertEqual([l.isEditable() for l in (self.la, self.lb, self.lc)],
                         [True, True, False])
        asked = self.stop(QMessageBox.StandardButton.Save)
        asked.assert_not_called()                    # nothing changed: no question
        self.assertFalse(self.la.isEditable() or self.lb.isEditable())

    def editable(self):
        return [lyr.isEditable() for lyr in (self.la, self.lb, self.lc)]

    def test_stop_editing_only_the_selected_layers(self):
        self.drag(2, 2, 45, 8)                       # three layers
        self.use(self.plugin.act_start)
        self.assertEqual(self.editable(), [True, True, True])
        self.click(5, 5)                             # keep only parcels selected
        self.stop(QMessageBox.StandardButton.Save)
        self.assertEqual(self.editable(), [False, True, True])
        self.drag(12, 2, 45, 8)                      # landuse and other
        self.stop(QMessageBox.StandardButton.Save)
        self.assertEqual(self.editable(), [False, False, False])

    def test_start_editing_only_the_selected_layers(self):
        self.click(15, 5)                            # landuse
        self.use(self.plugin.act_start)
        self.assertEqual(self.editable(), [False, True, False])
        self.click(45, 5, Qt.KeyboardModifier.ShiftModifier)   # add other
        self.use(self.plugin.act_start)
        self.assertEqual(self.editable(), [False, True, True])

    def test_stop_without_selection_does_nothing(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.click(30, 5)                            # clear the selection
        self.plugin.menu.aboutToShow.emit()
        self.assertFalse(self.plugin.act_stop.isEnabled())
        self.plugin.session.stop_editing()
        self.assertEqual(self.editable(), [True, True, False])
        self.assertIn("Select features", self.messages()[-1])

    def test_stop_asks_only_about_the_selected_layers(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.move_shared_vertex((10, 10), (12, 12))  # both modified
        self.click(5, 5)                             # stop parcels only
        asked = self.stop(QMessageBox.StandardButton.Discard)
        self.assertIn("parcels", asked.call_args[0][2])
        self.assertNotIn("landuse", asked.call_args[0][2])
        self.assertEqual(self.editable(), [False, True, False])
        self.assertIn("12 12", wkt(self.lb)[0])      # landuse keeps its edit

    def test_history_kept_for_the_layers_still_in_edit_mode(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.move_shared_vertex((10, 10), (12, 12))  # step 1: both layers
        self.move_shared_vertex((0, 10), (-1, 11))   # step 2: parcels only
        self.click(15, 5)                            # stop landuse only
        self.stop(QMessageBox.StandardButton.Save)
        history = self.plugin.session.history
        self.assertTrue(history.can_undo())          # step 2 is still there
        self.use(self.plugin.act_undo)
        self.assertNotIn("-1 11", wkt(self.la)[0])
        self.assertIn("12 12", wkt(self.la)[0])      # step 1 is not half undone
        self.assertFalse(history.can_undo())
        self.assertTrue(history.can_redo())
        self.assertFalse(any("Shared undo" in m for m in self.messages()))  # user's own stop

    def test_redo_stops_before_a_step_of_a_stopped_layer(self):
        self.click(5, 5, Qt.KeyboardModifier.ShiftModifier)
        self.click(45, 5, Qt.KeyboardModifier.ShiftModifier)
        self.use(self.plugin.act_start)              # parcels and other
        self.move_shared_vertex((0, 10), (-1, 11))   # step 1: parcels
        self.move_shared_vertex((40, 10), (39, 11))  # step 2: other
        self.use(self.plugin.act_undo)
        self.use(self.plugin.act_undo)
        self.click(45, 5)                            # stop other
        self.stop(QMessageBox.StandardButton.Discard)
        history = self.plugin.session.history
        self.use(self.plugin.act_redo)               # step 1 can still be redone
        self.assertIn("-1 11", wkt(self.la)[0])
        self.assertFalse(history.can_redo())         # step 2 is gone

    def test_start_without_selection_does_nothing(self):
        self.use(self.plugin.act_start)
        self.assertFalse(any(l.isEditable() for l in (self.la, self.lb, self.lc)))
        self.assertIn("Select features", self.messages()[-1])

    def test_stop_asks_once_and_saves_all(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.move_shared_vertex((10, 10), (12, 12))
        asked = self.stop(QMessageBox.StandardButton.Save)
        asked.assert_called_once()
        self.assertFalse(self.la.isEditable() or self.lb.isEditable())
        self.assertIn("12 12", wkt(self.la)[0])
        self.assertIn("12 12", wkt(self.lb)[0])

    def test_stop_discard_rolls_back_all(self):
        self.select_both()
        self.use(self.plugin.act_start)
        before = wkt(self.la) + wkt(self.lb)
        self.move_shared_vertex((10, 10), (12, 12))
        self.stop(QMessageBox.StandardButton.Discard)
        self.assertFalse(self.la.isEditable() or self.lb.isEditable())
        self.assertEqual(wkt(self.la) + wkt(self.lb), before)

    def test_stop_cancel_keeps_editing(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.move_shared_vertex((10, 10), (12, 12))
        self.stop(QMessageBox.StandardButton.Cancel)
        self.assertTrue(self.la.isEditable() and self.lb.isEditable())
        self.assertTrue(self.plugin.session.history.can_undo())

    # ------------------------------------------------------------ c) grouped undo / redo
    def test_one_undo_and_one_redo_cover_both_layers(self):
        self.select_both()
        self.use(self.plugin.act_start)
        before = wkt(self.la) + wkt(self.lb)
        self.move_shared_vertex((10, 10), (12, 12))
        moved = wkt(self.la) + wkt(self.lb)
        self.assertNotEqual(moved, before)
        self.assertTrue(all("12 12" in w for w in moved), moved)
        self.assertEqual((self.la.undoStack().index(), self.lb.undoStack().index()), (1, 1))

        self.plugin.menu.aboutToShow.emit()
        self.assertTrue(self.plugin.act_undo.isEnabled())
        self.assertFalse(self.plugin.act_redo.isEnabled())
        self.use(self.plugin.act_undo)               # one click
        self.assertEqual(wkt(self.la) + wkt(self.lb), before)
        self.assertFalse(self.plugin.session.history.can_undo())

        self.use(self.plugin.act_redo)               # one click
        self.assertEqual(wkt(self.la) + wkt(self.lb), moved)
        self.assertFalse(self.plugin.session.history.can_redo())

    def test_separate_actions_are_separate_steps(self):
        self.select_both()
        self.use(self.plugin.act_start)
        start = wkt(self.la) + wkt(self.lb)
        self.move_shared_vertex((10, 10), (12, 12))
        first = wkt(self.la) + wkt(self.lb)
        self.move_shared_vertex((10, 0), (11, -1))
        self.use(self.plugin.act_undo)
        self.assertEqual(wkt(self.la) + wkt(self.lb), first)
        self.use(self.plugin.act_undo)
        self.assertEqual(wkt(self.la) + wkt(self.lb), start)

    def test_new_edit_after_undo_drops_redo(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.move_shared_vertex((10, 10), (12, 12))
        self.use(self.plugin.act_undo)
        self.move_shared_vertex((10, 0), (11, -1))
        history = self.plugin.session.history
        self.assertFalse(history.can_redo())
        self.use(self.plugin.act_undo)
        self.assertEqual(wkt(self.la), [QgsGeometry.fromWkt(A).asWkt()])

    def test_layer_undo_resets_history_with_message(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.move_shared_vertex((10, 10), (12, 12))
        self.la.undoStack().undo()                   # layer-level undo, outside the plugin
        history = self.plugin.session.history
        self.assertFalse(history.can_undo() or history.can_redo())
        text, level = self.iface.bar.messages[-1]
        self.assertIn("reset", text)
        self.assertIn("parcels", text)
        self.assertEqual(level, Qgis.MessageLevel.Warning)
        self.assertIn("12 12", wkt(self.lb)[0])      # the other layer is left alone

    def test_layer_leaving_edit_mode_resets_history(self):
        self.select_both()
        self.use(self.plugin.act_start)
        self.move_shared_vertex((10, 10), (12, 12))
        self.lb.rollBack()
        self.assertFalse(self.plugin.session.history.can_undo())
        self.assertIn("landuse", self.messages()[-1])
        self.assertEqual(self.plugin.session.layers(), [self.la])

    def test_history_ignores_layers_outside_the_group(self):
        self.click(5, 5)
        self.use(self.plugin.act_start)              # only A
        self.lb.startEditing()                       # B edited by other means
        self.move_shared_vertex((10, 10), (12, 12))
        self.use(self.plugin.act_undo)
        self.assertNotIn("12 12", wkt(self.la)[0])
        self.assertIn("12 12", wkt(self.lb)[0])


if __name__ == "__main__":
    unittest.main()
