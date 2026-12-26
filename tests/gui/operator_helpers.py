"""Helpers shared by the in-GUI operator tests: the document, the pane, simulated user
input (typing, picking, double-clicking in the tree), the document fingerprint that
Cancel must restore, and model building.

A test sets DOC (the name of its document) before using them.
"""

import re

import FreeCAD
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

from harness import check, state
from operator_pane import runtime

DOC = None
Q = FreeCAD.Units.Quantity
V = FreeCAD.Vector


def doc():
    return FreeCAD.getDocument(DOC)


def obj(name):
    return doc().getObject(name)


def host():
    return runtime.host()


def legacy():
    return runtime.legacy()


def session():
    return runtime.active_session()


def adapter():
    return session().adapter


def button(which):
    return host()._buttons.button(QtWidgets.QDialogButtonBox.Ok if which == "ok"
                                  else QtWidgets.QDialogButtonBox.Cancel)


def type_value(field, text):
    """Simulate the user entering a value in a quantity field."""
    field.widget.setProperty("value", Q(text))


def overhang():
    """How far the pane goes beyond each edge of the screen (all 0: fully visible)."""
    pane, area = host().dock.frameGeometry(), Gui.getMainWindow().screen().availableGeometry()
    return [max(0, area.left() - pane.left()), max(0, area.top() - pane.top()),
            max(0, pane.right() - area.right()), max(0, pane.bottom() - area.bottom())]


def from_view_corner():
    """Distance of the pane's right edge from the right edge of the 3D view."""
    view = Gui.getMainWindow().centralWidget()
    return view.mapToGlobal(QtCore.QPoint(view.width(), 0)).x() - host().dock.geometry().right()


def at_view_corner():
    """The pane is wholly visible, at the top right corner of the 3D view."""
    return overhang() == [0, 0, 0, 0] and 0 < from_view_corner() < 20


def pick(name, sub=""):
    """Simulate a click on an object or sub-element in the 3D view or the tree."""
    Gui.Selection.addSelection(DOC, name, sub)


def selected():
    return [(s.ObjectName, list(s.SubElementNames)) for s in Gui.Selection.getSelectionEx(DOC)]


def volume(name):
    return obj(name).Shape.Volume


def near(value, expected, tolerance=1e-3):
    return abs(value - expected) <= tolerance


def link(value):
    """Comparable form of a LinkSub value."""
    return None if not value else (value[0].Name, list(value[1]))


def top_face(name):
    shape = obj(name).Shape
    zmax = shape.BoundBox.ZMax
    for index, face in enumerate(shape.Faces):
        if near(face.CenterOfMass.z, zmax) and near(face.BoundBox.ZLength, 0):
            return "Face%d" % (index + 1)
    raise RuntimeError("no top face")


def upward_edge(name):
    """A straight edge of the solid that runs along +Z."""
    for index, edge in enumerate(obj(name).Shape.Edges):
        tangent = edge.tangentAt(edge.FirstParameter)
        if near(tangent.z, 1) and near(getattr(edge.Curve, "Direction", V()).z, 1):
            return "Edge%d" % (index + 1)
    raise RuntimeError("no upward edge")


def pixel(widget, x, y):
    """Colour on screen of a point of `widget` (inside the pane)."""
    image = host().dock.grab().toImage()
    ratio = image.devicePixelRatio()
    point = widget.mapTo(host().dock, QtCore.QPoint(x, y))
    return QtGui.QColor(image.pixel(int(point.x() * ratio), int(point.y() * ratio)))


def session_ok(mode, kind=None):
    """A session of `mode` ("create" or "edit") is open, with an adapter of class `kind`."""
    current = session()
    return (current is not None and current.mode == mode
            and (kind is None or isinstance(current.adapter, kind)))


def pane_closed():
    return host().dock.isHidden() and session() is None and not Gui.Control.activeDialog()


def tree():
    return next(t for t in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget)
                if t.metaObject().className() == "Gui::TreeWidget" and t.isVisible())


def tree_item(label):
    return tree().findItems(label, QtCore.Qt.MatchExactly | QtCore.Qt.MatchRecursive, 0)[0]


def double_click(label):
    """A real double-click on a feature in the model tree: press, release, double-click,
    release, sent to the tree's viewport (QTest routes through the window and finds the
    target by position, which sometimes missed)."""
    widget, item = tree(), tree_item(label)
    widget.scrollToItem(item)
    rect = widget.visualItemRect(item)
    viewport = widget.viewport()
    local = QtCore.QPointF(rect.left() + min(30, rect.width() // 2), rect.center().y())
    target = widget.itemAt(local.toPoint())
    state["double_click"] = {"label": label, "rect": [rect.x(), rect.y(), rect.width(), rect.height()],
                             "hit": target.text(0) if target is not None else None,
                             "filtered": bool(viewport.property("operatorPaneRecall"))}
    global_pos = QtCore.QPointF(viewport.mapToGlobal(local.toPoint()))
    left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
    for kind, buttons in ((QtCore.QEvent.MouseButtonPress, left), (QtCore.QEvent.MouseButtonRelease, none),
                          (QtCore.QEvent.MouseButtonDblClick, left), (QtCore.QEvent.MouseButtonRelease, none)):
        event = QtGui.QMouseEvent(kind, local, global_pos, left, buttons, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(viewport, event)


def tasks_cancel():
    """Press Cancel in FreeCAD's own task dialog."""
    box = legacy().tasks_dock().findChild(QtWidgets.QDialogButtonBox)
    box.button(QtWidgets.QDialogButtonBox.Cancel).click()


def classic_editor_open(editor):
    """FreeCAD's own task dialog is open (not ours), showing a task box whose object or
    class name contains `editor` (e.g. "TaskFilletParameters")."""
    if not Gui.Control.activeDialog() or legacy().operation_active:
        return False
    return any(editor in w.objectName() or editor in w.metaObject().className()
               for w in legacy().tasks_dock().findChildren(QtWidgets.QWidget))


def classic_panel_size():
    """Area FreeCAD's open task dialog needs to show its parameters without scrolling: its
    task boxes and its buttons."""
    dock = legacy().tasks_dock()
    area = QtCore.QRect()
    for box in dock.findChildren(QtWidgets.QWidget):
        if box.inherits("Gui::TaskView::TaskBox") and box.isVisible():
            area = area.united(QtCore.QRect(box.mapTo(dock, QtCore.QPoint(0, 0)), box.size()))
    buttons = dock.findChild(QtWidgets.QDialogButtonBox)
    return [area.width(), area.height() + (buttons.height() if buttons else 0)]


def check_text_size(word):
    """All text of the open pane has the form's size (macOS gives labels, fields and buttons
    fonts of their own, which an inherited one does not replace), and fields hold it."""
    from operator_pane.widgets import FONT_SCALE, field_height

    kinds = (QtWidgets.QLabel, QtWidgets.QAbstractButton, QtWidgets.QAbstractSpinBox,
             QtWidgets.QComboBox, QtWidgets.QLineEdit)
    wanted = QtWidgets.QApplication.font().pointSizeF() * FONT_SCALE
    shown = [w for w in host().dock.widget().findChildren(QtWidgets.QWidget)
             if isinstance(w, kinds) and w.isVisible() and not isinstance(w, QtWidgets.QToolButton)]
    wrong = [[type(w).__name__, w.objectName(), w.font().pointSizeF()] for w in shown
             if abs(w.font().pointSizeF() - wanted) > 0.1]
    check(word + ": every text in the pane has the pane's size", shown and not wrong, [wanted, wrong])
    fields = [w for w in shown if isinstance(w, (QtWidgets.QAbstractSpinBox, QtWidgets.QComboBox))]
    heights = sorted({w.height() for w in fields})
    check(word + ": fields are one height, and tall enough for their text",
          heights in ([], [field_height()])
          and all(w.height() >= QtGui.QFontMetrics(w.font()).height() + 2 for w in fields), heights)


def _canon(value):
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return round(value, 7)
    if isinstance(value, (list, tuple)):
        return [_canon(item) for item in value]
    if isinstance(value, Part.Shape):
        if value.isNull():
            return "null shape"
        box = value.BoundBox
        return [value.ShapeType, len(value.Faces), len(value.Edges), round(value.Volume, 5),
                round(value.Area, 5)] + [round(x, 5) for x in (box.XMin, box.YMin, box.ZMin,
                                                               box.XMax, box.YMax, box.ZMax)]
    if hasattr(value, "TypeId") and hasattr(value, "Name"):
        return "<%s>" % value.Name
    return re.sub(r" (object )?at 0x[0-9a-fA-F]+", "", str(value))


def fingerprint():
    """Everything Cancel must restore: every property of every object (shape, links,
    visibility, state), the view providers' visibility and the undo/redo stacks."""
    d = doc()
    objects = {}
    for o in d.Objects:
        props = {name: _canon(getattr(o, name)) for name in o.PropertiesList}
        objects[o.Name] = {"type": o.TypeId, "props": props, "state": sorted(o.State),
                           "shown": bool(o.ViewObject.Visibility)}
    return {"objects": objects, "undo": list(d.UndoNames), "redo": list(d.RedoNames)}


def difference(before, after):
    out = []
    for key in ("undo", "redo"):
        if before[key] != after[key]:
            out.append({key: [before[key], after[key]]})
    for name in sorted(set(before["objects"]) | set(after["objects"])):
        a, b = before["objects"].get(name), after["objects"].get(name)
        if a is None or b is None:
            out.append({name: "only %s" % ("before" if b is None else "after")})
            continue
        for field in ("type", "state", "shown"):
            if a[field] != b[field]:
                out.append({"%s.%s" % (name, field): [a[field], b[field]]})
        for prop in sorted(set(a["props"]) | set(b["props"])):
            if a["props"].get(prop) != b["props"].get(prop):
                out.append({"%s.%s" % (name, prop): [a["props"].get(prop), b["props"].get(prop)]})
    return out


def rectangle(sketch, x, y, width, height):
    points = [V(x, y, 0), V(x + width, y, 0), V(x + width, y + height, 0), V(x, y + height, 0)]
    for index in range(4):
        sketch.addGeometry(Part.LineSegment(points[index], points[(index + 1) % 4]), False)


def new_sketch(body, name, x, y, width, height):
    plane = next(o for o in body.Origin.OriginFeatures if o.Role == "XY_Plane")
    sketch = body.newObject("Sketcher::SketchObject", name)
    sketch.AttachmentSupport = (plane, [""])
    sketch.MapMode = "FlatFace"
    rectangle(sketch, x, y, width, height)
    return sketch
