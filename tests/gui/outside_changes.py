"""In-GUI test: an open pane follows what is changed outside it.

For every operator, properties of the feature are set behind the pane's back, once
through the Property editor itself, otherwise from Python (as a macro or an expression
does). The pane must show the new value of every property it holds, adapt its layout
(a face field for "Up to face", More opened for a setting behind it), keep the value on
OK, and restore everything on Cancel.

Run inside FreeCAD via dev/launch.sh --suite (or --test outside_changes).
"""

import os
import sys

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import check, close_documents_on_finish, run, state  # noqa: E402

import operator_helpers  # noqa: E402
from operator_helpers import *  # noqa: E402,F401,F403  (document, pane and input helpers)
from operator_pane import runtime  # noqa: E402
from operator_pane.session import _comparable  # noqa: E402

LAB = "OperatorPaneLabWorkbench"
DOC = operator_helpers.DOC = "Outside"
Q = FreeCAD.Units.Quantity
V = FreeCAD.Vector
close_documents_on_finish(DOC)


# ---------------------------------------------------------------------- helpers
def same(a, b):
    if not a and not b:
        return True  # no reference: None or an empty list
    if isinstance(a, float) or isinstance(b, float):
        return near(a, b, 1e-4)
    if isinstance(a, tuple):
        return all(near(x, y, 1e-4) for x, y in zip(a, b))
    return a == b


def disagreements():
    """The properties the pane shows with another value than the feature's."""
    current, wrong = session(), {}
    slots = {slot.name: slot for slot in current.selection.slots}
    for name in current.adapter.tracked(current):
        actual = _comparable(getattr(current.obj, name))
        if name in current.adapter.fields and hasattr(current.adapter.fields[name], "value"):
            shown = _comparable(current.adapter.fields[name].value())
        elif name in slots and name != "ReferenceAxis":
            shown = [(o.Name, sub) for o, sub in slots[name].picks]
        else:
            continue  # a mode: each case checks it
        if not same(shown, actual):
            wrong[name] = [str(shown), str(actual)]
    return wrong


def visible(widget):
    return widget.isVisible()


def settled():
    """No preview pending: following a change does not set off an endless series."""
    return not session()._preview_timer.isActive() and not session()._dirty


def property_row(view, name):
    """The value cell of property `name` in the Property editor's tree."""
    model, stack = view.model(), [QtCore.QModelIndex()]
    while stack:
        parent = stack.pop()
        for row in range(model.rowCount(parent)):
            index = model.index(row, 0, parent)
            if index.data() == name:
                return model.index(row, 1, parent)
            stack.append(index)
    return None


def property_views():
    return [v for v in runtime.legacy().property_widget().findChildren(QtWidgets.QTreeView) if v.model()]


# ---------------------------------------------------------------------- the model
def s_prepare():
    import PartDesignGui  # noqa: F401
    d = FreeCAD.newDocument(DOC)
    body = d.addObject("PartDesign::Body", "Body")
    new_sketch(body, "Sketch", 0, 0, 40, 30)
    new_sketch(body, "SketchB", 0, 0, 20, 20)
    plane = body.newObject("PartDesign::Plane", "Level")
    xy, xz = (next(o for o in body.Origin.OriginFeatures if o.Role == role)
              for role in ("XY_Plane", "XZ_Plane"))
    plane.AttachmentSupport, plane.MapMode = (xy, [""]), "FlatFace"
    plane.AttachmentOffset.Base = V(0, 0, 15)
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile, pad.Length = (d.Sketch, [""]), 10
    d.recompute()
    cut = body.newObject("Sketcher::SketchObject", "CutSketch")
    cut.AttachmentSupport, cut.MapMode = (pad, [top_face("Pad")]), "FlatFace"
    rectangle(cut, 5, 5, 10, 10)
    turn = body.newObject("Sketcher::SketchObject", "TurnSketch")
    turn.AttachmentSupport, turn.MapMode = (xz, [""]), "FlatFace"
    rectangle(turn, 38, 0, 10, 8)
    pocket = body.newObject("PartDesign::Pocket", "Pocket")
    pocket.Profile, pocket.Length = (cut, [""]), 4
    d.recompute()
    revolution = body.newObject("PartDesign::Revolution", "Revolution")
    revolution.Profile, revolution.ReferenceAxis = (turn, [""]), (turn, ["V_Axis"])
    revolution.Angle = 40
    d.recompute()
    fillet = body.newObject("PartDesign::Fillet", "Fillet")
    fillet.Base, fillet.Radius = (revolution, [upward_edge("Revolution")]), 1
    d.addObject("Part::Box", "Box")
    d.recompute()
    state["valid"] = [o.Name for o in d.Objects if not o.isValid()]
    Gui.getDocument(DOC).ActiveView.setActiveObject("pdbody", body)
    Gui.activateWorkbench(LAB)
    runtime.set_panel_mode(runtime.MODE_NEW)


def s_prepared():
    tree().expandAll()  # double_click() must not have to unfold it: that shows in fingerprint()
    check("model: every feature is valid", not state["valid"], state["valid"])


# ---------------------------------------------------------------------- generic cases
def case(label, changes, keep=False):
    """Steps: open `label`, make each change outside the pane, then OK or Cancel.
    `changes`: (what, {property: value}, extra condition or None)."""
    steps = []

    def opened():
        state["before"] = fingerprint()
        double_click(label)

    def opened_check():
        check("%s: the pane is open and agrees with the feature" % label,
              session() is not None and not disagreements(),
              disagreements() if session() else [state.get("double_click"), runtime._recall.last])

    steps += [opened, opened_check]
    for what, values, condition in changes:
        def change(values=values):
            for name, value in values.items():
                setattr(obj(label), name, value() if callable(value) else value)

        def change_check(what=what, values=values, condition=condition):
            wrong = disagreements()
            check("%s, %s: the pane shows it" % (label, what),
                  not wrong and (condition is None or condition()), wrong)

        def settled_check(what=what):
            check("%s, %s: one preview, then at rest" % (label, what), settled(), session()._dirty)

        steps += [change, change_check, settled_check]

    def close():
        state["kept"] = {name: _comparable(getattr(obj(label), name))
                         for _what, values, _c in changes for name in values}
        button("ok" if keep else "cancel").click()

    def closed_check():
        if keep:
            now = {name: _comparable(getattr(obj(label), name)) for name in state["kept"]}
            check("%s: OK keeps the changes" % label, pane_closed() and now == state["kept"], now)
        else:
            changed = difference(state["before"], fingerprint())
            check("%s: Cancel restores the document" % label, pane_closed() and not changed, changed)

    steps += [close, closed_check]
    for step in steps:
        step.__name__ = "s_%s_%s" % (label, step.__name__)
    return steps


def sides(index=0):
    return adapter().sides[index]


PAD = case("Pad", [
    ("length", {"Length": 12.5}, lambda: "12.5" in sides().length.widget.text()),
    ("taper", {"TaperAngle": 3}, None),
    ("two sides", {"SideType": "Two sides", "Length2": 6}, lambda: visible(sides(1).group)),
    ("symmetric", {"SideType": "Symmetric"},
     lambda: not visible(sides(1).group) and not adapter().reversed.widget.isEnabled()),
    ("one side, reversed", {"SideType": "One side", "TaperAngle": 0, "Reversed": True}, None),
    ("up to face", {"Reversed": False, "UpToFace": lambda: (obj("Level"), [""]), "Type": "UpToFace"},
     lambda: visible(sides().face) and "Level" in sides().face.text() and not visible(sides().length.widget)),
    ("length again", {"Type": "Length"}, lambda: visible(sides().length.widget) and not visible(sides().face)),
    ("custom vector", {"UseCustomVector": True, "Direction": V(0, 1, 2)},
     lambda: adapter().direction.value() == "custom" and host().expanded and visible(adapter().vector.widget)),
    ("normal", {"UseCustomVector": False}, lambda: adapter().direction.value() == "normal"),
    ("start", {"StartType": "Offset", "StartOffset": 2}, lambda: visible(adapter().start_offset.widget)),
    ("options", {"Refine": False, "AllowMultiFace": False}, None),
    ("a tolerance finer than its field shows", {"FuzzyTolerance": 0.00001}, None),
    ("profile", {"Profile": lambda: (obj("SketchB"), [""])}, lambda: "SketchB" in adapter().profile.text()),
])

POCKET = case("Pocket", [
    ("depth", {"Length": 3}, None),
    ("through all", {"Type": "ThroughAll"}, lambda: not visible(sides().length.widget)),
    ("direction along an edge", {"Type": "Length", "ReferenceAxis": lambda: (obj("Pad"), [upward_edge("Pad")])},
     lambda: adapter().direction.value() == "reference" and "Pad" in adapter().axis.text()),
    ("keep the overlap", {"Operation": "Common"}, None),
    ("cut away", {"Operation": "Subtraction"}, None),
], keep=True)

REVOLUTION = case("Revolution", [
    ("angle", {"Angle": 30}, None),
    ("two sides", {"SideType": "Two sides", "Angle2": 15}, lambda: visible(sides(1).group)),
    ("reversed", {"SideType": "One side", "Reversed": lambda: not obj("Revolution").Reversed}, None),
    ("axis of the body", {"ReferenceAxis": lambda: (adapter()._body_axis("z"), [""])},
     lambda: adapter().axis_choice.value() == "z"),
    ("axis along an edge", {"ReferenceAxis": lambda: (obj("Pad"), [upward_edge("Pad")])},
     lambda: adapter().axis_choice.value() == "reference" and "Pad" in adapter().axis.text()),
    ("axis of the sketch", {"ReferenceAxis": lambda: (obj("TurnSketch"), ["V_Axis"])},
     lambda: adapter().axis_choice.value() == "sketch-v" and not visible(adapter().axis)),
])

FILLET = case("Fillet", [
    ("radius", {"Radius": 1.5}, None),
    ("edges", {"Base": lambda: (obj("Revolution"), ["Edge1", "Edge2"])}, lambda: len(adapter().edges_slot.picks) == 2),
    ("all edges", {"UseAllEdges": True, "Radius": 0.2}, lambda: not adapter().edges.isEnabled()),
])

BOX = case("Box", [("sizes", {"Length": 33, "Height": 4}, None)], keep=True)


# ---------------------------------------------------------------------- the Property editor itself
def s_editor():
    runtime.set_show_properties(True)
    state["before"] = fingerprint()
    double_click("Pad")


def s_editor_select():
    Gui.Selection.addSelection(DOC, "Pad")  # as a click on it in the tree


def s_editor_type():
    index = view = None
    for view in property_views():
        index = property_row(view, "Length")
        if index is not None:
            break
    check("Property editor: it lists the feature while the pane is open", index is not None)
    if index is None:
        return
    view.scrollTo(index)
    view.edit(index)
    editors = [w for w in view.viewport().findChildren(QtWidgets.QAbstractSpinBox) if w.isVisible()]
    check("Property editor: the length can be edited", len(editors) == 1, len(editors))
    if editors:
        editors[0].setProperty("value", Q("17 mm"))
        view.setCurrentIndex(QtCore.QModelIndex())


def s_editor_check():
    check("Property editor: a length typed there shows in the pane",
          near(obj("Pad").Length.Value, 17) and near(sides().length.value().Value, 17)
          and not disagreements(), [str(obj("Pad").Length), str(sides().length.value()), disagreements()])
    check("Property editor: the preview follows", near(obj("Pad").Shape.BoundBox.ZLength, 17),
          obj("Pad").Shape.BoundBox.ZLength)
    type_value(sides().length, "19 mm")


def s_editor_back_check():
    check("Property editor: the pane still sets the length afterwards",
          near(obj("Pad").Length.Value, 19) and not disagreements())
    button("cancel").click()


def s_editor_cancel_check():
    changed = difference(state["before"], fingerprint())
    check("Property editor: Cancel undoes what was typed there too", pane_closed() and not changed, changed)
    runtime.set_show_properties(False)


# ---------------------------------------------------------------------- expressions
def s_expression():
    double_click("Pad")


def s_expression_set():
    obj("Pad").setExpression("Length", "Box.Height * 2 + 1 mm")
    doc().recompute()


def s_expression_check():
    check("expression: its result shows in the pane",
          near(obj("Pad").Length.Value, 9) and "9.00" in sides().length.widget.text() and not disagreements(),
          [str(obj("Pad").Length), sides().length.widget.text()])
    obj("Box").Height = 7
    doc().recompute()


def s_expression_follow_check():
    check("expression: a new result shows too, and the expression stays",
          near(obj("Pad").Length.Value, 15) and "15.00" in sides().length.widget.text()
          and dict(obj("Pad").ExpressionEngine).get("Length") == "Box.Height * 2 + 1 mm",
          [str(obj("Pad").Length), sides().length.widget.text(), obj("Pad").ExpressionEngine])
    button("cancel").click()


def s_deleted():
    double_click("Fillet")


def s_deleted_now():
    obj("Fillet").Radius = 2
    doc().removeObject("Fillet")  # changed and deleted before the pane could look


def s_deleted_check():
    check("deleted right after a change: the pane closes quietly", pane_closed())


run("outside_changes", [s_prepare, s_prepared] + PAD + POCKET + REVOLUTION + FILLET + BOX + [
    s_editor, s_editor_select, s_editor_type, s_editor_check, s_editor_back_check, s_editor_cancel_check,
    s_expression, s_expression_set, s_expression_check, s_expression_follow_check,
    s_deleted, s_deleted_now, s_deleted_check])
