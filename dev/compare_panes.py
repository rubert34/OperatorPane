"""Legacy vs Operator Pane screenshots: the same model, window size and states. Pad in the
whole window and close up; Pocket, Revolution and Fillet close up.

Run:  dev/launch.sh --no-gsd --test dev/compare_panes.py --quit                  (dark theme)
      dev/launch.sh --no-gsd --theme light --test dev/compare_panes.py --quit    (light theme)
Writes side-by-side images to docs/screenshots/, replacing the previous ones of that theme
(the light theme's names end in "_light"). macOS only:
the FreeCAD window is captured with `screencapture`, because Qt's own grab leaves the 3D
view empty; a floating pane is painted in from its own rendering (see capture()).
"""

import ctypes
import ctypes.util
import os
import subprocess
import sys
import tempfile

import FreeCAD
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT, "tests", "gui"))
from harness import check, close_documents_on_finish, run  # noqa: E402

from operator_pane import runtime  # noqa: E402

OUT = os.path.join(PROJECT, "docs", "screenshots")
THEME = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/MainWindow").GetString("Theme")
SUFFIX = "_light" if "Light" in THEME else ""
TMP = tempfile.mkdtemp(prefix="operator-pane-compare-")
DOC = "Bracket"
LAB = "OperatorPaneLabWorkbench"
CLASSIC = "PartDesignWorkbench"
WINDOW = (1280, 800)
LEGACY_TITLE = "FreeCAD 26.3: its own task panel"
PANE_TITLE = "Operator Pane"
V = FreeCAD.Vector
close_documents_on_finish(DOC)


def main_window():
    return Gui.getMainWindow()


def obj(name):
    return FreeCAD.getDocument(DOC).getObject(name)


def tasks():
    return runtime.legacy().tasks_dock()


def windows():
    """(CGWindowID, x, y, width, height) of this process's normal windows on screen, the
    largest (the main window) first."""
    cg = ctypes.CDLL(ctypes.util.find_library("CoreGraphics"))
    cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
    ref = ctypes.c_void_p
    cg.CGWindowListCopyWindowInfo.restype = ref
    cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    cg.CGRectMakeWithDictionaryRepresentation.argtypes = [ref, ref]
    cf.CFArrayGetCount.restype = ctypes.c_long
    cf.CFArrayGetCount.argtypes = [ref]
    cf.CFArrayGetValueAtIndex.restype = ref
    cf.CFArrayGetValueAtIndex.argtypes = [ref, ctypes.c_long]
    cf.CFStringCreateWithCString.restype = ref
    cf.CFStringCreateWithCString.argtypes = [ref, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFDictionaryGetValue.restype = ref
    cf.CFDictionaryGetValue.argtypes = [ref, ref]
    cf.CFNumberGetValue.argtypes = [ref, ctypes.c_long, ref]

    class Rect(ctypes.Structure):
        _fields_ = [(name, ctypes.c_double) for name in "xywh"]

    def value(entry, key):
        return cf.CFDictionaryGetValue(entry, cf.CFStringCreateWithCString(None, key.encode(), 0x08000100))

    def number(entry, key):
        out = ctypes.c_int64(0)
        cf.CFNumberGetValue(value(entry, key), 4, ctypes.byref(out))
        return out.value

    found = []
    listing = cg.CGWindowListCopyWindowInfo(1, 0)  # the windows on screen, front to back
    for index in range(cf.CFArrayGetCount(listing)):
        entry = cf.CFArrayGetValueAtIndex(listing, index)
        if number(entry, "kCGWindowOwnerPID") != os.getpid() or number(entry, "kCGWindowLayer") != 0:
            continue
        rect = Rect()
        cg.CGRectMakeWithDictionaryRepresentation(value(entry, "kCGWindowBounds"), ctypes.byref(rect))
        if rect.w > 50 and rect.h > 50:
            found.append((number(entry, "kCGWindowNumber"), rect.x, rect.y, rect.w, rect.h))
    return sorted(found, key=lambda w: w[3] * w[4], reverse=True)


def capture(name):
    """The main window as on screen. A floating pane is a separate tool window, which macOS
    hides while FreeCAD is not the active application (the captures run in the
    background), so it is painted in from its own rendering, at its place, under a plain
    title bar."""
    QtWidgets.QApplication.processEvents()
    wid, x0, y0, width0, _height0 = windows()[0]
    path = os.path.join(TMP, name + ".png")
    done = subprocess.run(["screencapture", "-x", "-o", "-l", str(wid), path], capture_output=True, text=True)
    check("captured " + name, done.returncode == 0, done.stderr)
    host = runtime.host()
    if not (host.is_open and host.dock.isFloating()):
        return
    image = QtGui.QImage(path)
    scale = image.width() / width0
    pane = host.dock.grab().toImage()
    frame, inner = host.dock.frameGeometry(), host.dock.geometry()
    bar = max(inner.y() - frame.y(), 22)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    left, top = (inner.x() - x0) * scale, (inner.y() - bar - y0) * scale
    title = QtCore.QRectF(left, top, inner.width() * scale, bar * scale)
    painter.fillRect(title, QtGui.QColor("#3a3a3a"))
    font = painter.font()
    font.setPixelSize(int(13 * scale))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QtGui.QColor("#e0e0e0"))
    painter.drawText(title, QtCore.Qt.AlignCenter, host.title)
    painter.drawImage(QtCore.QRectF(left, top + bar * scale, inner.width() * scale, inner.height() * scale), pane)
    painter.setPen(QtGui.QPen(QtGui.QColor("#000000"), 2))
    painter.drawRect(QtCore.QRectF(left, top, inner.width() * scale, (inner.height() + bar) * scale))
    painter.end()
    image.save(path)


def capture_panel(name, widget):
    widget.grab().save(os.path.join(TMP, name + ".png"))


def compose(name, legacy, pane, width):
    """Legacy on the left, pane on the right, each under its title. Both are shrunk by the
    same factor (the wider one to `width`), so the picture shows their real proportions."""
    gap, bar = 24, 56
    images = [QtGui.QImage(os.path.join(TMP, part + ".png")) for part in (legacy, pane)]
    factor = min(1.0, width / max(image.width() for image in images))
    images = [image.scaledToWidth(round(image.width() * factor), QtCore.Qt.SmoothTransformation)
              for image in images]
    canvas = QtGui.QImage(images[0].width() + images[1].width() + 3 * gap,
                          max(image.height() for image in images) + bar + gap,
                          QtGui.QImage.Format_RGB32)
    canvas.fill(QtGui.QColor("#f2f2f2"))
    painter = QtGui.QPainter(canvas)
    font = painter.font()
    font.setPixelSize(26)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QtGui.QColor("#202020"))
    x = gap
    for image, title in zip(images, (LEGACY_TITLE, PANE_TITLE)):
        painter.drawText(QtCore.QRect(x, 0, image.width(), bar), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, title)
        painter.drawImage(x, bar, image)
        x += image.width() + gap
    painter.end()
    canvas.save(os.path.join(OUT, name + SUFFIX + ".png"))


def rectangle(sketch, x, y, width, height):
    points = [V(x, y, 0), V(x + width, y, 0), V(x + width, y + height, 0), V(x, y + height, 0)]
    for index in range(4):
        sketch.addGeometry(Part.LineSegment(points[index], points[(index + 1) % 4]), False)


def fit():
    Gui.getDocument(DOC).ActiveView.viewIsometric()
    Gui.SendMsgToActiveView("ViewFit")


def cancel_classic():
    tasks().findChild(QtWidgets.QDialogButtonBox).button(QtWidgets.QDialogButtonBox.Cancel).click()


def cancel_pane():
    runtime.host()._buttons.button(QtWidgets.QDialogButtonBox.Cancel).click()


# ---------------------------------------------------------------------- model
def s_build():
    import PartDesignGui  # noqa: F401
    main_window().showNormal()
    main_window().resize(*WINDOW)
    Gui.activateWorkbench(CLASSIC)
    doc = FreeCAD.newDocument(DOC)
    body = doc.addObject("PartDesign::Body", "Body")
    plane = next(o for o in body.Origin.OriginFeatures if o.Role == "XY_Plane")
    sketch = body.newObject("Sketcher::SketchObject", "Sketch")
    sketch.Label = "PlateSketch"
    sketch.AttachmentSupport = (plane, [""])
    sketch.MapMode = "FlatFace"
    rectangle(sketch, 0, 0, 60, 40)
    plate = body.newObject("PartDesign::Pad", "Pad")
    plate.Label = "Plate"
    plate.Profile = (sketch, [""])
    plate.ReferenceAxis = (sketch, ["N_Axis"])
    plate.Length = 8
    doc.recompute()
    sketch.Visibility = False
    top = next("Face%d" % (i + 1) for i, face in enumerate(plate.Shape.Faces)
               if abs(face.CenterOfMass.z - 8) < 1e-6)
    wall = body.newObject("Sketcher::SketchObject", "Sketch001")
    wall.Label = "WallSketch"
    wall.AttachmentSupport = (plate, [top])
    wall.MapMode = "FlatFace"
    rectangle(wall, 0, 0, 10, 40)
    doc.recompute()
    Gui.getDocument(DOC).ActiveView.setActiveObject("pdbody", body)
    runtime.set_panel_mode(runtime.MODE_NEW)
    fit()


# ---------------------------------------------------------------------- legacy
def s_legacy_edit():
    fit()
    Gui.Selection.clearSelection()
    obj("Pad").ViewObject.doubleClicked()


def s_legacy_edit_capture():
    capture("edit_legacy")
    capture_panel("edit_legacy_panel", tasks())
    cancel_classic()


def s_legacy_new():
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj("Sketch001"))
    Gui.runCommand("PartDesign_Pad")


def s_legacy_new_capture():
    capture("new_legacy")
    mode = tasks().findChild(QtWidgets.QComboBox, "changeMode")
    mode.setCurrentIndex(3)  # Up to face
    mode.activated.emit(3)


def s_legacy_face_capture():
    capture("face_legacy")
    capture_panel("face_legacy_panel", tasks())
    cancel_classic()


# ---------------------------------------------------------------------- Operator Pane
def s_lab():
    Gui.activateWorkbench(LAB)


def s_pane_edit():
    fit()
    Gui.Selection.clearSelection()
    runtime.edit_object(obj("Pad"))


def s_pane_edit_fit():
    fit()


def s_pane_edit_capture():
    capture("edit_pane")
    capture_panel("edit_pane_panel", runtime.host().dock)
    cancel_pane()


def s_pane_new():
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj("Sketch001"))
    Gui.runCommand("OperatorPane_PartDesign_Pad")


def s_pane_new_capture():
    capture("new_pane")
    runtime.active_session().adapter.sides[0].type.choose("UpToFace")


def s_pane_face_capture():
    capture("face_pane")
    capture_panel("face_pane_panel", runtime.host().dock)
    cancel_pane()


def s_compose():
    os.makedirs(OUT, exist_ok=True)
    for name in os.listdir(OUT):
        light = name.endswith("_light.png")
        if name.endswith(".png") and light == bool(SUFFIX):
            os.remove(os.path.join(OUT, name))
    compose("pad_1_edit", "edit_legacy", "edit_pane", 1400)
    compose("pad_2_new", "new_legacy", "new_pane", 1400)
    compose("pad_3_up_to_face", "face_legacy", "face_pane", 1400)
    compose("pad_4_panels_edit", "edit_legacy_panel", "edit_pane_panel", 760)
    compose("pad_5_panels_up_to_face", "face_legacy_panel", "face_pane_panel", 760)


# ---------------------------------------------------------------------- Pocket, Revolution, Fillet
def s_more_model():
    doc = FreeCAD.getDocument(DOC)
    body = doc.getObject("Body")
    plate = obj("Pad")
    top = next("Face%d" % (i + 1) for i, face in enumerate(plate.Shape.Faces)
               if abs(face.CenterOfMass.z - 8) < 1e-6)
    pocket = body.newObject("Sketcher::SketchObject", "PocketSketch")
    pocket.AttachmentSupport = (plate, [top])
    pocket.MapMode = "FlatFace"
    rectangle(pocket, 20, 10, 15, 10)
    plane = next(o for o in body.Origin.OriginFeatures if o.Role == "XZ_Plane")
    revolution = body.newObject("Sketcher::SketchObject", "RevSketch")
    revolution.AttachmentSupport = (plane, [""])
    revolution.MapMode = "FlatFace"
    rectangle(revolution, 70, 0, 5, 8)
    for sketch in (pocket, revolution, doc.getObject("Sketch001")):
        sketch.Visibility = False
    doc.recompute()
    Gui.activateWorkbench(CLASSIC)


def legacy_and_pane(word, command, *picks):
    """Steps: FreeCAD's own panel, then ours, for the same preselection."""
    def select():
        Gui.Selection.clearSelection()
        for name, sub in picks:
            Gui.Selection.addSelection(DOC, name, sub)

    def legacy():
        Gui.activateWorkbench(CLASSIC)
        runtime.set_panel_mode(runtime.MODE_CLASSIC)
        select()
        Gui.runCommand(command)

    def legacy_capture():
        capture_panel(word + "_legacy_panel", tasks())
        cancel_classic()

    def pane():
        Gui.activateWorkbench(LAB)
        runtime.set_panel_mode(runtime.MODE_NEW)
        select()
        Gui.runCommand("OperatorPane_" + command)

    def pane_capture():
        capture_panel(word + "_pane_panel", runtime.host().dock)
        cancel_pane()

    steps = [legacy, legacy_capture, pane, pane_capture]
    for step in steps:
        step.__name__ = "s_%s_%s" % (word, step.__name__)
    return steps


def s_compose_more():
    compose("pocket_panels", "pocket_legacy_panel", "pocket_pane_panel", 760)
    compose("revolution_panels", "revolution_legacy_panel", "revolution_pane_panel", 760)
    compose("fillet_panels", "fillet_legacy_panel", "fillet_pane_panel", 760)
    for name in os.listdir(TMP):
        os.remove(os.path.join(TMP, name))
    os.rmdir(TMP)


run("compare_panes", [
    s_build, s_legacy_edit, s_legacy_edit_capture, s_legacy_new, s_legacy_new_capture,
    s_legacy_face_capture,
    s_lab, s_pane_edit, s_pane_edit_fit, s_pane_edit_capture, s_pane_new, s_pane_new_capture,
    s_pane_face_capture, s_compose, s_more_model]
    + legacy_and_pane("pocket", "PartDesign_Pocket", ("PocketSketch", ""))
    + legacy_and_pane("revolution", "PartDesign_Revolution", ("RevSketch", ""))
    + legacy_and_pane("fillet", "PartDesign_Fillet", ("Pad", "Edge1"), ("Pad", "Edge3"))
    + [s_compose_more])
