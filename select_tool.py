# -*- coding: utf-8 -*-
"""Map tool that selects features in all visible vector layers at once.

Click: in every layer, the feature under the cursor (the closest one within
the search radius; of several, the smallest). Drag: every feature the
rectangle touches. No modifier replaces the selection, Shift adds to it,
Ctrl removes from it. Right click opens the plugin menu."""

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import QPoint, QRect, Qt
from qgis.PyQt.QtGui import QColor

DRAG_PIXELS = 4  # a press moved further than this is a rectangle, not a click

SET = Qgis.SelectBehavior.SetSelection
ADD = Qgis.SelectBehavior.AddToSelection
REMOVE = Qgis.SelectBehavior.RemoveFromSelection


def behavior_for(modifiers):
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        return REMOVE
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        return ADD
    return SET


def visible_vector_layers(canvas):
    scale = canvas.scale()
    return [lyr for lyr in canvas.layers(True)
            if isinstance(lyr, QgsVectorLayer) and lyr.isSpatial()
            and (not lyr.hasScaleBasedVisibility() or lyr.isInScaleRange(scale))]


def _size(geom):
    if geom.type() == Qgis.GeometryType.Polygon:
        return geom.area()
    if geom.type() == Qgis.GeometryType.Line:
        return geom.length()
    return 0.0


def features_hit(layer, area, point, transform):
    """Ids of the features of `layer` that `area` (map CRS) touches. With a
    click `point`, only the closest one (the smallest of equally close ones)."""
    area = QgsGeometry(area)
    try:
        area.transform(transform)
        if point is not None:
            point = QgsGeometry.fromPointXY(transform.transform(point))
    except QgsCsException:
        return []
    request = QgsFeatureRequest().setFilterRect(area.boundingBox()).setNoAttributes()
    hits = [(f.id(), f.geometry()) for f in layer.getFeatures(request)
            if f.hasGeometry() and f.geometry().intersects(area)]
    if point is None or not hits:
        return [fid for fid, _geom in hits]
    fid, _geom = min(hits, key=lambda h: (h[1].distance(point), _size(h[1])))
    return [fid]


def select(canvas, area, point, behavior):
    """Apply a click (`point` set) or rectangle `area` to all visible layers."""
    project = QgsProject.instance()
    dest = canvas.mapSettings().destinationCrs()
    hits = {}
    for layer in visible_vector_layers(canvas):
        transform = QgsCoordinateTransform(dest, layer.crs(), project)
        hits[layer.id()] = features_hit(layer, area, point, transform)

    if behavior == SET:   # a new selection: clear it in every other layer too
        for layer in project.mapLayers().values():
            if isinstance(layer, QgsVectorLayer) and layer.id() not in hits \
                    and layer.selectedFeatureCount():
                layer.removeSelection()
    for layer_id, ids in hits.items():
        layer = project.mapLayer(layer_id)
        if ids or (behavior == SET and layer.selectedFeatureCount()):
            layer.selectByIds(ids, behavior)


class MultiLayerSelectTool(QgsMapTool):

    def __init__(self, canvas, menu):
        super().__init__(canvas)
        self._menu = menu
        self._press = None   # pixel position of the left press
        self._rubber = None
        self.setCursor(QgsApplication.getThemeCursor(QgsApplication.Cursor.Select))

    def canvasPressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.pixelPoint()

    def canvasMoveEvent(self, e):  # noqa: N802
        if self._press is None:
            return
        if self._rubber is None:
            if (e.pixelPoint() - self._press).manhattanLength() < DRAG_PIXELS:
                return
            self._rubber = QgsRubberBand(self.canvas(), Qgis.GeometryType.Polygon)
            self._rubber.setStrokeColor(QColor(254, 58, 29, 150))
            self._rubber.setFillColor(QColor(254, 178, 76, 63))
            self._rubber.setWidth(1)
        self._rubber.setToCanvasRectangle(QRect(self._press, e.pixelPoint()).normalized())

    def canvasReleaseEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.RightButton:
            self._cancel()
            self._menu.exec(self.canvas().mapToGlobal(e.pixelPoint()))
            return
        if e.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        if self._rubber is not None:
            area, point = self._pixel_rect_geometry(self._press, e.pixelPoint()), None
        else:
            point = e.mapPoint()
            r = QgsMapTool.searchRadiusMU(self.canvas())
            area = QgsGeometry.fromRect(QgsRectangle(point.x() - r, point.y() - r,
                                                     point.x() + r, point.y() + r))
        self._cancel()
        select(self.canvas(), area, point, behavior_for(e.modifiers()))

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape and self._press is not None:
            self._cancel()
            e.accept()
        else:
            e.ignore()

    def deactivate(self):
        self._cancel()
        super().deactivate()

    def _pixel_rect_geometry(self, a, b):
        """The dragged rectangle in map coordinates (also on a rotated map)."""
        corners = (a, QPoint(b.x(), a.y()), b, QPoint(a.x(), b.y()), a)
        return QgsGeometry.fromPolygonXY(
            [[QgsPointXY(self.toMapCoordinates(c)) for c in corners]])

    def _cancel(self):
        self._press = None
        if self._rubber is not None:
            self.canvas().scene().removeItem(self._rubber)
            self._rubber = None
