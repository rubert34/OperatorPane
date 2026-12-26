"""Selection broker: reference picking for operator fields (handoff sections 6.6 and 7.6).

A session owns one broker. Each reference field of the form has a SelectionSlot that
declares what it accepts (a ReferenceFilter) and whether it holds one or many references.
At most one slot is armed at a time: that slot owns the selection. While a slot is armed

  - a selection gate lets FreeCAD refuse anything the slot cannot use, in the 3D view and
    in the tree alike, and the reason is shown next to the field;
  - an accepted pick fills the slot, the FreeCAD selection is cleared again, and a
    single-reference slot hands over to the next slot that still needs input.

The gate and the observer are installed only while a slot is armed and are removed by
close(), which the session calls however it ends. They are never removed from inside one
of FreeCAD's selection callbacks (FreeCAD would be freeing the observer it is running).
"""

import FreeCADGui as Gui
from PySide import QtCore


def describe(obj, subs=()):
    """Display text of one reference: "Sketch", "Pad: Face6, Face7", or for more than two
    elements "Pad: 5 edges"."""
    names = [s for s in subs if s]
    if len(names) > 2:
        kinds = {name.rstrip("0123456789") for name in names}
        kind = kinds.pop().lower() + "s" if len(kinds) == 1 else "elements"
        return "%s: %d %s" % (obj.Label, len(names), kind)
    return "%s: %s" % (obj.Label, ", ".join(names)) if names else obj.Label


class ReferenceFilter:
    """What a slot accepts.

    rules: sequence of (type_id, element). `element` is a sub-element prefix ("Face",
    "Edge", "Vertex"), None for the object as a whole whichever of its elements was
    clicked, "" for the object only when picked as a whole (in the tree), or "*" for
    whatever was picked, element or whole. The first
    rule whose type the object derives from and whose element matches wins, so list the
    specific types first.
    exclude: optional callable(obj, sub) returning a reason (str) to refuse an object the
    rules would accept (for example a reference that would create a dependency loop).
    """

    def __init__(self, description, rules, exclude=None):
        self.description = description
        self.rules = tuple(rules)
        self.exclude = exclude

    def match(self, obj, sub):
        """Return (sub, None) with the sub-element to store, or (None, reason)."""
        sub = sub or ""
        for type_id, element in self.rules:
            if not obj.isDerivedFrom(type_id):
                continue
            if element == "*":
                found = sub
            elif element is None or (element == "" and sub == ""):
                found = ""
            elif element and sub.startswith(element):
                found = sub
            else:
                continue
            reason = self.exclude(obj, found) if self.exclude is not None else None
            return (None, reason) if reason else (found, None)
        return None, "%s is not %s." % (describe(obj, (sub,)), self.description)


class SelectionSlot(QtCore.QObject):
    """The references of one field. `picks` is an ordered list of (object, sub-element)."""

    changed = QtCore.Signal()       # picks changed
    stateChanged = QtCore.Signal()  # armed, enabled or hint changed

    def __init__(self, broker, name, reference_filter, multiple=False):
        super().__init__(broker)
        self.broker = broker
        self.name = name
        self.filter = reference_filter
        self.multiple = multiple
        self.picks = []
        self.hint = ""          # why the last hovered or clicked element was refused
        self.enabled = True     # False while the field is not part of the current form
        self.on_pick = None     # callable(slot): the user changed the references

    # ------------------------------------------------------------------ state
    @property
    def armed(self):
        return self.broker.active is self

    @property
    def wants_input(self):
        return self.enabled and not self.picks

    def arm(self):
        self.broker.arm(self)

    def disarm(self):
        if self.armed:
            self.broker.disarm()

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self.enabled:
            return
        self.enabled = enabled
        if not enabled:
            self.disarm()
        self.stateChanged.emit()

    # ------------------------------------------------------------------ value
    def set_picks(self, picks):
        """Load references without reporting a user change (e.g. from the feature)."""
        self.picks = [(obj, sub or "") for obj, sub in picks]
        self.changed.emit()

    def set_link(self, link):
        """Load from the value of a link property of any kind."""
        self.set_picks(picks_from_link(link))

    def link_sub(self):
        """Value for a LinkSub property: (object, [subs]) of the first object, or None."""
        groups = self.link_sub_list()
        return groups[0] if groups else None

    def link_sub_list(self):
        """Value for a LinkSubList property: [(object, [subs]), ...] in pick order."""
        groups = []
        for obj, sub in self.picks:
            for group in groups:
                if group[0] is obj:
                    group[1].append(sub)
                    break
            else:
                groups.append((obj, [sub]))
        return groups

    def text(self):
        return "; ".join(describe(obj, subs) for obj, subs in self.link_sub_list())

    def remove(self, index):
        """The user removed one reference."""
        if 0 <= index < len(self.picks):
            del self.picks[index]
            self._user_changed()

    def clear(self):
        """The user removed the references."""
        if self.picks:
            self.picks = []
            self._user_changed()

    def _pick(self, obj, sub):
        pick = (obj, sub)
        if not self.multiple:
            self.picks = [pick]
        elif any(o is obj and s == sub for o, s in self.picks):
            self.picks = [(o, s) for o, s in self.picks if not (o is obj and s == sub)]
        else:
            self.picks.append(pick)
        self._user_changed()

    def _user_changed(self):
        self.changed.emit()
        if self.on_pick is not None:
            self.on_pick(self)

    def _set_hint(self, text):
        text = text or ""
        if text != self.hint:
            self.hint = text
            self.stateChanged.emit()


def picks_from_link(link):
    """[(object, sub-element)] of a link property's value: an object, (object,
    sub-elements), or a list of either."""
    if not link:
        return []
    groups = link if isinstance(link, list) else [link]
    picks = []
    for group in groups:
        obj, subs = group if isinstance(group, tuple) else (group, None)
        if obj is None:
            continue
        for sub in (subs or [""]):
            picks.append((obj, sub or ""))
    return picks


class _Gate:
    """FreeCAD selection gate: lets the armed slot's filter decide, hover included."""

    def __init__(self, broker):
        self._broker = broker

    def allow(self, doc, obj, sub):
        return self._broker._allow(obj, sub)


class SelectionBroker(QtCore.QObject):
    ownerChanged = QtCore.Signal(object)  # the armed slot, or None

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.slots = []
        self.active = None
        self._installed = False     # observer and gate are registered with FreeCAD
        self._in_callback = False
        self._highlighting = False
        self._closed = False

    def add_slot(self, name, reference_filter, multiple=False):
        slot = SelectionSlot(self, name, reference_filter, multiple)
        self.slots.append(slot)
        return slot

    # ------------------------------------------------------------------ ownership
    def arm(self, slot):
        if self._closed or slot is self.active or not slot.enabled:
            return
        previous, self.active = self.active, slot
        if previous is not None:
            previous._set_hint("")
            previous.stateChanged.emit()
        self._reconcile()
        Gui.Selection.clearSelection()
        slot.stateChanged.emit()
        self.ownerChanged.emit(slot)

    def disarm(self):
        slot, self.active = self.active, None
        if slot is None:
            return
        self._reconcile()
        slot._set_hint("")
        slot.stateChanged.emit()
        self.ownerChanged.emit(None)

    def arm_next(self, after=None):
        """Arm the next slot that still needs input (after `after`, else from the top)."""
        slots = self.slots
        if after in slots:
            index = slots.index(after) + 1
            slots = slots[index:] + slots[:index]
        for slot in slots:
            if slot.wants_input:
                self.arm(slot)
                return slot
        self.disarm()
        return None

    def close(self):
        """End of the session: nothing of the broker stays in FreeCAD's selection system."""
        if self._closed:
            return
        self.disarm()
        self._in_callback = False
        self._reconcile()
        self._closed = True

    def _reconcile(self):
        """Register with FreeCAD's selection system exactly while a slot is armed."""
        wanted = self.active is not None
        if wanted == self._installed:
            return
        if wanted:
            Gui.Selection.addObserver(self)
            Gui.Selection.addSelectionGate(_Gate(self))
            self._installed = True
        elif self._in_callback:
            QtCore.QTimer.singleShot(0, self._reconcile)
        else:
            self._installed = False
            try:
                Gui.Selection.removeObserver(self)
            except Exception:
                pass
            Gui.Selection.removeSelectionGate()
            Gui.Selection.clearPreselection()

    # ------------------------------------------------------------------ highlight
    def highlight(self, slot, on, index=0):
        """Show one of a slot's references in the 3D view and tree (pane hover)."""
        self._highlighting = True
        try:
            if on and 0 <= index < len(slot.picks):
                obj, sub = slot.picks[index]
                Gui.Selection.setPreselection(obj, sub)
            else:
                Gui.Selection.clearPreselection()
        except Exception:  # the object may be gone
            pass
        finally:
            self._highlighting = False

    # ------------------------------------------------------------------ FreeCAD callbacks
    def _allow(self, obj, sub):
        slot = self.active
        if slot is None or self._highlighting:
            return True
        _found, reason = slot.filter.match(obj, sub)
        slot._set_hint(reason)
        return reason is None

    def addSelection(self, doc_name, obj_name, sub, _point=None):
        slot = self.active
        if slot is None or doc_name != self.doc.Name:
            return
        obj = self.doc.getObject(obj_name)
        if obj is None:
            return
        found, reason = slot.filter.match(obj, sub)
        if reason is not None:
            slot._set_hint(reason)
            return
        self._in_callback = True
        try:
            slot._set_hint("")
            slot._pick(obj, found)
            if not slot.multiple and self.active is slot:
                self.arm_next(after=slot)
        finally:
            self._in_callback = False
        # The pick is now held by the slot; an object left selected would hide the preview.
        QtCore.QTimer.singleShot(0, self._after_pick)

    def removePreselection(self, *_args):
        if self.active is not None and not self._highlighting:
            self.active._set_hint("")

    def _after_pick(self):
        self._reconcile()
        if not self._closed:
            Gui.Selection.clearSelection()
