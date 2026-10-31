"""PartDesign Revolution: a profile revolved around an axis.

Layout, in lines of as many items as suit them:
  Profile [selection ......................................... x]
  Axis   [sketch V] [sketch H] [X] [Y] [Z] [edge]   (icons)
  Edge   [selection .................................. x]     (an edge or datum line)
  -- Limit ----------------------------------------------------------
  Type [Angle v]   Angle [360 deg]   Second [0 deg]      (two angles)
  Up to [face ......................... x]                (up to face)
  [ ] Symmetric to the profile   [ ] Reversed
  -- Options --  behind More: what FreeCAD leaves to the Property editor
FreeCAD's own dialog also offers "To first", which its kernel refuses in 1.1.2 ("Revolve up
to first is not yet supported"): it is not offered here.

Reversed follows FreeCAD's suggestion (Revolution::suggestReversed, not exposed to Python,
reproduced in suggested_reversed()) when the revolution is created and whenever its profile
or axis changes, unless the user has set Reversed.
"""

import FreeCAD
import Part

from ..widgets import ChoiceButtons, ChoiceField, CheckField, OperatorForm, QuantityField, ReferenceSelector
from . import partdesign_common as pd

AXES = (("sketch-v", "Vertical axis of the sketch"), ("sketch-h", "Horizontal axis of the sketch"),
        ("x", "X axis of the body"), ("y", "Y axis of the body"), ("z", "Z axis of the body"),
        ("reference", "An edge or a datum line"))
AXIS_ICONS = {"sketch-v": "options/axis-sketch-vertical", "sketch-h": "options/axis-sketch-horizontal",
              "x": "options/axis-x", "y": "options/axis-y", "z": "options/axis-z",
              "reference": "options/direction-edge"}
SKETCH_AXES = {"sketch-v": "V_Axis", "sketch-h": "H_Axis"}
BODY_AXES = {"x": "X_Axis", "y": "Y_Axis", "z": "Z_Axis"}
LIMIT_TYPES = (("Angle", "Angle"), ("UpToLast", "To last"), ("UpToFace", "Up to face"),
               ("TwoAngles", "Two angles"))
UNUSED = "not used by Revolution in FreeCAD 1.1.2 (none of its limit types reads it)"


class RevolutionAdapter(pd.SketchBasedAdapter):
    ID = "partdesign-revolution"
    TITLE = "Revolution"
    COMMAND = "PartDesign_Revolution"
    TYPE_IDS = ("PartDesign::Revolution",)
    FEATURE_TYPE, FEATURE_NAME, WORD = "PartDesign::Revolution", "Revolution", "revolution"
    HANDLED_ELSEWHERE = {"UpToFace2": UNUSED, "UpToShape": UNUSED, "UpToShape2": UNUSED}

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

        group = self.limit_group = form.add_group("Limit")
        self.type = self.bind(ChoiceField("Type", LIMIT_TYPES, feature.Type, self._type_changed))
        self.angle = self.bind(QuantityField(feature, "Angle", change, 0.0, 360.0))
        self.angle2 = self.bind(QuantityField(feature, "Angle2", change, 0.0, 360.0))
        group.add_line(("Type", self.type.widget), ("Angle", self.angle.widget),
                       ("Second", self.angle2.widget))
        self.face_slot = broker.add_slot("UpToFace", self.face_filter())
        self.face_slot.set_link(feature.UpToFace)
        self.face_slot.on_pick = self._face_picked
        self.face = ReferenceSelector(self.face_slot)
        group.add_line(("Up to", self.face))
        self.midplane = self.bind(CheckField(feature, "Midplane", "Symmetric to the profile",
                                             self._check_changed))
        self.reversed = self.bind(CheckField(feature, "Reversed", "Reversed", self._reversed_changed))
        group.add_line(self.midplane.widget, self.reversed.widget)
        # FreeCAD suggests Reversed when it creates a revolution, not when it edits one
        self._user_reversed = session.mode == "edit"
        self._suggested_for = None
        self.add_options(form)

        broker.ownerChanged.connect(self.selection_owner_changed)
        self._update_form()
        return form

    def _update_form(self):
        feature = self.feature
        limit = feature.Type
        self.limit_group.set_item_visible(self.angle.widget, limit in ("Angle", "TwoAngles"))
        self.limit_group.set_item_visible(self.angle2.widget, limit == "TwoAngles")
        self.limit_group.set_item_visible(self.face, limit == "UpToFace")
        self.face_slot.set_enabled(limit == "UpToFace")
        self.limit_group.set_item_visible(self.midplane.widget, limit == "Angle")
        symmetric = limit == "Angle" and feature.Midplane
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

    def _type_changed(self, name, value):
        self.session.set_property(name, value)
        self._update_form()
        self.session.selection.arm_next()  # "Up to face" starts by picking the face
        self.session.validate()

    def _check_changed(self, name, value):
        self.session.set_property(name, value)
        self._update_form()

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
        self.feature.UpToFace = slot.link_sub()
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

        message = ""
        if feature.Type == "Angle" and feature.Angle.Value <= 0:
            message, ok = "The angle must be greater than zero.", False
        elif feature.Type == "TwoAngles" and feature.Angle.Value + feature.Angle2.Value <= 0:
            message, ok = "The angles cannot both be zero.", False
        elif feature.Type == "UpToFace":
            message = missing(self.face_slot, "An end face is required.")
            ok &= bool(self.face_slot.picks)
        self.limit_group.message.show_message(message)
        if not ok:
            self.incomplete(session)
        return ok
