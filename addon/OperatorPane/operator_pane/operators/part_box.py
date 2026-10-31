"""Part Box: framework smoke-test operator (handoff Prototype 1)."""

import FreeCAD

from ..host import COMPACT, PresentationProfile
from ..registry import OperatorAdapter

DIMENSIONS = ("Length", "Width", "Height")
NO_RESULT = "\u2014"


class PartBoxAdapter(OperatorAdapter):
    """One instance per session; it owns that session's widgets. Box has no designed form:
    it uses the default layout, one line per declared field."""

    ID = "part-box"
    TITLE = "Box"
    COMMAND = "Part_Box"
    GUI_MODULE = "PartGui"
    TYPE_IDS = ("Part::Box",)
    FIELDS = DIMENSIONS
    PROFILE = PresentationProfile(**COMPACT, preview=False)  # preview is automatic

    def create(self, doc):
        return doc.addObject("Part::Box", "Box")

    def build(self, session):
        form = super().build(session)
        self.dimension_group = self.group
        return form

    def validate(self, session):
        zero = [prop for prop in DIMENSIONS if getattr(session.obj, prop).Value <= 0]
        message = ("%s must be greater than zero." % " and ".join(zero)) if zero else ""
        self.dimension_group.message.show_message(message)
        if zero:
            session.set_status(NO_RESULT, label="Volume")  # never show a stale result for invalid input
        session.relayout()
        return not zero

    def refresh(self, session):
        shape = getattr(session.obj, "Shape", None)
        if not session.valid or shape is None or shape.isNull():  # no result to show
            session.set_status(NO_RESULT, label="Volume")
            return
        volume = FreeCAD.Units.Quantity(shape.Volume, FreeCAD.Units.Volume)
        session.set_status(volume.UserString, label="Volume")
