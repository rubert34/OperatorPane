"""PartDesign conventions shared by the migrated PartDesign operators.

What FreeCAD's own PartDesign commands and task dialogs do around a feature, reproduced
here because the Operator Pane replaces them. Verified against FreeCAD 26.3 (see
docs/environment.md):
  - a feature is created with Body.newObject, which makes it the Tip and hides the solid
    it builds on; it takes over the look of that solid;
  - one solid feature of a body is visible at a time: showing one hides the others (the
    view providers do this from the Visibility property);
  - while a reference is being picked, the base solid is shown instead of the feature;
  - when editing ends, the feature that was visible before is shown again;
  - a feature may only reference objects of its own body (FreeCAD refuses to recompute
    links that leave the body).
Visibility is a document property, so all of it is undone when the session is cancelled.

PartDesignAdapter, below, is the base of the PartDesign operators.
"""

import FreeCAD
import FreeCADGui as Gui

from ..host import COMPACT, PresentationProfile
from ..registry import OperatorAdapter
from ..selection import ReferenceFilter
from ..widgets import CheckField, ChoiceField, NumberField, QuantityField, ReferenceSelector

BODY_TYPE = "PartDesign::Body"
FEATURE_TYPE = "PartDesign::Feature"
ACTIVE_BODY_KEY = "pdbody"
VISUAL_PROPERTIES = ("ShapeAppearance", "LineColor", "PointColor", "Transparency", "DisplayMode")


def body_of(obj):
    parent = obj.getParentGeoFeatureGroup()
    return parent if parent is not None and parent.isDerivedFrom(BODY_TYPE) else None


def in_body(obj, body):
    """`obj` may be referenced by the features of `body`."""
    if body_of(obj) is body:
        return True
    origin = getattr(body, "Origin", None)  # the body's own planes and axes
    return origin is not None and obj in origin.OriginFeatures


def active_body(doc):
    try:
        body = Gui.getDocument(doc.Name).ActiveView.getActiveObject(ACTIVE_BODY_KEY)
    except Exception:  # no 3D view
        return None
    return body if body is not None and body.Document.Name == doc.Name else None


def target_body(doc, near=None):
    """Body a new feature goes into: the body of `near` (a preselected reference), else
    the active body, else the only body of the document."""
    body = body_of(near) if near is not None else None
    if body is None:
        body = active_body(doc)
    if body is None:
        bodies = [obj for obj in doc.Objects if obj.isDerivedFrom(BODY_TYPE)]
        body = bodies[0] if len(bodies) == 1 else None
    return body


def new_feature(body, type_id, name):
    feature = body.newObject(type_id, name)
    source = feature.BaseFeature or body
    for prop in VISUAL_PROPERTIES:
        try:
            setattr(feature.ViewObject, prop, getattr(source.ViewObject, prop))
        except Exception:  # not every view provider has every property
            pass
    return feature


def depends_on(obj, feature):
    """Referencing `obj` from `feature` would create a dependency loop."""
    return obj is feature or feature in obj.OutListRecursive


def _show(obj, shown):
    if obj is not None and bool(obj.Visibility) != shown:
        obj.Visibility = shown


class FeatureDisplay:
    """Which solid of the body the 3D view shows while `feature` is being defined."""

    def __init__(self, feature):
        self.feature = feature
        body = body_of(feature)
        solids = [obj for obj in body.Group if obj.isDerivedFrom(FEATURE_TYPE)] if body else []
        self._before = [(obj, bool(obj.Visibility)) for obj in solids]

    def show(self, valid, picking=False):
        """The feature when it is valid; its base while it is not (never stale geometry)
        or while a reference is being picked on the base."""
        if valid and not picking:
            _show(self.feature, True)
        else:
            _show(self.feature, False)
            _show(self.feature.BaseFeature, True)

    def restore(self):
        """Editing is over: show what was visible before it."""
        for shown in (False, True):  # showing one solid hides the others, so hide first
            for obj, was_shown in self._before:
                if was_shown == shown and obj.isAttachedToDocument():
                    _show(obj, shown)


# ---------------------------------------------------------------------- operator base
SKETCH_TYPE = "Part::Part2DObject"
SOLID_TYPE = "Part::Feature"
NO_RESULT = "—"

START_TYPES = (("Profile plane", "Profile"), ("Offset", "Profile, offset"),
               ("Reference", "Face or plane"))
OPERATIONS = (("Subtraction", "Cut away"), ("Common", "Keep the overlap"))
OPTION_CHECKS = (("Refine", "Refine the shape"), ("AllowMultiFace", "Several profile faces"),
                 ("SupportTransform", "Base shape in patterns"), ("Suppressed", "Suppressed"))

# Properties a pane does not need to edit, because FreeCAD offers them elsewhere.
HANDLED_ELSEWHERE = {
    "Label": "renamed in the model tree",
    "ShapeMaterial": "Std_SetMaterial (Material... in the context menu)",
}


def editable_properties(obj):
    """What the Property editor would let a user change on `obj`: not hidden, not a
    computed shape."""
    return {name for name in obj.PropertiesList
            if "Hidden" not in obj.getEditorMode(name)
            and not obj.getTypeIdOfProperty(name).startswith("Part::PropertyPartShape")}


class PartDesignAdapter(OperatorAdapter):
    """What every PartDesign operator shares: the body, which solid is shown, references
    kept inside the body, the Options group, the volume in the footer, and the check that
    no property is left to the Property editor (coverage())."""

    GUI_MODULE = "PartDesignGui"
    PROFILE = PresentationProfile(**COMPACT, preview=False, expandable=True)  # automatic preview
    FEATURE_TYPE = None          # e.g. "PartDesign::Pad"
    FEATURE_NAME = None          # e.g. "Pad"
    WORD = "feature"             # how messages name it
    HANDLED_ELSEWHERE = {}       # operator-specific additions to HANDLED_ELSEWHERE
    OPTION_CHECKS = OPTION_CHECKS  # (property, label) of the check boxes in Options

    # ------------------------------------------------------------------ creation
    @staticmethod
    def preselection(doc):
        """[(object, sub-element)] selected when the command starts."""
        picks = []
        for selected in Gui.Selection.getSelectionEx(doc.Name):
            for sub in (selected.SubElementNames or [""]):
                picks.append((selected.Object, sub))
        return picks

    @classmethod
    def available(cls, doc):
        picks = cls.preselection(doc)
        return target_body(doc, picks[0][0] if picks else None) is not None

    def create(self, doc):
        picks = self.preselection(doc)
        body = target_body(doc, picks[0][0] if picks else None)
        if body is None:
            raise RuntimeError("%s needs a body: activate one, or select something in it."
                               % self.TITLE)
        self.body = body
        self.feature = new_feature(body, self.FEATURE_TYPE, self.FEATURE_NAME)
        self.created(picks)
        return self.feature

    def created(self, picks):
        """Use what was selected when the command started (inside the transaction)."""

    # ------------------------------------------------------------------ references
    def usable(self, obj, _sub):
        """Why the feature cannot reference `obj` (None if it can)."""
        if depends_on(obj, self.feature):
            return ("%s is this %s." if obj is self.feature else "%s depends on this %s.") % (
                obj.Label, self.WORD)
        if not in_body(obj, self.body):
            return "%s is not in the body %s." % (obj.Label, self.body.Label)
        return None

    def face_filter(self):
        return ReferenceFilter("a face or datum plane",
                               [("App::Plane", None), ("PartDesign::Plane", None),
                                (SOLID_TYPE, "Face")], self.usable)

    def axis_filter(self):
        def usable_axis(obj, sub):
            if obj.isDerivedFrom(SKETCH_TYPE):
                return "%s is a sketch: pick an edge of a solid or a datum line." % obj.Label
            return self.usable(obj, sub)

        return ReferenceFilter("an edge or datum line",
                               [("App::Line", None), ("PartDesign::Line", None),
                                (SOLID_TYPE, "Edge")], usable_axis)

    # ------------------------------------------------------------------ session hooks
    def begin(self, session):
        self.feature = session.obj
        self.body = body_of(self.feature)
        self.display = FeatureDisplay(self.feature)
        self.fields = {}
        self.more_groups = []
        Gui.Selection.clearSelection()

    def bind(self, field):
        """Record a field as the editor of its property (see coverage())."""
        self.fields[field.name] = field
        return field

    def add_options(self, form):
        """The settings FreeCAD's own panels leave to the Property editor, behind More."""
        feature, change = self.feature, self.session.set_property
        group = form.add_group("Options")
        checks, labelled = [], []
        for name, label in self.OPTION_CHECKS:
            if name in feature.PropertiesList:
                field = self.bind(CheckField(feature, name, label, change))
                field.widget.setToolTip(feature.getDocumentationOfProperty(name))
                checks.append(field.widget)
        if self.has_operation():
            self.operation = self.bind(ChoiceField("Operation", OPERATIONS, feature.Operation, change))
            self.operation.widget.setToolTip(feature.getDocumentationOfProperty("Operation"))
            labelled.append(("Result", self.operation.widget))
        if "FuzzyTolerance" in feature.PropertiesList:
            fuzzy = self.bind(NumberField(feature, "FuzzyTolerance", change))
            fuzzy.widget.setToolTip(feature.getDocumentationOfProperty("FuzzyTolerance"))
            labelled.append(("Fuzzy tolerance", fuzzy.widget))
        # Two items to a line, a check box first: no line starts with a label, so the
        # options never widen the label column when More opens them.
        items = []
        while checks:
            items.append(checks.pop(0))
            if labelled:
                items.append(labelled.pop(0))
        items += labelled
        for start in range(0, len(items), 2):
            group.add_line(*items[start:start + 2])
        self.more_groups.append(group)
        group.hide()
        return group

    def has_operation(self):
        """The feature can combine with the solid in more than one way (a pocket)."""
        feature = self.feature
        return ("Operation" in feature.PropertiesList
                and "Hidden" not in feature.getEditorMode("Operation"))

    def expand(self, session, expanded):
        for group in self.more_groups:
            group.setVisible(expanded)
        session.relayout()

    def needs_more(self):
        """The optional part must be open (e.g. it holds a setting other than the default)."""
        return self.has_operation() and self.feature.Operation != OPERATIONS[0][0]

    def opened(self, session):
        if self.needs_more():
            session.expand()
        session.selection.arm_next()  # a new feature without references starts by picking

    def reload(self, session, names):
        super().reload(session, names)
        self.reloaded(names)
        if self.needs_more():
            session.expand()

    def reloaded(self, names):
        """The fields show the feature again: update what depends on them."""

    def selection_owner_changed(self, _slot):
        if self.session.active:
            # Picking happens on the base solid; FreeCAD's own dialogs switch the same way.
            self.show_solid()
            self.session.validate()

    def show_solid(self):
        session = self.session
        self.display.show(session.valid, session.selection.active is not None)

    def refresh(self, session):
        self.show_solid()
        self.refreshed(session)
        if session.valid:
            volume = FreeCAD.Units.Quantity(self.feature.Shape.Volume, FreeCAD.Units.Volume)
            session.set_status(volume.UserString, label="Volume")
        elif session.error:
            session.set_status(session.error, error=True)
        else:
            session.set_status(NO_RESULT, label="Volume")

    def refreshed(self, session):
        """After a preview, before the footer: operator-specific view updates."""

    def incomplete(self, session):
        """validate() found missing inputs: no result to show."""
        session.set_status(NO_RESULT, label="Volume")

    def finish(self, session):
        if session.mode == "edit":
            self.display.restore()
        else:
            self.display.show(True)

    # ------------------------------------------------------------------ coverage
    def coverage(self, session):
        """Editable properties of the feature that the pane neither edits nor knows to be
        handled elsewhere. Must be empty: the pane is to work without the Property editor."""
        handled = set(HANDLED_ELSEWHERE) | set(self.HANDLED_ELSEWHERE)
        return sorted(editable_properties(self.feature) - super().tracked(session) - handled)


class SketchBasedAdapter(PartDesignAdapter):
    """Operators on a profile, a sketch or a face (Pad, Pocket, Revolution): the profile
    field, the preselected profile, where the shape starts, and the sketch hidden once the
    solid shows (as FreeCAD does)."""

    START_RANGE = (-1e9, 1e9)  # of the start offset: a length, or an angle

    def created(self, picks):
        if picks:
            sub, reason = self.profile_filter().match(*picks[0])
            if reason is None:  # anything else is ignored: the profile is then picked in the pane
                self.write_profile((picks[0][0], [sub]))

    def profile_filter(self):
        return ReferenceFilter("a sketch or a face",
                               [(SKETCH_TYPE, None), (SOLID_TYPE, "Face")], self.usable)

    def profile_sketch(self):
        profile = self.feature.Profile
        return profile[0] if profile and profile[0].isDerivedFrom(SKETCH_TYPE) else None

    def write_profile(self, link):
        self.feature.Profile = link
        self.profile_changed()

    def profile_changed(self):
        """The profile was set: update what depends on it (an axis, a direction)."""

    def begin(self, session):
        super().begin(session)
        self._hidden_sketches = []  # profile sketches this session hid

    def add_profile_line(self, group):
        self.profile_slot = self.session.selection.add_slot("Profile", self.profile_filter())
        self.profile_slot.set_link(self.feature.Profile)
        self.profile_slot.on_pick = self._profile_picked
        self.profile = ReferenceSelector(self.profile_slot)
        group.add_line(("Profile", self.profile))
        return self.profile

    # ------------------------------------------------------------------ start
    def add_start(self, form):
        """Where the shape starts, behind More: at the profile, at an offset from it, or at
        a face or plane (with an offset from that)."""
        feature, broker = self.feature, self.session.selection
        group = self.start_group = form.add_group("Start")
        self.start_type = self.bind(ChoiceField("StartType", START_TYPES, feature.StartType,
                                                self._start_changed))
        self.start_offset = self.bind(QuantityField(feature, "StartOffset", self.session.set_property,
                                                    *self.START_RANGE))
        self.start_type.widget.setToolTip("Where the %s begins: at the profile, at a distance "
                                          "from it, or at a face or plane." % self.WORD)
        self.start_offset.widget.setToolTip("Along the direction of the %s; a negative value "
                                            "starts before the profile or face." % self.WORD)
        group.add_line(("From", self.start_type.widget), ("Offset", self.start_offset.widget))
        self.start_slot = broker.add_slot("StartReference", self.start_filter())
        self.start_slot.set_link(feature.StartReference)
        self.start_slot.on_pick = self._start_picked
        self.start = ReferenceSelector(self.start_slot)
        group.add_line(("Face", self.start))
        self.more_groups.append(group)
        group.hide()
        self._update_start()

    def start_filter(self):
        return ReferenceFilter("a face, a datum plane or a sketch",
                               [("App::Plane", None), ("PartDesign::Plane", None), (SKETCH_TYPE, None),
                                (SOLID_TYPE, "Face")], self.usable)

    def _update_start(self):
        start = self.feature.StartType
        self.start_group.set_item_visible(self.start_offset.widget, start != "Profile plane")
        self.start_group.set_item_visible(self.start, start == "Reference")
        self.start_slot.set_enabled(start == "Reference")

    def reloaded(self, names):
        self._update_start()

    def _start_changed(self, name, value):
        self.session.set_property(name, value)
        self._update_start()
        self.session.relayout()
        self.session.selection.arm_next()  # "Face or plane" starts by picking it
        self.session.validate()

    def _start_picked(self, slot):
        self.feature.StartReference = slot.link_sub()
        self.session.changed()

    def validate_start(self, session):
        """FreeCAD takes a missing start face for the profile's plane, without a word."""
        gap = self.feature.StartType == "Reference" and not self.start_slot.picks
        message = "A start face is required." if gap and not self.start_slot.armed else ""
        self.start_group.message.show_message(message)
        if message and self.start_group.isHidden():
            session.expand()
        return not gap

    def needs_more(self):
        return super().needs_more() or self.feature.StartType != "Profile plane"

    def _profile_picked(self, slot):
        self.write_profile(slot.link_sub())
        self.session.changed()

    def refreshed(self, session):
        # A sketch used as profile is hidden once the solid shows; one that stops being the
        # profile comes back.
        profile = self.feature.Profile[0] if self.feature.Profile else None
        for sketch in [s for s in self._hidden_sketches if s is not profile]:
            self._hidden_sketches.remove(sketch)
            if sketch.isAttachedToDocument():
                sketch.Visibility = True
        if (session.valid and profile is not None and profile.Visibility
                and profile.isDerivedFrom(SKETCH_TYPE)):
            profile.Visibility = False
            self._hidden_sketches.append(profile)
