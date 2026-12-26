# Operator Pane — compact operator dialogs for FreeCAD (prototype)

An experiment in streamlining how features are created and edited in
FreeCAD: one pane instead of two, and a smaller one. Each command gets a
compact, purpose-built **operator pane** in place of the Task panel +
Property editor pair. It takes about a third of the area of FreeCAD
26.3's own task panel for the same feature.

The Property editor is not removed, only hidden by default:

- **Operator pane alone** (default): everything a feature has is in its
  pane.
- **Operator pane + Property editor**: **Operator Pane → Show Property
  Editor** brings it back, and the choice is remembered.

The layout follows the dense dialogs of high-end CAD systems. Several
items share a line where that saves room, option buttons can be icons,
labels are muted so the values stand out, and rarely used options sit
behind a **More** button.

This is a prototype for discussion, not a finished workbench.

## Before / after

PartDesign Pad, editing an existing pad. FreeCAD 26.3's own task panel
on the left, the operator pane on the right:

![Pad: FreeCAD's task panel and the operator pane](docs/screenshots/pad_1_edit.png)

Close-ups of the panels, both at the same scale (Pad, Revolution, Pad
"up to face" in the Light theme):

![Pad panels](docs/screenshots/pad_4_panels_edit.png)
![Revolution panels](docs/screenshots/revolution_panels.png)
![Pad up to face, Light theme](docs/screenshots/pad_5_panels_up_to_face_light.png)

More pairs (Pocket, Fillet, dark and light) are in
[docs/screenshots](docs/screenshots).

Area of the collapsed pane against FreeCAD 26.3's own panel: Pad 33 %,
Pocket 31 %, Revolution 33 %, Fillet 19 %.

## What works

- **Operators:** PartDesign Pad, Pocket, Revolution and Fillet, with
  designed forms; Part Box with the default form (below).
- **Create and edit in the same pane:** a new feature opens in it, and
  so does a double-click on an existing feature in the model tree.
- **No Property editor needed:** every editable property of these
  features is in the pane, the uncommon ones under More (Refine the
  shape, Several profile faces, Suppressed, ...). Each operator's test checks
  that no property is left out.
- **Reference picking:** one reusable selector for profiles, faces,
  edges and axes. It takes picks from the 3D view or the tree, accepts
  only what the field needs, highlights its references and moves on to
  the next empty field.
- **Fields that follow the options:** "Up to face" shows a face field,
  "Two sides" a second length, and so on. Missing inputs are named in
  the pane; errors and the solid's volume appear in its footer.
- **Live result:** the feature recomputes as soon as its inputs are
  complete.
- **Undo:** OK makes exactly one undo step; Cancel restores the document
  exactly, including visibility.
- **Operation in progress:** while a pane is open, FreeCAD treats it as
  an open task dialog, so commands that would alter the document are
  disabled as usual.
- **Default form:** an operator without a designed form gets one line per
  property, with a widget chosen from the property type and FreeCAD's
  property description as tooltip.
- **Themes:** colours are taken from FreeCAD's theme (tested with FreeCAD
  Dark and Light).
- **Classic for all:** one setting gives back plain FreeCAD: its own
  commands, task panels and layout.

## Limits

- The pane is only used inside the **Operator Pane Lab** workbench; the
  PartDesign workbench itself is untouched.
- FreeCAD's transparent preview overlay and on-model drag arrow have no
  Python API, so the pane shows the recomputed solid instead.
- Editing is routed from a tree double-click only, not from the
  context menu.
- The pane does not put the feature in FreeCAD's edit mode, so Undo
  and Delete stay enabled while it is open.
- A value changed in the Property editor while a pane is open reaches the
  feature, but the pane keeps showing the old one until it is reopened.
- One operation at a time. FreeCAD 26.3 keeps one task panel per
  document; while a pane is open in one document, the panes' commands
  are disabled in the others.
- Tested on macOS with FreeCAD 26.3. Linux and Windows are untested with
  this version.

## Trying it

Requires FreeCAD 26.3 or newer.

1. Clone this repository into the `Mod` folder of FreeCAD's user data
   folder (type `App.getUserAppDataDir()` in the Python console to find
   it), or start FreeCAD with `-M <repo>/addon/OperatorPane`.
2. Restart FreeCAD and switch to the **Operator Pane Lab** workbench.
3. Use Pad, Pocket, Revolution or Fillet from its toolbar, or
   double-click a feature of those types in the tree.

**Operator Pane → Classic panels for all** turns the panes off.

## Developing

The in-GUI tests are in `tests/gui/` and run inside FreeCAD. On macOS:

```bash
dev/launch.sh --suite
```

The launcher runs FreeCAD with an isolated profile, so it never touches
your normal FreeCAD settings. It expects
`/Applications/FreeCAD 26.3.app`; set `FREECAD_APP` to use another one.
See the comments at the top of `dev/launch.sh` for the other options, and
[docs/environment.md](docs/environment.md) for the FreeCAD internals the
code depends on.

```
addon/OperatorPane/       the add-on
  operator_pane/          host, session, selection, widgets, routing
  operator_pane/operators the operators (Box, Pad, Pocket, Revolution, Fillet)
  resources/icons         workbench and option icons
dev/                      launcher and screenshot tool
docs/                     FreeCAD internals, screenshots
tests/gui/                in-GUI tests
```

FreeCAD-specific, version-sensitive code is kept in two modules:
`legacy_panes.py` (docks and task dialogs) and `tree_recall.py` (model
tree).

## Related

[GenSurf](https://github.com/rubert34/GenSurf), a generative surfacing
workbench for FreeCAD by the same author: 40 parametric operators for
curves and surfaces.

## Credits and licence

Operator Pane is developed by rubert34, with implementation by Claude
(Anthropic). The option icons are original work of this project.

Licence: LGPL-2.1-or-later (see LICENSE), the same as FreeCAD.
