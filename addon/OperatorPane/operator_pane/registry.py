"""Operator registry: which commands and feature types have a new Operator Pane.

Routing honours the panel-mode preference: in "classic" mode nothing is routed, so every
command and edit falls back to FreeCAD's own behaviour.
"""

from .host import PresentationProfile


class OperatorAdapter:
    """Describes one migrated operator. Subclass per operator (see operators/)."""

    ID = None                     # stable key (remembered pane size, etc.)
    TITLE = None
    COMMAND = None                # FreeCAD command this operator replaces
    GUI_MODULE = None             # FreeCAD module that provides COMMAND and the feature
    TYPE_IDS = ()                 # feature TypeIds it can edit
    FIELDS = ()                   # without a designed form: the properties to show, one per
    #                               line ("Name" or ("Name", "Label")); see build()
    PROFILE = PresentationProfile()

    @classmethod
    def available(cls, doc):
        """True if the operator can be created in `doc` now (command enabled state)."""
        return True

    # The hooks below run inside the session's transaction, in this order.
    def create(self, doc):
        """Create the feature with defaults. Raise to refuse (nothing is kept)."""
        raise NotImplementedError

    def begin(self, session):
        """The feature exists (created or recalled): prepare the document and the view."""

    def build(self, session):
        """Return the form widget, bound to session.obj. The default is the layout for an
        operator not designed yet: one line per FIELDS entry, the field chosen from the
        property's type (self.group, self.fields)."""
        if not self.FIELDS:
            raise NotImplementedError("declare FIELDS or design build()")
        from .widgets import default_form

        form, self.group, self.fields = default_form(session, self.FIELDS)
        return form

    def opened(self, session):
        """The form is on screen (e.g. give the selection to the first empty reference)."""

    def expand(self, session, expanded):
        """Show or hide the optional parameters (PROFILE.expandable: the More button)."""

    fields = {}                   # property -> its field, once built
    INDIRECT = {}                 # property -> the control that sets it

    def tracked(self, session):
        """The properties whose value the form shows."""
        return set(self.fields) | {slot.name for slot in session.selection.slots} | set(self.INDIRECT)

    def reload(self, session, names):
        """These properties were changed outside the pane (the Property editor, an
        expression, a macro): show their values. Must not write to the feature."""
        for slot in session.selection.slots:
            if slot.name in names:
                slot.set_link(getattr(session.obj, slot.name))
                if slot.picks and not slot.multiple:
                    slot.disarm()  # what it was waiting for is there
        for name in names:
            show = getattr(self.fields.get(name), "set_value", None)
            if show is not None:
                show(getattr(session.obj, name))
        session.relayout()

    def validate(self, session):
        """Show inline messages; return True if the inputs are complete."""
        return True

    def refresh(self, session):
        """Show the outcome of a preview: session.valid, and session.error if the kernel
        failed. Not valid without error means the inputs are incomplete. By default a
        failure is reported in the footer."""
        session.set_status(session.error or "", error=bool(session.error))

    def finish(self, session):
        """OK was pressed and the feature is valid: last changes before the commit."""


class OperatorRegistry:
    def __init__(self):
        self._by_command = {}
        self._by_type = {}

    def register(self, adapter_cls):
        if adapter_cls.COMMAND:
            self._by_command[adapter_cls.COMMAND] = adapter_cls
        for type_id in adapter_cls.TYPE_IDS:
            self._by_type[type_id] = adapter_cls

    def for_command(self, command):
        return self._by_command.get(command)

    def for_object(self, obj):
        return self._by_type.get(getattr(obj, "TypeId", None))

    def load_gui_modules(self):
        """Import the FreeCAD modules of the migrated operators, so that the original
        commands (classic mode) and their icons exist whatever was loaded so far."""
        import importlib

        for adapter_cls in set(self._by_command.values()):
            if adapter_cls.GUI_MODULE:
                importlib.import_module(adapter_cls.GUI_MODULE)


REGISTRY = OperatorRegistry()
