# -*- coding: utf-8 -*-
"""Plugin entry: one toolbar icon. Left click switches the multi-layer
selection tool on and off; right click on the icon, or on the map while the
tool is on, opens the menu: Start editing, Stop editing, Undo, Redo, and the
layer actions for the layers with selected features (see layer_menu)."""

import os

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QMenu

try:  # Qt6
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5
    from qgis.PyQt.QtWidgets import QAction

from .layer_menu import add_layer_actions
from .select_tool import MultiLayerSelectTool
from .session import TITLE, EditSession, selected_layers


class MultiLayerEditPlugin:

    def __init__(self, iface):
        self.iface = iface
        self.session = None
        self.menu = None
        self.action = None
        self.toolbar = None
        self.tool = None

    def initGui(self):  # noqa: N802
        window = self.iface.mainWindow()
        self.session = EditSession(self.iface)

        self.menu = QMenu(window)
        self.act_start = self._menu_action("Start editing", "mActionToggleEditing.svg",
                                           self.session.start_editing)
        self.act_stop = self._menu_action("Stop editing", "mActionSaveAllEdits.svg",
                                          self.session.stop_editing)
        self.menu.addSeparator()
        self.act_undo = self._menu_action("Undo", "mActionUndo.svg", self.session.undo)
        self.act_redo = self._menu_action("Redo", "mActionRedo.svg", self.session.redo)
        self.menu.addSeparator()
        self._layer_actions = []    # rebuilt each time the menu opens
        self.menu.aboutToShow.connect(self._update_menu)

        icon = QIcon(os.path.join(os.path.dirname(__file__), "icon.svg"))
        self.action = QAction(icon, TITLE, window)
        self.action.setCheckable(True)
        self.action.setToolTip("{}: select features in several layers at once (Shift adds, "
                               "Ctrl removes). Right click: start/stop editing the layers with "
                               "selected features, shared Undo/Redo, layer actions."
                               .format(TITLE))
        self.action.triggered.connect(self._toggle)

        self.toolbar = self.iface.addToolBar(TITLE)
        self.toolbar.setObjectName("MultiLayerEditToolbar")
        self.toolbar.addAction(self.action)
        button = self.toolbar.widgetForAction(self.action)
        button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        button.customContextMenuRequested.connect(
            lambda pos: self.menu.exec(button.mapToGlobal(pos)))

        self.tool = MultiLayerSelectTool(self.iface.mapCanvas(), self.menu)
        self.tool.setAction(self.action)

    def _menu_action(self, text, theme_icon, slot):
        action = QAction(QgsApplication.getThemeIcon(theme_icon), text, self.menu)
        action.triggered.connect(slot)
        self.menu.addAction(action)
        return action

    def _update_menu(self):
        self.act_stop.setEnabled(bool(self.session.stoppable_layers()))
        self.act_undo.setEnabled(self.session.history.can_undo())
        self.act_redo.setEnabled(self.session.history.can_redo())
        for action in self._layer_actions:
            self.menu.removeAction(action)
            (action.menu() or action).deleteLater()
        self._layer_actions = add_layer_actions(self.menu, self.iface, selected_layers())

    def _toggle(self, checked):
        canvas = self.iface.mapCanvas()
        if checked:
            canvas.setMapTool(self.tool)
        elif canvas.mapTool() is self.tool:
            canvas.unsetMapTool(self.tool)

    def unload(self):
        canvas = self.iface.mapCanvas()
        if self.tool is not None and canvas.mapTool() is self.tool:
            canvas.unsetMapTool(self.tool)
        if self.session is not None:
            self.session.cleanup()
            self.session.deleteLater()
        if self.toolbar is not None:
            self.iface.mainWindow().removeToolBar(self.toolbar)
            self.toolbar.deleteLater()
        if self.menu is not None:
            self.menu.deleteLater()
        self.tool = self.toolbar = self.action = self.menu = self.session = None
