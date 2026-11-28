# -*- coding: utf-8 -*-
"""Layer actions of the plugin menu: Layer properties, Attribute table, Edit
attributes, Zoom to feature and Zoom to layer, for the layers with selected
features. With one such layer they are plain actions; with several, each
opens a submenu listing the layers to choose from."""

from qgis.core import (
    QgsApplication,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeatureRequest,
    QgsIconUtils,
)

try:  # Qt6
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5
    from qgis.PyQt.QtWidgets import QAction

FEATURE_LIMIT = 25  # selected features listed under Edit attributes per layer


def add_layer_actions(menu, iface, layers):
    """Add the layer actions for `layers` to `menu`; returns what was added."""
    canvas = iface.mapCanvas()
    added = [
        _per_layer(menu, "Layer properties", "mActionOptions.svg", layers,
                   iface.showLayerProperties),
        _per_layer(menu, "Attribute table", "mActionOpenTable.svg", layers,
                   lambda lyr: iface.showAttributeTable(lyr, selected_filter(lyr))),
        _edit_attributes(menu, iface, layers),
        _action(menu, "Zoom to feature", "mActionZoomToSelected.svg",
                lambda: canvas.zoomToSelected(layers), bool(layers)),
        _per_layer(menu, "Zoom to layer", "mActionZoomToLayer.svg", layers,
                   lambda lyr: zoom_to_layer(canvas, lyr)),
    ]
    return added


def selected_filter(layer):
    """Expression that shows the selected features in the attribute table."""
    ids = ",".join(str(fid) for fid in sorted(layer.selectedFeatureIds()))
    return "$id IN ({})".format(ids)


def zoom_to_layer(canvas, layer):
    extent = canvas.mapSettings().layerExtentToOutputExtent(layer, layer.extent())
    if not extent.isEmpty():
        extent.scale(1.05)
    canvas.setExtent(extent)
    canvas.refresh()


def feature_label(layer, feature):
    context = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    context.setFeature(feature)
    value = QgsExpression(layer.displayExpression()).evaluate(context)
    return str(value) if value not in (None, "") else "Feature {}".format(feature.id())


# ------------------------------------------------------------ helpers
def _action(menu, text, icon, slot, enabled=True):
    action = QAction(QgsApplication.getThemeIcon(icon), text, menu)
    action.triggered.connect(lambda _checked=False: slot())
    action.setEnabled(enabled)
    menu.addAction(action)
    return action


def _submenu(menu, text, icon, enabled=True):
    sub = menu.addMenu(QgsApplication.getThemeIcon(icon), text)
    sub.setEnabled(enabled)
    return sub


def _layer_entry(menu, layer, text, slot):
    entry = menu.addAction(QgsIconUtils.iconForLayer(layer), text)
    entry.triggered.connect(lambda _checked=False: slot())
    return entry


def _per_layer(menu, text, icon, layers, on_layer):
    """One layer: a plain action. Several: a submenu listing the layers."""
    if len(layers) == 1:
        return _action(menu, text, icon, lambda: on_layer(layers[0]))
    sub = _submenu(menu, text, icon, bool(layers))
    for layer in layers:
        _layer_entry(sub, layer, layer.name(), lambda lyr=layer: on_layer(lyr))
    return sub.menuAction()


def _edit_attributes(menu, iface, layers):
    """The feature form of a selected feature. One layer with one selected
    feature: a plain action. Otherwise submenus by layer, then by feature."""
    text, icon = "Edit attributes", "mActionFormView.svg"
    if len(layers) == 1 and layers[0].selectedFeatureCount() == 1:
        layer = layers[0]
        feature = next(layer.getFeatures(QgsFeatureRequest(layer.selectedFeatureIds()[0])))
        return _action(menu, text, icon, lambda: iface.openFeatureForm(layer, feature,
                                                                       False, False))
    sub = _submenu(menu, text, icon, bool(layers))
    for layer in layers:
        target = sub
        if len(layers) > 1 and layer.selectedFeatureCount() > 1:
            target = sub.addMenu(QgsIconUtils.iconForLayer(layer), layer.name())
        ids = sorted(layer.selectedFeatureIds())[:FEATURE_LIMIT]
        features = layer.getFeatures(QgsFeatureRequest().setFilterFids(ids))
        for feature in sorted(features, key=lambda f: f.id()):
            label = layer.name() if target is sub and len(layers) > 1 \
                else feature_label(layer, feature)
            _layer_entry(target, layer, label,
                         lambda lyr=layer, f=feature: iface.openFeatureForm(lyr, f, False, False))
        more = layer.selectedFeatureCount() - FEATURE_LIMIT
        if more > 0:
            target.addAction("… {} more (use the attribute table)".format(more)).setEnabled(False)
    return sub.menuAction()
