# -*- coding: utf-8 -*-
"""Edit session: the layers with selected features go into edit mode together
and leave it together. The plugin never edits features itself; it only
toggles edit mode and keeps the shared undo/redo history of the group."""

from functools import partial

from qgis.core import Qgis, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtWidgets import QMessageBox

from .history import SharedHistory

TITLE = "Multi Layer Edit"


def selected_layers():
    """Vector layers with selected features, in layer panel order."""
    root = QgsProject.instance().layerTreeRoot()
    return [lyr for lyr in root.layerOrder()
            if isinstance(lyr, QgsVectorLayer) and lyr.selectedFeatureCount()]


def _names(layers):
    return ", ".join("'{}'".format(lyr.name()) for lyr in layers)


class EditSession(QObject):

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.history = SharedHistory(self)
        self.history.reset.connect(self._on_history_reset)
        self._group = {}  # layer id -> (layer, slot connected to editingStopped)
        QgsProject.instance().layersWillBeRemoved.connect(self._on_layers_removed)

    def layers(self):
        """The layers of the group, in edit mode."""
        return [lyr for lyr, _slot in self._group.values() if lyr.isEditable()]

    @staticmethod
    def stoppable_layers():
        """The layers Stop editing acts on: selected features, in edit mode."""
        return [lyr for lyr in selected_layers() if lyr.isEditable()]

    # ------------------------------------------------------------ actions
    def start_editing(self):
        layers = selected_layers()
        if not layers:
            self._message("Select features in the layers you want to edit first.")
            return
        failed = []
        for layer in layers:
            if layer.isEditable() or layer.startEditing():
                self._add(layer)
            else:
                failed.append(layer)
        if failed:
            self._message("Cannot edit {}.".format(_names(failed)), Qgis.MessageLevel.Warning)
        started = [lyr for lyr in layers if lyr not in failed]
        if started:
            self._message("Editing {} layer(s): {}.".format(len(started), _names(started)),
                          Qgis.MessageLevel.Info, 3)

    def stop_editing(self):
        """Stop editing the selected layers only; the others stay in edit mode."""
        layers = self.stoppable_layers()
        if not layers:
            self._message("Select features in the layers you want to stop editing.")
            return
        modified = [lyr for lyr in layers if lyr.isModified()]
        save = True
        if modified:
            buttons = (QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                       | QMessageBox.StandardButton.Cancel)
            answer = QMessageBox.question(
                self.iface.mainWindow(), TITLE,
                "Save the edits in {} layer(s)?\n\n{}".format(len(modified), _names(modified)),
                buttons, QMessageBox.StandardButton.Save)
            if answer == QMessageBox.StandardButton.Cancel:
                return
            save = answer == QMessageBox.StandardButton.Save

        failed = []
        for layer in layers:
            self._remove(layer.id())        # quietly: the user stops it
            if not (layer.commitChanges() if save else layer.rollBack()):
                failed.append(layer)
                self._add(layer)        # still in edit mode: keep it in the group
        if failed:
            errors = "; ".join(err for lyr in failed for err in lyr.commitErrors())
            self._message("Could not save {}: {}".format(_names(failed), errors),
                          Qgis.MessageLevel.Critical, 0)

    def undo(self):
        if self.history.can_undo():
            self.history.undo()
        else:
            self._message("Nothing to undo.", duration=2)

    def redo(self):
        if self.history.can_redo():
            self.history.redo()
        else:
            self._message("Nothing to redo.", duration=2)

    def cleanup(self):
        QgsProject.instance().layersWillBeRemoved.disconnect(self._on_layers_removed)
        self.history.clear()
        for layer_id in list(self._group):
            self._remove(layer_id)

    # ------------------------------------------------------------ group
    def _add(self, layer):
        if layer.id() not in self._group:
            slot = partial(self._on_editing_stopped, layer.id())
            layer.editingStopped.connect(slot)
            self._group[layer.id()] = (layer, slot)
        self.history.track(layer)

    def _remove(self, layer_id, reason=None):
        entry = self._group.pop(layer_id, None)
        if entry is not None:
            layer, slot = entry
            try:
                layer.editingStopped.disconnect(slot)
            except (RuntimeError, TypeError):  # layer already deleted
                pass
        self.history.untrack(layer_id, reason)

    def _on_editing_stopped(self, layer_id):
        layer = self._group[layer_id][0]
        self._remove(layer_id, "layer '{}' left edit mode".format(layer.name()))

    def _on_layers_removed(self, layer_ids):
        for layer_id in layer_ids:
            if layer_id in self._group:
                self._remove(layer_id, "a layer of the group was removed")

    # ------------------------------------------------------------ messages
    def _on_history_reset(self, text):
        self._message(text, Qgis.MessageLevel.Warning, 8)

    def _message(self, text, level=Qgis.MessageLevel.Info, duration=4):
        self.iface.messageBar().pushMessage(TITLE, text, level, duration)
