"""PartDesign Revolution: a profile revolved around an axis, to limits on one or two sides.

Layout, in lines of as many items as suit them:
  Profile [selection ......................................... x]
  Axis   [sketch V] [sketch H] [X] [Y] [Z] [edge]   (icons)
  Edge   [selection .................................. x]     (an edge or datum line)
  Sides  [one] [two] [symmetric]  (icons)    [ ] Reversed
  -- Limit ----------------------------------------------------------
  Type [Angle v]   Angle [360 deg]          (or Up to [face ........ x])
  -- Second limit --  the same, for two sides
  -- Start --    behind More: From [Profile v]  Offset [0 deg], or a face
  -- Options --  behind More: what FreeCAD leaves to the Property editor

Reversed follows FreeCAD's suggestion (Revolution::suggestReversed, not exposed to Python,
reproduced in suggested_reversed()) when the revolution is created and whenever its profile
or axis changes, unless the user has set Reversed.
"""

import FreeCAD
import Part

from ..widgets import ChoiceButtons, ChoiceField, CheckField, OperatorForm, QuantityField, ReferenceSelector
from . import partdesign_common as pd
from .partdesign_extrude import SIDE_ICONS, SIDE_TYPES

AXES = (("sketch-v", "Vertical axis of the sketch"), ("sketch-h", "Horizontal axis of the sketch"),
        ("x", "X axis of the body"), ("y", "Y axis of the body"), ("z", "Z axis of the body"),
        ("reference", "An edge or a datum line"))
AXIS_ICONS = {"sketch-v": "options/axis-sketch-vertical", "sketch-h": "options/axis-sketch-horizontal",
              "x": "options/axis-x", "y": "options/axis-y", "z": "options/axis-z",
              "reference": "options/direction-edge"}
SKETCH_AXES = {"sketch-v": "V_Axis", "sketch-h": "H_Axis"}
BODY_AXES = {"x": "X_Axis", "y": "Y_Axis", "z": "Z_Axis"}
LIMIT_TYPES = (("Angle", "Angle"), ("UpToLast", "To last"), ("UpToFirst", "To first"),
               ("UpToFace", "Up to face"))
UNUSED = "not used by Revolution in FreeCAD 26.3 (none of its limit types reads it)"


class _Side:
    """Widgets of one limit ("" = first side, "2" = second side)."""

    def __init__(self, suffix):
        self.suffix = suffix
        self.type_prop = "Type" + suffix
        self.angle_prop = "Angle" + suffix


class RevolutionAdapter(pd.SketchBasedAdapter):
    ID = "partdesign-revolution"
    TITLE = "Revolution"
    COMMAND = "PartDesign_Revolution"
    TYPE_IDS = ("PartDesign::Revolution",)
    FEATURE_TYPE, FEATURE_NAME, WORD = "PartDesign::Revolution", "Revolution", "revolution"
    HANDLED_ELSEWHERE = {"Midplane": "kept for old files; Sides: symmetric replaces it",
                         "UpToShape": UNUSED, "UpToShape2": UNUSED}
    OPTION_CHECKS = (("ProjectAxis", "Project the axis"),) + pd.OPTION_CHECKS
    START_RANGE = (-360.0, 360.0)

    # ------------------------------------------------------------------ axis
    def _body_axis(self, mode):
        role = BODY_AXES[mode]
        return next((o for o in self.body.Origin.OriginFeatures if getattr(o, "Role", "") == role), None)

    def _axis_mode(self):
        axis = self.feature.ReferenceAxis
        if axis is None or axis[0] is None:
            return "sketch-v"
        obj, subs = axis[0], list(axis[1]) or [""]
        if obj is self.profile_sketch():
            for mode, name in SKETCH_AXES.items():
                if subs[0] == name:
                    return mode
        for mode in BODY_AXES:
            if obj is self._body_axis(mode):
                return mode
        return "reference"

    def _axis_link(self, mode):
        if mode in SKETCH_AXES:
            sketch = self.profile_sketch()
            return (sketch, [SKETCH_AXES[mode]]) if sketch is not None else None
        if mode in BODY_AXES:
            axis = self._body_axis(mode)
            return (axis, [""]) if axis is not None else None
        return self.axis_slot.link_sub() if hasattr(self, "axis_slot") else None

    def profile_changed(self):
        mode = getattr(self, "axis_mode", "sketch-v")
        if mode in SKETCH_AXES:  # the sketch's own axis follows the sketch
            self.feature.ReferenceAxis = self._axis_link(mode)

    # ------------------------------------------------------------------ reversed
    def suggested_reversed(self):
        """FreeCAD's suggestion, from ProfileBased::getReversedAngle: reversed when the
        sketch normal points against (axis x direction from the axis to the profile's
        centre). Uses the axis of the last recompute (the Base and Axis properties)."""
        feature = self.feature
        profile = feature.Profile
        if not profile or profile[0] is None:
            return None
        obj, subs = profile[0], [s for s in profile[1] if s]
        try:
            if subs:
                face = obj.getSubObject(subs[0])
            else:
                face = Part.makeFace(obj.Shape.Wires, "Part::FaceMakerBullseye")
            centre = face.CenterOfMass
        except Exception:
            return None
        base, axis = feature.Base, FreeCAD.Vector(feature.Axis)
        if axis.Length < 1e-12:
            return None
        axis.normalize()
        foot = base + axis * (centre - base).dot(axis)
        normal = obj.Placement.Rotation.multVec(FreeCAD.Vector(0, 0, 1))
        return normal.dot(axis.cross(centre - foot)) < 0

    def _suggest(self, session):
        key = (str(self.feature.Profile), str(self.feature.ReferenceAxis))
        if self._user_reversed or key == self._suggested_for:
            return
        self._suggested_for = key
        suggested = self.suggested_reversed()
        if suggested is not None and suggested != self.feature.Reversed:
            self.feature.Reversed = suggested
            self.reversed.set_value(suggested)
            session.changed()  # one more preview, with the suggestion

    def refreshed(self, session):
        super().refreshed(session)
        if session.valid:
            self._suggest(session)

    def _reversed_changed(self, name, value):
        self._user_reversed = True  # the user's choice now stands
        self.session.set_property(name, value)

    # ------------------------------------------------------------------ form
    def build(self, session):
        feature, broker, change = self.feature, session.selection, session.set_property
        self.session = session
        form = self.form = OperatorForm()

        group = self.profile_group = form.add_group()
        self.add_profile_line(group)
        self.axis_mode = self._axis_mode()
        self.axis_choice = ChoiceButtons("AxisMode", AXES, self.axis_mode, self._axis_changed,
                                         icons=AXIS_ICONS)
        group.add_line(("Axis", self.axis_choice.widget))
        self.axis_slot = broker.add_slot("ReferenceAxis", self.axis_filter())
        if self.axis_mode == "reference":
            self.axis_slot.set_link(feature.ReferenceAxis)
        self.axis_slot.on_pick = self._axis_picked
        self.axis = ReferenceSelector(self.axis_slot)
        group.add_line(("Edge", self.axis))

        self.side_type = self.bind(ChoiceButtons("SideType", SIDE_TYPES, feature.SideType,
                                                 self._choice_changed, icons=SIDE_ICONS))
        self.reversed = self.bind(CheckField(feature, "Reversed", "Reversed", self._reversed_changed))
        group.add_line(("Sides", self.side_type.widget), self.reversed.widget)

        self.sides = [self._build_side(form, _Side(suffix)) for suffix in ("", "2")]
        # FreeCAD suggests Reversed when it creates a revolution, not when it edits one
        self._user_reversed = session.mode == "edit"
        self._suggested_for = None
        self.add_start(form)
        self.add_options(form)

        broker.ownerChanged.connect(self.selection_owner_changed)
        self._update_form()
        return form

    def _build_side(self, form, side):
        feature, broker = self.feature, self.session.selection
        side.group = form.add_group("Limit")
        side.type = self.bind(ChoiceField(side.type_prop, LIMIT_TYPES, getattr(feature, side.type_prop),
                                          self._choice_changed))
        side.angle = self.bind(QuantityField(feature, side.angle_prop, self.session.set_property,
                                             0.0, 360.0))
        side.group.add_line(("Type", side.type.widget), ("Angle", side.angle.widget))
        name = "UpToFace" + side.suffix
        side.face_slot = broker.add_slot(name, self.face_filter())
        side.face_slot.set_link(getattr(feature, name))
        side.face_slot.on_pick = self._face_picked
        side.face = ReferenceSelector(side.face_slot)
        side.group.add_line(("Up to", side.face))
        return side

    def _update_form(self):
        feature = self.feature
        two_sides = feature.SideType == "Two sides"
        for side in self.sides:
            shown = two_sides or not side.suffix
            limit = getattr(feature, side.type_prop)
            side.group.setVisible(shown)
            side.group.set_caption(("Second limit" if side.suffix else "First limit")
                                   if two_sides else "Limit")
            side.group.set_item_visible(side.angle.widget, limit == "Angle")
            side.group.set_item_visible(side.face, limit == "UpToFace")
            side.face_slot.set_enabled(shown and limit == "UpToFace")
        symmetric = feature.SideType == "Symmetric"
        self.reversed.widget.setEnabled(not symmetric)
        self.reversed.widget.setToolTip("A symmetric revolution has no side to reverse." if symmetric
                                        else "Revolve the other way round.")
        sketch = self.profile_sketch() is not None
        for mode in SKETCH_AXES:
            button = self.axis_choice.button(mode)
            button.setEnabled(sketch)
            button.setToolTip(dict(AXES)[mode] + ("" if sketch else " (needs a sketch as profile)"))
        self.profile_group.set_item_visible(self.axis, self.axis_mode == "reference")
        self.axis_slot.set_enabled(self.axis_mode == "reference")
        self.session.relayout()

    def reloaded(self, names):
        super().reloaded(names)
        if names & {"Reversed", "ReferenceAxis"}:
            self._user_reversed = True  # a choice made outside the pane stands too
        if names & {"Profile", "ReferenceAxis"}:
            self.axis_mode = self._axis_mode()
            self.axis_choice.set_value(self.axis_mode)
            self.axis_slot.set_link(self.feature.ReferenceAxis if self.axis_mode == "reference" else None)
        self._update_form()

    def _choice_changed(self, name, value):
        self.session.set_property(name, value)
        self._update_form()
        self.session.selection.arm_next()  # "Up to face" starts by picking the face
        self.session.validate()

    def _axis_changed(self, _name, mode):
        self._user_reversed = False  # a new axis: FreeCAD's suggestion applies again
        self.axis_mode = mode
        self.feature.ReferenceAxis = self._axis_link(mode)
        self._update_form()
        self.session.selection.arm_next()
        self.session.changed()

    def _axis_picked(self, slot):
        self.feature.ReferenceAxis = slot.link_sub()
        self.session.changed()

    def _face_picked(self, slot):
        setattr(self.feature, slot.name, slot.link_sub())
        self.session.changed()

    def _profile_picked(self, slot):
        super()._profile_picked(slot)
        self._update_form()  # the sketch axes need a sketch

    # ------------------------------------------------------------------ validation
    def validate(self, session):
        feature = self.feature
        ok = True

        def missing(slot, text):
            return text if slot.enabled and not slot.picks and not slot.armed else ""

        messages = [missing(self.profile_slot, "A profile is required.")]
        ok &= bool(self.profile_slot.picks)
        if self.axis_mode == "reference":
            messages.append(missing(self.axis_slot, "An axis edge or line is required."))
            ok &= bool(self.axis_slot.picks)
        elif self.axis_mode in SKETCH_AXES and self.profile_slot.picks and self.profile_sketch() is None:
            messages.append("The sketch's axes need a sketch as profile: choose another axis.")
            ok = False
        self.profile_group.message.show_message(" ".join(m for m in messages if m))

        shown = [side for side in self.sides if not side.group.isHidden()]
        for side in shown:
            limit, message = getattr(feature, side.type_prop), ""
            if limit == "UpToFace":
                message = missing(side.face_slot, "An end face is required.")
                ok &= bool(side.face_slot.picks)
            elif all(getattr(feature, s.type_prop) == "Angle" and getattr(feature, s.angle_prop).Value <= 0
                     for s in shown):
                message = ("The angles cannot both be zero." if len(shown) > 1
                           else "The angle must be greater than zero.")
                ok = False
            side.group.message.show_message(message)
        ok &= self.validate_start(session)
        if not ok:
            self.incomplete(session)
        return ok
