# Dev environment and FreeCAD internals

Verified against the dev install on the Mac (2026-10-14). The lifecycle part was also verified on the Linux AppImage of the same release (2026-09-26).

## Versions

| | |
|---|---|
| FreeCAD | 1.1.2 (conda build 20260723), arm64 |
| Python / PySide / Qt | 3.11.14 / PySide6 6.8.3 / Qt 6.8.3 |
| OCCT | 7.8.1 |

## Running

- `dev/Launch FreeCAD dev.command` (or `dev/launch.sh`) opens the dev install with an isolated profile (`dev/profiles/stock`), the addon (`addon/OperatorPane`) and GenSurf (loaded with `-M` from `FreeCAD GSD/GenSurf` next to this project, or from `FREECAD_GSD`). `--skin` uses a copy of the personal config; `--reset` wipes the profile.
- `dev/Run spike tests.command` (or `dev/launch.sh --suite`) runs every in-GUI test in a fresh stock profile: lifecycle (three phases), Box, Pad.
  - Results go to `dev/logs/summary.txt`, the JSON results and screenshots to `dev/logs/`. Each run overwrites the last.
  - The exit status is 1 if a check failed, a run left no results, or FreeCAD had to be stopped.
  - A run that has not quit after 240 s is stopped (`OPERATOR_PANE_TEST_TIMEOUT` changes the limit).
- `dev/launch.sh --theme light` (or `dark`, `classic`) starts from a fresh profile seeded with FreeCAD's own theme pack (`share/Gui/PreferencePacks/<theme>/<theme>.cfg`, read from the bundle). FreeCAD has no Python call to switch theme while running.
- `dev/launch.sh --no-gsd [--theme light] --test dev/compare_panes.py --quit` regenerates the legacy-versus-pane screenshots in `docs/screenshots/`. macOS only:
  - It captures the real window with `screencapture`, because Qt's own grab leaves the 3D view empty.
  - The floating pane is a separate tool window, which macOS hides while FreeCAD is not the active application. It is therefore painted in from its own rendering.
- Isolation relies on `FREECAD_USER_HOME` / `FREECAD_USER_TEMP` (the folders must already exist). Temp files and the Python cache go to `$TMPDIR`. FreeCAD's Python ignores `PYTHONPYCACHEPREFIX`, so the addon's `Init.py` applies it; no `__pycache__` folders appear in the project.
- The dev install shares its bundle id (`org.freecad.FreeCAD`) and its default settings folders with the normal install. Opening it directly is therefore **not** isolated.
- Cloud sessions can run the tests headless with the Linux AppImage (`FreeCAD_1.1.2-Linux-x86_64-py311.AppImage`, extracted and run under Xvfb). Only the lifecycle and Box tests have been run that way so far.

## FreeCAD 1.1.2 facts the code depends on

Each group names the one module that holds that knowledge.

### Docks and layout (`legacy_panes.py`)

- Docks (QDockWidget objectName = inner widget objectName): `Tasks` (Gui::TaskView::TaskView, `Std_TaskView`), `Model` (Gui::DockWnd::ComboView, `Std_ComboView`), plus `Report view`, `Python console`, `Selection view`. The optional `Property view` / `Tree view` docks exist only when enabled in the preferences.
- `Model` = QSplitter(tree, Gui::PropertyView). Tasks is no longer a tab of the combo view.
- In the stock layout, **Tasks is an overlay panel** (parent `Gui::OverlaySplitter`, dock area = none) over the right of the 3D view. Hiding it with `QDockWidget.setVisible` works.
- `TaskView` emits `taskUpdate()` on show/remove (PySide can connect to it).
- On every workbench switch, `DockWindowManager::setup` writes each dock's visibility to `BaseApp/MainWindow/DockWindows/<Std_*>`. 100 ms after any bool change in that group, it re-applies those values to the docks. That is why concealment is enforced continuously rather than set once.
- Workbench switch order: the new workbench's C++ activate (dock setup) → old `Deactivated()` → new `Activated()`.
- `MainWindow.mainWindowClosed` fires before the window layout is saved. The layout is restored there.
- Hiding the PropertyView shaves ~4 px off the `Model` dock width, and the main window keeps that width. The captured width is re-applied.

### Task dialogs: "operation in progress" (`legacy_panes.py`)

- `Gui.Control.activeDialog()` returns a bool. `Gui.Control.showDialog(panel)` shows the Tasks dock at once, returns the dialog object, and raises `RuntimeError` if a dialog is already open.
- While any task dialog is open, FreeCAD disables the toolbar, menu and shortcut of every command that alters the document. Undo, Delete, Edit, the visibility toggle and Save stay enabled. `Gui.runCommand` from Python is not blocked.
- When FreeCAD destroys a Python task dialog, it sets the panel's `form` attribute to None. That is how the placeholder is known to be gone.
- A Python task dialog is not closed when its document closes, and Esc in the 3D view does not reject it.

### Model tree: double-click recall (`tree_recall.py`)

- The trees are QTreeWidgets of class `Gui::TreeWidget`; object items have type 1001.
- A double-click calls the C++ view provider's `doubleClicked()`, which opens FreeCAD's editor. There is no Python hook, so the event is filtered on the tree's viewport.
- An item cannot be mapped to its object directly. The item is made the tree's selection and FreeCAD's selection is read back.
- A double-click in the 3D view does not start editing.

### Transactions (`session.py`)

- Opening a transaction commits any pending one. Sessions use `FreeCAD.setActiveTransaction(name, True)` → id, and `closeActiveTransaction(abort, id)`, so they only ever close their own transaction.
- A document opens its transaction lazily, on the first change that counts as a modification. A `Visibility` change does not count, but is recorded once the transaction is open. An edit session therefore opens the transaction itself (it changes the object's description and puts it back).
- `doc.undo()` while a transaction is open commits that transaction and undoes it.

### Selection (`selection.py`)

- Python selection observers and gates receive resolved names (`Pad`, `Face6`), whether the pick comes from the 3D view, the tree or `Gui.Selection.addSelection`.
- A gate is also asked on hover. `Gui.Selection.setPreselection(obj, sub)` highlights an element in the view and the tree.
- Removing an observer from inside its own callback is avoided (FreeCAD would free the observer it is running).

### PartDesign and Pad (`operators/partdesign_common.py`, `operators/partdesign_pad.py`)

- Pad properties: `Profile` (LinkSub), `SideType` (One side / Two sides / Symmetric), `Type` and `Type2` (Length, UpToLast, UpToFirst, UpToFace, UpToShape), `Length(2)`, `Offset(2)`, `TaperAngle(2)`, `UpToFace(2)` (LinkSub), `UpToShape(2)` (LinkSubList), `Reversed`, `ReferenceAxis` (LinkSub; `(sketch, ['N_Axis'])` is the sketch normal), `UseCustomVector`, `Direction`, `AlongSketchNormal`. `Midplane` and the type `?TwoLengths` are leftovers of older versions.
- The kernel applies `Offset` to "up to shape" too, although FreeCAD's dialog hides it there. A positive offset stops the pad short of the face.
- `Body.newObject` makes the feature the Tip and hides the solid it builds on. One solid feature of a body is visible at a time: setting `Visibility` of one hides the others.
- FreeCAD's own command: transaction "Make Pad", `Profile = (sketch, [''])`, `ReferenceAxis = (sketch, ['N_Axis'])`, sketch hidden, look copied from the base, then `setEdit`. With nothing selected and exactly one unused sketch, it takes that sketch.
- FreeCAD's own editor hides the feature, shows the base with a transparent preview and an on-model drag arrow, and shows the previously visible feature again when it closes. The preview overlay and the arrow have no Python API.
- The view provider's `setEdit` switches to the PartDesign workbench (and back when editing ends), and asks in a modal box whether to close any other open task dialog. That is why the pane does not call `setEdit`.
- A link that leaves the body makes the recompute fail, so the pane only accepts references inside the body.
- A failed recompute leaves the feature with its last shape and prints `<Label>: <reason>` as an error.
- Pocket types: Length, ThroughAll, UpToFirst, UpToFace, UpToShape. Revolution types: Angle, UpToLast, UpToFirst (the kernel refuses it: "Revolve up to first is not yet supported"), UpToFace, TwoAngles. Revolution's UpToFace2, UpToShape and UpToShape2 are never read-only, and no type uses them.
- FreeCAD's Revolution command sets Reversed from `Revolution::suggestReversed()`, which Python cannot call. `partdesign_revolution.py` reproduces it from the hidden Base and Axis properties.
- Fillet: `Base` = (the solid before the fillet, [edges or faces]); `BaseFeature` is that solid.
- There is no command to suppress a feature (`Std_ToggleFreeze` freezes; it does not suppress). Material and appearance have commands: `Std_SetMaterial`, `Std_SetAppearance`.
- FreeCAD's own task boxes are recognised by class name: `TaskPadPocketParameters`, `TaskPocketParameters`, `TaskRevolutionParameters`, `TaskFilletParameters`.

### Widgets and themes (`widgets.py`, `host.py`)

- A floating QDockWidget cannot be resized below the minimum size its layouts last computed. After hiding content, the layouts are activated before resizing.
- QScrollArea keeps the size hint its widget had when it was set. The pane's size is therefore computed from the body's own size hint.
- The stock theme gives push buttons an 80 px minimum width. The footer overrides it, so that the buttons do not set the pane's width.

- `Gui.UiLoader().createWidget("Gui::QuantitySpinBox")`, bound with `Gui.ExpressionBinding(w).bind(obj, prop)`. Its `valueChanged` delivers a `Quantity`.
- FreeCAD's themes are a style sheet plus a token file (`Stylesheets/parameters/<theme>.yaml`). Their colours reach a widget's palette only once the widget is styled (`ensurePolished`). The application palette follows the operating system, so on a Mac in dark mode it is dark even with FreeCAD Light. Measured: FreeCAD Dark has background #191919, fields #191919 and white text; FreeCAD Light has #f0f0f0, #fafafa and black. The accent is the preference `Themes/ThemeAccentColor1`.
- PySide6's QtSvg is bundled. Option icons are SVGs recoloured from the theme at load time.

## Known FreeCAD 1.1.2 problem

The notification area (the error pop-ups at the bottom right) can deadlock the application: it holds a lock while creating a pop-up window, and if Qt logs a warning at that moment, the warning is sent back to the notification area. It was seen once, when a failing test printed about thirty errors as the main window closed. The test harness turns the pop-ups off while a test runs and puts the setting back afterwards.
