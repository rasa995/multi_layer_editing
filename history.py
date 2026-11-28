# -*- coding: utf-8 -*-
"""Shared undo/redo history across layers.

QGIS keeps one undo stack per layer. This history watches the undo stacks of
the layers being edited together and groups the commands one user action
pushes into several of them into one step: every command pushed before
control returns to the Qt event loop belongs to the same step (a topological
vertex move edits all its layers in one go). A command the same action takes
back at once (QGIS cancels an edit command that changed nothing that way)
is dropped from the step. Undo and Redo then move all stacks of a step
together.

The history knows which undo index it expects in every layer. If a stack
changes in any other way (e.g. layer undo or a save), the history no longer
matches the layers: it is reset and `reset` is emitted.

When a layer leaves the group (e.g. its editing is stopped), only what can no
longer be undone or redone in full is dropped: the steps up to the last one
that changed the layer, and the redo steps from the first one that does. The
other layers keep the rest of their shared history."""

from functools import partial

from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal


class SharedHistory(QObject):

    changed = pyqtSignal()   # can_undo() / can_redo() may have changed
    reset = pyqtSignal(str)  # steps were dropped; a message for the user

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layers = {}    # layer id -> (layer, slot connected to indexChanged)
        self._expected = {}  # layer id -> undo index the history expects
        self._steps = []     # one {layer id: number of commands} per user action
        self._pos = 0        # steps[:pos] are done, steps[pos:] can be redone
        self._collecting = None  # step the current user action adds to
        self._busy = False   # True while the history moves the stacks itself
        self._close_timer = QTimer(self)
        self._close_timer.setSingleShot(True)
        self._close_timer.setInterval(0)
        self._close_timer.timeout.connect(self._close_step)

    # ------------------------------------------------------------ layers
    def track(self, layer):
        if layer.id() in self._layers:
            return
        slot = partial(self._on_index_changed, layer.id())
        layer.undoStack().indexChanged.connect(slot)
        self._layers[layer.id()] = (layer, slot)
        self._expected[layer.id()] = layer.undoStack().index()

    def untrack(self, layer_id, reason=None):
        """Stop watching a layer and drop the steps that can no longer be
        undone or redone in full without it (reported with `reason`)."""
        entry = self._layers.pop(layer_id, None)
        if entry is None:
            return
        layer, slot = entry
        try:
            layer.undoStack().indexChanged.disconnect(slot)
        except (RuntimeError, TypeError):  # layer already deleted
            pass
        del self._expected[layer_id]

        self._close_step()
        involved = [i for i, step in enumerate(self._steps) if layer_id in step]
        redo = [i for i in involved if i >= self._pos]
        done = [i for i in involved if i < self._pos]
        dropped = 0
        if redo:                            # redo stops before the first such step
            dropped += len(self._steps) - redo[0]
            del self._steps[redo[0]:]
        if done:                            # undo stops after the last such step
            dropped += done[-1] + 1
            del self._steps[:done[-1] + 1]
            self._pos -= done[-1] + 1
        self.changed.emit()
        if dropped and reason:
            self.reset.emit("Shared undo history: {}, so the steps that changed it can no "
                            "longer be undone or redone.".format(reason))

    def clear(self):
        """Stop watching all layers and forget all steps, without a message."""
        for layer_id in list(self._layers):
            self.untrack(layer_id)
        self._reset(None)

    # ------------------------------------------------------------ undo / redo
    def can_undo(self):
        return self._pos > 0

    def can_redo(self):
        return self._pos < len(self._steps)

    def undo(self):
        self._close_step()
        if not self.can_undo():
            return False
        step = self._steps[self._pos - 1]
        if not self._stacks_match(step, lambda stack, lid, n: stack.index() >= n):
            return False
        self._move(step, -1)
        self._pos -= 1
        self.changed.emit()
        return True

    def redo(self):
        self._close_step()
        if not self.can_redo():
            return False
        step = self._steps[self._pos]
        if not self._stacks_match(
                step, lambda stack, lid, n: stack.count() >= self._expected[lid] + n):
            return False
        self._move(step, +1)
        self._pos += 1
        self.changed.emit()
        return True

    # ------------------------------------------------------------ internals
    def _stacks_match(self, step, has_commands):
        for lid, n in step.items():
            layer = self._layers[lid][0]
            stack = layer.undoStack()
            if stack.index() != self._expected[lid] or not has_commands(stack, lid, n):
                self._reset("the undo history of layer '{}' changed outside the shared "
                            "history".format(layer.name()))
                return False
        return True

    def _move(self, step, direction):
        self._busy = True
        try:
            for lid, n in reversed(list(step.items())):
                layer = self._layers[lid][0]
                stack = layer.undoStack()
                for _ in range(n):
                    stack.undo() if direction < 0 else stack.redo()
                self._expected[lid] = stack.index()
                layer.triggerRepaint()
        finally:
            self._busy = False

    def _on_index_changed(self, layer_id, index):
        if self._busy or layer_id not in self._layers:
            return
        layer = self._layers[layer_id][0]
        expected = self._expected[layer_id]
        if index == expected:
            return
        if index == expected + 1 and layer.undoStack().count() == index:
            self._expected[layer_id] = index
            self._record(layer_id)
            return
        if index == expected - 1 and self._collecting and self._collecting.get(layer_id):
            self._expected[layer_id] = index
            self._unrecord(layer_id)
            return
        self._reset("the undo history of layer '{}' changed outside the shared history "
                    "(e.g. layer undo or save)".format(layer.name()))

    def _record(self, layer_id):
        """A new command was pushed on top of a layer's stack."""
        if self._collecting is None:
            del self._steps[self._pos:]     # a new action drops what could be redone
            self._collecting = {}
            self._steps.append(self._collecting)
            self._pos = len(self._steps)
            self._close_timer.start()
        self._collecting[layer_id] = self._collecting.get(layer_id, 0) + 1
        self.changed.emit()

    def _unrecord(self, layer_id):
        """The same action took back the command it just pushed: QGIS does this
        for an edit command that changed nothing (destroyEditCommand), e.g. the
        Vertex Tool's 'Topological points added' when no point was added."""
        self._collecting[layer_id] -= 1
        if not self._collecting[layer_id]:
            del self._collecting[layer_id]
        if not self._collecting:            # the action changed nothing after all
            self._steps.pop()
            self._pos = len(self._steps)
            self._close_step()
        self.changed.emit()

    def _close_step(self):
        self._close_timer.stop()
        self._collecting = None

    def _reset(self, reason):
        had_steps = bool(self._steps)
        self._close_step()
        self._steps = []
        self._pos = 0
        for lid, (layer, _slot) in self._layers.items():
            self._expected[lid] = layer.undoStack().index()
        self.changed.emit()
        if had_steps and reason:
            self.reset.emit("Shared undo history was reset: {}. Undo/Redo start again from "
                            "here.".format(reason))
