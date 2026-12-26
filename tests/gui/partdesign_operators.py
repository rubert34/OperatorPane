"""In-GUI test of the PartDesign Pocket, Revolution and Fillet operators: each works in the
pane with no property left to the Property editor.

For each operator: creation from a preselection, its conditional fields, live preview,
one undo step on OK, exact restore on Cancel after a double-click recall, property
coverage, size against FreeCAD's own panel, and classic mode (FreeCAD's own command).

Run inside FreeCAD via dev/launch.sh --suite (or --test partdesign_operators).
"""

import os
import sys

import FreeCAD
import FreeCADGui as Gui
from PySide import QtWidgets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import check, close_documents_on_finish, results, run, shot, state  # noqa: E402

import operator_helpers  # noqa: E402
from operator_helpers import *  # noqa: E402,F401,F403  (document, pane and input helpers)
from operator_pane import runtime  # noqa: E402
from operator_pane.operators.partdesign_extrude import PocketAdapter  # noqa: E402
from operator_pane.operators.partdesign_fillet import FilletAdapter  # noqa: E402
from operator_pane.operators.partdesign_revolution import RevolutionAdapter  # noqa: E402

LAB = "OperatorPaneLabWorkbench"
DOC = operator_helpers.DOC = "PartDesignOps"
MAX_AREA_RATIO = 0.6  # a pane must take at most this share of FreeCAD's panel area
close_documents_on_finish(DOC)


def run_command(name, *preselection):
    Gui.Selection.clearSelection()
    for name_sub in preselection:
        pick(*name_sub)
    Gui.runCommand(name)


def coverage_check(word):
    uncovered = adapter().coverage(session())
    check("%s: every editable property is in the pane (or handled elsewhere)" % word, not uncovered, uncovered)


def remember_size(word):
    state[word + "_pane"] = [host().dock.width(), host().dock.height()]
    check_text_size(word)


def size_check(word):
    ours, theirs = state[word + "_pane"], classic_panel_size()
    ratio = (ours[0] * ours[1]) / float(theirs[0] * theirs[1])
    results["facts"]["density_" + word] = {"pane": ours, "freecad_panel": theirs, "area_ratio": round(ratio, 2)}
    check("%s: the pane takes at most %d%% of the area of FreeCAD's own panel" % (word, MAX_AREA_RATIO * 100),
          ratio <= MAX_AREA_RATIO, results["facts"]["density_" + word])


def edge_where(name, test):
    for index, edge in enumerate(obj(name).Shape.Edges):
        if test(edge):
            return "Edge%d" % (index + 1)
    raise RuntimeError("no such edge on %s" % name)


# ---------------------------------------------------------------------- model
def s_prepare():
    import PartDesignGui  # noqa: F401
    d = FreeCAD.newDocument(DOC)
    body = d.addObject("PartDesign::Body", "Body")
    sketch = new_sketch(body, "BaseSketch", 0, 0, 40, 30)
    base = body.newObject("PartDesign::Pad", "Base")
    base.Profile = (sketch, [""])
    base.Length = 10
    d.recompute()
    pocket_sketch = body.newObject("Sketcher::SketchObject", "PocketSketch")
    pocket_sketch.AttachmentSupport = (base, [top_face("Base")])
    pocket_sketch.MapMode = "FlatFace"
    rectangle(pocket_sketch, 5, 5, 10, 10)
    plane = next(o for o in body.Origin.OriginFeatures if o.Role == "XZ_Plane")
    rev_sketch = body.newObject("Sketcher::SketchObject", "RevSketch")
    rev_sketch.AttachmentSupport = (plane, [""])
    rev_sketch.MapMode = "FlatFace"
    rectangle(rev_sketch, 50, 0, 5, 8)
    for o in (sketch, pocket_sketch, rev_sketch):
        o.Visibility = False
    d.recompute()
    Gui.getDocument(DOC).ActiveView.setActiveObject("pdbody", body)
    Gui.activateWorkbench(LAB)
    runtime.set_panel_mode(runtime.MODE_NEW)


# ---------------------------------------------------------------------- Pocket
def floors(o):
    """Heights of the horizontal faces."""
    return sorted({round(f.CenterOfMass.z, 3) for f in o.Shape.Faces if abs(f.normalAt(0, 0).z) > 0.99})


def s_pocket_create():
    state["undo0"] = doc().UndoCount
    state["base_volume"] = volume("Base")
    run_command("OperatorPane_PartDesign_Pocket", ("PocketSketch",))


def s_pocket_check():
    pocket = obj("Pocket")
    check("pocket: the pane opens with the preselected sketch as profile",
          session_ok("create", PocketAdapter) and pocket is not None
          and link(pocket.Profile) == ("PocketSketch", [""]))
    check("pocket: previewed, cutting into the solid",
          pocket.isValid() and near(volume("Pocket"), state["base_volume"] - 100 * pocket.Length.Value),
          [volume("Pocket"), str(pocket.Length)])
    coverage_check("pocket")
    remember_size("pocket")
    check("pocket, closed: the whole pane is visible, at the corner of the 3D view", at_view_corner(),
          [overhang(), from_view_corner()])
    shot("01_pocket", host().dock)
    adapter().sides[0].type.choose("ThroughAll")


def s_pocket_through_all():
    pocket, current = obj("Pocket"), adapter().sides[0]
    check("pocket: through all needs no length, offset or taper",
          not current.length.widget.isVisible() and not current.offset.widget.isVisible()
          and not current.taper.widget.isVisible())
    check("pocket: through all cuts the whole thickness", near(volume("Pocket"), state["base_volume"] - 1000),
          volume("Pocket"))
    adapter().sides[0].type.choose("Length")
    check("pocket: the start and the result are behind More",
          adapter().start_group.isHidden() and not adapter().operation.widget.isVisible())
    session().expand()
    adapter().start_type.choose("Offset")
    type_value(adapter().start_offset, "2 mm")


def s_pocket_start_check():
    pocket = obj("Pocket")
    # starting 2 mm deeper in a 10 mm plate, the pocket leaves a skin at the top
    check("pocket: starts at an offset from the profile", pocket.StartType == "Offset" and pocket.isValid()
          and adapter().start_offset.widget.isVisible() and not adapter().start.isVisible()
          and floors(pocket) == [0, 3, 8, 10],
          [pocket.StartType, str(pocket.StartOffset), floors(pocket)])
    check("pocket with More: the whole pane is visible, at the corner of the 3D view", at_view_corner(),
          [overhang(), from_view_corner()])
    shot("01b_pocket_more", host().dock)
    adapter().start_type.choose("Reference")


def s_pocket_start_pick():
    check("pocket: a start face is asked for, OK disabled",
          adapter().start.isVisible() and adapter().start_slot.armed and not button("ok").isEnabled())
    pick("Base", top_face("Base"))


def s_pocket_start_picked():
    pocket = obj("Pocket")
    check("pocket: starts at the picked face, plus the offset",
          link(pocket.StartReference) == ("Base", [top_face("Base")]) and pocket.isValid()
          and floors(pocket) == [0, 3, 8, 10], [link(pocket.StartReference), session().error])
    adapter().start_type.choose("Profile plane")
    adapter().operation.choose("Common")


def s_pocket_common_check():
    pocket = obj("Pocket")
    check("pocket: keeps only the shared part", pocket.Operation == "Common" and pocket.isValid()
          and near(volume("Pocket"), 100 * pocket.Length.Value), [pocket.Operation, volume("Pocket")])
    adapter().operation.choose("Subtraction")


def s_pocket_ok():
    check("pocket: removes the material again",
          near(volume("Pocket"), state["base_volume"] - 100 * obj("Pocket").Length.Value), volume("Pocket"))
    button("ok").click()


def s_pocket_ok_check():
    check("pocket: OK gives one undo step 'Create Pocket'",
          pane_closed() and doc().UndoCount == state["undo0"] + 1 and doc().UndoNames[:1] == ["Create Pocket"],
          doc().UndoNames[:2])
    tree_item("Body").setExpanded(True)


def s_pocket_edit():
    state["before_pocket_edit"] = fingerprint()
    double_click("Pocket")


def s_pocket_edit_check():
    check("pocket: double-click opens the same pane", session_ok("edit", PocketAdapter))
    type_value(adapter().sides[0].length, "7 mm")


def s_pocket_edit_cancel():
    check("pocket: edit previewed", near(obj("Pocket").Length.Value, 7)
          and near(volume("Pocket"), state["base_volume"] - 700), volume("Pocket"))
    button("cancel").click()


def s_pocket_cancel_check():
    changes = difference(state["before_pocket_edit"], fingerprint())
    check("pocket: Cancel restores the document exactly", not changes and pane_closed(), changes)


# ---------------------------------------------------------------------- Revolution
def s_rev_create():
    state["undo1"] = doc().UndoCount
    state["before_rev"] = volume("Pocket")
    run_command("OperatorPane_PartDesign_Revolution", ("RevSketch",))


def s_rev_check():
    rev = obj("Revolution")
    state["ring"] = 3.141592653589793 * (55 ** 2 - 50 ** 2) * 8
    check("revolution: the pane opens with the sketch and its vertical axis",
          session_ok("create", RevolutionAdapter) and link(rev.Profile) == ("RevSketch", [""])
          and link(rev.ReferenceAxis) == ("RevSketch", ["V_Axis"]) and adapter().axis_choice.value() == "sketch-v",
          [link(rev.Profile), link(rev.ReferenceAxis)])
    check("revolution: previewed, a full turn", rev.isValid()
          and near(volume("Revolution"), state["before_rev"] + state["ring"], 0.5), volume("Revolution"))
    check("revolution: Reversed as FreeCAD's own command suggests it for this sketch",
          rev.Reversed and adapter().reversed.value(), [rev.Reversed, adapter().reversed.value()])
    coverage_check("revolution")
    remember_size("revolution")
    shot("02_revolution", host().dock)
    adapter().axis_choice.choose("z")


def s_rev_body_axis():
    rev = obj("Revolution")
    check("revolution: the body's Z axis is the same axis here",
          link(rev.ReferenceAxis) == ("Z_Axis", [""])
          and near(volume("Revolution"), state["before_rev"] + state["ring"], 0.5),
          [link(rev.ReferenceAxis), volume("Revolution")])
    adapter().axis_choice.choose("reference")


def s_rev_pick_axis():
    check("revolution: an edge axis is picked in the 3D view",
          adapter().axis.isVisible() and adapter().axis_slot.armed and not button("ok").isEnabled())
    state["z_edge"] = edge_where("Base", lambda e: near(e.CenterOfMass.x, 0) and near(e.CenterOfMass.y, 0)
                                 and near(e.BoundBox.ZLength, 10))
    pick("Base", state["z_edge"])


def s_rev_axis_check():
    rev = obj("Revolution")
    check("revolution: the picked edge is the axis",
          link(rev.ReferenceAxis) == ("Base", [state["z_edge"]]) and rev.isValid()
          and near(volume("Revolution"), state["before_rev"] + state["ring"], 0.5),
          [link(rev.ReferenceAxis), volume("Revolution"), session().error])
    adapter().axis_choice.choose("sketch-v")
    adapter().side_type.choose("Two sides")
    type_value(adapter().sides[0].angle, "90 deg")
    type_value(adapter().sides[1].angle, "45 deg")


def s_rev_two_sides_check():
    check("revolution: two sides, 90 and 45 degrees",
          adapter().sides[1].angle.widget.isVisible() and adapter().sides[1].group.caption() == "Second limit"
          and near(volume("Revolution"), state["before_rev"] + state["ring"] * 135 / 360, 0.5), volume("Revolution"))
    check("revolution, two sides: the whole pane is visible, at the corner of the 3D view", at_view_corner(),
          [overhang(), from_view_corner()])
    shot("02b_revolution_two_sides", host().dock)
    type_value(adapter().sides[0].angle, "0 deg")
    type_value(adapter().sides[1].angle, "0 deg")


def s_rev_zero_check():
    check("revolution: two zero angles are refused next to the field, OK disabled",
          not button("ok").isEnabled() and "zero" in adapter().sides[0].group.message.text(),
          adapter().sides[0].group.message.text())
    adapter().side_type.choose("One side")
    type_value(adapter().sides[0].angle, "90 deg")
    session().expand()
    adapter().start_type.choose("Offset")
    type_value(adapter().start_offset, "90 deg")


def s_rev_start_check():
    rev = obj("Revolution")
    box = rev.Shape.Solids[-1].BoundBox if len(rev.Shape.Solids) > 1 else rev.Shape.BoundBox
    check("revolution: starts at an angle from the profile", rev.StartType == "Offset" and rev.isValid()
          and near(rev.StartOffset.Value, 90)
          and near(volume("Revolution"), state["before_rev"] + state["ring"] / 4, 0.5),
          [str(rev.StartOffset), volume("Revolution"), [round(v, 2) for v in (box.XMin, box.XMax, box.YMin, box.YMax)]])
    check("revolution with More: the whole pane is visible, at the corner of the 3D view", at_view_corner(),
          [overhang(), from_view_corner()])
    shot("02c_revolution_more", host().dock)
    adapter().start_type.choose("Profile plane")
    type_value(adapter().sides[0].angle, "180 deg")
    adapter().side_type.choose("Symmetric")


def s_rev_symmetric_check():
    check("revolution: symmetric to the profile, Reversed disabled",
          obj("Revolution").SideType == "Symmetric" and not adapter().reversed.widget.isEnabled()
          and near(volume("Revolution"), state["before_rev"] + state["ring"] / 2, 0.5), volume("Revolution"))
    button("ok").click()


def s_rev_ok_check():
    check("revolution: OK gives one undo step 'Create Revolution'",
          pane_closed() and doc().UndoCount == state["undo1"] + 1 and doc().UndoNames[:1] == ["Create Revolution"],
          doc().UndoNames[:2])


def s_rev_edit():
    state["before_rev_edit"] = fingerprint()
    double_click("Revolution")


def s_rev_edit_check():
    check("revolution: double-click opens the same pane with the stored values",
          session_ok("edit", RevolutionAdapter) and adapter().side_type.value() == "Symmetric"
          and near(adapter().sides[0].angle.value().Value, 180))
    adapter().axis_choice.choose("sketch-h")


def s_rev_edit_cancel():
    check("revolution: edit previewed", link(obj("Revolution").ReferenceAxis) == ("RevSketch", ["H_Axis"]))
    button("cancel").click()


def s_rev_cancel_check():
    changes = difference(state["before_rev_edit"], fingerprint())
    check("revolution: Cancel restores the document exactly", not changes and pane_closed(), changes)


# ---------------------------------------------------------------------- Fillet
def s_fillet_create():
    state["undo2"] = doc().UndoCount
    state["before_fillet"] = volume("Revolution")
    top = lambda e: near(e.CenterOfMass.z, 10) and near(e.BoundBox.XLength, 40)  # noqa: E731
    state["edge_front"] = edge_where("Revolution", lambda e: top(e) and near(e.CenterOfMass.y, 0))
    state["edge_back"] = edge_where("Revolution", lambda e: top(e) and near(e.CenterOfMass.y, 30))
    state["edge_side"] = edge_where("Revolution", lambda e: near(e.CenterOfMass.z, 10)
                                    and near(e.CenterOfMass.x, 0) and near(e.BoundBox.YLength, 30))
    run_command("OperatorPane_PartDesign_Fillet", ("Revolution", state["edge_front"]),
                ("Revolution", state["edge_back"]))


def s_fillet_check():
    fillet = obj("Fillet")
    rows = adapter().edges.rows
    check("fillet: the pane opens with the preselected edges",
          session_ok("create", FilletAdapter) and fillet is not None
          and link(fillet.Base) == ("Revolution", [state["edge_front"], state["edge_back"]]),
          link(fillet.Base) if fillet else None)
    check("fillet: one row per edge under the field", rows.count() == 2 and rows.isVisible(), rows.count())
    check("fillet: previewed, material removed", fillet.isValid() and volume("Fillet") < state["before_fillet"],
          [volume("Fillet"), state["before_fillet"]])
    coverage_check("fillet")
    remember_size("fillet")
    check("fillet: the whole pane is visible, at the corner of the 3D view", at_view_corner(),
          [overhang(), from_view_corner()])
    shot("03_fillet", host().dock)
    adapter().edges_slot.remove(0)  # the row's cross


def s_fillet_removed_check():
    check("fillet: removing a row removes that edge",
          link(obj("Fillet").Base) == ("Revolution", [state["edge_back"]])
          and adapter().edges.rows.count() == 1, link(obj("Fillet").Base))
    adapter().edges.selector.field.click()
    pick("Revolution", state["edge_side"])


def s_fillet_added_check():
    check("fillet: picking adds an edge, the field stays armed for more",
          link(obj("Fillet").Base) == ("Revolution", [state["edge_back"], state["edge_side"]])
          and adapter().edges_slot.armed, link(obj("Fillet").Base))
    check("fillet: while picking, the solid being rounded is shown",
          obj("Revolution").Visibility and not obj("Fillet").Visibility)
    adapter().edges.selector.field.click()  # done picking
    type_value(adapter().radius, "0 mm")


def s_fillet_radius_check():
    message = adapter().edges_group.message
    check("fillet: a zero radius is refused next to the field, OK disabled",
          not button("ok").isEnabled() and "radius" in message.text(), message.text())
    type_value(adapter().radius, "2 mm")


def s_fillet_ok():
    check("fillet: previewed again", obj("Fillet").isValid() and obj("Fillet").Visibility, session().error)
    button("ok").click()


def s_fillet_ok_check():
    check("fillet: OK gives one undo step 'Create Fillet'",
          pane_closed() and doc().UndoCount == state["undo2"] + 1 and doc().UndoNames[:1] == ["Create Fillet"],
          doc().UndoNames[:2])


def s_fillet_edit():
    state["before_fillet_edit"] = fingerprint()
    double_click("Fillet")


def s_fillet_edit_check():
    check("fillet: double-click opens the same pane with the stored edges",
          session_ok("edit", FilletAdapter) and adapter().edges.rows.count() == 2
          and near(adapter().radius.value().Value, 2))
    type_value(adapter().radius, "3 mm")


def s_fillet_edit_cancel():
    check("fillet: edit previewed", near(obj("Fillet").Radius.Value, 3))
    button("cancel").click()


def s_fillet_cancel_check():
    changes = difference(state["before_fillet_edit"], fingerprint())
    check("fillet: Cancel restores the document exactly", not changes and pane_closed(), changes)


# ---------------------------------------------------------------------- classic mode, sizes
def classic(word, command, editor, *preselection):
    def start():
        runtime.set_panel_mode(runtime.MODE_CLASSIC)
        state["classic_undo"] = doc().UndoCount
        run_command(command, *preselection)

    def measure():
        check("classic %s: FreeCAD's own command and panel, not the pane" % word,
              classic_editor_open(editor) and host().dock.isHidden() and session() is None)
        if classic_editor_open(editor):
            size_check(word)
        tasks_cancel()

    def back():
        check("classic %s: FreeCAD's Cancel leaves the document as it was" % word,
              not Gui.Control.activeDialog() and doc().UndoCount == state["classic_undo"])
        Gui.activateWorkbench(LAB)
        runtime.set_panel_mode(runtime.MODE_NEW)

    start.__name__, measure.__name__, back.__name__ = ("s_classic_%s_%s" % (word, n) for n in ("start", "measure", "back"))
    return [start, measure, back]


STEPS = (
    [s_prepare,
     s_pocket_create, s_pocket_check, s_pocket_through_all, s_pocket_start_check, s_pocket_start_pick,
     s_pocket_start_picked, s_pocket_common_check, s_pocket_ok, s_pocket_ok_check,
     s_pocket_edit, s_pocket_edit_check, s_pocket_edit_cancel, s_pocket_cancel_check,
     s_rev_create, s_rev_check, s_rev_body_axis, s_rev_pick_axis, s_rev_axis_check,
     s_rev_two_sides_check, s_rev_zero_check, s_rev_start_check, s_rev_symmetric_check, s_rev_ok_check,
     s_rev_edit, s_rev_edit_check, s_rev_edit_cancel, s_rev_cancel_check,
     s_fillet_create, s_fillet_check, s_fillet_removed_check, s_fillet_added_check,
     s_fillet_radius_check, s_fillet_ok, s_fillet_ok_check,
     s_fillet_edit, s_fillet_edit_check, s_fillet_edit_cancel, s_fillet_cancel_check]
    + classic("pocket", "OperatorPane_PartDesign_Pocket", "TaskPocketParameters", ("PocketSketch",))
    + classic("revolution", "OperatorPane_PartDesign_Revolution", "TaskRevolutionParameters", ("RevSketch",))
    + classic("fillet", "OperatorPane_PartDesign_Fillet", "TaskFilletParameters",
              ("Fillet", "Edge1"))
)

run("partdesign_operators", STEPS)
