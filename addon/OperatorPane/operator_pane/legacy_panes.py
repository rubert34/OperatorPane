"""Legacy Pane Manager.

The only module that knows how FreeCAD's built-in Tasks and Property surfaces are built
(dock object names, widget class names, preference keys) and how Gui.Control arbitrates
task dialogs. Everything here is version-sensitive; verified against FreeCAD 26.3
(Qt/PySide 6.8.3). See docs/environment.md.

Contract while entered: the manager changes *visibility only* (never position, size or
tabification) of
  - the "Tasks" dock: concealed while no legacy task dialog is active, revealed while one is;
  - the PropertyView inside the "Model" combo view, and the standalone "Property view" dock
    (concealed unless explicitly revealed).
Concealment is enforced (signals + 250 ms poll), not set once, because FreeCAD re-shows docks.
exit() puts those back exactly, including the DockWindows preference keys that FreeCAD
rewrites on workbench switches. The snapshot is also written to disk so a crash can be
recovered on the next start (recover_stale()).

Operation in progress: while the Operator Pane is open, begin_operation() registers an empty
placeholder task dialog with Gui.Control. FreeCAD then behaves as for any task dialog: it
disables the commands that alter the document and refuses other task dialogs. The
placeholder is recognised as ours, so it never counts as a legacy dialog and Tasks stays
concealed.
"""

import json
import os

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

TASKS_DOCK = "Tasks"
MODEL_DOCK = "Model"
PROPERTY_DOCK = "Property view"
PROPERTY_VIEW_CLASS = "Gui::PropertyView"
OVERLAY_CLASS_PREFIX = "Gui::Overlay"
DOCK_PARAM_PATH = "User parameter:BaseApp/MainWindow/DockWindows"
DOCK_PARAM_KEYS = ("Std_TaskView", "Std_ComboView", "Std_PropertyView")
SNAPSHOT_FILE = "legacy_layout_snapshot.json"
SNAPSHOT_VERSION = 1


def class_name(obj):
    return obj.metaObject().className() if obj is not None else None


class _OperationPlaceholder:
    """Task panel shown to Gui.Control on behalf of the Operator Pane. It has no parameters;
    if FreeCAD rejects it (its Cancel button, or a view provider asking to close the open
    dialog), the operation in the pane is cancelled."""

    def __init__(self, title, on_cancel):
        self.form = QtWidgets.QLabel("%s is open in the Operator Pane." % title)
        self.form.setObjectName("OperatorPanePlaceholder")
        self.form.setWindowTitle(title)
        self.form.setWordWrap(True)
        self._on_cancel = on_cancel
        self.rejecting = False

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Cancel

    def accept(self):
        return False

    def reject(self):
        self.rejecting = True  # FreeCAD removes the dialog itself once this returns True
        try:
            self._on_cancel()
        finally:
            self.rejecting = False
        return True


class LegacyPaneManager(QtCore.QObject):
    def __init__(self, main_window, state_dir):
        super().__init__(main_window)
        self._mw = main_window
        self._state_path = os.path.join(state_dir, SNAPSHOT_FILE)
        self._snapshot = None
        self._dialog_was_active = False
        self._properties_revealed = False
        self._connected_task_view = None
        self._connected_tasks_dock = None
        self._signal_mode = None
        self._sync_pending = False
        self._placeholder = None
        self._tasks_shown_before_operation = None
        self._operation_doc = None     # name of the document our placeholder belongs to
        self.on_operation_lost = None  # callback: FreeCAD closed our placeholder itself
        self._poll = QtCore.QTimer(self)
        self._poll.setInterval(250)
        self._poll.timeout.connect(self._sync)

    # ------------------------------------------------------------------ discovery
    def dock(self, name):
        for dock in self._mw.findChildren(QtWidgets.QDockWidget):
            if dock.objectName() == name:
                return dock
        return None

    def tasks_dock(self):
        return self.dock(TASKS_DOCK)

    def property_dock(self):
        return self.dock(PROPERTY_DOCK)

    def property_widget(self):
        model = self.dock(MODEL_DOCK)
        if model is None:
            return None
        for widget in model.findChildren(QtWidgets.QWidget):
            if class_name(widget) == PROPERTY_VIEW_CLASS:
                return widget
        return None

    def model_splitter(self):
        widget = self.property_widget()
        parent = widget.parentWidget() if widget is not None else None
        return parent if isinstance(parent, QtWidgets.QSplitter) else None

    def is_overlay(self, dock):
        parent = dock.parentWidget() if dock is not None else None
        return parent is not None and (class_name(parent) or "").startswith(OVERLAY_CLASS_PREFIX)

    def capabilities(self):
        tasks = self.tasks_dock()
        return {
            "tasks_dock": tasks is not None,
            "tasks_overlay": self.is_overlay(tasks),
            "model_property_view": self.property_widget() is not None,
            "model_splitter": self.model_splitter() is not None,
            "property_dock": self.property_dock() is not None,
            "task_signal": self._signal_mode,
        }

    def legacy_dialog_active(self):
        """A task dialog other than our own placeholder is open in the active document."""
        ours = self.operation_active and self._operation_doc == self._active_doc()
        return bool(Gui.Control.activeDialog()) and not ours

    # ------------------------------------------------------------------ operation in progress
    @property
    def operation_active(self):
        # A task dialog belongs to a document: FreeCAD hides it while another document is
        # active. It sets a Python panel's `form` to None when it destroys the dialog.
        return self._placeholder is not None and self._placeholder.form is not None

    @staticmethod
    def _active_doc():
        return FreeCAD.ActiveDocument.Name if FreeCAD.ActiveDocument is not None else None

    def _dialog_args(self):
        """The document argument of Gui.Control's calls (none without a document)."""
        return (Gui.getDocument(self._operation_doc),) if self._operation_doc else ()

    def begin_operation(self, title, on_cancel, doc=None):
        """Make FreeCAD treat the Operator Pane as the task dialog of `doc` (else of the
        active document). Returns False if another task dialog already owns the operation."""
        self._operation_doc = doc.Name if doc is not None else self._active_doc()
        if Gui.Control.activeDialog(*self._dialog_args()):
            return False
        dock = self.tasks_dock()
        shown_before = dock is not None and not dock.isHidden()
        panel = _OperationPlaceholder(title, on_cancel)
        try:
            Gui.Control.showDialog(panel, *self._dialog_args())
        except RuntimeError:
            return False
        self._placeholder = panel
        self._tasks_shown_before_operation = shown_before
        # showDialog shows the Tasks dock; the placeholder has nothing to offer there.
        self._set_shown(dock, shown_before and not self.active)
        if not self._poll.isActive():
            self._poll.start()
        return True

    def end_operation(self):
        panel, self._placeholder = self._placeholder, None
        if panel is None:
            return
        if panel.form is not None and not panel.rejecting:
            Gui.Control.closeDialog(*self._dialog_args())
        if not self.active:
            self._poll.stop()
            self._set_shown(self.tasks_dock(), bool(self._tasks_shown_before_operation))

    def _check_operation(self):
        if self._placeholder is not None and not self.operation_active:
            # Our placeholder is gone but the pane is still open: FreeCAD closed it.
            self._placeholder = None
            if not self.active:
                self._poll.stop()
            if self.on_operation_lost is not None:
                self.on_operation_lost()

    # ------------------------------------------------------------------ lifecycle
    @property
    def active(self):
        return self._snapshot is not None

    @property
    def properties_revealed(self):
        return self._properties_revealed

    def enter(self):
        """Switch to the experimental layout. Idempotent."""
        if self.active:
            return
        self._snapshot = self.capture()
        self._write_state_file(self._snapshot)
        self._conceal_properties()
        self._pin_model_size(self._snapshot)
        self._dialog_was_active = self.legacy_dialog_active()
        if not self._dialog_was_active:
            self._set_shown(self.tasks_dock(), False)
        self._connect_task_signals()
        self._poll.start()
        QtCore.QTimer.singleShot(150, self._sync)  # after FreeCAD's post-switch re-show

    def exit(self):
        """Restore the legacy layout exactly as captured by enter(). Idempotent."""
        if not self.active:
            return
        if self._placeholder is None:
            self._poll.stop()
        self._disconnect_task_signals()
        snapshot, self._snapshot = self._snapshot, None
        self.apply(snapshot)
        self._remove_state_file()
        self._dialog_was_active = False
        self._properties_revealed = False

    def recover_stale(self):
        """Apply a snapshot left on disk by a session that never exited (crash)."""
        if self.active:
            return False
        snapshot = self._read_state_file()
        if not snapshot:
            return False
        self.apply(snapshot)
        self._remove_state_file()
        FreeCAD.Console.PrintWarning(
            "Operator Pane: restored the legacy panel layout left by an unfinished session.\n"
        )
        return True

    def set_properties_revealed(self, revealed):
        """Explicit expert access to the Property Editor while the experimental layout is on."""
        if not self.active:
            return
        self._properties_revealed = bool(revealed)
        if not revealed:
            self._conceal_properties()
            return
        widget = self.property_widget()
        if widget is not None:
            widget.show()
            self._restore_splitter(self._snapshot)
            self._pin_model_size(self._snapshot)
        dock_record = self._snapshot["docks"].get(PROPERTY_DOCK)
        if dock_record and dock_record["shown"]:
            self._set_shown(self.property_dock(), True)

    # ------------------------------------------------------------------ snapshot
    def capture(self):
        snapshot = {"version": SNAPSHOT_VERSION, "docks": {}, "params": {},
                    "property_view": None, "splitter": None, "model_size": None}
        for name in (TASKS_DOCK, PROPERTY_DOCK):
            dock = self.dock(name)
            if dock is not None:
                snapshot["docks"][name] = {"shown": not dock.isHidden()}
        group = FreeCAD.ParamGet(DOCK_PARAM_PATH)
        existing = set(group.GetBools())
        for key in DOCK_PARAM_KEYS:
            if key in existing:
                snapshot["params"][key] = group.GetBool(key)
        widget = self.property_widget()
        if widget is not None:
            snapshot["property_view"] = {"shown": not widget.isHidden()}
        model = self.dock(MODEL_DOCK)
        if model is not None and model.parentWidget() is self._mw and not model.isFloating():
            snapshot["model_size"] = [model.width(), model.height()]
        splitter = self.model_splitter()
        if splitter is not None:
            snapshot["splitter"] = bytes(splitter.saveState().toBase64()).decode("ascii")
        return snapshot

    def apply(self, snapshot):
        group = FreeCAD.ParamGet(DOCK_PARAM_PATH)
        existing = set(group.GetBools())
        for key in DOCK_PARAM_KEYS:
            wanted = snapshot["params"].get(key)
            if wanted is None:
                if key in existing:
                    group.RemBool(key)
            elif key not in existing or group.GetBool(key) != wanted:
                group.SetBool(key, wanted)
        for name, record in snapshot["docks"].items():
            self._set_shown(self.dock(name), record["shown"])
        if self.legacy_dialog_active():
            self._set_shown(self.tasks_dock(), True)  # never strand an open legacy dialog
        widget = self.property_widget()
        if widget is not None and snapshot.get("property_view"):
            widget.setVisible(snapshot["property_view"]["shown"])
        self._restore_splitter(snapshot)
        self._pin_model_size(snapshot)

    def _pin_model_size(self, snapshot):
        """Hiding the PropertyView makes Qt shave a few px off the Model dock, and the main
        window keeps that size afterwards. Re-assert the captured size (now and once the
        layout has settled)."""
        size = snapshot.get("model_size") if snapshot else None
        if not size:
            return

        def pin():
            model = self.dock(MODEL_DOCK)
            if model is None or model.isHidden() or model.isFloating():
                return
            area = self._mw.dockWidgetArea(model)
            if area in (QtCore.Qt.LeftDockWidgetArea, QtCore.Qt.RightDockWidgetArea):
                if model.width() != size[0]:
                    self._mw.resizeDocks([model], [size[0]], QtCore.Qt.Horizontal)
            elif area in (QtCore.Qt.TopDockWidgetArea, QtCore.Qt.BottomDockWidgetArea):
                if model.height() != size[1]:
                    self._mw.resizeDocks([model], [size[1]], QtCore.Qt.Vertical)

        pin()
        QtCore.QTimer.singleShot(0, pin)

    def _restore_splitter(self, snapshot):
        splitter = self.model_splitter()
        if splitter is not None and snapshot.get("splitter"):
            splitter.restoreState(QtCore.QByteArray.fromBase64(snapshot["splitter"].encode("ascii")))

    # ------------------------------------------------------------------ concealment
    @staticmethod
    def _set_shown(dock, shown):
        # Plain setVisible: the dock's toggleViewAction would also rewrite user preferences.
        if dock is not None and dock.isHidden() == bool(shown):
            dock.setVisible(bool(shown))

    def _conceal_properties(self):
        widget = self.property_widget()
        if widget is not None:
            widget.hide()
        self._set_shown(self.property_dock(), False)

    # ------------------------------------------------------------------ legacy dialogs
    def _connect_task_signals(self):
        dock = self.tasks_dock()
        task_view = dock.widget() if dock is not None else None
        self._signal_mode = "poll"
        if task_view is not None:
            try:
                task_view.taskUpdate.connect(self._schedule_sync)
                self._connected_task_view = task_view
                self._signal_mode = "taskUpdate+poll"
            except (AttributeError, RuntimeError, TypeError):
                self._connected_task_view = None
        if dock is not None:
            dock.visibilityChanged.connect(self._schedule_sync)
            self._connected_tasks_dock = dock

    def _disconnect_task_signals(self):
        for obj, signal_name in ((self._connected_task_view, "taskUpdate"),
                                 (self._connected_tasks_dock, "visibilityChanged")):
            if obj is None:
                continue
            try:
                getattr(obj, signal_name).disconnect(self._schedule_sync)
            except (AttributeError, RuntimeError, TypeError):
                pass
        self._connected_task_view = None
        self._connected_tasks_dock = None

    def _schedule_sync(self, *_args):
        if not self._sync_pending:
            self._sync_pending = True
            QtCore.QTimer.singleShot(0, self._sync)

    def _sync(self):
        """Enforce the experimental layout. FreeCAD itself re-shows docks (e.g. the
        DockWindowManager re-applies DockWindows preferences 100 ms after a workbench
        switch), so concealment is re-asserted here rather than set once."""
        self._sync_pending = False
        self._check_operation()
        if not self.active:
            return
        dock = self.tasks_dock()
        if dock is not None:
            if self.legacy_dialog_active():
                self._set_shown(dock, True)
                if not self._dialog_was_active:
                    dock.raise_()
                self._dialog_was_active = True
            else:
                self._dialog_was_active = False
                self._set_shown(dock, False)
        if not self._properties_revealed:
            self._conceal_properties()

    # ------------------------------------------------------------------ crash recovery file
    def _write_state_file(self, snapshot):
        try:
            os.makedirs(os.path.dirname(self._state_path), exist_ok=True)
            with open(self._state_path, "w", encoding="utf-8") as handle:
                json.dump(snapshot, handle)
        except OSError as exc:
            FreeCAD.Console.PrintWarning("Operator Pane: cannot write layout snapshot: %s\n" % exc)

    def _read_state_file(self):
        try:
            with open(self._state_path, encoding="utf-8") as handle:
                snapshot = json.load(handle)
        except (OSError, ValueError):
            return None
        return snapshot if snapshot.get("version") == SNAPSHOT_VERSION else None

    def _remove_state_file(self):
        try:
            os.remove(self._state_path)
        except OSError:
            pass

    def _simulate_crash(self):
        """Test hook: forget the in-memory session but leave the snapshot file behind."""
        if self._placeholder is None:
            self._poll.stop()
        self._disconnect_task_signals()
        self._snapshot = None
        self._dialog_was_active = False
        self._properties_revealed = False
