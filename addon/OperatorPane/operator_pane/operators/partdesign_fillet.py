"""PartDesign Fillet: rounds edges of the solid it follows.

Layout, in lines of as many items as suit them:
  Edges  [Pad: 3 edges ............................ x]   (picking adds or removes)
         Edge4                                       x    (one row per edge)
         Edge7                                       x
  Radius [1 mm]      [ ] All edges
  -- Options --  behind More: what FreeCAD leaves to the Property editor
Edges are picked on the solid being rounded, which is shown instead of the fillet while
the edge field owns the selection (FreeCAD's own dialog switches the same way).
"""

from ..selection import ReferenceFilter
from ..widgets import CheckField, OperatorForm, QuantityField, ReferenceList
from . import partdesign_common as pd


class FilletAdapter(pd.PartDesignAdapter):
    ID = "partdesign-fillet"
    TITLE = "Fillet"
    COMMAND = "PartDesign_Fillet"
    TYPE_IDS = ("PartDesign::Fillet",)
    FEATURE_TYPE, FEATURE_NAME, WORD = "PartDesign::Fillet", "Fillet", "fillet"

    # ------------------------------------------------------------------ references
    def edge_filter(self):
        def usable(obj, _sub):
            base = self.feature.BaseFeature
            if base is None:
                return "There is no solid before this fillet to round."
            if obj is not base:
                return "%s is not the solid being rounded (%s)." % (obj.Label, base.Label)
            return None

        return ReferenceFilter("edges or faces of the solid",
                               [(pd.SOLID_TYPE, "Edge"), (pd.SOLID_TYPE, "Face")], usable)

    def created(self, picks):
        base = self.feature.BaseFeature
        subs = [sub for obj, sub in picks if obj is base and sub.startswith(("Edge", "Face"))]
        if base is not None and subs:  # the edges selected when the command started
            self.feature.Base = (base, subs)

    # ------------------------------------------------------------------ form
    def build(self, session):
        feature, broker, change = self.feature, session.selection, session.set_property
        self.session = session
        form = self.form = OperatorForm()
        group = self.edges_group = form.add_group()
        self.edges_slot = broker.add_slot("Base", self.edge_filter(), multiple=True)
        self.edges_slot.set_link(feature.Base)
        self.edges_slot.on_pick = self._edges_picked
        self.edges = ReferenceList(self.edges_slot)
        group.add_line(("Edges", self.edges))
        self.radius = self.bind(QuantityField(feature, "Radius", change, 0.0))
        self.all_edges = self.bind(CheckField(feature, "UseAllEdges", "All edges", self._all_changed))
        group.add_line(("Radius", self.radius.widget), self.all_edges.widget)
        self.add_options(form)
        broker.ownerChanged.connect(self.selection_owner_changed)
        self._update_form()
        return form

    def _update_form(self):
        self.edges_slot.set_enabled(not self.feature.UseAllEdges)
        self.edges.setEnabled(not self.feature.UseAllEdges)
        self.session.relayout()

    def reloaded(self, names):
        self._update_form()

    def _all_changed(self, name, value):
        self.session.set_property(name, value)
        self._update_form()
        self.session.selection.arm_next()
        self.session.validate()

    def _edges_picked(self, slot):
        self.feature.Base = slot.link_sub()
        self.session.changed()

    # ------------------------------------------------------------------ validation
    def validate(self, session):
        feature = self.feature
        ok = True
        message = ""
        if not feature.UseAllEdges and not self.edges_slot.picks:
            ok = False
            if not self.edges_slot.armed:
                message = "Edges to round are required."
        if feature.Radius.Value <= 0:
            message, ok = "The radius must be greater than zero.", False
        self.edges_group.message.show_message(message)
        if not ok:
            self.incomplete(session)
        return ok
