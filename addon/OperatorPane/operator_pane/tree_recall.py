"""Double-click recall: route a double-click on a feature in the model tree to the
Operator Pane.

The only module that knows FreeCAD's tree widget. Version-sensitive; verified against
FreeCAD 26.3 (see docs/environment.md):
  - the trees are QTreeWidgets of class Gui::TreeWidget; object items have type 1001;
  - FreeCAD reacts in mouseDoubleClickEvent by calling the C++ view provider's
    doubleClicked(), which opens FreeCAD's own editor. There is no Python hook for that,
    so the event is filtered on the tree's viewport before FreeCAD sees it;
  - an item cannot be mapped to its object directly: the item is made the tree's
    selection (as the first click of a real double-click does) and FreeCAD's selection is
    read back; if that is ambiguous, the object is looked up by its label in the item's
    document (the top-level item);
  - a double-click in the 3D view does not start editing in this version, so only the
    tree needs routing.
"""

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

TREE_CLASS = "Gui::TreeWidget"
OBJECT_ITEM_TYPE = 1001
_MARK = "operatorPaneRecall"


class TreeRecall(QtCore.QObject):
    PASS, SWALLOW, ROUTE = range(3)

    def __init__(self, main_window, mode, handler):
        """mode() -> PASS (FreeCAD handles the double-click alone), SWALLOW (ignore
        double-clicks on features: an operation is open) or ROUTE (ask the handler).
        handler(obj) -> bool: True if the double-click was handled."""
        super().__init__(main_window)
        self._mw = main_window
        self._mode = mode
        self._handler = handler
        self.last = None  # what the last double-click led to (diagnostics)
        self.attach()

    def attach(self):
        """Filter every model tree not filtered yet. Idempotent."""
        for tree in self._mw.findChildren(QtWidgets.QTreeWidget):
            if tree.metaObject().className() != TREE_CLASS:
                continue
            viewport = tree.viewport()
            if not viewport.property(_MARK):
                viewport.setProperty(_MARK, True)
                viewport.installEventFilter(self)

    def eventFilter(self, viewport, event):
        if (event.type() != QtCore.QEvent.MouseButtonDblClick
                or event.button() != QtCore.Qt.LeftButton):
            return False
        try:
            mode = self._mode()
            self.last = {"mode": mode}
            if mode == self.PASS:
                return False
            tree = viewport.parent()
            item = tree.itemAt(event.position().toPoint())
            self.last["item"] = item.text(0) if item is not None else None
            if item is None or item.type() != OBJECT_ITEM_TYPE:
                return False
            if mode == self.SWALLOW:
                return True
            obj = self._object_of(tree, item)
            self.last["object"] = obj.Name if obj is not None else None
            self.last["handled"] = obj is not None and bool(self._handler(obj))
            return self.last["handled"]
        except Exception as exc:  # never break the tree: fall back to FreeCAD's behaviour
            FreeCAD.Console.PrintWarning("Operator Pane: double-click recall failed: %s\n" % exc)
            return False

    def _object_of(self, tree, item):
        label = item.text(0)
        if not item.isSelected() or len(tree.selectedItems()) != 1:
            tree.setCurrentItem(item)
        selection = Gui.Selection.getSelection("*")
        self.last["selection"] = [obj.Name for obj in selection]
        if len(selection) == 1 and selection[0].Label == label:
            return selection[0]
        # Keep every item on the way up: when Python drops its handle on a parent item,
        # the handles on its children stop working.
        chain = [item]
        while (parent := chain[-1].parent()) is not None:
            chain.append(parent)
        document = chain[-1].text(0)
        documents = [doc for doc in FreeCAD.listDocuments().values() if doc.Label == document]
        found = documents[0].getObjectsByLabel(label) if len(documents) == 1 else []
        self.last["by_label"] = [obj.Name for obj in found]
        return found[0] if len(found) == 1 else None
