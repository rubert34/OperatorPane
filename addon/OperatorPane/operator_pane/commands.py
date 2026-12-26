"""Commands of the Operator Pane Lab workbench (spike tooling)."""

import os

import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import runtime
from .host import PresentationProfile

ICON = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                    "resources", "icons", "OperatorPaneLab.svg")

EMPTY_PROFILES = {
    "standard": PresentationProfile(),
    "wide": PresentationProfile(width=720, height=420, floating=True),
}


class EmptySession:
    """Placeholder session for the empty host: OK and Cancel both just close."""

    def accept(self):
        runtime.host().close()

    def reject(self):
        runtime.host().close()

    def preview(self):
        pass


def open_empty_host(profile="standard"):
    body = QtWidgets.QLabel("Empty operator (host spike).\nOK or Cancel closes the pane.")
    body.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
    body.setContentsMargins(8, 8, 8, 8)
    return runtime.host().open("Empty operator", body, EmptySession(),
                               EMPTY_PROFILES[profile], key="empty-" + profile)


class LegacyTestPanel:
    """A plain Gui.Control task dialog, standing in for any unmigrated command."""

    def __init__(self):
        self.form = QtWidgets.QLabel("Legacy task dialog\n(simulated unmigrated command)")
        self.form.setWindowTitle("Legacy test dialog")

    def accept(self):
        Gui.Control.closeDialog()
        return True

    def reject(self):
        Gui.Control.closeDialog()
        return True


class _OpenEmptyHost:
    def GetResources(self):
        return {"Pixmap": ICON, "MenuText": "Open empty Operator Pane",
                "ToolTip": "Show the Operator Pane host with an empty operator"}

    def Activated(self):
        open_empty_host()

    def IsActive(self):
        return not runtime.host().is_open and not Gui.Control.activeDialog()


class _OpenLegacyDialog:
    def GetResources(self):
        return {"MenuText": "Open legacy test dialog",
                "ToolTip": "Open a classic task dialog, as an unmigrated command would"}

    def Activated(self):
        Gui.Control.showDialog(LegacyTestPanel())

    def IsActive(self):
        return not runtime.host().is_open and not Gui.Control.activeDialog()


class _Migrated:
    """A migrated FreeCAD command: its operator opens in the Operator Pane, or FreeCAD's
    own command runs when the panel mode is classic."""

    def __init__(self, command, text, tooltip):
        self._command = command
        original = Gui.Command.get(command)
        pixmap = original.getInfo().get("pixmap", "") if original is not None else ""
        self._resources = {"Pixmap": pixmap, "MenuText": text, "ToolTip": tooltip
                           + " (Operator Pane, or classic when panel mode is classic)"}

    def GetResources(self):
        return self._resources

    def Activated(self):
        runtime.run_command(self._command)

    def IsActive(self):
        return runtime.command_active(self._command)


class _EditSelected:
    def GetResources(self):
        return {"Pixmap": "edit-edit", "MenuText": "Edit selected feature",
                "ToolTip": "Reopen the selected feature in its Operator Pane"}

    def Activated(self):
        runtime.edit_object(Gui.Selection.getSelection()[0])

    def IsActive(self):
        return (len(Gui.Selection.getSelection()) == 1 and runtime.active_session() is None
                and not Gui.Control.activeDialog())


class _ShowProperties:
    def GetResources(self):
        return {"MenuText": "Show Property Editor",
                "ToolTip": "Keep the Property Editor beside the Operator Panes. They hold every "
                           "property themselves, so it is hidden by default",
                "Checkable": runtime.show_properties()}

    def Activated(self, checked):
        runtime.set_show_properties(bool(checked))

    def IsActive(self):
        return runtime.legacy().active


class _ClassicPanels:
    def GetResources(self):
        return {"MenuText": "Classic panels for all",
                "ToolTip": "Use the classic Task panel for every command",
                "Checkable": runtime.panel_mode() == runtime.MODE_CLASSIC}

    def Activated(self, checked):
        runtime.set_panel_mode(runtime.MODE_CLASSIC if checked else runtime.MODE_NEW)

    def IsActive(self):
        return True


_COMMANDS = {
    "OperatorPane_Part_Box": lambda: _Migrated("Part_Box", "Box", "Create a box"),
    "OperatorPane_PartDesign_Pad": lambda: _Migrated(
        "PartDesign_Pad", "Pad", "Pad a sketch or a face of the active body"),
    "OperatorPane_PartDesign_Pocket": lambda: _Migrated(
        "PartDesign_Pocket", "Pocket", "Cut a sketch or a face into the active body"),
    "OperatorPane_PartDesign_Revolution": lambda: _Migrated(
        "PartDesign_Revolution", "Revolution", "Revolve a sketch or a face around an axis"),
    "OperatorPane_PartDesign_Fillet": lambda: _Migrated(
        "PartDesign_Fillet", "Fillet", "Round edges of the active body"),
    "OperatorPane_EditSelected": _EditSelected,
    "OperatorPane_OpenEmptyHost": _OpenEmptyHost,
    "OperatorPane_OpenLegacyDialog": _OpenLegacyDialog,
    "OperatorPane_ShowProperties": _ShowProperties,
    "OperatorPane_ClassicPanels": _ClassicPanels,
}
TOOLBAR = ["OperatorPane_Part_Box", "OperatorPane_PartDesign_Pad", "OperatorPane_PartDesign_Pocket",
           "OperatorPane_PartDesign_Revolution", "OperatorPane_PartDesign_Fillet", "OperatorPane_EditSelected",
           "Separator", "OperatorPane_OpenEmptyHost", "OperatorPane_OpenLegacyDialog"]
MENU = list(_COMMANDS)

_registered = False


def register_all():
    global _registered
    if _registered:
        return
    runtime.load_gui_modules()  # the original commands and their icons
    for name, factory in _COMMANDS.items():
        Gui.addCommand(name, factory())
    _registered = True
