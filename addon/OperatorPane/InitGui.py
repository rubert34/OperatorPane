# Operator Pane addon - GUI init.
# Registers the "Operator Pane Lab" development workbench. While it is active (and the
# panel mode is "new where available") the legacy Tasks/Property surfaces are concealed
# and restored exactly on leaving it. See operator_pane/runtime.py.

import FreeCADGui


class OperatorPaneLabWorkbench(FreeCADGui.Workbench):
    MenuText = "Operator Pane Lab"
    ToolTip = "Development bench for the Operator Pane framework"

    def __init__(self):
        import os
        import operator_pane

        self.__class__.Icon = os.path.join(
            os.path.dirname(os.path.dirname(operator_pane.__file__)),
            "resources", "icons", "OperatorPaneLab.svg",
        )

    def Initialize(self):
        from operator_pane import commands

        commands.register_all()
        self.appendToolbar("Operator Pane", commands.TOOLBAR)
        self.appendMenu("Operator Pane", commands.MENU)

    def Activated(self):
        from operator_pane import runtime

        runtime.workbench_activated()

    def Deactivated(self):
        from operator_pane import runtime

        runtime.workbench_deactivated()

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(OperatorPaneLabWorkbench())


def _operator_pane_startup():
    from operator_pane import runtime

    runtime.install()


from PySide import QtCore  # noqa: E402

QtCore.QTimer.singleShot(0, _operator_pane_startup)
