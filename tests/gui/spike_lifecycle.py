"""In-GUI test of the shell spike: host lifecycle + legacy pane conceal/reveal/restore.

Run inside FreeCAD (dev/launch.sh --test spike_lifecycle). Environment:
  OPERATOR_PANE_LOG_DIR     where results/screenshots go (launcher sets dev/logs)
  OPERATOR_PANE_TEST_PHASE  main (default) | quit-in-lab | after-quit
  OPERATOR_PANE_TEST_QUIT   1 = close FreeCAD when done
Results: <log dir>/spike_lifecycle_<phase>.json, screenshots in <log dir>/shots.
"""

import json
import os
import sys

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import LOG_DIR, PHASE, check, close_documents_on_finish, results, run, shot, state  # noqa: E402

from operator_pane import commands, runtime  # noqa: E402
from operator_pane.legacy_panes import DOCK_PARAM_PATH, class_name  # noqa: E402

LAB = "OperatorPaneLabWorkbench"
BASE = "PartWorkbench"
DOC = "SpikeTest"
close_documents_on_finish(DOC)


def mw():
    return Gui.getMainWindow()


def dock(name):
    return runtime.legacy().dock(name)


def fingerprint():
    main = mw()
    fp = {}
    for d in main.findChildren(QtWidgets.QDockWidget):
        if d.objectName() == "OperatorPaneHost":
            continue
        fp["dock:" + d.objectName()] = {
            "hidden": d.isHidden(),
            "visible": d.isVisible(),
            "floating": d.isFloating(),
            "area": str(main.dockWidgetArea(d)),
            "parent": class_name(d.parentWidget()),
            "geometry": list(d.geometry().getRect()) if d.isVisible() else None,
            "tabbed": sorted(x.objectName() for x in main.tabifiedDockWidgets(d)),
        }
    lp = runtime.legacy()
    pw, sp = lp.property_widget(), lp.model_splitter()
    fp["property_view"] = {"hidden": pw.isHidden(), "visible": pw.isVisible()} if pw else None
    fp["model_splitter_sizes"] = sp.sizes() if sp else None
    group = FreeCAD.ParamGet(DOCK_PARAM_PATH)
    fp["params"] = {k: group.GetBool(k) for k in sorted(group.GetBools())}
    fp["central_geometry"] = list(main.centralWidget().geometry().getRect())
    return fp


def diff(a, b, ignore_geometry=False):
    out = []
    for key in sorted(set(a) | set(b)):
        va, vb = a.get(key), b.get(key)
        if ignore_geometry:
            if key == "central_geometry" or key == "model_splitter_sizes":
                continue
            if isinstance(va, dict) and isinstance(vb, dict):
                va = {k: v for k, v in va.items() if k != "geometry"}
                vb = {k: v for k, v in vb.items() if k != "geometry"}
        if va != vb:
            out.append({"key": key, "before": va, "after": vb})
    return out


def tasks_hidden():
    return dock("Tasks").isHidden()


def property_hidden():
    return runtime.legacy().property_widget().isHidden()


def state_file_exists():
    return os.path.exists(runtime.legacy()._state_path)


# ---------------------------------------------------------------------- steps: main phase
def s_facts():
    import PySide6
    lp = runtime.legacy()
    results["facts"] = {
        "freecad": ".".join(FreeCAD.Version()[:3]),
        "build": FreeCAD.Version()[3] if len(FreeCAD.Version()) > 3 else None,
        "python": sys.version.split()[0],
        "pyside": PySide6.__version__,
        "qt": QtCore.qVersion(),
        "platform": sys.platform,
        "user_app_data": FreeCAD.getUserAppDataDir(),
        "user_config": FreeCAD.ConfigGet("UserConfigPath"),
        "start_workbench": Gui.activeWorkbench().name(),
        "workbenches": sorted(Gui.listWorkbenches()),
        "module_dirs": sorted(getattr(FreeCAD, "__ModDirs__", [])),
        "docks": [
            {"name": d.objectName(), "widget": class_name(d.widget()),
             "parent": class_name(d.parentWidget()), "area": str(mw().dockWidgetArea(d))}
            for d in mw().findChildren(QtWidgets.QDockWidget)
        ],
        "capabilities": lp.capabilities(),
    }


def s_prepare_baseline():
    import PartGui  # noqa: F401  registers Part commands (Part_Primitives)
    Gui.activateWorkbench(BASE)
    FreeCAD.newDocument(DOC)


def s_warmup_away():
    # A plain FreeCAD round trip first, so preferences FreeCAD rewrites on every workbench
    # switch are already settled; the baseline is then "what FreeCAD alone would do".
    Gui.activateWorkbench("PartDesignWorkbench")


def s_warmup_back():
    Gui.activateWorkbench(BASE)


def s_baseline():
    state["F0"] = fingerprint()
    results["fingerprints"]["F0_baseline"] = state["F0"]
    shot("01_baseline")


def s_enter_lab():
    Gui.activateWorkbench(LAB)


def s_check_lab():
    lp = runtime.legacy()
    results["fingerprints"]["F1_lab"] = fingerprint()
    results["facts"]["capabilities_in_lab"] = lp.capabilities()
    check("lab: experimental layout active", lp.active)
    check("lab: Tasks concealed", tasks_hidden())
    check("lab: Property view concealed", property_hidden())
    check("lab: host hidden while idle", runtime.host().dock.isHidden())
    check("lab: Model tree still shown", not dock("Model").isHidden())
    check("lab: snapshot written for crash recovery", state_file_exists())
    shot("02_lab_idle")


def s_host_open():
    check("host: open standard", commands.open_empty_host("standard"))


def s_host_open_check():
    h = runtime.host()
    check("host: visible", h.dock.isVisible())
    check("host: docked right", not h.dock.isFloating()
          and mw().dockWidgetArea(h.dock) == QtCore.Qt.RightDockWidgetArea,
          str(mw().dockWidgetArea(h.dock)))
    check("host: width near profile (340)", abs(h.dock.width() - 340) <= 40, h.dock.width())
    check("host: refuses a second operation", not commands.open_empty_host("wide"))
    check("host: Tasks still concealed", tasks_hidden())
    shot("03_host_docked")


def s_host_cancel():
    runtime.host()._buttons.button(QtWidgets.QDialogButtonBox.Cancel).click()


def s_host_cancel_check():
    h = runtime.host()
    check("host: Cancel hides it", h.dock.isHidden() and not h.is_open)
    check("host: body released", h.body is None)


def s_host_wide():
    check("host: open wide floating", commands.open_empty_host("wide"))


def s_host_wide_check():
    h = runtime.host()
    size = h.dock.size()
    check("host: floating", h.dock.isFloating())
    check("host: wide size (720x420)", abs(size.width() - 720) <= 40 and abs(size.height() - 420) <= 60,
          [size.width(), size.height()])
    shot("04_host_floating")
    h._buttons.button(QtWidgets.QDialogButtonBox.Ok).click()


def s_host_wide_closed():
    check("host: OK hides it", runtime.host().dock.isHidden())


def s_legacy_open():
    Gui.Control.showDialog(commands.LegacyTestPanel())


def s_legacy_open_check():
    check("legacy: dialog active", bool(Gui.Control.activeDialog()))
    check("legacy: Tasks revealed for unmigrated dialog", dock("Tasks").isVisible())
    check("legacy: host refuses while legacy dialog owns the operation",
          not commands.open_empty_host("standard"))
    shot("05_legacy_dialog")


def s_legacy_close():
    Gui.Control.closeDialog()


def s_legacy_close_check():
    check("legacy: dialog closed", not Gui.Control.activeDialog())
    check("legacy: Tasks concealed again", tasks_hidden())


def s_real_command():
    Gui.runCommand("Part_Primitives")


def s_real_command_check():
    check("Part_Primitives: dialog active", bool(Gui.Control.activeDialog()))
    check("Part_Primitives: Tasks revealed", dock("Tasks").isVisible())
    shot("06_part_primitives")
    Gui.Control.closeDialog()


def s_real_command_closed():
    check("Part_Primitives: Tasks concealed after close", tasks_hidden())


def s_props_reveal():
    check("properties: hidden unless asked for", not runtime.show_properties())
    Gui.runCommand("OperatorPane_ShowProperties", 1)


def s_props_reveal_check():
    lp = runtime.legacy()
    check("properties: revealed on request", not property_hidden())
    check("properties: splitter sizes as before",
          lp.model_splitter().sizes() == state["F0"]["model_splitter_sizes"],
          [lp.model_splitter().sizes(), state["F0"]["model_splitter_sizes"]])
    Gui.activateWorkbench(BASE)


def s_props_away():
    Gui.activateWorkbench(LAB)


def s_props_remembered_check():
    check("properties: still shown after leaving the workbench and coming back",
          runtime.legacy().active and not property_hidden())
    Gui.runCommand("OperatorPane_ShowProperties", 0)


def s_props_conceal_check():
    check("properties: concealed again", property_hidden())
    Gui.activateWorkbench(BASE)


def s_props_away_again():
    Gui.activateWorkbench(LAB)


def s_props_still_concealed_check():
    check("properties: still hidden after leaving the workbench and coming back",
          runtime.legacy().active and property_hidden())


def s_classic():
    runtime.set_panel_mode(runtime.MODE_CLASSIC)


def s_classic_check():
    check("classic mode: experimental layout off", not runtime.legacy().active)
    check("classic mode: Tasks back as before",
          dock("Tasks").isHidden() == state["F0"]["dock:Tasks"]["hidden"])
    check("classic mode: Property view back", not property_hidden())
    runtime.set_panel_mode(runtime.MODE_NEW)


def s_new_again_check():
    check("new mode again: layout re-entered", runtime.legacy().active and tasks_hidden())


def s_leave_lab():
    Gui.activateWorkbench(BASE)


def s_leave_lab_check():
    f2 = fingerprint()
    results["fingerprints"]["F2_restored"] = f2
    d = diff(state["F0"], f2)
    check("restore: layout identical to baseline", not d, d)
    check("restore: experimental layout off", not runtime.legacy().active)
    check("restore: snapshot file removed", not state_file_exists())
    shot("07_restored")


def s_crash_enter():
    Gui.activateWorkbench(LAB)


def s_crash_simulate():
    lp = runtime.legacy()
    lp._simulate_crash()
    check("crash: snapshot left on disk", state_file_exists())
    check("crash: recover_stale applies it", lp.recover_stale())


def s_crash_leave():
    Gui.activateWorkbench(BASE)


def s_crash_check():
    f3 = fingerprint()
    results["fingerprints"]["F3_after_recovery"] = f3
    d = diff(state["F0"], f3)
    check("crash: layout identical to baseline after recovery", not d, d)
    check("crash: snapshot file removed", not state_file_exists())


MAIN_STEPS = [
    s_facts, s_prepare_baseline, s_warmup_away, s_warmup_back, s_baseline, s_enter_lab, s_check_lab,
    s_host_open, s_host_open_check, s_host_cancel, s_host_cancel_check,
    s_host_wide, s_host_wide_check, s_host_wide_closed,
    s_legacy_open, s_legacy_open_check, s_legacy_close, s_legacy_close_check,
    s_real_command, s_real_command_check, s_real_command_closed,
    s_props_reveal, s_props_reveal_check, s_props_away, s_props_remembered_check,
    s_props_conceal_check, s_props_away_again, s_props_still_concealed_check,
    s_classic, s_classic_check, s_new_again_check,
    s_leave_lab, s_leave_lab_check,
    s_crash_enter, s_crash_simulate, s_crash_leave, s_crash_check,
]


# ---------------------------------------------------------------------- quit-in-lab / after-quit
def baseline_file():
    return os.path.join(LOG_DIR, "quit_baseline.json")


def s_quit_prepare():
    Gui.activateWorkbench(BASE)


def s_quit_baseline():
    with open(baseline_file(), "w") as handle:
        json.dump(fingerprint(), handle)
    Gui.activateWorkbench(LAB)


def s_quit_in_lab_check():
    check("quit-in-lab: experimental layout active before quit", runtime.legacy().active)
    # Next session starts directly in the Lab: exercises activation during startup.
    FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General").SetString("AutoloadModule", LAB)


def s_after_quit_startup():
    check("after-quit: started in Lab with layout entered",
          Gui.activeWorkbench().name() == LAB and runtime.legacy().active,
          Gui.activeWorkbench().name())
    check("after-quit: Tasks concealed at startup", tasks_hidden())
    check("after-quit: Property view concealed at startup", property_hidden())
    shot("08_startup_in_lab")
    Gui.activateWorkbench(BASE)


def s_after_quit_check():
    with open(baseline_file()) as handle:
        before = json.load(handle)
    after = json.loads(json.dumps(fingerprint()))
    d = diff(before, after, ignore_geometry=True)
    check("after-quit: layout in new session identical to pre-quit baseline", not d, d)
    check("after-quit: no stale snapshot", not state_file_exists())


PHASES = {
    "main": MAIN_STEPS,
    "quit-in-lab": [s_facts, s_quit_prepare, s_quit_baseline, s_quit_in_lab_check],
    "after-quit": [s_after_quit_startup, s_after_quit_check],
}


# ---------------------------------------------------------------------- run
def trace(step_name):
    tasks, model = dock("Tasks"), dock("Model")
    return [step_name, Gui.activeWorkbench().name(),
            "tasks:" + ("hidden" if tasks.isHidden() else "shown"),
            "model_w:%d" % model.width(),
            "central:%s" % list(mw().centralWidget().geometry().getRect())]


run("spike_lifecycle", PHASES[PHASE], trace=trace, force_quit=(PHASE == "quit-in-lab"))
