"""Process-wide wiring: one host, one legacy pane manager, the panel-mode preference.

Panel mode (user preference, BaseApp/Preferences/Mod/OperatorPane/PanelMode):
  "classic"             - every command uses the legacy Task panel; layout untouched.
  "new-where-available" - operators that have a new panel use the Operator Pane; the
                          legacy Tasks/Property surfaces are concealed (Tasks reappears
                          for any unmigrated task dialog).
During the spike the experimental layout, and with it the routing of commands and of
double-click recall to the Operator Pane, is scoped to the Operator Pane Lab workbench.
"""

import os

import FreeCAD
import FreeCADGui as Gui

PARAM_PATH = "User parameter:BaseApp/Preferences/Mod/OperatorPane"
MODE_CLASSIC = "classic"
MODE_NEW = "new-where-available"

_host = None
_legacy = None
_recall = None
_session = None
_scope_active = False  # an experimental-layout scope (the Lab workbench) is active


def params():
    return FreeCAD.ParamGet(PARAM_PATH)


def panel_mode():
    mode = params().GetString("PanelMode", MODE_NEW)
    return mode if mode in (MODE_CLASSIC, MODE_NEW) else MODE_NEW


def set_panel_mode(mode):
    if mode not in (MODE_CLASSIC, MODE_NEW):
        raise ValueError(mode)
    params().SetString("PanelMode", mode)
    if _scope_active:
        _apply_layout()


def show_properties():
    """The user wants the Property editor beside the panes (off by default)."""
    return params().GetBool("ShowPropertyEditor", False)


def set_show_properties(shown):
    params().SetBool("ShowPropertyEditor", bool(shown))
    legacy().set_properties_revealed(shown)


def state_dir():
    return os.path.join(FreeCAD.getUserAppDataDir(), "OperatorPane")


def install():
    """Create the singletons once the main window exists. Idempotent."""
    global _host, _legacy, _recall
    if _legacy is not None:
        return
    from .host import OperatorPaneHost
    from .legacy_panes import LegacyPaneManager
    from .tree_recall import TreeRecall

    main_window = Gui.getMainWindow()
    _legacy = LegacyPaneManager(main_window, state_dir())
    _legacy.recover_stale()
    # FreeCAD closed our "operation in progress" placeholder itself: the pane no longer
    # owns the operation, so the operator is cancelled.
    _legacy.on_operation_lost = _cancel_host
    _host = OperatorPaneHost(main_window, _legacy)
    _recall = TreeRecall(main_window, _recall_mode, recall_object)
    # Emitted before FreeCAD saves the window layout: restore first so nothing leaks.
    main_window.mainWindowClosed.connect(_on_main_window_closed)


def host():
    install()
    return _host


def legacy():
    install()
    return _legacy


def workbench_activated():
    global _scope_active
    install()
    _scope_active = True
    _recall.attach()  # trees created since the last time (e.g. the standalone Tree view)
    _apply_layout()


def workbench_deactivated():
    global _scope_active
    _scope_active = False
    _cancel_host()
    legacy().exit()


def _apply_layout():
    if panel_mode() == MODE_NEW:
        legacy().enter()
        legacy().set_properties_revealed(show_properties())
    else:
        _cancel_host()
        legacy().exit()


def _cancel_host():
    if _host is not None and _host.is_open:
        handler = _host._handler
        handler.reject()
        _host.close()  # in case the handler did not close it


# ---------------------------------------------------------------------- operator routing
def routing_active():
    """Migrated commands and double-click recall go to the Operator Pane."""
    return _scope_active and panel_mode() == MODE_NEW


def _registry():
    from .registry import REGISTRY
    from . import operators  # noqa: F401  registers adapters

    return REGISTRY


def load_gui_modules():
    _registry().load_gui_modules()


def active_session():
    return _session


def _session_finished(session):
    global _session
    if _session is session:
        _session = None


def _start(adapter_cls, doc, obj=None):
    global _session
    from .session import OperatorSession

    if _session is not None or not host().available:
        return None
    session = OperatorSession(adapter_cls(), doc, obj)
    _session = session
    if not session.start(host()):
        _session = None
        return None
    return session


def command_active(command):
    """Enabled state of a migrated command."""
    doc = FreeCAD.ActiveDocument
    if doc is None or _session is not None or not host().available:
        return False
    adapter_cls = _registry().for_command(command)
    if adapter_cls is None or panel_mode() != MODE_NEW:
        return True
    return bool(adapter_cls.available(doc))


def run_command(command):
    """Entry point of a migrated command: new pane when available, else FreeCAD's own."""
    adapter_cls = _registry().for_command(command)
    doc = FreeCAD.ActiveDocument
    if adapter_cls is not None and panel_mode() == MODE_NEW and doc is not None:
        return _start(adapter_cls, doc)
    Gui.runCommand(command)
    return None


def edit_object(obj):
    """Recall an existing feature: same operator pane as creation, else FreeCAD's editor
    (exactly what a double-click in the tree does)."""
    adapter_cls = _registry().for_object(obj)
    if adapter_cls is not None and panel_mode() == MODE_NEW:
        return _start(adapter_cls, obj.Document, obj)
    obj.ViewObject.doubleClicked()
    return None


def _recall_mode():
    from .tree_recall import TreeRecall

    if _host is not None and _host.is_open:
        return TreeRecall.SWALLOW  # one operation at a time: finish or cancel it first
    return TreeRecall.ROUTE if routing_active() else TreeRecall.PASS


def recall_object(obj):
    """A feature was double-clicked in the tree. True: its Operator Pane opened, FreeCAD
    must not also open its editor. False: FreeCAD's own behaviour."""
    if not routing_active():
        return False
    adapter_cls = _registry().for_object(obj)
    if adapter_cls is None:
        return False
    return _start(adapter_cls, obj.Document, obj) is not None


def _on_main_window_closed():
    _cancel_host()
    if _legacy is not None:
        _legacy.exit()
