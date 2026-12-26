"""Minimal in-GUI test harness: timed steps, checks, screenshots, JSON results.

Environment (set by dev/launch.sh):
  OPERATOR_PANE_LOG_DIR     results go to <dir>/<test>_<phase>.json, screenshots to <dir>/shots
  OPERATOR_PANE_TEST_PHASE  phase name (default "main")
  OPERATOR_PANE_TEST_QUIT   1 = close FreeCAD when done
"""

import json
import os
import traceback

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

LOG_DIR = os.environ.get("OPERATOR_PANE_LOG_DIR") or os.path.join(
    FreeCAD.getUserAppDataDir(), "OperatorPane", "logs")
PHASE = os.environ.get("OPERATOR_PANE_TEST_PHASE", "main")
QUIT = os.environ.get("OPERATOR_PANE_TEST_QUIT") == "1"
STEP_DELAY_MS = 500

# FreeCAD 1.1.2 can deadlock in its notification area when an error pop-up appears while
# Qt logs a warning (seen when errors are printed as the main window closes). Tests log
# errors on purpose, so the pop-ups are off while a test runs (docs/environment.md).
_NOTIFICATIONS = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/NotificationArea")
_POPUPS_KEY = "NonIntrusiveNotificationsEnabled"
_popups_before = _NOTIFICATIONS.GetBool(_POPUPS_KEY, True)
_NOTIFICATIONS.SetBool(_POPUPS_KEY, False)

results = {"phase": PHASE, "checks": [], "facts": {}, "fingerprints": {}, "trace": []}
state = {}
_test = {"name": "test", "docs": []}


def check(name, ok, detail=None):
    results["checks"].append({"name": name, "ok": bool(ok), "detail": detail})


def shot(name, widget=None):
    folder = os.path.join(LOG_DIR, "shots")
    os.makedirs(folder, exist_ok=True)
    target = widget if widget is not None else Gui.getMainWindow()
    target.grab().save(os.path.join(folder, "%s_%s_%s.png" % (_test["name"], PHASE, name)))


def close_documents_on_finish(*names):
    _test["docs"].extend(names)


def finish(force_quit=False):
    checks = results["checks"]
    failed = [c for c in checks if not c["ok"]]
    results["summary"] = "%s/%s: %d/%d passed" % (_test["name"], PHASE,
                                                  len(checks) - len(failed), len(checks))
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, "%s_%s.json" % (_test["name"], PHASE))
    with open(path, "w") as handle:
        json.dump(results, handle, indent=1, default=str)
    FreeCAD.Console.PrintMessage("[test] %s\n" % results["summary"])
    for c in failed:
        FreeCAD.Console.PrintMessage("[test] FAIL %s: %s\n" % (c["name"], c["detail"]))
    _NOTIFICATIONS.SetBool(_POPUPS_KEY, _popups_before)
    if QUIT or force_quit:
        for name in _test["docs"]:
            try:
                if FreeCAD.listDocuments().get(name):
                    FreeCAD.closeDocument(name)
            except Exception as exc:
                FreeCAD.Console.PrintMessage("[test] cannot close %s: %s\n" % (name, exc))
        QtCore.QTimer.singleShot(300, Gui.getMainWindow().close)


def _dismiss_modal():
    """A modal dialog would block the steps for ever: record it as a failure and close it."""
    modal = QtWidgets.QApplication.activeModalWidget()
    if modal is None:
        return
    text = modal.text() if isinstance(modal, QtWidgets.QMessageBox) else modal.windowTitle()
    check("unexpected modal dialog", False, text)
    modal.reject() if isinstance(modal, QtWidgets.QDialog) else modal.close()


def _computing():
    from operator_pane import runtime

    session = runtime.active_session()
    return session is not None and session._computing


def _ignore_real_mouse():
    """The user keeps working while tests run: their pointer passing over the 3D view would
    change its highlighting (and clear a hint a test is about to read). The tests' own
    clicks are sent to the widgets directly."""
    window = Gui.getMainWindow().windowHandle()
    if window is not None:
        window.setFlag(QtCore.Qt.WindowTransparentForInput, True)
    results["facts"]["real_mouse_ignored"] = bool(
        window is not None and window.flags() & QtCore.Qt.WindowTransparentForInput)


def run(test_name, steps, trace=None, force_quit=False):
    """Run `steps` (callables) STEP_DELAY_MS apart, starting 2 s after the event loop."""
    _test["name"] = test_name
    if QUIT or force_quit:  # an unattended run
        _ignore_real_mouse()
    iterator = iter(steps)
    watchdog = QtCore.QTimer(QtWidgets.QApplication.instance())
    watchdog.timeout.connect(_dismiss_modal)
    watchdog.start(200)

    def next_step():
        if _computing():  # FreeCAD runs timers inside a slow recompute: the result is not in yet
            QtCore.QTimer.singleShot(50, next_step)
            return
        step = next(iterator, None)
        if step is None:
            finish(force_quit)
            return
        try:
            step()
        except Exception:
            check("exception in " + step.__name__, False, traceback.format_exc())
        if trace is not None:
            QtCore.QTimer.singleShot(STEP_DELAY_MS - 50,
                                     lambda name=step.__name__: results["trace"].append(trace(name)))
        QtCore.QTimer.singleShot(STEP_DELAY_MS, next_step)

    QtCore.QTimer.singleShot(2000, next_step)
