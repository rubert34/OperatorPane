"""Operator Pane Host: the sibling container that shows one operator at a time.

Invisible while idle. Scrollable body + fixed footer (status, More/Less, Preview, OK,
Cancel); the operator's title is the window title, so no row is spent on it. The host
owns no document logic: button presses are forwarded to the handler passed to open() (an
operator session), which decides whether and when to close().

Like CATIA's operator dialogs, a compact profile (width None) makes the pane as small as
its content: it floats over the top-right corner of the 3D view and refits whenever the
form changes shape, keeping its right edge in place. The user can still dock it; the host
remembers that, and where it was, per operator.

While it is open the host holds FreeCAD's "operation in progress" claim (see
LegacyPaneManager.begin_operation), so other commands and task dialogs stay out.
"""

from dataclasses import dataclass
from typing import Optional

from PySide import QtCore, QtGui, QtWidgets

from .widgets import pane_colors

VIEW_INSET = 10  # gap between a floating pane and the corner of the 3D view


@dataclass
class PresentationProfile:
    width: Optional[int] = 340    # None: as narrow as the content
    height: Optional[int] = None  # floating only; None: as tall as the content
    min_width: int = 0
    floating: bool = False
    preview: bool = True          # show the Preview button
    expandable: bool = False      # "More" button: the operator's optional parameters


COMPACT = dict(width=None, floating=True)  # PresentationProfile(**COMPACT, ...)


class OperatorPaneHost(QtCore.QObject):
    OBJECT_NAME = "OperatorPaneHost"

    def __init__(self, main_window, legacy):
        super().__init__(main_window)
        self._mw = main_window
        self._legacy = legacy
        self._handler = None
        self._key = None
        self._profile = PresentationProfile()
        self._remembered = {}  # key -> (floating, size or None, position the user chose or None)
        self._own_place = False  # the pane chose its place (not one the user dragged it to)
        self._put = (QtCore.QPoint(), 0)  # position and width last given to the floating pane
        self._expanded = {}    # key -> More/Less state

        dock = QtWidgets.QDockWidget(main_window)
        dock.setObjectName(self.OBJECT_NAME)
        dock.setWindowTitle("Operator")
        # Not closable: closing must go through Cancel so the session can roll back.
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable
                         | QtWidgets.QDockWidget.DockWidgetFloatable)
        dock.setAllowedAreas(QtCore.Qt.LeftDockWidgetArea | QtCore.Qt.RightDockWidgetArea)

        root = QtWidgets.QWidget()
        root.setObjectName("OperatorPaneRoot")
        root.setAttribute(QtCore.Qt.WA_StyledBackground, True)  # the substrate, see open()
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._scroll = QtWidgets.QScrollArea()
        self._scroll.setObjectName("OperatorPaneBody")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea#OperatorPaneBody { background: transparent; }")
        self._scroll.viewport().setAutoFillBackground(False)
        self._scroll.viewport().setStyleSheet("background: transparent;")

        self._footer = QtWidgets.QWidget()
        self._footer.setObjectName("OperatorPaneFooter")
        # Compact buttons: the theme's 80 px minimum would set the pane's width on its own.
        self._footer.setStyleSheet("QPushButton { min-width: 0px; padding: 2px 10px; }")
        footer_layout = QtWidgets.QHBoxLayout(self._footer)
        footer_layout.setContentsMargins(9, 6, 9, 9)
        footer_layout.setSpacing(6)
        self._status = QtWidgets.QLabel()
        self._status.setObjectName("OperatorPaneStatus")
        self._status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self._status.setTextFormat(QtCore.Qt.RichText)
        self._status_text = ""
        self._more = QtWidgets.QPushButton()
        self._more.setObjectName("OperatorPaneMore")
        self._more.setCheckable(True)
        self._more.toggled.connect(self._on_more)
        self._preview = QtWidgets.QPushButton("Preview")
        self._preview.clicked.connect(self._on_preview)
        self._buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        self._buttons.layout().setSpacing(4)
        self._buttons.accepted.connect(self._on_accept)
        self._buttons.rejected.connect(self._on_reject)
        footer_layout.addWidget(self._status, 1)
        footer_layout.addWidget(self._more)
        footer_layout.addWidget(self._preview)
        footer_layout.addWidget(self._buttons)

        self._rule = QtWidgets.QFrame()
        self._rule.setFrameShape(QtWidgets.QFrame.HLine)
        self._rule.setFrameShadow(QtWidgets.QFrame.Sunken)

        layout.addWidget(self._scroll, 1)
        layout.addWidget(self._rule)
        layout.addWidget(self._footer)
        dock.setWidget(root)

        escape = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key_Escape), root)
        escape.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
        escape.activated.connect(self._on_reject)

        main_window.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
        dock.hide()
        self.dock = dock
        self._fit_timer = QtCore.QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._fit_now)

    # ------------------------------------------------------------------ state
    @property
    def is_open(self):
        return self._handler is not None

    @property
    def available(self):
        """No operation is in progress, here or in a legacy task dialog."""
        return not self.is_open and not self._legacy.legacy_dialog_active()

    @property
    def body(self):
        return self._scroll.widget()

    @property
    def title(self):
        return self.dock.windowTitle()

    @property
    def expanded(self):
        return self._more.isVisible() and self._more.isChecked()

    # ------------------------------------------------------------------ open / close
    def open(self, title, body, handler, profile=None, key=None, doc=None):
        """Show `body` for one operation. Returns False if the host or a legacy task dialog
        already owns an operation (one operation at a time). `doc`: the document it is on."""
        if not self.available or not self._legacy.begin_operation(title, self._on_reject, doc):
            return False
        self._profile = profile = profile or PresentationProfile()
        self._handler = handler
        self._key = key or title
        self.dock.setWindowTitle(title)
        self.dock.widget().setStyleSheet("QWidget#OperatorPaneRoot { background: %s; }"
                                         % pane_colors().substrate.name())  # theme of the moment
        self._scroll.setWidget(body)
        body.installEventFilter(self)  # its layout changes (rows shown or hidden): refit
        self._preview.setVisible(profile.preview)
        self.set_status("")
        self.set_accept_enabled(True)
        self.dock.setMinimumWidth(profile.min_width)
        self._more.setVisible(profile.expandable)
        blocker = QtCore.QSignalBlocker(self._more)
        self._more.setChecked(self._expanded.get(self._key, False))
        del blocker
        self._label_more()

        floating, size, position = self._remembered.get(self._key, (profile.floating, None, None))
        self.dock.setFloating(floating)
        self.dock.show()
        self.dock.raise_()
        if profile.expandable:
            self._on_more(self._more.isChecked())  # let the operator show its optional part
        self._place(size, position)
        self.fit()  # again once the title bar and the layouts have settled
        return True

    def close(self):
        if not self.is_open:
            return
        floating = self.dock.isFloating()
        size = self.dock.size() if self._profile.width is not None else None
        moved = floating and (not self._own_place or self._dragged())
        self._remembered[self._key] = (floating, size, self.dock.pos() if moved else None)
        self._handler = None
        self._fit_timer.stop()
        self._legacy.end_operation()
        self.dock.hide()
        body = self._scroll.takeWidget()
        if body is not None:
            body.deleteLater()

    def set_aside(self, aside):
        """Out of the way while another document is in front, as FreeCAD's task dialogs are."""
        if self.is_open and self.dock.isHidden() != bool(aside):
            self.dock.setVisible(not aside)
            if not aside:
                self.dock.raise_()
                self.fit()

    def set_accept_enabled(self, enabled):
        self._buttons.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(bool(enabled))

    def set_preview_enabled(self, enabled):
        self._preview.setEnabled(bool(enabled))

    def set_status(self, text, error=False, label=None):
        """One line of feedback in the footer: a result (`label` muted, `text` at full
        contrast), or why the preview failed (error)."""
        import html

        text = text or ""
        self._status_text = ("%s %s" % (label, text)) if label else text
        self._status.setToolTip(self._status_text)
        if error:
            self._status.setText('<span style="color: #d0443e;">%s</span>' % html.escape(text))
        elif label:
            muted = pane_colors(self._status).muted
            self._status.setText('<span style="color: %s;">%s</span> %s'
                                 % (muted.name(), html.escape(label), html.escape(text)))
        else:
            self._status.setText(html.escape(text))

    def status_text(self):
        return self._status_text

    # ------------------------------------------------------------------ size and place
    def fit(self):
        """The body changed shape (rows or a column shown or hidden): refit, once the
        layouts have settled."""
        if self.is_open:
            self._fit_timer.start(0)

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.LayoutRequest and watched is self._scroll.widget():
            self.fit()
        return False

    def _fit_content(self):
        """Compact profile: the body may not be squeezed below its natural size (up to 85%
        of the window's height, beyond which it scrolls), so the pane's own size hint is
        the content's."""
        body = self._scroll.widget()
        if body is None or self._profile.width is not None:
            self._scroll.setMinimumSize(0, 0)
            return
        if hasattr(body, "align_leads"):
            body.align_leads()  # what is shown has changed
        body.layout().activate()
        hint = body.sizeHint()
        room = int(self._mw.height() * 0.85) - self._footer.sizeHint().height()
        width = hint.width()
        if hint.height() > room:
            width += self._scroll.verticalScrollBar().sizeHint().width()
        self._scroll.setMinimumSize(width, min(hint.height(), room))

    def _place(self, size=None, position=None):
        profile = self._profile
        self._fit_content()
        if self.dock.isFloating():
            self._settle()
            if size is None:
                size = self._floating_size()
            self.dock.resize(size)
            own = position is None
            if own:  # the top right of the 3D view
                view = self._mw.centralWidget()
                corner = view.mapToGlobal(QtCore.QPoint(view.width(), 0))
                position = QtCore.QPoint(corner.x() - size.width() - VIEW_INSET,
                                         corner.y() + VIEW_INSET)
            self._own_place = own
            self._put_at(position, size, VIEW_INSET if own else 0)
        else:
            width = size.width() if size is not None else (profile.width or self._root_hint().width())
            self._mw.resizeDocks([self.dock], [width], QtCore.Qt.Horizontal)

    def _on_screen(self, position, size, margin=0):
        """`position`, moved as little as needed for the whole pane to be visible: the
        FreeCAD window may hang off the screen, More may need room that is not there, and a
        remembered position may be on a display that is gone."""
        frame = self.dock.frameGeometry().size() - self.dock.geometry().size()  # title bar
        wanted = QtCore.QRect(position, size + frame)

        def visible(screen):
            part = screen.availableGeometry().intersected(wanted)
            return part.width() * part.height() if part.isValid() else 0

        screen = max(QtGui.QGuiApplication.screens(), key=visible)
        if not visible(screen):
            screen = self._mw.screen()
        area = screen.availableGeometry().adjusted(margin, margin, -margin, -margin)
        # Too large for the screen: its top left corner is what must show.
        return QtCore.QPoint(max(area.x(), min(wanted.x(), area.x() + area.width() - wanted.width())),
                             max(area.y(), min(wanted.y(), area.y() + area.height() - wanted.height())))

    def _put_at(self, position, size, margin=0):
        self.dock.move(self._on_screen(position, size, margin))
        self._put = (self.dock.pos(), size.width())

    def _dragged(self):
        """The user has moved the pane since it was last placed."""
        return (self.dock.pos() - self._put[0]).manhattanLength() > 3

    def _settle(self):
        """Apply the new minimum sizes now: a floating window cannot be resized below the
        minimum its layouts last computed, which would keep a pane wide after Less."""
        self.dock.widget().layout().activate()
        self.dock.layout().activate()

    def _root_hint(self):
        """Body (at its fitted minimum) + rule + footer. Computed here because the scroll
        area keeps the size hint its body had when it was set."""
        footer = self._footer.sizeHint()
        return QtCore.QSize(max(self._scroll.minimumWidth(), footer.width()),
                            self._scroll.minimumHeight() + self._rule.sizeHint().height()
                            + footer.height())

    def _floating_size(self):
        profile = self._profile
        if profile.width is None:  # the content's size
            return self._root_hint().expandedTo(QtCore.QSize(profile.min_width, 0))
        height = profile.height or int(self._mw.height() * 0.6)
        return QtCore.QSize(max(profile.width, profile.min_width), height)

    def _fit_now(self):
        if not self.is_open or self._profile.width is not None:
            return
        self._fit_content()
        if self.dock.isFloating():
            self._settle()
            if self._dragged():
                self._own_place = False
            size = self._floating_size()
            self.dock.resize(size)
            # Grow and shrink to the left. The width is the one we last gave it: by now Qt
            # may have widened the pane to the right, to its new minimum size.
            left = self.dock.x() + self._put[1] - size.width()
            self._put_at(QtCore.QPoint(left, self.dock.y()), size)
        else:
            self._mw.resizeDocks([self.dock], [self._root_hint().width()], QtCore.Qt.Horizontal)

    # ------------------------------------------------------------------ footer
    def _label_more(self):
        self._more.setText("« Less" if self._more.isChecked() else "More »")
        self._more.setToolTip("Hide the optional parameters" if self._more.isChecked()
                              else "Show the optional parameters")

    def _on_more(self, checked):
        self._label_more()
        if self._handler is None:
            return
        self._expanded[self._key] = bool(checked)
        if hasattr(self._handler, "set_expanded"):
            self._handler.set_expanded(bool(checked))
        self.fit()

    def set_expanded(self, expanded):
        """The operator needs its optional part shown (e.g. a second limit)."""
        if self._more.isVisible() and self._more.isChecked() != bool(expanded):
            self._more.setChecked(bool(expanded))

    def _on_accept(self):
        if self._handler is not None:
            self._handler.accept()

    def _on_reject(self):
        if self._handler is not None:
            self._handler.reject()

    def _on_preview(self):
        if self._handler is not None and hasattr(self._handler, "preview"):
            self._handler.preview()
