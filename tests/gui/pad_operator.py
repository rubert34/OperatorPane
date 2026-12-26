"""In-GUI test of the PartDesign Pad operator (Prototype 2).

Covers: create with a preselected sketch; create by picking the profile in the pane
(refused picks, face profile, replacing it, up to face, up to shape); the conditional
parameters; live preview; one undo step on OK; exact restore on Cancel (create and edit);
recall by double-click in the tree (same pane, also for a pad that is not the tip);
"operation in progress" towards FreeCAD; undo while the pane is open; classic mode
(FreeCAD's own command and editor).

Run inside FreeCAD via dev/launch.sh --suite (or --test pad_operator).
"""

import os
import re
import sys

import FreeCAD
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import check, close_documents_on_finish, results, run, shot, state  # noqa: E402

import operator_helpers  # noqa: E402
from operator_helpers import *  # noqa: E402,F401,F403  (document, pane and input helpers)
from operator_pane import commands, runtime  # noqa: E402
from operator_pane.host import COMPACT, PresentationProfile  # noqa: E402
from operator_pane.operators.partdesign_extrude import PadAdapter  # noqa: E402
from operator_pane.registry import OperatorAdapter  # noqa: E402
from operator_pane.widgets import ReferenceSelector, pane_colors  # noqa: E402

LAB = "OperatorPaneLabWorkbench"
DOC = operator_helpers.DOC = "PadTest"
PAD_COMMAND = "OperatorPane_PartDesign_Pad"
CLASSIC_EDITOR = "PartDesignGui__TaskPadPocketParameters"  # FreeCAD's own Pad task box
Q = FreeCAD.Units.Quantity
V = FreeCAD.Vector
close_documents_on_finish(DOC)


# ---------------------------------------------------------------------- helpers
def session_ok(mode):
    return operator_helpers.session_ok(mode, PadAdapter)


def side(index=0):
    return adapter().sides[index]


def classic_pad_editor_open():
    return classic_editor_open(CLASSIC_EDITOR)


# ---------------------------------------------------------------------- setup
def s_prepare():
    import PartDesignGui  # noqa: F401
    d = FreeCAD.newDocument(DOC)
    body = d.addObject("PartDesign::Body", "Body")
    new_sketch(body, "Sketch", 0, 0, 20, 10)     # first pad
    new_sketch(body, "SketchB", 20, 2, 6, 6)     # touches the first pad at x = 20
    new_sketch(body, "SketchC", 0, 10, 20, 5)    # for FreeCAD's own command (classic mode)
    other = d.addObject("PartDesign::Body", "Body001")
    new_sketch(other, "SketchOther", 50, 0, 5, 5)
    box = d.addObject("Part::Box", "Box")
    box.Placement.Base = V(100, 0, 0)
    d.recompute()
    Gui.activateWorkbench(LAB)
    runtime.set_panel_mode(runtime.MODE_NEW)


# ---------------------------------------------------------------------- create, sketch preselected
def s_create():
    state["undo0"] = doc().UndoCount
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj("Sketch"))
    Gui.runCommand(PAD_COMMAND)


def s_create_check():
    pad = obj("Pad")
    check("create: Pad session in the pane", session_ok("create") and host().dock.isVisible())
    check("create: pad made in the sketch's body, as its tip",
          pad is not None and obj("Body").Tip == pad, [o.Name for o in obj("Body").Group])
    check("create: preselected sketch is the profile", link(pad.Profile) == ("Sketch", [""]),
          link(pad.Profile))
    check("create: direction follows the sketch normal",
          link(pad.ReferenceAxis) == ("Sketch", ["N_Axis"]), link(pad.ReferenceAxis))
    check("create: previewed at once", pad.isValid() and near(volume("Pad"), 2000), volume("Pad"))
    check("create: profile field shows the sketch", adapter().profile.text() == "Sketch",
          adapter().profile.text())
    check("create: no field owns the selection", session().selection.active is None)
    check("create: sketch hidden, pad shown", not obj("Sketch").Visibility and pad.Visibility)
    check("create: selection cleared", selected() == [], selected())
    check("create: Tasks stays concealed", legacy().tasks_dock().isHidden())
    check("create: OK enabled", button("ok").isEnabled())
    uncovered = adapter().coverage(session())
    check("coverage: every editable property of the pad is in the pane (or handled elsewhere)",
          not uncovered, uncovered)
    dock = host().dock
    state["pane_size"] = [dock.width(), dock.height()]
    check_text_size("pad")
    check("compact: the pane floats, sized to its content (no scroll bar)",
          dock.isFloating() and not host()._scroll.verticalScrollBar().isVisible(), state["pane_size"])
    check("compact: the direction waits behind More",
          host()._more.isVisible() and not host().expanded and adapter().direction_group.isHidden())
    shot("00_pad_compact", dock)
    field = side().length.widget
    well, substrate = pixel(field, 3, field.height() - 4), pixel(adapter().form, 2, 2)
    dark = pane_colors().dark
    results["facts"]["colours"] = {"theme": "dark" if dark else "light", "field": well.name(),
                                   "substrate": substrate.name()}
    check("colours: value fields are wells, darker than the pane (dark theme) or white (light theme)",
          (well.lightness() < substrate.lightness() - 8) if dark
          else (well.lightness() > substrate.lightness() + 8), results["facts"]["colours"])
    session().selection.highlight(adapter().profile_slot, True)
    hovered = Gui.Selection.getPreselection()
    check("create: hovering the profile field highlights the sketch",
          "Sketch" in hovered.ObjectName + str(hovered.SubElementNames),
          [hovered.ObjectName, hovered.SubElementNames])
    session().selection.highlight(adapter().profile_slot, False)
    type_value(side().length, "25 mm")


def s_preview_check():
    check("preview: length written and recomputed",
          near(obj("Pad").Length.Value, 25) and near(volume("Pad"), 5000), volume("Pad"))
    shown = host().status_text()
    check("preview: volume shown in the footer",
          near(Q(shown.replace("Volume ", "")).getValueAs("mm^3").Value, 5000, 1), shown)
    adapter().side_type.choose("Symmetric")


def s_symmetric_check():
    box = obj("Pad").Shape.BoundBox
    check("symmetric: half the length on each side", near(box.ZMin, -12.5) and near(box.ZMax, 12.5),
          [box.ZMin, box.ZMax])
    check("symmetric: Reversed disabled, with the reason",
          not adapter().reversed.widget.isEnabled() and adapter().reversed.widget.toolTip() != "")
    check("symmetric: no second limit", side(1).group.isHidden())
    adapter().side_type.choose("Two sides")


def s_two_sides_check():
    check("two sides: the second limit appears under the first",
          side(1).group.isVisible() and side(1).length.widget.isVisible())
    check("two sides: the pane grows to fit, still without scrolling",
          host().dock.height() > state["pane_size"][1] + 30
          and not host()._scroll.verticalScrollBar().isVisible(),
          [host().dock.width(), host().dock.height(), state["pane_size"]])
    check("two sides: limits are named", [side(0).group.caption(), side(1).group.caption()]
          == ["First limit", "Second limit"])
    shot("01_pad_two_sides", host().dock)
    type_value(side(1).length, "5 mm")


def s_two_sides_value_check():
    box = obj("Pad").Shape.BoundBox
    check("two sides: second length previewed",
          near(volume("Pad"), 6000) and near(box.ZMin, -5) and near(box.ZMax, 25),
          [volume("Pad"), box.ZMin, box.ZMax])
    adapter().side_type.choose("One side")
    adapter().reversed.widget.click()


def s_reversed_check():
    box = obj("Pad").Shape.BoundBox
    check("one side: second limit hidden again, its value kept",
          side(1).group.isHidden() and near(obj("Pad").Length2.Value, 5))
    check("reversed: pad on the other side", near(box.ZMin, -25) and near(box.ZMax, 0),
          [box.ZMin, box.ZMax])
    adapter().reversed.widget.click()
    type_value(side().taper, "10 deg")


def s_taper_check():
    check("taper: previewed", obj("Pad").isValid() and not near(volume("Pad"), 5000, 1), volume("Pad"))
    type_value(side().taper, "0 deg")
    type_value(side().length, "0 mm")


def s_zero_length_check():
    message = side().group.message
    check("validation: zero length disables OK", not button("ok").isEnabled())
    check("validation: message next to the length", message.isVisible() and "Length" in message.text(),
          message.text())
    check("validation: no stale volume", host().status_text() == "Volume \u2014", host().status_text())
    type_value(side().length, "25 mm")
    side().type.choose("UpToFace")


def s_up_to_face_empty_check():
    current = side()
    check("up to face: face and offset replace length and taper",
          current.face.isVisible() and current.offset.widget.isVisible()
          and not current.length.widget.isVisible() and not current.taper.widget.isVisible()
          and not current.shape.isVisible())
    check("up to face: the face field owns the selection", current.face_slot.armed)
    check("up to face: OK waits for the face", not button("ok").isEnabled())
    current.face.field.click()  # give the selection back without picking


def s_up_to_face_disarmed_check():
    message = side().group.message
    check("up to face: missing face is named once the field is left",
          not side().face_slot.armed and message.isVisible() and "face" in message.text(),
          message.text())
    side().type.choose("UpToLast")


def s_up_to_last_check():
    current, status = side(), host().status_text()
    check("to last: only the offset is asked",
          current.offset.widget.isVisible() and not current.face.isVisible()
          and not current.length.widget.isVisible())
    check("to last: a kernel failure (nothing to reach) is reported in the pane, OK disabled",
          status not in ("", "Volume \u2014") and not status.startswith("Volume")
          and not button("ok").isEnabled() and not obj("Pad").Visibility, status)
    side().type.choose("Length")


def s_direction():
    check("dimension: length is back with its value, OK enabled",
          side().length.widget.isVisible() and near(volume("Pad"), 5000) and button("ok").isEnabled(),
          volume("Pad"))
    check("direction: hidden behind More while it is the profile normal",
          adapter().direction_group.isHidden() and not host().expanded)
    host()._more.click()
    check("More: shows the direction, and the profile normal needs no further input",
          host().expanded and adapter().direction_group.isVisible()
          and not adapter().vector.widget.isVisible() and not adapter().axis.isVisible()
          and not adapter().along_normal.widget.isVisible())
    refine = adapter().fields["Refine"].widget
    before = obj("Pad").Refine
    refine.click()
    check("More: options FreeCAD leaves to the Property editor are here (Refine)",
          refine.isVisible() and obj("Pad").Refine != before, [refine.isVisible(), before])
    refine.click()
    adapter().direction.choose("custom")


def s_direction_custom():
    check("custom direction: vector shown with the current direction",
          adapter().vector.widget.isVisible() and adapter().along_normal.widget.isVisible()
          and near(adapter().vector.value().z, 1) and obj("Pad").UseCustomVector)
    adapter().vector.spins[1].setValue(1.0)  # (0, 1, 1)


def s_direction_custom_check():
    shot("05_pad_direction_vector", host().dock)
    box = obj("Pad").Shape.BoundBox
    check("custom direction: sheared pad, length still along the normal",
          near(box.YMax, 35) and near(box.ZMax, 25) and near(volume("Pad"), 5000),
          [box.YMax, box.ZMax, volume("Pad")])
    adapter().along_normal.widget.click()


def s_direction_along_check():
    box = obj("Pad").Shape.BoundBox
    check("custom direction: length along the vector", near(box.ZMax, 25 / 2 ** 0.5),
          [box.ZMax, volume("Pad")])
    adapter().along_normal.widget.click()
    adapter().direction.choose("reference")


def s_direction_reference():
    check("along an edge: the edge field owns the selection, OK waits",
          adapter().axis.isVisible() and adapter().axis_slot.armed and not button("ok").isEnabled())
    pick("Sketch")


def s_direction_reference_refused():
    check("along an edge: a sketch is refused with the reason",
          not adapter().axis_slot.picks and "not an edge" in adapter().axis_slot.hint,
          adapter().axis_slot.hint)
    pick("Box", "Edge1")


def s_direction_reference_outside():
    check("along an edge: an edge outside the body is refused with the reason",
          not adapter().axis_slot.picks and "not in the body" in adapter().axis_slot.hint
          and obj("Pad").ReferenceAxis is None, adapter().axis_slot.hint)
    adapter().direction.choose("normal")


def s_ok():
    pad = obj("Pad")
    check("profile normal: back to the sketch normal",
          not pad.UseCustomVector and link(pad.ReferenceAxis) == ("Sketch", ["N_Axis"])
          and near(volume("Pad"), 5000), [link(pad.ReferenceAxis), volume("Pad")])
    shot("02_pad_create", host().dock)
    host()._more.click()  # Less


def s_less_check():
    check("Less: the direction folds away and the pane shrinks back",
          not host().expanded and adapter().direction_group.isHidden()
          and host().dock.height() <= state["pane_size"][1] + 5,
          [host().dock.width(), host().dock.height(), state["pane_size"]])
    button("ok").click()


def s_ok_check():
    check("OK: pane closed, FreeCAD free again", pane_closed())
    check("OK: exactly one undo step, 'Create Pad'",
          doc().UndoCount == state["undo0"] + 1 and doc().UndoNames[:1] == ["Create Pad"],
          doc().UndoNames[:3])
    check("OK: pad kept and shown, sketch hidden",
          obj("Pad").Visibility and not obj("Sketch").Visibility and near(volume("Pad"), 5000))
    check("OK: Tasks concealed", legacy().tasks_dock().isHidden())
    Gui.Selection.clearSelection()


# ---------------------------------------------------------------------- create by picking, then Cancel
def s_pick_start():
    check("command: disabled while the body is ambiguous (two bodies, none active)",
          not runtime.command_active("PartDesign_Pad"))
    Gui.getDocument(DOC).ActiveView.setActiveObject("pdbody", obj("Body"))
    check("command: enabled with an active body", runtime.command_active("PartDesign_Pad"))
    state["before_pick"] = fingerprint()
    Gui.getDocument(DOC).Modified = False  # as if just saved
    Gui.runCommand(PAD_COMMAND)


def s_pick_started_check():
    slot = adapter().profile_slot
    check("pick: pane open on a pad without profile", session_ok("create") and obj("Pad001") is not None)
    check("pick: the profile field owns the selection and says what to pick",
          slot.armed and "sketch or a face" in adapter().profile.text(), adapter().profile.text())
    check("pick: OK waits for the profile", not button("ok").isEnabled())
    check("pick: the solid to pick on stays visible",
          obj("Pad").Visibility and not obj("Pad001").Visibility)
    shot("03_pad_pick_profile", host().dock)
    pick("Box")


def s_pick_refused_check():
    slot = adapter().profile_slot
    check("pick: a wrong object is refused by FreeCAD itself", not slot.picks and selected() == [],
          selected())
    check("pick: the reason is shown at the field",
          adapter().profile.hint.isVisible() and "not a sketch or a face" in adapter().profile.hint.text(),
          adapter().profile.hint.text())
    pick("SketchOther")


def s_pick_other_body_check():
    slot = adapter().profile_slot
    check("pick: a sketch of another body is refused with the reason",
          not slot.picks and "not in the body" in slot.hint, slot.hint)
    state["top"] = top_face("Pad")
    pick("Pad", state["top"])


def s_pick_face_check():
    slot, pad = adapter().profile_slot, obj("Pad001")
    check("pick: face taken as profile", link(pad.Profile) == ("Pad", [state["top"]]), link(pad.Profile))
    check("pick: field filled and released",
          not slot.armed and adapter().profile.text() == "Pad: " + state["top"]
          and not adapter().profile.hint.isVisible(), adapter().profile.text())
    check("pick: FreeCAD selection cleared", selected() == [], selected())
    check("pick: previewed", pad.isValid() and pad.Visibility and near(volume("Pad001"), 7000),
          volume("Pad001"))
    check("pick: OK enabled", button("ok").isEnabled())
    adapter().profile.field.click()  # replace the profile


def s_replace_start_check():
    check("replace: field armed, base solid shown for picking",
          adapter().profile_slot.armed and obj("Pad").Visibility and not obj("Pad001").Visibility)
    pick("Pad001", "Face1")


def s_replace_self_check():
    slot = adapter().profile_slot
    check("replace: the pad's own face is refused", "this pad" in slot.hint
          and link(obj("Pad001").Profile) == ("Pad", [state["top"]]), slot.hint)
    pick("SketchB")


def s_replace_check():
    pad = obj("Pad001")
    check("replace: sketch picked in the tree is the new profile",
          link(pad.Profile) == ("SketchB", [""]) and link(pad.ReferenceAxis) == ("SketchB", ["N_Axis"]),
          [link(pad.Profile), link(pad.ReferenceAxis)])
    check("replace: previewed", near(volume("Pad001"), 5360), volume("Pad001"))
    check("replace: sketch hidden, pad shown", not obj("SketchB").Visibility and pad.Visibility)
    adapter().direction.choose("reference")


def s_edge_pick():
    check("along an edge: field armed, base solid shown",
          adapter().axis_slot.armed and obj("Pad").Visibility)
    state["edge"] = upward_edge("Pad")
    pick("Pad", state["edge"])


def s_edge_check():
    pad = obj("Pad001")
    check("along an edge: edge of the body stored", link(pad.ReferenceAxis) == ("Pad", [state["edge"]]),
          link(pad.ReferenceAxis))
    check("along an edge: previewed, field released",
          pad.isValid() and near(volume("Pad001"), 5360) and not adapter().axis_slot.armed
          and adapter().axis.text() == "Pad: " + state["edge"],
          [volume("Pad001"), session().error, adapter().axis.text()])
    side().type.choose("UpToFace")


def s_up_to_face_pick():
    check("up to face: field armed, base solid shown",
          side().face_slot.armed and obj("Pad").Visibility)
    pick("SketchB")


def s_up_to_face_refused_check():
    check("up to face: a sketch is refused", not side().face_slot.picks and side().face_slot.hint != "",
          side().face_slot.hint)
    pick("Pad", state["top"])


def s_up_to_face_check():
    pad = obj("Pad001")
    check("up to face: face stored", link(pad.UpToFace) == ("Pad", [state["top"]]), link(pad.UpToFace))
    check("up to face: previewed up to that face", pad.isValid() and near(volume("Pad001"), 5900),
          [volume("Pad001"), session().error])
    check("up to face: field released, pad shown", not side().face_slot.armed and pad.Visibility)
    type_value(side().offset, "2 mm")


def s_offset_check():
    check("up to face: offset previewed (the pad stops short of the face)",
          near(volume("Pad001"), 5828), volume("Pad001"))
    side().type.choose("UpToShape")


def s_up_to_shape_pick():
    current = side()
    check("up to shape: faces field shown and armed, offset kept",
          current.shape.isVisible() and not current.face.isVisible() and current.shape_slot.armed
          and current.offset.widget.isVisible())
    pick("Pad", state["top"])


def s_up_to_shape_check():
    pad, slot = obj("Pad001"), side().shape_slot
    stored = [(o.Name, list(subs)) for o, subs in pad.UpToShape]
    check("up to shape: face added", stored == [("Pad", [state["top"]])], stored)
    check("up to shape: a field for many stays armed", slot.armed)
    check("up to shape: previewed", pad.isValid() and near(volume("Pad001"), 5828),
          [volume("Pad001"), session().error])
    pick("Pad", state["top"])  # picking it again removes it


def s_up_to_shape_removed_check():
    check("up to shape: picking a face again removes it",
          not side().shape_slot.picks and list(obj("Pad001").UpToShape) == [] and not button("ok").isEnabled())
    pick("Pad", state["top"])


def s_cancel():
    check("up to shape: face back, OK enabled", button("ok").isEnabled() and near(volume("Pad001"), 5828),
          volume("Pad001"))
    shot("04_pad_up_to_shape", host().dock)
    button("cancel").click()


def s_cancel_check():
    changes = difference(state["before_pick"], fingerprint())
    check("cancel (create): document exactly as before", not changes, changes)
    check("cancel (create): document not marked as modified", not Gui.getDocument(DOC).Modified)
    check("cancel (create): pane closed, FreeCAD free again", pane_closed())
    pick("Box")
    check("cancel (create): selection is free again", selected() == [("Box", [])], selected())
    Gui.Selection.clearSelection()


# ---------------------------------------------------------------------- a second pad, committed
def s_second():
    Gui.Selection.addSelection(obj("SketchB"))
    Gui.runCommand(PAD_COMMAND)


def s_second_ok():
    check("second pad: previewed", session_ok("create") and near(volume("Pad001"), 5360))
    button("ok").click()


def s_second_check():
    check("second pad: committed as the tip",
          pane_closed() and obj("Body").Tip == obj("Pad001") and doc().UndoNames[:1] == ["Create Pad"])
    tree_item("Body").setExpanded(True)


# ---------------------------------------------------------------------- recall by double-click
def s_edit():
    state["before_edit"] = fingerprint()
    Gui.getDocument(DOC).Modified = False
    double_click("Pad")


def s_edit_check():
    check("double-click: the same pane, in edit mode", session_ok("edit") and host().dock.isVisible(),
          [state.get("double_click"), runtime._recall.last])
    check("double-click: titled 'Edit Pad'", host().title == "Edit Pad", host().title)
    check("double-click: FreeCAD's own editor stayed closed",
          Gui.getDocument(DOC).getInEdit() is None and legacy().operation_active
          and legacy().tasks_dock().isHidden())
    check("edit: fields show the stored values",
          near(side().length.value().Value, 25) and adapter().profile.text() == "Sketch"
          and side().type.value() == "Length", adapter().profile.text())
    check("edit: the edited pad is shown, not the tip",
          obj("Pad").Visibility and not obj("Pad001").Visibility)
    check("edit: OK enabled", button("ok").isEnabled())
    type_value(side().length, "30 mm")


def s_edit_preview_check():
    check("edit: previewed through the later features",
          near(volume("Pad"), 6000) and near(volume("Pad001"), 6360), [volume("Pad"), volume("Pad001")])
    state["session"] = session()
    double_click("Pad001")  # one operation at a time


def s_edit_busy_check():
    check("edit: double-click on another feature is ignored while the pane is open",
          session() is state["session"] and Gui.getDocument(DOC).getInEdit() is None)
    button("cancel").click()


def s_edit_cancel_check():
    changes = difference(state["before_edit"], fingerprint())
    check("cancel (edit): document exactly as before", not changes, changes)
    check("cancel (edit): document not marked as modified", not Gui.getDocument(DOC).Modified)
    check("cancel (edit): pane closed", pane_closed())
    state["undo1"] = doc().UndoCount
    double_click("Pad")


def s_edit_again():
    type_value(side().length, "30 mm")


def s_edit_ok():
    button("ok").click()


def s_edit_ok_check():
    check("OK (edit): change kept", near(obj("Pad").Length.Value, 30) and near(volume("Pad001"), 6360))
    check("OK (edit): exactly one undo step, 'Edit Pad'",
          doc().UndoCount == state["undo1"] + 1 and doc().UndoNames[:1] == ["Edit Pad"], doc().UndoNames[:3])
    check("OK (edit): the tip is shown again", obj("Pad001").Visibility and not obj("Pad").Visibility)
    check("OK (edit): pane closed", pane_closed())
    doc().undo()
    doc().recompute()


def s_edit_undo_check():
    changes = difference(state["before_edit"], dict(fingerprint(), redo=[]))
    check("undo: one step reverts the whole edit", not changes, changes)


# ---------------------------------------------------------------------- slow recompute
class DuringRecompute:
    """Runs `action` once, in the middle of the next recompute, as a timer would when the
    recompute is slow."""

    def __init__(self, action):
        self._action = action
        FreeCAD.addDocumentObserver(self)

    def slotRecomputedObject(self, _obj):
        action, self._action = self._action, None
        if action is not None:
            action()


def s_slow():
    state["at_10"] = volume("Pad001")
    edit_pad001()


def s_slow_change():
    def change():
        state["inside"] = session()._computing
        type_value(side().length, "14 mm")
        session().recompute()  # the preview timer fires

    state["observer"] = DuringRecompute(change)
    type_value(side().length, "12 mm")


def s_slow_check():
    FreeCAD.removeDocumentObserver(state["observer"])
    result, shown = volume("Pad001"), host().status_text().replace("Volume ", "")
    check("slow recompute: a value typed in the middle of it is previewed too",
          state["inside"] and near(obj("Pad001").Length.Value, 14) and "Touched" not in obj("Pad001").State
          and near(Q(shown).getValueAs("mm^3").Value, result, result / 100), [shown, result, obj("Pad001").State])
    state["at_14"] = result

    def cancel():
        state["inside"] = session()._computing
        session().reject()
        state["still_open"] = session() is not None

    state["observer"] = DuringRecompute(cancel)
    type_value(side().length, "15 mm")


def s_slow_cancel_check():
    FreeCAD.removeDocumentObserver(state["observer"])
    check("slow recompute: Cancel in the middle of it waits, then restores the pad",
          state["inside"] and state["still_open"] and pane_closed() and near(obj("Pad001").Length.Value, 10)
          and near(volume("Pad001"), state["at_10"]), [state["still_open"], volume("Pad001"), state["at_10"]])


# ---------------------------------------------------------------------- on the screen
def edit_pad001():
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj("Pad001"))
    Gui.runCommand("OperatorPane_EditSelected")


def s_screen():
    window = Gui.getMainWindow()
    state["window"] = (window.isMaximized(), window.geometry())
    area = window.screen().availableGeometry()
    window.showNormal()
    window.resize(900, 650)
    window.move(area.right() - 600, area.top() + 20)  # 300 px of it are off the screen
    host()._remembered.clear()
    host()._expanded.clear()


def s_screen_open():
    edit_pad001()


def s_screen_check():
    view = Gui.getMainWindow().centralWidget()
    beyond = view.mapToGlobal(QtCore.QPoint(view.width(), 0)).x() - Gui.getMainWindow().screen().geometry().right()
    check("on screen: whole pane visible although the FreeCAD window hangs off the screen",
          beyond > 200 and session_ok("edit") and overhang() == [0, 0, 0, 0], [beyond, overhang()])
    area = Gui.getMainWindow().screen().availableGeometry()
    host().dock.move(area.right() - host().dock.width(), area.bottom() - host().dock.frameGeometry().height())
    session().expand()


def s_screen_more_check():
    check("on screen: More in the bottom right corner keeps the whole pane visible",
          host().expanded and overhang() == [0, 0, 0, 0], overhang())
    host().dock.move(60, 90)
    button("cancel").click()


def s_screen_dragged():
    edit_pad001()


def s_screen_dragged_check():
    where = host().dock.pos()
    check("on screen: a pane the user dragged opens again where they left it",
          abs(where.x() - 60) + abs(where.y() - 90) <= 3, [where.x(), where.y()])
    button("cancel").click()
    floating, size, _position = host()._remembered["partdesign-pad"]
    host()._remembered["partdesign-pad"] = (floating, size, QtCore.QPoint(9000, 5000))  # a display now gone


def s_screen_gone():
    edit_pad001()


def s_screen_gone_check():
    check("on screen: a position on a display that is gone is brought back",
          session_ok("edit") and overhang() == [0, 0, 0, 0], overhang())
    button("cancel").click()
    host()._remembered.clear()
    host()._expanded.clear()


def s_screen_follow():
    edit_pad001()


def s_screen_follow_move():
    button("cancel").click()  # not dragged: next time it goes with the window
    window = Gui.getMainWindow()
    window.move(window.screen().availableGeometry().left() + 10, window.y())


def s_screen_follow_open():
    edit_pad001()


def s_screen_follow_check():
    check("on screen: a pane not dragged opens at the 3D view's corner, wherever the window is",
          at_view_corner(), [overhang(), from_view_corner()])
    button("cancel").click()
    maximized, geometry = state["window"]
    Gui.getMainWindow().setGeometry(geometry)
    if maximized:
        Gui.getMainWindow().showMaximized()


# ---------------------------------------------------------------------- operation in progress
def s_busy():
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj("Pad001"))
    Gui.runCommand("OperatorPane_EditSelected")


def s_busy_check():
    check("in progress: 'Edit selected feature' opens the same pane", session_ok("edit"))
    check("in progress: FreeCAD sees an active task dialog that is ours",
          bool(Gui.Control.activeDialog()) and legacy().operation_active
          and not legacy().legacy_dialog_active())
    check("in progress: FreeCAD blocks commands that alter the document",
          not Gui.Control.isAllowedAlterDocument()
          and not Gui.Command.get("Std_Part").getAction()[0].isEnabled())
    check("in progress: migrated commands are disabled",
          not Gui.Command.get(PAD_COMMAND).isActive()
          and not Gui.Command.get("OperatorPane_Part_Box").isActive())
    try:
        Gui.Control.showDialog(commands.LegacyTestPanel())
        refused = False
    except RuntimeError:
        refused = True
    check("in progress: FreeCAD refuses another task dialog", refused and session_ok("edit"))
    check("in progress: Tasks stays concealed", legacy().tasks_dock().isHidden())
    type_value(side().length, "12 mm")


def new_document_with_a_box():
    Gui.runCommand("Std_New")  # FreeCAD 26.3 leaves New and Open enabled during an operation
    other = FreeCAD.ActiveDocument
    other.openTransaction("Add box")
    other.addObject("Part::Box", "OtherBox")
    other.commitTransaction()
    other.recompute()
    state["other_doc"] = other.Name


def other_document_kept():
    other = FreeCAD.getDocument(state["other_doc"])
    return other.getObject("OtherBox") is not None and other.UndoNames == ["Add box"]


def s_busy_new_document():
    adapter().profile_slot.arm()
    new_document_with_a_box()


def s_busy_new_document_check():
    check("other document in front: the pane steps aside, the operation stays open",
          state["other_doc"] != DOC and session() is not None and session().obj is obj("Pad001")
          and host().is_open and host().dock.isHidden() and near(obj("Pad001").Length.Value, 12),
          [state["other_doc"], bool(session()), host().dock.isHidden()])
    check("other document in front: it is free to edit, nothing is being picked",
          Gui.Control.isAllowedAlterDocument() and not Gui.Control.activeDialog()
          and session().selection.active is None and other_document_kept())
    Gui.setActiveDocument(DOC)


def s_busy_back_check():
    check("back in its document: the pane returns, with the field that was picking",
          session_ok("edit") and not host().dock.isHidden() and adapter().profile_slot.armed
          and near(side().length.value().Value, 12) and not Gui.Control.isAllowedAlterDocument(),
          [bool(session()), host().dock.isHidden()])
    check("back in its document: the other document kept its work", other_document_kept())
    FreeCAD.closeDocument(state["other_doc"])
    adapter().profile_slot.disarm()


def s_busy_undo():
    check("in progress: change previewed", near(obj("Pad001").Length.Value, 12))
    doc().undo()  # Undo stays available in every FreeCAD task dialog


def s_busy_undo_check():
    check("undo while open: the pane closes instead of showing stale values", pane_closed())
    check("undo while open: the change is undone", near(obj("Pad001").Length.Value, 10),
          str(obj("Pad001").Length))
    check("undo while open: FreeCAD is free again", Gui.Control.isAllowedAlterDocument())
    doc().recompute()


def s_away():
    state["before_away"] = fingerprint()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj("Pad001"))
    Gui.runCommand("OperatorPane_EditSelected")


def s_away_change():
    type_value(side().length, "13 mm")


def s_away_leave():
    check("cancelled from another document: a change is open", near(obj("Pad001").Length.Value, 13))
    new_document_with_a_box()


def s_away_switch():
    Gui.activateWorkbench("PartDesignWorkbench")  # leaving the Lab cancels the operation


def s_away_check():
    changes = difference(state["before_away"], dict(fingerprint(), redo=state["before_away"].get("redo")))
    check("cancelled from another document: the operation's document is restored exactly",
          pane_closed() and session() is None and not changes, changes)
    check("cancelled from another document: that one kept its work", other_document_kept())
    FreeCAD.closeDocument(state["other_doc"])
    Gui.setActiveDocument(DOC)
    Gui.activateWorkbench(LAB)


# ---------------------------------------------------------------------- default layout
class _DeclaredPad(OperatorAdapter):
    """Pad as it would be before anyone designs its form: it only declares its fields."""

    ID = "test-declared-pad"
    TITLE = "Pad (declared)"
    FIELDS = ("Profile", "SideType", "Length", ("TaperAngle", "Taper"), "Reversed", "Direction",
              "FuzzyTolerance", "Label")
    PROFILE = PresentationProfile(**COMPACT, preview=False)


def s_declared():
    state["before_declared"] = fingerprint()
    runtime._start(_DeclaredPad, doc(), obj("Pad001"))


def s_declared_check():
    fields = adapter().fields if session() is not None else {}
    kinds = {name: type(getattr(f, "widget", f)).__name__ for name, f in fields.items()}
    kinds["Length"] = getattr(fields.get("Length"), "widget", None).metaObject().className() if fields else None
    expected = {"Profile": "ReferenceSelector", "SideType": "QComboBox", "Length": "Gui::QuantitySpinBox",
                "TaperAngle": "QWidget", "Reversed": "QCheckBox", "Direction": "QWidget",
                "FuzzyTolerance": "QDoubleSpinBox", "Label": "QLineEdit"}
    check("default layout: a declared operator opens with one field per declared property",
          session() is not None and isinstance(session().adapter, _DeclaredPad)
          and list(fields) == [f if isinstance(f, str) else f[0] for f in _DeclaredPad.FIELDS], kinds)
    check("default layout: each field matches its property's type",
          isinstance(fields.get("Profile"), ReferenceSelector) and kinds["SideType"] == "QComboBox"
          and kinds["Length"] == "Gui::QuantitySpinBox" and kinds["Reversed"] == "QCheckBox"
          and kinds["FuzzyTolerance"] == "QDoubleSpinBox" and kinds["Label"] == "QLineEdit"
          and len(fields["Direction"].spins) == 3, kinds)
    tops = [getattr(f, "widget", f).mapTo(host().dock, QtCore.QPoint(0, 0)).y() for f in fields.values()]
    check("default layout: one line per field, in the declared order", tops == sorted(set(tops)), tops)
    docs = {name: getattr(f, "widget", f).toolTip() == obj("Pad001").getDocumentationOfProperty(name)
            for name, f in fields.items()}
    check("default layout: FreeCAD's description of each property is its tooltip", all(docs.values()), docs)
    shot("06_declared_pad", host().dock)
    type_value(fields["Length"], "14 mm")
    fields["Reversed"].widget.click()
    fields["SideType"].choose("Symmetric")
    fields["Profile"].field.click()
    pick("SketchC")


def s_declared_edit_check():
    pad = obj("Pad001")
    check("default layout: fields write their properties",
          near(pad.Length.Value, 14) and pad.Reversed and pad.SideType == "Symmetric"
          and link(pad.Profile) == ("SketchC", [""]),
          [str(pad.Length), pad.Reversed, pad.SideType, link(pad.Profile)])
    # The default layout knows no dependency between properties: the direction still
    # follows the old sketch, which the kernel refuses. The pane must say so.
    check("default layout: a result the kernel refuses is reported in the footer, OK disabled",
          not pad.isValid() and host().status_text() == session().error and not button("ok").isEnabled(),
          [host().status_text(), session().error])
    button("cancel").click()


def s_declared_cancel_check():
    # Starting any operation clears FreeCAD's redo history, as its own task panels do;
    # everything else must be exactly as before.
    changes = difference(dict(state["before_declared"], redo=[]), dict(fingerprint(), redo=[]))
    check("default layout: Cancel restores the document exactly (redo history aside)",
          not changes and pane_closed(), changes)


# ---------------------------------------------------------------------- classic mode
def s_classic():
    runtime.set_panel_mode(runtime.MODE_CLASSIC)
    state["pads"] = len(doc().findObjects("PartDesign::Pad"))
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj("SketchC"))
    Gui.runCommand(PAD_COMMAND)


def s_classic_check():
    edited = Gui.getDocument(DOC).getInEdit()
    check("classic: no Operator Pane", host().dock.isHidden() and session() is None)
    check("classic: FreeCAD's own Pad command ran",
          len(doc().findObjects("PartDesign::Pad")) == state["pads"] + 1
          and doc().UndoNames[:1] == ["Make Pad"], doc().UndoNames[:2])
    check("classic: FreeCAD's own Pad editor is open on the new pad",
          classic_pad_editor_open() and edited is not None and edited.Object.TypeId == "PartDesign::Pad")
    # Density: the area FreeCAD's panel needs to show the same parameters without
    # scrolling (its task boxes and its buttons), against the collapsed pane, which shows
    # them without scrolling.
    dock = legacy().tasks_dock()
    boxes = [w for w in dock.findChildren(QtWidgets.QWidget)
             if w.inherits("Gui::TaskView::TaskBox") and w.isVisible()]
    area = QtCore.QRect()
    for box in boxes:
        area = area.united(QtCore.QRect(box.mapTo(dock, QtCore.QPoint(0, 0)), box.size()))
    buttons = dock.findChild(QtWidgets.QDialogButtonBox)
    legacy_size = [area.width(), area.height() + buttons.height()]
    ours = state["pane_size"]
    ratio = (ours[0] * ours[1]) / float(legacy_size[0] * legacy_size[1])
    results["facts"]["density"] = {"pane": ours, "freecad_panel_content": legacy_size,
                                   "freecad_tasks_on_screen": [dock.width(), dock.height()],
                                   "area_ratio": round(ratio, 2)}
    check("compact: the pane takes at most 60% of the area of FreeCAD's own Pad panel",
          ratio <= 0.6, results["facts"]["density"])
    results["facts"]["classic_workbench_while_editing"] = Gui.activeWorkbench().name()
    tasks_cancel()


def s_classic_cancelled():
    check("classic: Cancel in FreeCAD's editor removes the pad",
          not Gui.Control.activeDialog() and len(doc().findObjects("PartDesign::Pad")) == state["pads"])
    results["facts"]["classic_workbench_after"] = Gui.activeWorkbench().name()
    Gui.activateWorkbench(LAB)
    tree_item("Body").setExpanded(True)


def s_classic_double_click():
    double_click("Pad")


def s_classic_double_click_check():
    edited = Gui.getDocument(DOC).getInEdit()
    check("classic: double-click opens FreeCAD's own editor",
          classic_pad_editor_open() and edited is not None and edited.Object.Name == "Pad"
          and host().dock.isHidden() and session() is None)
    tasks_cancel()


def s_classic_done():
    check("classic: editor closed", not Gui.Control.activeDialog())
    Gui.activateWorkbench(LAB)
    runtime.set_panel_mode(runtime.MODE_NEW)


def s_final_check():
    check("end: new mode again, nothing left open",
          legacy().active and pane_closed() and legacy().tasks_dock().isHidden())


STEPS = [
    s_prepare,
    s_create, s_create_check, s_preview_check, s_symmetric_check, s_two_sides_check,
    s_two_sides_value_check, s_reversed_check, s_taper_check, s_zero_length_check,
    s_up_to_face_empty_check, s_up_to_face_disarmed_check, s_up_to_last_check,
    s_direction, s_direction_custom, s_direction_custom_check, s_direction_along_check,
    s_direction_reference, s_direction_reference_refused, s_direction_reference_outside,
    s_ok, s_less_check, s_ok_check,
    s_pick_start, s_pick_started_check, s_pick_refused_check, s_pick_other_body_check,
    s_pick_face_check, s_replace_start_check, s_replace_self_check, s_replace_check,
    s_edge_pick, s_edge_check,
    s_up_to_face_pick, s_up_to_face_refused_check, s_up_to_face_check, s_offset_check,
    s_up_to_shape_pick, s_up_to_shape_check, s_up_to_shape_removed_check, s_cancel, s_cancel_check,
    s_second, s_second_ok, s_second_check,
    s_edit, s_edit_check, s_edit_preview_check, s_edit_busy_check, s_edit_cancel_check,
    s_edit_again, s_edit_ok, s_edit_ok_check, s_edit_undo_check,
    s_slow, s_slow_change, s_slow_check, s_slow_cancel_check,
    s_screen, s_screen_open, s_screen_check, s_screen_more_check, s_screen_dragged, s_screen_dragged_check,
    s_screen_gone, s_screen_gone_check, s_screen_follow, s_screen_follow_move, s_screen_follow_open,
    s_screen_follow_check,
    s_busy, s_busy_check, s_busy_new_document, s_busy_new_document_check, s_busy_back_check,
    s_busy_undo, s_busy_undo_check, s_away, s_away_change, s_away_leave, s_away_switch, s_away_check,
    s_declared, s_declared_check, s_declared_edit_check, s_declared_cancel_check,
    s_classic, s_classic_check, s_classic_cancelled, s_classic_double_click,
    s_classic_double_click_check, s_classic_done, s_final_check,
]

run("pad_operator", STEPS)
