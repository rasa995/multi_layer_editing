# -*- coding: utf-8 -*-
"""GUI test of Multi Layer Edit inside the real QGIS application: real mouse
events to the map canvas, and the real QGIS Vertex Tool moves the vertex
shared by two polygon layers with topological editing and snapping on.

Run from the plugin folder with a throw-away profile (QGIS closes itself):

    set MLE_OUT=%TEMP%\\mle_gui.log
    set MLE_PLUGIN=%CD%
    "C:\\Program Files\\QGIS 4.x\\bin\\qgis.bat" --profiles-path %TEMP%\\mle_profile ^
        --nologo --code tests\\gui_test_qgis.py

The log ends with "RESULT OK n/n" or "RESULT FAILED"."""

import importlib
import os
import sys
import time
import traceback
from unittest import mock

from qgis.core import (Qgis, QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsRectangle,
                       QgsSnappingConfig, QgsTolerance, QgsVectorLayer)
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QPointF, Qt, QTimer
from qgis.PyQt.QtGui import QMouseEvent
from qgis.PyQt.QtWidgets import QApplication, QMessageBox
from qgis.utils import iface

OUT = os.environ["MLE_OUT"]
PARENT, NAME = os.path.split(os.environ["MLE_PLUGIN"])
log = open(OUT, "w", encoding="utf-8")
results = []


def say(*a):
    log.write(" ".join(str(x) for x in a) + "\n")
    log.flush()


def check(name, ok, detail=""):
    results.append(ok)
    say("PASS" if ok else "FAIL", name, detail)


def wait(ms):
    end = time.time() + ms / 1000.0
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def layer(name, wkt_):
    lyr = QgsVectorLayer("Polygon?crs=EPSG:3857", name, "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(wkt_))
    lyr.dataProvider().addFeatures([f])
    QgsProject.instance().addMapLayer(lyr)
    return lyr


def moved_near(lyr, x=12, y=12, tol=0.2):
    g = next(lyr.getFeatures()).geometry()
    return any(abs(v.x() - x) < tol and abs(v.y() - y) < tol for v in g.vertices())


def wkt(lyr):
    return [f.geometry().asWkt() for f in lyr.getFeatures()]


def run():
    try:
        canvas = iface.mapCanvas()
        say("QGIS", Qgis.version(), "Qt", QCoreApplication.instance().applicationVersion())
        sys.path.insert(0, PARENT)
        pkg = importlib.import_module(NAME)
        session_mod = importlib.import_module(NAME + ".session")
        plugin = pkg.classFactory(iface)
        plugin.initGui()

        la = layer("parcels", "Polygon((0 0, 10 0, 10 10, 0 10, 0 0))")
        lb = layer("landuse", "Polygon((10 0, 20 0, 20 10, 10 10, 10 0))")
        lc = layer("other", "Polygon((40 0, 50 0, 50 10, 40 10, 40 0))")
        canvas.setExtent(QgsRectangle(-5, -5, 55, 15))
        canvas.refresh()
        wait(1500)

        def pix(x, y):
            p = canvas.getCoordinateTransform().transform(QgsPointXY(x, y))
            return QPointF(p.x(), p.y())

        def send(kind, x, y, button=Qt.MouseButton.LeftButton,
                 mods=Qt.KeyboardModifier.NoModifier):
            buttons = button if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton
            if kind == QEvent.Type.MouseMove:
                button = Qt.MouseButton.NoButton
            QApplication.sendEvent(canvas.viewport(),
                                   QMouseEvent(kind, pix(x, y), button, buttons, mods))
            wait(60)

        def click(x, y, mods=Qt.KeyboardModifier.NoModifier):
            send(QEvent.Type.MouseMove, x, y, mods=mods)
            send(QEvent.Type.MouseButtonPress, x, y, mods=mods)
            send(QEvent.Type.MouseButtonRelease, x, y, mods=mods)

        def drag(x1, y1, x2, y2, mods=Qt.KeyboardModifier.NoModifier):
            send(QEvent.Type.MouseMove, x1, y1, mods=mods)
            send(QEvent.Type.MouseButtonPress, x1, y1, mods=mods)
            for i in range(1, 6):
                t = i / 5.0
                send(QEvent.Type.MouseMove, x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, mods=mods)
            send(QEvent.Type.MouseButtonRelease, x2, y2, mods=mods)

        def counts():
            return [l.selectedFeatureCount() for l in (la, lb, lc)]

        def use(action):
            plugin.menu.aboutToShow.emit()
            enabled = action.isEnabled()
            action.trigger()
            return enabled

        SHIFT, CTRL = Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.ControlModifier

        # ---------------- a) multi-layer selection
        plugin.action.trigger()
        check("tool active after left click on icon", canvas.mapTool() is plugin.tool)
        click(10, 5)
        check("a) click on shared boundary selects in both layers", counts() == [1, 1, 0], counts())
        click(5, 5)
        check("a) click inside A replaces selection", counts() == [1, 0, 0], counts())
        click(15, 5, SHIFT)
        check("a) Shift+click adds B", counts() == [1, 1, 0], counts())
        click(5, 5, CTRL)
        check("a) Ctrl+click removes A", counts() == [0, 1, 0], counts())
        drag(2, 2, 45, 8)
        check("a) drag rectangle selects in 3 layers", counts() == [1, 1, 1], counts())
        drag(38, -2, 52, 12, CTRL)
        check("a) Ctrl+drag removes C", counts() == [1, 1, 0], counts())

        with mock.patch.object(plugin.menu, "exec") as menu_exec:
            send(QEvent.Type.MouseButtonPress, 30, 5, Qt.MouseButton.RightButton)
            send(QEvent.Type.MouseButtonRelease, 30, 5, Qt.MouseButton.RightButton)
        check("right click on map opens the menu", menu_exec.call_count == 1)
        plugin.menu.aboutToShow.emit()           # the menu builds its layer actions on opening
        texts = [a.text() for a in plugin.menu.actions() if not a.isSeparator()]
        check("menu actions", texts == [
            "Start editing", "Stop editing", "Undo", "Redo", "Layer properties",
            "Attribute table", "Edit attributes", "Zoom to feature", "Zoom to layer"], texts)

        # ---------------- layer actions with the real iface (A and B selected)
        def entry(*path):
            menu = plugin.menu
            menu.aboutToShow.emit()
            for text in path:
                action = next(a for a in menu.actions() if a.text() == text)
                menu = action.menu()
            return action

        def dialogs():
            return {w for w in QApplication.topLevelWidgets() if w.isVisible()}

        listed = [a.text() for a in entry("Attribute table").menu().actions()]
        check("layers listed under Attribute table", listed == ["landuse", "parcels"], listed)
        before_dialogs = dialogs()
        entry("Attribute table", "landuse").trigger()
        wait(500)
        new = dialogs() - before_dialogs
        names = [w.windowTitle() for w in new]
        check("attribute table of the chosen layer opens",
              any("landuse" in t for t in names), names)
        for w in new:
            w.close()
        before_dialogs = dialogs()
        entry("Edit attributes", "parcels").trigger()
        wait(500)
        new = dialogs() - before_dialogs
        check("feature form of the chosen layer opens (not modal)",
              len(new) == 1 and "parcels" in next(iter(new)).windowTitle(),
              [w.windowTitle() for w in new])
        for w in new:
            w.close()
        closed = []

        def close_modal():
            w = QApplication.activeModalWidget()
            if w is not None:
                closed.append(w.windowTitle())
                w.reject()
        QTimer.singleShot(800, close_modal)
        entry("Layer properties", "landuse").trigger()   # modal dialog, closed by the timer
        check("layer properties of the chosen layer opens",
              any("landuse" in t for t in closed), closed)
        canvas.setExtent(QgsRectangle(100, 100, 200, 150))
        entry("Zoom to feature").trigger()
        wait(200)
        ext = canvas.extent()
        check("zoom to feature shows the selected features",
              ext.contains(QgsRectangle(0, 0, 20, 10)) and ext.width() < 40, ext.toString())
        entry("Zoom to layer", "parcels").trigger()
        wait(200)
        ext = canvas.extent()
        center = ext.center()     # the window's aspect ratio widens the extent sideways
        check("zoom to layer shows the chosen layer", ext.contains(QgsRectangle(0, 0, 10, 10))
              and abs(center.x() - 5) < 0.01 and abs(center.y() - 5) < 0.01, ext.toString())
        canvas.setExtent(QgsRectangle(-5, -5, 55, 15))
        canvas.refresh()
        wait(500)

        # ---------------- b) start editing
        use(plugin.act_start)
        check("b) start editing: A and B editable, C not",
              [l.isEditable() for l in (la, lb, lc)] == [True, True, False])

        # ---------------- c) topological vertex move with the real Vertex Tool
        project = QgsProject.instance()
        project.setTopologicalEditing(True)
        cfg = QgsSnappingConfig(project)
        cfg.setEnabled(True)
        cfg.setMode(Qgis.SnappingMode.AllLayers)
        cfg.setTypeFlag(Qgis.SnappingType.Vertex)
        cfg.setTolerance(12)
        cfg.setUnits(QgsTolerance.UnitType.Pixels)
        project.setSnappingConfig(cfg)
        wait(300)
        before = wkt(la) + wkt(lb)
        iface.setActiveLayer(la)     # the Vertex Tool is enabled for an editable active layer
        wait(300)
        say("vertex tool action enabled:", iface.actionVertexTool().isEnabled())
        iface.actionVertexTool().trigger()
        wait(500)
        say("map tool:", type(canvas.mapTool()).__name__)
        check("QGIS Vertex Tool is the active map tool", canvas.mapTool() is not plugin.tool)
        history = plugin.session.history
        send(QEvent.Type.MouseMove, 10.2, 9.8)
        wait(800)                                   # locator index
        send(QEvent.Type.MouseMove, 10.1, 9.9)
        send(QEvent.Type.MouseButtonPress, 10.1, 9.9)
        send(QEvent.Type.MouseButtonRelease, 10.1, 9.9)   # click-click: pick vertex
        for i in range(1, 6):
            send(QEvent.Type.MouseMove, 10 + 0.4 * i, 10 + 0.4 * i)
        send(QEvent.Type.MouseButtonPress, 12, 12)
        send(QEvent.Type.MouseButtonRelease, 12, 12)      # place vertex
        wait(300)
        moved = wkt(la) + wkt(lb)
        say("after vertex tool:", moved, "undo idx", la.undoStack().index(), lb.undoStack().index())
        check("c) vertex tool moved the shared vertex in both layers",
              moved_near(la) and moved_near(lb) and moved != before, moved)
        history = plugin.session.history
        check("c) one shared step recorded",
              history.can_undo() and len(history._steps) == 1, history._steps)

        plugin.action.trigger()                     # back to the plugin tool
        check("c) Undo enabled in menu", use(plugin.act_undo))
        check("c) ONE Undo restores both layers", wkt(la) + wkt(lb) == before, wkt(la) + wkt(lb))
        check("c) Redo enabled in menu", use(plugin.act_redo))
        check("c) ONE Redo re-applies in both layers", wkt(la) + wkt(lb) == moved,
              wkt(la) + wkt(lb))

        # layer-level undo outside the plugin -> reset + message bar warning
        bar = iface.messageBar()
        la.undoStack().undo()
        wait(100)
        item = bar.currentItem()
        text = item.text() if item is not None else ""
        check("history reset after layer-level undo", not history.can_undo())
        check("reset reported in message bar", "reset" in text, text)
        la.undoStack().redo()

        # ---------------- b) stop editing, asked once, save
        with mock.patch.object(session_mod.QMessageBox, "question",
                               return_value=QMessageBox.StandardButton.Save) as asked:
            use(plugin.act_stop)
        check("b) stop editing asked once", asked.call_count == 1, asked.call_count)
        check("b) stop editing: A and B out of edit mode",
              not la.isEditable() and not lb.isEditable())
        check("b) edits saved", moved_near(la) and moved_near(lb), wkt(la) + wkt(lb))

        # ---------------- stop editing only the selected layers
        plugin.action.trigger()
        if canvas.mapTool() is not plugin.tool:
            plugin.action.trigger()
        drag(2, 2, 45, 8)                           # three layers
        use(plugin.act_start)
        editable = [l.isEditable() for l in (la, lb, lc)]
        check("three selected layers in edit mode", editable == [True, True, True], editable)
        click(5, 5)                                 # keep only parcels selected
        with mock.patch.object(session_mod.QMessageBox, "question",
                               return_value=QMessageBox.StandardButton.Save):
            use(plugin.act_stop)
        editable = [l.isEditable() for l in (la, lb, lc)]
        check("stop editing stops only the selected layer", editable == [False, True, True],
              editable)
        drag(12, 2, 45, 8)                          # landuse and other
        with mock.patch.object(session_mod.QMessageBox, "question",
                               return_value=QMessageBox.StandardButton.Save):
            use(plugin.act_stop)
        editable = [l.isEditable() for l in (la, lb, lc)]
        check("stop editing the other two", editable == [False, False, False], editable)

        plugin.unload()
        check("plugin unloads", plugin.toolbar is None)
    except Exception:  # noqa
        say("ERROR", traceback.format_exc())
        results.append(False)
    say("RESULT", "OK" if results and all(results) else "FAILED",
        "{}/{}".format(sum(results), len(results)))
    log.close()
    QgsProject.instance().clear()
    QgsProject.instance().setDirty(False)
    os._exit(0)


QTimer.singleShot(4000, run)
