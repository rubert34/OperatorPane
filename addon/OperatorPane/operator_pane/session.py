"""Operator session: the transactional lifetime of one create or edit operation.

open -> transaction -> (create feature) -> form in host -> live preview (debounced
recompute) -> OK commits / Cancel aborts (the document is restored by FreeCAD's undo
machinery) -> host hidden. Survives deletion of its object or document, and an undo or
redo made while it is open. What is changed outside the pane meanwhile (in the Property
editor, by an expression or a macro) shows in the form: see feature_changed(). While another document is in front the pane steps aside; the
operation stays open and the pane comes back with its document (FreeCAD keeps a transaction
and a task dialog per document).

The document is only recomputed while the adapter finds the inputs complete: a feature
that cannot succeed yet (no profile, zero length) is not sent to the kernel, so FreeCAD
does not report an error for every intermediate state of the form.

Transactions use FreeCAD's application-level API with an explicit id, so closing only ever
touches the session's own transaction: if another command opened a transaction meanwhile
(FreeCAD then commits ours), Cancel cannot abort the other command's work.

Everything an adapter does to the document during the session (properties, visibility)
happens inside that transaction, which is what makes Cancel exact. FreeCAD opens a
document's transaction lazily, on the first change that counts as a modification, and a
visibility change does not count: see _open_document_transaction().
"""

import traceback

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore

from .selection import SelectionBroker, picks_from_link

PREVIEW_DELAY_MS = 150


class OperatorSession(QtCore.QObject):
    def __init__(self, adapter, doc, obj=None):
        super().__init__()
        self.adapter = adapter
        self.doc = doc
        self.obj = obj
        self.mode = "edit" if obj is not None else "create"
        self.form = None
        self.valid = False       # the feature has an up-to-date, valid result
        self.error = None        # why the last recompute of the feature failed, or None
        self.selection = SelectionBroker(doc, self)
        self._host = None
        self._modified_before = None
        self._finished = False
        self._complete = False   # the adapter found the inputs complete
        self._dirty = False      # properties changed since the last preview
        self._computing = False  # inside doc.recompute(), see _later()
        self._known = {}         # the values the form shows, see _follow_feature()
        self._follow_pending = False
        self._tid = 0
        self._in_front = True    # our document is the active one
        self._paused_slot = None  # the field that was picking when it stopped being so
        self._observer = None
        self._preview_timer = QtCore.QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self.recompute)

    # ------------------------------------------------------------------ lifecycle
    def start(self, host):
        verb = "Edit" if self.mode == "edit" else "Create"
        self._host = host
        if FreeCAD.ActiveDocument != self.doc:
            Gui.setActiveDocument(self.doc.Name)
        self._modified_before = self._gui_modified()
        self._tid = FreeCAD.setActiveTransaction("%s %s" % (verb, self.adapter.TITLE), True)
        try:
            if self.mode == "create":
                self.obj = self.adapter.create(self.doc)  # creating opens the transaction
            else:
                self._open_document_transaction()
            self.adapter.begin(self)
            self.form = self.adapter.build(self)
        except Exception:
            return self._fail("cannot start", traceback.format_exc())
        opened = host.open("%s %s" % (verb, self.adapter.TITLE) if self.mode == "edit"
                           else self.adapter.TITLE,
                           self.form, self, self.adapter.PROFILE, key=self.adapter.ID, doc=self.doc)
        if not opened:
            self.form.deleteLater()
            return self._fail("the pane is not available", None)
        self._note()
        self._observer = _DocumentWatch(self)
        FreeCAD.addDocumentObserver(self._observer)
        self.recompute()
        self.adapter.opened(self)
        return True

    def _open_document_transaction(self):
        """Make the document record changes from now on. Without this, visibility changes
        made before the first real modification stay outside the transaction: Cancel
        would not restore them and Undo would restore only half of them. Changing the
        object's description and putting it back opens the transaction without touching
        the object (the description takes no part in the recompute)."""
        description = self.obj.Label2
        self.obj.Label2 = description + " "
        self.obj.Label2 = description

    def _gui_modified(self, restore=None):
        """The document's "modified" flag; with `restore`, put it back."""
        try:
            gui_doc = Gui.getDocument(self.doc.Name)
            if restore is not None:
                gui_doc.Modified = restore
            return bool(gui_doc.Modified)
        except Exception:  # no GUI document (closed meanwhile)
            return None

    def _restore_modified(self):
        if self._modified_before is not None:  # an operation that was not kept changed nothing
            self._gui_modified(restore=self._modified_before)

    def _fail(self, what, detail):
        self._finished = True
        self.selection.close()
        FreeCAD.closeActiveTransaction(True, self._tid)
        self._restore_modified()
        FreeCAD.Console.PrintError("Operator Pane: %s: %s\n" % (self.adapter.TITLE, what))
        if detail:
            FreeCAD.Console.PrintError(detail)
        return False

    @property
    def active(self):
        return not self._finished

    def set_property(self, name, value):
        """Called by bound fields on user edits: write, validate, schedule preview."""
        if self._finished:
            return
        setattr(self.obj, name, value)
        self._note([name])
        self._touched()

    def changed(self):
        """The adapter changed the feature itself: validate, schedule preview."""
        if self._finished:
            return
        self._note()
        self._touched()

    def _touched(self):
        self._dirty = True
        self.validate()
        self._preview_timer.start(PREVIEW_DELAY_MS)

    # ------------------------------------------------------------------ changes from outside
    def _note(self, names=None):
        """The form shows the feature's current values (of these properties, or of all)."""
        for name in self.adapter.tracked(self) if names is None else names:
            self._known[name] = _comparable(getattr(self.obj, name))

    def feature_changed(self):
        """Some property of the feature was set, by the pane or not: look once it is over."""
        if not self._follow_pending:
            self._follow_pending = True
            QtCore.QTimer.singleShot(0, self._follow_feature)

    def _feature_exists(self):
        try:
            return self.obj.isAttachedToDocument()
        except Exception:  # its document is closed
            return False

    def _follow_feature(self):
        """Show what was changed outside the pane: in the Property editor, by an
        expression, by a macro."""
        if self._finished:
            return
        if self._later(self._follow_feature):
            return
        self._follow_pending = False
        if not self._feature_exists():
            return  # deleted since: about to be abandoned
        names = {name for name in self.adapter.tracked(self)
                 if self._known.get(name) != _comparable(getattr(self.obj, name))}
        if names:
            self.adapter.reload(self, names)
            self.changed()

    def validate(self):
        """OK is offered while the inputs are complete and, once previewed, the feature
        is valid."""
        self._complete = bool(self.adapter.validate(self))
        ok = self._complete and (self._dirty or self.valid)
        if self._host is not None:
            self._host.set_accept_enabled(ok)
        return ok

    def recompute(self):
        """Preview: recompute if the inputs are complete, then let the adapter show the
        outcome (session.valid, session.error)."""
        self._preview_timer.stop()
        if self._finished or self._later(self.recompute):
            return
        self.validate()
        self.error = None
        self._dirty = False  # before computing: a change made meanwhile counts
        if self._complete:
            self._computing = True
            try:
                self.doc.recompute()
            finally:
                self._computing = False
            self.valid = self.obj.isValid()
            if not self.valid:
                self.error = self.obj.getStatusString() or "The feature cannot be computed."
        else:
            self.valid = False
        self.adapter.refresh(self)
        self.validate()

    def _later(self, action):
        """FreeCAD runs timers and events in the middle of a slow recompute. What needs the
        document at rest is put off until it is over."""
        if self._computing:
            QtCore.QTimer.singleShot(PREVIEW_DELAY_MS, action)
        return self._computing

    # ------------------------------------------------------------------ host handler API
    def accept(self):
        if self._finished or self._later(self.accept) or not self.validate():
            return
        self.recompute()
        if not self.valid:
            return  # the adapter shows the reason; the user can fix it or cancel
        self.selection.close()  # before finish(): a pick in progress must not outlive it
        self.adapter.finish(self)
        self._finish()
        FreeCAD.closeActiveTransaction(False, self._tid)

    def reject(self):
        if self._finished or self._later(self.reject):
            return
        self._finish()
        FreeCAD.closeActiveTransaction(True, self._tid)
        self.doc.recompute()
        self._restore_modified()

    def preview(self):
        self.recompute()

    def follow_document(self):
        """Another document came to the front, or ours did again."""
        if self._finished or self._in_front == (FreeCAD.ActiveDocument == self.doc):
            return
        self._in_front = not self._in_front
        if self._in_front:
            self._host.set_aside(False)
            if self._paused_slot is not None:
                self.selection.arm(self._paused_slot)
        else:
            self._paused_slot = self.selection.active
            self.selection.disarm()
            self._host.set_aside(True)

    # ------------------------------------------------------------------ presentation
    def set_status(self, text, error=False, label=None):
        if self._host is not None:
            self._host.set_status(text, error, label)

    def relayout(self):
        """The form changed shape: let the pane refit."""
        if self._host is not None and not self._finished:
            self._host.fit()

    def set_expanded(self, expanded):
        """The pane's More / Less button."""
        if not self._finished:
            self.adapter.expand(self, expanded)

    def expand(self):
        """The adapter needs its optional part shown."""
        if self._host is not None and not self._finished:
            self._host.set_expanded(True)

    # ------------------------------------------------------------------ teardown
    def abandon(self, document_alive=False):
        """Our document or object vanished, or the document was undone or redone. If the
        document is still there, commit what the transaction holds so the user's own
        action is kept (and undoable)."""
        if self._finished:
            return
        self._finish()
        if document_alive:
            FreeCAD.closeActiveTransaction(False, self._tid)

    def _finish(self):
        self._finished = True
        self._preview_timer.stop()
        self.selection.close()
        if self._observer is not None:
            try:
                FreeCAD.removeDocumentObserver(self._observer)
            except Exception:
                pass
            self._observer = None
        if self._host is not None:
            self._host.close()
        from . import runtime
        runtime._session_finished(self)


def _comparable(value):
    """A property's value in a form that `==` compares (links and vectors do not)."""
    if isinstance(value, FreeCAD.Units.Quantity):
        return value.Value
    if isinstance(value, FreeCAD.Vector):
        return tuple(value)
    if isinstance(value, (tuple, list, FreeCAD.DocumentObject)):
        return [(obj.Name, sub) for obj, sub in picks_from_link(value)]
    return value


class _DocumentWatch:
    """App document observer: tell the session when its feature changes and when another
    document comes to the front; end it if its document or object disappears, or if the
    document is undone or redone under it (the form would no longer match)."""

    def __init__(self, session):
        self._session = session

    def slotChangedObject(self, obj, _name):
        if obj == self._session.obj and self._session.active:
            self._session.feature_changed()

    def slotActivateDocument(self, _doc):
        QtCore.QTimer.singleShot(0, self._session.follow_document)

    def slotDeletedDocument(self, doc):
        if doc == self._session.doc:
            QtCore.QTimer.singleShot(0, self._session.abandon)

    def slotDeletedObject(self, obj):
        if obj == self._session.obj and self._session.active:
            self._abandon_keeping_document()

    def slotUndoDocument(self, doc):
        if doc == self._session.doc and self._session.active:
            self._abandon_keeping_document()

    slotRedoDocument = slotUndoDocument

    def _abandon_keeping_document(self):
        QtCore.QTimer.singleShot(0, lambda: self._session.abandon(document_alive=True))
