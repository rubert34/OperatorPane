"""In-GUI test of the Part Box operator (Prototype 1): create / preview / validate / OK /
Cancel / edit / classic fallback / operation in progress / object and document deletion.

Run inside FreeCAD via dev/launch.sh --suite (or --test box_operator).
"""

import os
import sys

import FreeCAD
import FreeCADGui as Gui
from PySide import QtWidgets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import check, close_documents_on_finish, run, shot, state  # noqa: E402

from operator_pane import commands, runtime  # noqa: E402

LAB = "OperatorPaneLabWorkbench"
DOC = "BoxTest"
Q = FreeCAD.Units.Quantity
close_documents_on_finish(DOC)


def doc():
    return FreeCAD.getDocument(DOC)


def boxes():
    return sorted(o.Name for o in doc().Objects if o.TypeId == "Part::Box")


def host():
    return runtime.host()


def session():
    return runtime.active_session()


def button(which):
    box = host()._buttons
    return box.button(QtWidgets.QDialogButtonBox.Ok if which == "ok"
                      else QtWidgets.QDialogButtonBox.Cancel)


def type_value(prop, text):
    """Simulate the user entering a value in a field."""
    session().adapter.fields[prop].widget.setProperty("value", Q(text))


# ---------------------------------------------------------------------- create + OK
def s_prepare():
    import PartGui  # noqa: F401
    FreeCAD.newDocument(DOC)
    Gui.activateWorkbench(LAB)
    runtime.set_panel_mode(runtime.MODE_NEW)


def s_create():
    state["undo0"] = doc().UndoCount
    Gui.runCommand("OperatorPane_Part_Box")


def s_create_check():
    check("create: session active", session() is not None and session().mode == "create")
    check("create: host visible", host().dock.isVisible())
    check("create: box exists for live preview", boxes() == ["Box"], boxes())
    check("create: Tasks stays concealed", runtime.legacy().tasks_dock().isHidden())
    check("create: volume shown", host().status_text() not in ("", "Volume —"), host().status_text())
    fields = session().adapter.fields
    check("default layout: one line per declared field, with FreeCAD's description as tooltip",
          list(fields) == ["Length", "Width", "Height"]
          and all(f.widget.toolTip() for f in fields.values())
          and len({f.widget.mapTo(host().dock, f.widget.rect().topLeft()).y() for f in fields.values()}) == 3,
          {name: f.widget.toolTip() for name, f in fields.items()})
    check("create: compact pane, floating and sized to its content",
          host().dock.isFloating() and not host()._scroll.verticalScrollBar().isVisible()
          and host().dock.width() <= 300, [host().dock.width(), host().dock.height()])
    type_value("Length", "25 mm")


def s_preview_check():
    box = doc().getObject("Box")
    check("preview: property written", abs(box.Length.Value - 25) < 1e-9, str(box.Length))
    check("preview: geometry recomputed", abs(box.Shape.Volume - 2500) < 1e-6, box.Shape.Volume)
    shown = host().status_text()
    check("preview: volume output updated (user unit schema)",
          abs(Q(shown.replace("Volume ", "")).getValueAs("mm^3").Value - 2500) < 1, shown)
    shot("01_box_create", host().dock)
    button("ok").click()


def s_ok_check():
    check("OK: host hidden, session over", host().dock.isHidden() and session() is None)
    check("OK: box kept", boxes() == ["Box"], boxes())
    check("OK: one undo step", doc().UndoCount == state["undo0"] + 1, doc().UndoNames[:3])
    check("OK: undo step named 'Create Box'", doc().UndoNames[:1] == ["Create Box"], doc().UndoNames[:3])


# ---------------------------------------------------------------------- create + Cancel
def s_cancel_create():
    state["undo1"] = doc().UndoCount
    Gui.runCommand("OperatorPane_Part_Box")


def s_cancel_create_click():
    check("cancel: second box previewed", boxes() == ["Box", "Box001"], boxes())
    button("cancel").click()


def s_cancel_check():
    check("cancel: preview box removed", boxes() == ["Box"], boxes())
    check("cancel: no undo step added", doc().UndoCount == state["undo1"], doc().UndoNames[:3])
    check("cancel: host hidden", host().dock.isHidden() and session() is None)


# ---------------------------------------------------------------------- validation
def s_validation():
    Gui.runCommand("OperatorPane_Part_Box")


def s_validation_zero():
    type_value("Height", "0 mm")


def s_validation_zero_check():
    message = session().adapter.dimension_group.message
    check("validation: OK disabled for zero height", not button("ok").isEnabled())
    check("validation: inline message shown", message.isVisible() and "Height" in message.text(),
          message.text())
    shot("02_box_invalid", host().dock)
    type_value("Height", "5 mm")


def s_validation_fixed_check():
    check("validation: OK re-enabled", button("ok").isEnabled())
    check("validation: message hidden", not session().adapter.dimension_group.message.isVisible())
    button("cancel").click()


# ---------------------------------------------------------------------- edit
def s_edit_cancel():
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc().getObject("Box"))
    state["undo2"] = doc().UndoCount
    Gui.runCommand("OperatorPane_EditSelected")


def s_edit_cancel_change():
    check("edit: session in edit mode", session() is not None and session().mode == "edit")
    check("edit: fields show stored values",
          abs(session().adapter.fields["Length"].value().Value - 25) < 1e-9)
    type_value("Width", "40 mm")


def s_edit_cancel_click():
    check("edit: preview applied", abs(doc().getObject("Box").Shape.Volume - 25 * 40 * 10) < 1e-6,
          doc().getObject("Box").Shape.Volume)
    button("cancel").click()


def s_edit_cancel_check():
    box = doc().getObject("Box")
    check("edit cancel: width restored", abs(box.Width.Value - 10) < 1e-9, str(box.Width))
    check("edit cancel: geometry restored", abs(box.Shape.Volume - 2500) < 1e-6, box.Shape.Volume)
    check("edit cancel: no undo step", doc().UndoCount == state["undo2"], doc().UndoNames[:3])


def s_edit_ok():
    Gui.runCommand("OperatorPane_EditSelected")


def s_edit_ok_change():
    type_value("Width", "40 mm")


def s_edit_ok_click():
    button("ok").click()


def s_edit_ok_check():
    box = doc().getObject("Box")
    check("edit OK: width kept", abs(box.Width.Value - 40) < 1e-9, str(box.Width))
    check("edit OK: undo step 'Edit Box'", doc().UndoNames[:1] == ["Edit Box"], doc().UndoNames[:3])
    doc().undo()
    doc().recompute()


def s_undo_check():
    check("undo: reverts the edit", abs(doc().getObject("Box").Width.Value - 10) < 1e-9)


# ---------------------------------------------------------------------- classic fallback
def s_classic():
    runtime.set_panel_mode(runtime.MODE_CLASSIC)
    Gui.runCommand("OperatorPane_Part_Box")


def s_classic_check():
    check("classic: no Operator Pane", host().dock.isHidden() and session() is None)
    check("classic: FreeCAD's own Part_Box ran", len(boxes()) == 2, boxes())
    runtime.set_panel_mode(runtime.MODE_NEW)


# ---------------------------------------------------------------------- operation in progress
def s_in_progress():
    state["boxes_before"] = boxes()
    Gui.runCommand("OperatorPane_Part_Box")


def s_in_progress_check():
    check("in progress: FreeCAD sees the pane as its active task dialog",
          bool(Gui.Control.activeDialog()) and runtime.legacy().operation_active
          and not runtime.legacy().legacy_dialog_active())
    try:
        Gui.Control.showDialog(commands.LegacyTestPanel())
        refused = False
    except RuntimeError:
        refused = True
    check("in progress: a legacy dialog cannot take over", refused and session() is not None)
    check("in progress: Tasks stays concealed", runtime.legacy().tasks_dock().isHidden())
    Gui.Control.closeDialog()  # as when FreeCAD itself closes the active task dialog


def s_claim_lost_check():
    check("claim lost: operator cancelled when FreeCAD closes its placeholder",
          session() is None and host().dock.isHidden())
    check("claim lost: its preview box removed", boxes() == state["boxes_before"], boxes())


# ---------------------------------------------------------------------- object / document deleted
def s_delete_object():
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc().getObject("Box"))
    Gui.runCommand("OperatorPane_EditSelected")


def s_delete_object_do():
    doc().removeObject("Box")


def s_delete_object_check():
    check("object deleted: session closed", session() is None and host().dock.isHidden())
    check("object deleted: deletion kept", "Box" not in boxes(), boxes())


def s_close_doc():
    Gui.runCommand("OperatorPane_Part_Box")


def s_close_doc_do():
    FreeCAD.closeDocument(DOC)


def s_close_doc_check():
    check("document closed: session closed", session() is None and host().dock.isHidden())


STEPS = [
    s_prepare, s_create, s_create_check, s_preview_check, s_ok_check,
    s_cancel_create, s_cancel_create_click, s_cancel_check,
    s_validation, s_validation_zero, s_validation_zero_check, s_validation_fixed_check,
    s_edit_cancel, s_edit_cancel_change, s_edit_cancel_click, s_edit_cancel_check,
    s_edit_ok, s_edit_ok_change, s_edit_ok_click, s_edit_ok_check, s_undo_check,
    s_classic, s_classic_check,
    s_in_progress, s_in_progress_check, s_claim_lost_check,
    s_delete_object, s_delete_object_do, s_delete_object_check,
    s_close_doc, s_close_doc_do, s_close_doc_check,
]

run("box_operator", STEPS)
