"""PartDesign Pad and Pocket (handoff Prototype 2): a profile extruded to limits on one
or two sides, along a direction. The same form creates a feature and recalls it; Pad and
Pocket differ only in their limit types and words.

Layout, in lines of as many items as suit them:
  Profile [selection .................................... x]
  Sides  [one] [two] [symmetric]  (icons)    [ ] Reversed
  -- Limit ----------------------------------------------------
  Type [Dimension v]   Length [25 mm]       (or Offset, for the "up to" types)
  Taper [0 deg]                             (or Up to [face / faces ...... x])
  -- Second limit --  the same, for two sides
  -- Direction --     behind More: Along [normal] [edge] [vector] (icons),
                      then the edge or X Y Z, and "length along the normal"
  -- Start --         behind More: From [Profile v]  Offset [0 mm], or a face
  -- Options --       behind More: what FreeCAD leaves to the Property editor; for a pocket,
                      whether it removes the material or keeps only the shared part
The part behind More opens by itself when the feature uses it, or when an input is missing
there.

Form topology (what is shown depends on the choices, as in FreeCAD's own dialogs):
  Sides      One side | Two sides (second limit group) | Symmetric (Reversed disabled)
  Limit type Dimension (length, taper) | the "up to" types (offset; FreeCAD's Pad dialog
             hides the offset for "up to shape" although the kernel applies it)
             | Up to face (face) | Up to shape (faces) | Through all (Pocket: nothing)
  Direction  Profile normal | An edge or line (reference) | Custom vector (X Y Z)
Values that a choice hides are kept in the feature, so switching back restores them.
"""

from ..selection import ReferenceFilter
from ..widgets import (CheckField, ChoiceButtons, ChoiceField, QuantityField, ReferenceSelector,
                       VectorField, OperatorForm)
from . import partdesign_common as pd

SKETCH_NORMAL = "N_Axis"
SIDE_TYPES = (("One side", "One side"), ("Two sides", "Two sides, two lengths"),
              ("Symmetric", "Symmetric to the profile"))
SIDE_ICONS = {"One side": "options/side-one", "Two sides": "options/side-two",
              "Symmetric": "options/side-symmetric"}
DIRECTIONS = (("normal", "Normal to the profile"), ("reference", "Along an edge or line"),
              ("custom", "Along a custom vector"))
DIRECTION_ICONS = {"normal": "options/direction-normal", "reference": "options/direction-edge",
                   "custom": "options/direction-vector"}
MAX_TAPER = 89.99


class _Side:
    """Widgets of one limit ("" = first side, "2" = second side)."""

    def __init__(self, suffix):
        self.suffix = suffix
        self.type_prop = "Type" + suffix
        self.length_prop = "Length" + suffix


class ExtrudeAdapter(pd.SketchBasedAdapter):
    LIMIT_TYPES = ()           # (value, label) of the limit types offered
    OFFSET_TYPES = ()          # limit types that take an offset
    INDIRECT = {"UseCustomVector": "Direction: along a custom vector"}
    HANDLED_ELSEWHERE = {"Midplane": "kept for old files; Sides: symmetric replaces it"}

    # ------------------------------------------------------------------ references
    def shape_filter(self):
        return ReferenceFilter("faces, or a solid in the tree",
                               [(pd.SOLID_TYPE, "Face"), (pd.SOLID_TYPE, "")], self.usable)

    # ------------------------------------------------------------------ form
    def build(self, session):
        feature, broker, change = self.feature, session.selection, session.set_property
        self.session = session
        form = self.form = OperatorForm()

        group = self.profile_group = form.add_group()
        self.add_profile_line(group)
        self.side_type = self.bind(ChoiceButtons("SideType", SIDE_TYPES, feature.SideType,
                                                 self._choice_changed, icons=SIDE_ICONS))
        self.reversed = self.bind(CheckField(feature, "Reversed", "Reversed", change))
        group.add_line(("Sides", self.side_type.widget), self.reversed.widget)

        self.sides = [self._build_side(form, _Side(suffix)) for suffix in ("", "2")]

        group = self.direction_group = form.add_group("Direction")
        self.direction_mode = self._direction_mode()
        self.direction = ChoiceButtons("DirectionMode", DIRECTIONS, self.direction_mode,
                                       self._direction_changed, icons=DIRECTION_ICONS)
        group.add_line(("Along", self.direction.widget))
        self.axis_slot = broker.add_slot("ReferenceAxis", self.axis_filter())
        if self.direction_mode == "reference":
            self.axis_slot.set_link(feature.ReferenceAxis)
        self.axis_slot.on_pick = self._axis_picked
        self.axis = ReferenceSelector(self.axis_slot)
        group.add_line(("Edge", self.axis))
        self.vector = self.bind(VectorField(feature, "Direction", change))
        group.add_line(("Vector", self.vector.widget))
        self.along_normal = self.bind(CheckField(feature, "AlongSketchNormal",
                                                 "Length along the profile normal", change))
        group.add_line(self.along_normal.widget)
        self.more_groups.append(group)
        group.hide()  # behind More
        self.add_start(form)
        self.add_options(form)

        broker.ownerChanged.connect(self.selection_owner_changed)
        self._update_form()
        return form

    def _build_side(self, form, side):
        feature, broker, change = self.feature, self.session.selection, self.session.set_property
        sfx = side.suffix
        side.group = form.add_group("Limit")
        side.type = self.bind(ChoiceField(side.type_prop, self.LIMIT_TYPES,
                                          getattr(feature, side.type_prop), self._choice_changed))
        side.length = self.bind(QuantityField(feature, side.length_prop, change))
        side.offset = self.bind(QuantityField(feature, "Offset" + sfx, change))
        side.group.add_line(("Type", side.type.widget), ("Length", side.length.widget),
                            ("Offset", side.offset.widget))
        side.taper = self.bind(QuantityField(feature, "TaperAngle" + sfx, change, -MAX_TAPER, MAX_TAPER))
        side.group.add_line(("Taper", side.taper.widget))
        side.face_slot = broker.add_slot("UpToFace" + sfx, self.face_filter())
        side.face_slot.set_link(getattr(feature, "UpToFace" + sfx))
        side.face_slot.on_pick = self._limit_picked
        side.face = ReferenceSelector(side.face_slot)
        side.group.add_line(("Up to", side.face))
        side.shape_slot = broker.add_slot("UpToShape" + sfx, self.shape_filter(), multiple=True)
        side.shape_slot.set_link(getattr(feature, "UpToShape" + sfx))
        side.shape_slot.on_pick = self._limit_picked
        side.shape = ReferenceSelector(side.shape_slot)
        side.group.add_line(("Up to", side.shape))
        return side

    def _direction_mode(self):
        """Which of the DIRECTIONS the feature uses."""
        axis = self.feature.ReferenceAxis
        if self.feature.UseCustomVector:
            return "custom"
        return "normal" if axis is None or list(axis[1]) == [SKETCH_NORMAL] else "reference"

    def needs_more(self):
        return super().needs_more() or self.direction_mode != "normal"

    # ------------------------------------------------------------------ changes from outside
    def tracked(self, session):
        # FreeCAD computes the direction itself unless it is a custom vector.
        computed = {"Direction"} if self.direction_mode != "custom" else set()
        return super().tracked(session) - computed

    def reloaded(self, names):
        super().reloaded(names)
        if names & {"UseCustomVector", "ReferenceAxis"}:
            self.direction_mode = self._direction_mode()
            self.direction.set_value(self.direction_mode)
            self.axis_slot.set_link(self.feature.ReferenceAxis if self.direction_mode == "reference"
                                    else None)
            self.vector.set_value(self.feature.Direction)
        self._update_form()

    # ------------------------------------------------------------------ form topology
    def _update_form(self):
        feature = self.feature
        two_sides = feature.SideType == "Two sides"
        for side in self.sides:
            shown = two_sides or not side.suffix
            limit = getattr(feature, side.type_prop)
            side.group.setVisible(shown)
            side.group.set_caption(("Second limit" if side.suffix else "First limit")
                                   if two_sides else "Limit")
            side.group.set_item_visible(side.length.widget, limit == "Length")
            side.group.set_item_visible(side.taper.widget, limit == "Length")
            side.group.set_item_visible(side.offset.widget, limit in self.OFFSET_TYPES)
            side.group.set_item_visible(side.face, limit == "UpToFace")
            side.group.set_item_visible(side.shape, limit == "UpToShape")
            side.face_slot.set_enabled(shown and limit == "UpToFace")
            side.shape_slot.set_enabled(shown and limit == "UpToShape")
        symmetric = feature.SideType == "Symmetric"
        self.reversed.widget.setEnabled(not symmetric)
        self.reversed.widget.setToolTip(("A symmetric %s has no side to reverse." % self.WORD)
                                        if symmetric else "Go to the other side of the profile.")
        mode = self.direction_mode
        self.direction_group.set_item_visible(self.axis, mode == "reference")
        self.direction_group.set_item_visible(self.vector.widget, mode == "custom")
        self.direction_group.set_item_visible(self.along_normal.widget, mode != "normal")
        self.axis_slot.set_enabled(mode == "reference")
        self.session.relayout()

    def _choice_changed(self, name, value):
        self.session.set_property(name, value)
        self._update_form()
        self.session.selection.arm_next()  # e.g. "Up to face" starts by picking the face
        self.session.validate()

    def _direction_changed(self, _name, mode):
        feature = self.feature
        self.direction_mode = mode
        feature.UseCustomVector = mode == "custom"
        if mode == "normal":
            feature.ReferenceAxis = self._profile_normal()
        elif mode == "reference":
            feature.ReferenceAxis = self.axis_slot.link_sub()
        self.vector.set_value(feature.Direction)
        self._update_form()
        self.session.selection.arm_next()
        self.session.changed()

    # ------------------------------------------------------------------ references
    def _profile_normal(self):
        sketch = self.profile_sketch()
        return (sketch, [SKETCH_NORMAL]) if sketch is not None else None

    def profile_changed(self):
        if not self.feature.UseCustomVector and getattr(self, "direction_mode", "normal") == "normal":
            self.feature.ReferenceAxis = self._profile_normal()

    def _limit_picked(self, slot):
        setattr(self.feature, slot.name, slot.link_sub_list() if slot.multiple else slot.link_sub())
        self.session.changed()

    def _axis_picked(self, slot):
        self.feature.ReferenceAxis = slot.link_sub()
        self.session.changed()

    # ------------------------------------------------------------------ validation
    def validate(self, session):
        feature = self.feature
        ok = True

        def missing(slot, text):
            # An armed field already says what to pick; otherwise name the gap.
            return text if slot.enabled and not slot.picks and not slot.armed else ""

        message = missing(self.profile_slot, "A profile is required.")
        ok &= bool(self.profile_slot.picks)
        self.profile_group.message.show_message(message)

        for side in self.sides:
            if side.group.isHidden():
                side.group.message.show_message("")
                continue
            limit = getattr(feature, side.type_prop)
            message = ""
            if limit == "Length":
                if feature.SideType != "Two sides" and getattr(feature, side.length_prop).Value <= 0:
                    message = "Length must be greater than zero."
                    ok = False
            elif limit == "UpToFace":
                message = missing(side.face_slot, "An end face is required.")
                ok &= bool(side.face_slot.picks)
            elif limit == "UpToShape":
                message = missing(side.shape_slot, "End faces are required.")
                ok &= bool(side.shape_slot.picks)
            side.group.message.show_message(message)

        message = ""
        if self.direction_mode == "reference":
            message = missing(self.axis_slot, "An edge or line is required.")
            ok &= bool(self.axis_slot.picks)
        elif self.direction_mode == "custom" and self.vector.value().Length < 1e-9:
            message = "The direction cannot be a zero vector."
            ok = False
        self.direction_group.message.show_message(message)

        if message and self.direction_group.isHidden():
            session.expand()  # a gap behind More must not go unseen
        ok &= self.validate_start(session)
        if not ok:
            self.incomplete(session)  # never show a stale result for invalid input
        return ok

    # ------------------------------------------------------------------ preview
    def refreshed(self, session):
        super().refreshed(session)
        if self.direction_mode != "custom":
            self.vector.set_value(self.feature.Direction)


class PadAdapter(ExtrudeAdapter):
    ID = "partdesign-pad"
    TITLE = "Pad"
    COMMAND = "PartDesign_Pad"
    TYPE_IDS = ("PartDesign::Pad",)
    FEATURE_TYPE, FEATURE_NAME, WORD = "PartDesign::Pad", "Pad", "pad"
    LIMIT_TYPES = (("Length", "Dimension"), ("UpToLast", "To last"), ("UpToFirst", "To first"),
                   ("UpToFace", "Up to face"), ("UpToShape", "Up to shape"))
    OFFSET_TYPES = ("UpToLast", "UpToFirst", "UpToFace", "UpToShape")


class PocketAdapter(ExtrudeAdapter):
    ID = "partdesign-pocket"
    TITLE = "Pocket"
    COMMAND = "PartDesign_Pocket"
    TYPE_IDS = ("PartDesign::Pocket",)
    FEATURE_TYPE, FEATURE_NAME, WORD = "PartDesign::Pocket", "Pocket", "pocket"
    LIMIT_TYPES = (("Length", "Dimension"), ("ThroughAll", "Through all"), ("UpToFirst", "To first"),
                   ("UpToFace", "Up to face"), ("UpToShape", "Up to shape"))
    OFFSET_TYPES = ("UpToFirst", "UpToFace", "UpToShape")
