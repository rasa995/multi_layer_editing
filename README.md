# Multi Layer Edit (QGIS 3.44 – 4.x)

Select features in **several layers at once**, put exactly those layers into
edit mode together, and **undo/redo an edit that changed several layers in one
step**, like choosing the layers to edit together in ArcGIS Pro. Built on QGIS
core only (no third-party libraries).

The standard QGIS selection tool selects in the active layer only, so two
polygons of two layers that share a boundary cannot be selected together, and
after a topological vertex move every layer has to be undone on its own.

## Install
Plugins > Manage and Install Plugins > Install from ZIP > `multi_layer_editing.<version>.zip`.

Or add the plugin repository once and get updates from the Plugin Manager
(Settings > Add…):

    https://raw.githubusercontent.com/rasa995/multi_layer_editing/main/plugins.xml

The **Multi Layer Edit** icon appears in its own toolbar. Everything lives in
this one icon.

## Use
- **Left click on the icon** switches the multi-layer selection tool on and off.
- **Right click on the map** while the tool is on (or right click on the icon at
  any time) opens the menu:
  - **Start editing** – puts the layers with selected features into edit mode.
  - **Stop editing** – takes the layers with selected features out of edit
    mode, one or several; the other layers stay in edit mode. If any of them
    has changes, it asks **once** whether to save or discard them for all of
    them (or cancel).
  - **Undo** / **Redo** – the shared history (see below).
  - **Layer properties**, **Attribute table**, **Edit attributes**, **Zoom to
    feature**, **Zoom to layer** – for the layers with selected features (see
    below).

### Layer actions
They work on the **layers with selected features**, in layer panel order:

| Action | One layer | Several layers |
|---|---|---|
| Layer properties | opens its properties | submenu: choose the layer |
| Attribute table | opens its table, showing the selected features | submenu: choose the layer |
| Edit attributes | opens the feature form of the selected feature (not modal, the map stays usable); with several selected features, a submenu lists them by their display name | submenu: choose the layer, then the feature if the layer has several |
| Zoom to feature | zooms to the selected features | zooms to the selected features of all of them |
| Zoom to layer | zooms to the layer | submenu: choose the layer |

Edit attributes lists up to 25 features per layer; for more, use the attribute
table. Without a selection these actions are disabled.

### Selecting
The tool works on all **visible vector layers** at the same time:

| Action | Result |
|---|---|
| Click | In every layer, the feature under the cursor (the closest one within a few pixels; of several, the smallest). A click on a shared boundary selects both neighbours. |
| Drag a rectangle | Every feature the rectangle touches, in every layer. |
| **Shift** + click / drag | Adds to the selection. |
| **Ctrl** + click / drag | Removes from the selection. |
| Click / drag without a modifier | Replaces the selection; in all other layers it is cleared. |
| Click on empty space | Clears the selection. |
| Esc while dragging | Cancels the rectangle. |

Layers that are hidden, or outside their scale range, are not selected.

### Editing
1. Select features in the layers you want to edit (e.g. two polygons of two
   layers that share a boundary).
2. Right click > **Start editing**. The layers with selected features go into
   edit mode together. You can start editing more layers later the same way.
3. Edit with the QGIS tools or your own plugins, e.g. the Vertex Tool with
   topological editing and snapping on. **The plugin never moves features or
   changes anything itself.**
4. Right click > **Undo** / **Redo** as needed.
5. Select features in the layers you are done with and right click > **Stop
   editing**: save or discard for all of them at once. Layers without selected
   features stay in edit mode, so you can stop some layers and go on editing
   the others.

## Shared Undo / Redo
QGIS keeps a separate undo stack per layer. The plugin builds a shared
history on top of these stacks for the layers it put into edit mode: the
edit commands one user action pushes into several of them (all commands
pushed before QGIS goes back to waiting for input, e.g. a topological vertex
move that changes two layers) form **one step**. One **Undo** takes this step
back in all of those layers, one **Redo** applies it again in all of them.
A new edit after an Undo drops the steps that could be redone, as usual.

When you **stop editing some of the layers**, the others keep their shared
history, except for what can no longer be undone or redone in full: a step
that also changed a stopped layer is never undone in only some of its layers
(that would break shared boundaries). So Undo goes back as far as the last
step that changed a stopped layer, and Redo goes forward until the first such
step.

The history must match the layers' own undo stacks. When it no longer does,
it is **reset** and the message bar says why. Undo/Redo then start again
from there; the edits themselves are kept. This happens when:
- you use the layer-level Undo/Redo of QGIS (Ctrl+Z, Edit menu) on one of
  these layers,
- you save one of these layers with the QGIS *Save Layer Edits* button (QGIS
  clears its undo stack).

If one of these layers leaves edit mode in another way (e.g. the QGIS *Toggle
Editing* button) or is removed, the steps that changed it are dropped as
above, and the message bar says so.

Layers that are in edit mode but were not started with the plugin are not
part of the shared history.

## Notes
- Works with QGIS 3.44 (Qt5) and QGIS 4.x (Qt6).
- Stop editing only affects layers with selected features. Without a
  selection in a layer in edit mode it is disabled. If saving fails in a
  layer, it stays in edit mode and the error is shown.
- Layers in a transaction group (*automatic transaction mode*) are started and
  stopped together by QGIS anyway.

## Tests
From the plugin folder, with the Python of QGIS (skipped without QGIS):

    "C:\Program Files\QGIS 3.44.x\bin\python-qgis-ltr.bat" -m unittest discover -s tests
    "C:\Program Files\QGIS 4.x\bin\python-qgis.bat" -m unittest discover -s tests

`tests/gui_test_qgis.py` runs inside the QGIS application itself and uses the
real Vertex Tool for the shared-vertex move (instructions at the top of the
file). The `tests` folder is not included in the release ZIP.

## License
Author: Rasa.H. MIT License. No third-party code included.
