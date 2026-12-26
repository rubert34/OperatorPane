"""Shared operator widgets and the density grammar (handoff sections 6.2, 6.4 and 9).

Density: the form is as small as its content and is built from lines, each holding as
many items as suits it: one wide selection field, a choice and two values, three option
buttons and a check box. Every item keeps its natural width; only selection fields
stretch, to show long names. So the composition is free rather than a grid, and only the
first field of each line starts on a common edge (the lead labels share one width).
Fields are one line of text high (field_height), lines are 5 px apart and groups 12 px. The
form's font is smaller than the application's (FONT_SCALE), the footer's too.

Semantic roles (6.1): labels and captions sit on the pane's substrate, a mid tone; every
control that holds a value (number, choice, reference) is a well at the extreme tone,
darker than the substrate in a dark theme and white in a light one; buttons stay buttons.
Read-only outputs are plain text; errors sit next to the group they concern. All colours
are derived from the active theme (pane_colors), so light, dark and custom themes keep the
same relationships.

Fields are bound to one property of the session's object. A user edit is forwarded to
`on_change(name, value)` (normally session.set_property), which writes the property.
"""

import os

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

ROW_SPACING = 5       # between the lines of one group
GROUP_SPACING = 12    # between semantic groups
ITEM_SPACING = 14     # between the items of one line
LABEL_SPACING = 4     # between a label and its field
OUTER_MARGIN = 9
FONT_SCALE = 0.88     # of the application's font: 13 becomes 11.4
MUTED = 0.42          # secondary text: this far from the text colour towards the background
SURFACE_LIFT = 0.075  # dark themes: the pane is this much lighter than the theme's background
WELL_DEPTH = 0.2      # dark themes: value fields are this much darker than the theme's background
ACCENT_PARAM = ("User parameter:BaseApp/Preferences/Themes", "ThemeAccentColor1")
ICON_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "icons")
ICON_SIZE = 18
QUANTITY_SAMPLE = "-00000.00 mm"  # what a quantity field is sized for
ERROR_COLOR = "#d0443e"


def _blend(a, b, t):
    """Colour between a (t=0) and b (t=1)."""
    return QtGui.QColor(*[round(x + (y - x) * t) for x, y in
                          zip((a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()))])


def _styled_palette(widget_class):
    """The palette FreeCAD's theme gives a widget of this class. FreeCAD themes are style
    sheets: their colours reach a widget's palette when it is styled, while the
    application palette keeps following the operating system (dark on a Mac in dark mode
    even with FreeCAD's Light theme)."""
    import FreeCADGui as Gui

    probe = widget_class(Gui.getMainWindow())
    probe.hide()
    probe.ensurePolished()
    palette = QtGui.QPalette(probe.palette())
    probe.deleteLater()
    return palette


def _theme_accent(fallback):
    group, name = ACCENT_PARAM
    value = FreeCAD.ParamGet(group).GetUnsigned(name, 0)
    if not value:
        return fallback
    return QtGui.QColor((value >> 24) & 255, (value >> 16) & 255, (value >> 8) & 255)


class PaneColors:
    """The pane's colour roles, derived from the active FreeCAD theme."""

    def __init__(self):
        background = _styled_palette(QtWidgets.QDockWidget).color(QtGui.QPalette.Window)
        self.text = _styled_palette(QtWidgets.QLabel).color(QtGui.QPalette.WindowText)
        self.dark = background.lightness() < 128
        if self.dark:  # very dark grey substrate, wells darker still
            self.substrate = _blend(background, self.text, SURFACE_LIFT)
            self.field = _blend(background, QtGui.QColor("black"), WELL_DEPTH)
        else:          # light grey substrate, white wells
            self.substrate = background
            self.field = QtGui.QColor("white")
        self.muted = _blend(self.text, self.substrate, MUTED)
        highlight = _styled_palette(QtWidgets.QLineEdit).color(QtGui.QPalette.Highlight)
        self.accent = _theme_accent(highlight)


def pane_colors(_widget=None):
    """Colour roles of the active theme. Muted text is for what the eye should skip (labels,
    captions, options not chosen); values and choices made stay at full contrast, as in
    Claude Desktop's sidebar."""
    return PaneColors()


def themed_icon(name, size=ICON_SIZE):
    """Icon resources/icons/<name>.svg drawn in the theme's colours. The SVG uses
    "currentColor" for its lines and "ACCENT" for what it highlights; the off state (an
    option not chosen) is muted, like the text of options not chosen."""
    from PySide6 import QtSvg

    c = pane_colors()
    with open(os.path.join(ICON_DIR, name + ".svg"), encoding="utf-8") as handle:
        source = handle.read()
    ratio = QtWidgets.QApplication.instance().devicePixelRatio()
    icon = QtGui.QIcon()
    for state, line, accent in ((QtGui.QIcon.On, c.text, c.accent),
                                (QtGui.QIcon.Off, c.muted, _blend(c.accent, c.substrate, 0.45))):
        svg = source.replace("currentColor", line.name()).replace("ACCENT", accent.name())
        renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")))
        pixmap = QtGui.QPixmap(int(size * ratio), int(size * ratio))
        pixmap.fill(QtCore.Qt.transparent)
        painter = QtGui.QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap, QtGui.QIcon.Normal, state)
    return icon


def form_font():
    font = QtWidgets.QApplication.font()
    if font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF() * FONT_SCALE)
    else:  # sized in pixels
        font.setPixelSize(max(1, round(font.pixelSize() * FONT_SCALE)))
    return font


def field_height():
    """Every field is one line of the form's text high, plus the same padding and outline."""
    return QtGui.QFontMetrics(form_font()).height() + 6


def font_rule():
    """Style sheet rule giving every text of a pane the form's font size. Setting the font on
    the parent is not enough: macOS gives labels, fields and buttons fonts of their own,
    which win over an inherited one."""
    font = form_font()
    size = "%.2fpt" % font.pointSizeF() if font.pointSizeF() > 0 else "%dpx" % font.pixelSize()
    return ("QLabel, QCheckBox, QRadioButton, QPushButton, QAbstractSpinBox, QComboBox, QLineEdit,"
            " QAbstractItemView { font-size: %s; }" % size)


def _grows(widget):
    return widget.sizePolicy().horizontalPolicy() in (QtWidgets.QSizePolicy.Expanding,
                                                      QtWidgets.QSizePolicy.MinimumExpanding)


class OperatorForm(QtWidgets.QWidget):
    """Groups of lines, stacked (or, with columns > 1, side by side for wide operators)."""

    def __init__(self, columns=1):
        super().__init__()
        self.setObjectName("OperatorForm")
        self.setFont(form_font())
        c = pane_colors(self)
        self.setStyleSheet(
            font_rule() +
            "#OperatorForm { background: transparent; }"
            "QLabel#OperatorLabel, QLabel#OperatorGroupCaption { color: %(m)s; }"
            "QRadioButton, QCheckBox { color: %(m)s; }"
            "QRadioButton:checked, QCheckBox:checked { color: %(t)s; }"
            # value wells
            # no outline: the fill alone sets a well apart (an outline the colour of the fill
            # keeps the geometry when focus colours it)
            "QAbstractSpinBox, QComboBox, QLineEdit#OperatorText { background: %(f)s; color: %(t)s;"
            " border: 1px solid %(f)s; border-radius: 3px; }"
            # as tall as their text, not the theme's minimum
            "QAbstractSpinBox, QComboBox, QLineEdit#OperatorText { min-height: %(l)dpx; max-height: %(l)dpx; }"
            "QAbstractSpinBox { padding: 1px 2px; }"
            "Gui--QuantitySpinBox { padding: 0px 2px 2px 2px; }"  # its text sits a little low
            "QComboBox { padding: 1px 18px 1px 6px; }"
            "QLineEdit#OperatorText { padding: 1px 4px; }"
            "QAbstractSpinBox > QLineEdit { background: transparent; border: none; }"
            "QAbstractSpinBox::up-button, QAbstractSpinBox::down-button"
            " { border: none; background: transparent; }"
            "QAbstractSpinBox:focus, QComboBox:focus, QLineEdit#OperatorText:focus"
            " { border: 1px solid %(a)s; }"
            "QAbstractSpinBox:disabled, QComboBox:disabled { color: %(m)s; }"
            # icon options: the chosen one sits in a well, like any value
            "QToolButton#OperatorChoice { border: none; border-radius: 4px; padding: 2px;"
            " background: transparent; }"
            "QToolButton#OperatorChoice:checked { background: %(f)s; }"
            "QToolButton#OperatorChoice:hover:!checked { background: %(h)s; }"
            % {"l": field_height() - 4, "h": _blend(c.field, c.substrate, 0.6).name(), "m": c.muted.name(), "t": c.text.name(), "f": c.field.name(), "a": c.accent.name()})
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(OUTER_MARGIN, OUTER_MARGIN, OUTER_MARGIN, OUTER_MARGIN)
        layout.setSpacing(ITEM_SPACING + 4)
        self._columns = []
        for _index in range(columns):
            column = QtWidgets.QWidget()
            stack = QtWidgets.QVBoxLayout(column)
            stack.setContentsMargins(0, 0, 0, 0)
            stack.setSpacing(GROUP_SPACING)
            stack.addStretch(1)
            layout.addWidget(column, 0, QtCore.Qt.AlignTop)
            self._columns.append(column)
        self._lead_labels = []

    def add_group(self, caption=None, column=0):
        group = ParameterGroup(self, caption)
        stack = self._columns[column].layout()
        stack.insertWidget(stack.count() - 1, group)
        return group

    def _add_lead_label(self, label):
        self._lead_labels.append(label)
        self.align_leads()

    def align_leads(self):
        """The first labels of the lines share the width of the widest one shown, so the
        first fields start on one edge. Hidden lines (a closed group, an option not chosen)
        do not count, so they never push the fields to the right."""
        shown = [lead for lead in self._lead_labels if lead.isVisibleTo(self)]
        width = max((lead.sizeHint().width() for lead in shown), default=0)
        for lead in self._lead_labels:
            lead.setMinimumWidth(width)


class ParameterGroup(QtWidgets.QWidget):
    """Caption on a rule, then lines of items, tightly packed. Items, lines and the whole
    group can be hidden, which is how conditional sub-forms are built (6.3)."""

    def __init__(self, form, caption=None):
        super().__init__()
        self._form = form
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(ROW_SPACING)
        self._header = QtWidgets.QWidget()
        header = QtWidgets.QHBoxLayout(self._header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(LABEL_SPACING)
        self._caption = QtWidgets.QLabel()
        self._caption.setObjectName("OperatorGroupCaption")
        font = self._caption.font()
        font.setBold(True)
        self._caption.setFont(font)
        rule = QtWidgets.QFrame()
        rule.setFrameShape(QtWidgets.QFrame.HLine)
        rule.setFrameShadow(QtWidgets.QFrame.Sunken)
        header.addWidget(self._caption)
        header.addWidget(rule, 1)
        outer.addWidget(self._header)
        self.set_caption(caption)
        self._lines = QtWidgets.QVBoxLayout()
        self._lines.setContentsMargins(0, 0, 0, 0)
        self._lines.setSpacing(ROW_SPACING)
        outer.addLayout(self._lines)
        self.message = ValidationMessage()
        outer.addWidget(self.message)
        self._items = {}     # widget -> (item holder, its line)
        self._line_items = {}  # line -> item holders

    def set_caption(self, caption):
        self._caption.setText(caption or "")
        self._header.setVisible(bool(caption))

    def caption(self):
        return self._caption.text()

    def add_line(self, *items):
        """One line of items. An item is a widget (a check box, a button) or a
        (label, widget) pair. Items keep their natural width; a widget whose size policy
        expands (a selection field) takes the rest of the line."""
        line = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(line)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(ITEM_SPACING)
        holders = []
        for index, item in enumerate(items):
            label, widget = item if isinstance(item, tuple) else (None, item)
            tall = hasattr(widget, "line_height")  # a field with a note under it
            align = QtCore.Qt.AlignTop if tall else QtCore.Qt.AlignVCenter
            holder = widget
            if label is not None:
                holder = QtWidgets.QWidget()
                pair = QtWidgets.QHBoxLayout(holder)
                pair.setContentsMargins(0, 0, 0, 0)
                pair.setSpacing(LABEL_SPACING)
                text = QtWidgets.QLabel(label)
                text.setObjectName("OperatorLabel")
                text.setBuddy(widget)
                if tall:
                    text.setFixedHeight(widget.line_height())
                pair.addWidget(text, 0, align)
                pair.addWidget(widget, 1 if _grows(widget) else 0, align)
                holder.setSizePolicy(widget.sizePolicy().horizontalPolicy(),
                                     QtWidgets.QSizePolicy.Preferred)
                if index == 0:
                    self._form._add_lead_label(text)
            layout.addWidget(holder, 1 if _grows(widget) else 0, align)
            self._items[widget] = (holder, line)
            holders.append(holder)
        layout.addStretch(0)  # takes the rest of the line when no item stretches
        self._lines.addWidget(line)
        self._line_items[line] = holders
        return line

    def set_item_visible(self, widget, visible):
        """Show or hide one item (with its label); a line with no item left is hidden."""
        holder, line = self._items[widget]
        holder.setVisible(bool(visible))
        line.setVisible(any(not item.isHidden() for item in self._line_items[line]))


class ValidationMessage(QtWidgets.QLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName("OperatorValidationMessage")
        self.setWordWrap(True)
        self.setStyleSheet("color: %s;" % ERROR_COLOR)
        self.hide()

    def show_message(self, text):
        self.setText(text or "")
        self.setVisible(bool(text))


class OutputValue(QtWidgets.QLabel):
    """Read-only computed value: plain text on the substrate, selectable, never boxed."""

    def __init__(self):
        super().__init__()
        self.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)


def _quantity_spin_box():
    """A new Gui::QuantitySpinBox. Code that lists every widget of the window (another add-on,
    a test) leaves Python handles to fields FreeCAD has deleted since; a new field created at
    the same address in memory is then given the dead handle. The next one lives elsewhere."""
    for _attempt in range(20):
        widget = Gui.UiLoader().createWidget("Gui::QuantitySpinBox")
        try:
            widget.objectName()
        except RuntimeError:
            continue
        return widget
    raise RuntimeError("FreeCAD gives no usable quantity field")


class QuantityField:
    """Unit- and expression-aware input (Gui::QuantitySpinBox) bound to one property."""

    def __init__(self, obj, name, on_change, minimum=0.0, maximum=1e9):
        self.name = name
        self.widget = _quantity_spin_box()
        self.widget.setObjectName("field_" + name)
        # Sized for usual values (its own size hint is for the 1e9 maximum); room for
        # the expression button and the arrows.
        self.widget.setFixedWidth(QtGui.QFontMetrics(form_font()).horizontalAdvance(QUANTITY_SAMPLE) + 46)
        quantity = getattr(obj, name)  # setting a Quantity also sets the field's unit
        self.widget.setProperty("minimum", minimum)
        self.widget.setProperty("maximum", maximum)
        self.widget.setProperty("value", quantity)
        self._binding = Gui.ExpressionBinding(self.widget)
        self._binding.bind(obj, name)
        self._binding.setAutoApply(True)
        self._on_change = on_change
        self.widget.valueChanged.connect(self._changed)

    def _changed(self, value):
        if isinstance(value, FreeCAD.Units.Quantity):
            self._on_change(self.name, value)

    def set_value(self, quantity):
        blocker = QtCore.QSignalBlocker(self.widget)
        self.widget.setProperty("value", quantity)
        del blocker

    def value(self):
        return self.widget.property("value")


class ChoiceField:
    """Drop-down over the values of a choice. `choices` is a sequence of (value, label);
    a current value outside it is kept and shown as is."""

    def __init__(self, name, choices, current, on_change):
        self.name = name
        self.widget = QtWidgets.QComboBox()
        self.widget.setObjectName("field_" + name)
        self.widget.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        for value, label in choices:
            self.widget.addItem(label, value)
        if self.widget.findData(current) < 0:
            self.widget.addItem(str(current), current)
        self.widget.setCurrentIndex(self.widget.findData(current))
        self._on_change = on_change
        self.widget.currentIndexChanged.connect(self._changed)

    def _changed(self, _index):
        self._on_change(self.name, self.value())

    def value(self):
        return self.widget.currentData()

    def choose(self, value):
        """Select `value` as the user would (reports the change)."""
        self.widget.setCurrentIndex(self.widget.findData(value))

    def set_value(self, value):
        """Show a value that is already in the feature (not reported)."""
        blocker = QtCore.QSignalBlocker(self.widget)
        if self.widget.findData(value) < 0:
            self.widget.addItem(str(value), value)
        self.widget.setCurrentIndex(self.widget.findData(value))
        del blocker


class ChoiceButtons:
    """A few exclusive options on one line, all visible, one click to change (such
    as "None / Tangent / Curvature", or a row of icons). With `icons` ({value: icon name})
    each option is an icon, its label the tooltip, the chosen one in a well. Same interface
    as ChoiceField."""

    def __init__(self, name, choices, current, on_change, icons=None):
        self.name = name
        self.widget = QtWidgets.QWidget()
        self.widget.setObjectName("field_" + name)
        layout = QtWidgets.QHBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2 if icons else ITEM_SPACING - 4)
        self._group = QtWidgets.QButtonGroup(self.widget)
        self._group.setExclusive(True)
        self._values = []
        for index, (value, label) in enumerate(choices):
            if icons:
                button = QtWidgets.QToolButton()
                button.setObjectName("OperatorChoice")
                button.setCheckable(True)
                button.setIcon(themed_icon(icons[value]))
                button.setIconSize(QtCore.QSize(ICON_SIZE, ICON_SIZE))
                button.setToolTip(label)
                button.setAccessibleName(label)
            else:
                button = QtWidgets.QRadioButton(label)
            button.setProperty("choice", value)
            button.setChecked(value == current)
            self._group.addButton(button, index)
            layout.addWidget(button)
            self._values.append(value)
        self._on_change = on_change
        self._group.idToggled.connect(self._toggled)

    def _toggled(self, index, checked):
        if checked:
            self._on_change(self.name, self._values[index])

    def value(self):
        index = self._group.checkedId()
        return self._values[index] if index >= 0 else None

    def choose(self, value):
        """Select `value` as the user would (reports the change)."""
        self._group.button(self._values.index(value)).setChecked(True)

    def set_value(self, value):
        """Show a value that is already in the feature (not reported)."""
        blocker = QtCore.QSignalBlocker(self._group)
        self.choose(value)
        del blocker

    def button(self, value):
        return self._group.button(self._values.index(value))


class TextField:
    """One-line text bound to a string property."""

    def __init__(self, obj, name, on_change):
        self.name = name
        self.widget = QtWidgets.QLineEdit(getattr(obj, name))
        self.widget.setObjectName("OperatorText")
        self.widget.setMinimumWidth(QtGui.QFontMetrics(form_font()).horizontalAdvance(QUANTITY_SAMPLE))
        self._on_change = on_change
        self.widget.editingFinished.connect(lambda: self._on_change(self.name, self.value()))

    def value(self):
        return self.widget.text()

    def set_value(self, text):
        self.widget.setText(text)


class NumberField:
    """Plain number (integer or float property without a unit)."""

    def __init__(self, obj, name, on_change, integer=False):
        self.name = name
        self.widget = QtWidgets.QSpinBox() if integer else QtWidgets.QDoubleSpinBox()
        self.widget.setObjectName("field_" + name)
        if not integer:
            self.widget.setDecimals(4)
        self.widget.setRange(-10 ** 9, 10 ** 9)
        self.widget.setValue(getattr(obj, name))
        self.widget.setFixedWidth(QtGui.QFontMetrics(form_font()).horizontalAdvance(QUANTITY_SAMPLE) + 30)
        self._on_change = on_change
        self.widget.valueChanged.connect(lambda value: self._on_change(self.name, value))

    def value(self):
        return self.widget.value()

    def set_value(self, number):
        blocker = QtCore.QSignalBlocker(self.widget)
        self.widget.setValue(number)
        del blocker


class CheckField:
    """Check box bound to a boolean property."""

    def __init__(self, obj, name, label, on_change):
        self.name = name
        self.widget = QtWidgets.QCheckBox(label)
        self.widget.setObjectName("field_" + name)
        self.widget.setChecked(bool(getattr(obj, name)))
        self._on_change = on_change
        self.widget.toggled.connect(lambda checked: self._on_change(self.name, bool(checked)))

    def value(self):
        return self.widget.isChecked()

    def set_value(self, checked):
        """Show a value set by the operator (not reported as a user change)."""
        blocker = QtCore.QSignalBlocker(self.widget)
        self.widget.setChecked(bool(checked))
        del blocker


class VectorField:
    """X / Y / Z inputs bound to a vector property."""

    def __init__(self, obj, name, on_change):
        self.name = name
        self.widget = QtWidgets.QWidget()
        self.widget.setObjectName("field_" + name)
        layout = QtWidgets.QHBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(LABEL_SPACING)
        vector = getattr(obj, name)
        self.spins = []
        for axis, component in zip("XYZ", (vector.x, vector.y, vector.z)):
            spin = QtWidgets.QDoubleSpinBox()
            spin.setObjectName("field_%s_%s" % (name, axis))
            spin.setRange(-1e9, 1e9)
            spin.setDecimals(4)
            spin.setSingleStep(0.1)
            spin.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)  # three fit on a line
            spin.setPrefix(axis + " ")
            spin.setFixedWidth(QtGui.QFontMetrics(form_font()).horizontalAdvance("X -00.0000") + 14)
            spin.setToolTip("%s component" % axis)
            spin.setValue(component)
            spin.valueChanged.connect(self._changed)
            layout.addWidget(spin)
            self.spins.append(spin)
        self._on_change = on_change

    def _changed(self, _value):
        self._on_change(self.name, self.value())

    def value(self):
        return FreeCAD.Vector(*[spin.value() for spin in self.spins])

    def set_value(self, vector):
        for spin, component in zip(self.spins, (vector.x, vector.y, vector.z)):
            blocker = QtCore.QSignalBlocker(spin)
            spin.setValue(component)
            del blocker


class ReferenceSelector(QtWidgets.QWidget):
    """`[ reference | No selection ] [x]` for one SelectionSlot (handoff 6.6).

    The field shows what is referenced. Clicking it gives it the viewport selection: it is
    then armed (accent border, marker and guidance line) and the next valid pick in the 3D
    view or the tree fills it. A field for many references stays armed and each pick adds
    or removes one element; a field for one reference is replaced by the pick. Hovering
    the field highlights its reference in the 3D view.
    """

    ARMED_MARK = "▸ "

    def __init__(self, slot, empty_text="No selection"):
        super().__init__()
        self.slot = slot
        self._empty_text = empty_text
        self.setObjectName("selector_" + slot.name)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(140)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)
        line = QtWidgets.QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(2)
        self.field = QtWidgets.QPushButton()
        self.field.setFixedHeight(field_height())
        self.field.setObjectName("ReferenceField")
        self.field.setCheckable(True)
        self.field.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.field.setCursor(QtCore.Qt.PointingHandCursor)
        self.field.clicked.connect(self._toggle)
        self._text = ""
        self.clear_button = QtWidgets.QToolButton()
        self.clear_button.setObjectName("ReferenceClear")
        self.clear_button.setText("✕")
        self.clear_button.setAutoRaise(True)
        self.clear_button.setToolTip("Remove the reference")
        self.clear_button.clicked.connect(slot.clear)
        line.addWidget(self.field, 1)
        line.addWidget(self.clear_button)
        outer.addLayout(line)
        self.hint = QtWidgets.QLabel()
        self.hint.setObjectName("ReferenceHint")
        self.hint.setWordWrap(True)
        self.hint.hide()
        outer.addWidget(self.hint)
        slot.changed.connect(self.refresh)
        slot.stateChanged.connect(self.refresh)
        self.refresh()

    def _toggle(self):
        if self.slot.armed:
            self.slot.disarm()
        else:
            self.slot.arm()
        self.refresh()  # a refused arm must not leave the button checked

    def refresh(self):
        slot = self.slot
        armed, empty = slot.armed, not slot.picks
        expected = slot.filter.description
        guidance = ("Pick to add or remove: " if slot.multiple and not empty else "Pick ") + expected
        if armed and empty:
            text = guidance + "\u2026"
        else:
            text = self._empty_text if empty else slot.text()
        self._text = (self.ARMED_MARK if armed else "") + text
        self.field.setChecked(armed)
        self.field.setToolTip(slot.text() or "Click, then pick %s." % expected)
        self.field.setEnabled(slot.enabled)
        self.clear_button.setEnabled(slot.enabled and not empty)
        hint = slot.hint or (guidance + "." if armed and not empty else "")
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        self._restyle(armed, empty, bool(slot.hint))
        side = self.line_height()
        self.clear_button.setFixedSize(side, side)
        self._fit_text()

    def text(self):
        """The full text of the field (the field itself may show it shortened)."""
        return self._text

    def line_height(self):
        """Height of the field line (the guidance note goes under it)."""
        return field_height()

    def _fit_text(self):
        """Show the text, shortened with an ellipsis if the field is too narrow for it."""
        room = self.field.width() - 16  # padding and border of the style sheet
        metrics = QtGui.QFontMetrics(self.field.font())
        self.field.setText(metrics.elidedText(self._text, QtCore.Qt.ElideRight, max(room, 40)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_text()

    def _restyle(self, armed, empty, refused):
        c = pane_colors(self)
        self.field.setStyleSheet(
            "QPushButton#ReferenceField { text-align: left; min-width: 0px; border-radius: 3px;"
            " padding: 2px 5px; border: 1px solid %(f)s; background: %(f)s; color: %(v)s;"
            " font-style: %(i)s; }"
            "QPushButton#ReferenceField:checked { padding: 1px 4px; border: 2px solid %(a)s;"
            " background: %(tint)s; color: %(t)s; font-style: normal; }"
            "QPushButton#ReferenceField:disabled { color: %(m)s; }"
            % {"f": c.field.name(), "v": (c.muted if empty else c.text).name(),
               "i": "italic" if empty else "normal", "a": c.accent.name(),
               "tint": _blend(c.field, c.accent, 0.22).name(), "t": c.text.name(), "m": c.muted.name()})
        self.clear_button.setStyleSheet(
            "QToolButton#ReferenceClear { border: none; background: transparent; color: %(m)s; }"
            "QToolButton#ReferenceClear:hover { color: %(t)s; background: %(f)s; border-radius: 3px; }"
            % {"m": c.muted.name(), "t": c.text.name(), "f": c.field.name()})
        self.hint.setStyleSheet("color: %s;" % (ERROR_COLOR if refused else c.muted.name()))

    def enterEvent(self, event):
        self.slot.broker.highlight(self.slot, True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.slot.broker.highlight(self.slot, False)
        super().leaveEvent(event)


class ReferenceList(QtWidgets.QWidget):
    """A field for many references with the list under it (the edges to fillet, say):
    the field arms picking and sums up ("Pad: 5 edges"); each reference has its own row with
    a cross to remove it, and hovering a row highlights that element in the 3D view. The
    list shows up to MAX_ROWS rows and scrolls beyond."""

    MAX_ROWS = 5

    def __init__(self, slot, empty_text="No selection"):
        super().__init__()
        self.slot = slot
        self.setObjectName("list_" + slot.name)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.selector = ReferenceSelector(slot, empty_text)
        layout.addWidget(self.selector)
        self.rows = QtWidgets.QListWidget()
        self.rows.setObjectName("ReferenceRows")
        self.rows.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.rows.setMouseTracking(True)
        self.rows.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.rows.setFocusPolicy(QtCore.Qt.NoFocus)
        self.rows.itemEntered.connect(lambda item: slot.broker.highlight(slot, True, self.rows.row(item)))
        self.rows.viewport().installEventFilter(self)
        layout.addWidget(self.rows)
        slot.changed.connect(self.refresh)
        self.refresh()

    def line_height(self):
        return self.selector.line_height()

    def refresh(self):
        c = pane_colors()
        self.rows.clear()
        for index, (obj, sub) in enumerate(self.slot.picks):
            item = QtWidgets.QListWidgetItem()
            row = QtWidgets.QWidget()
            line = QtWidgets.QHBoxLayout(row)
            line.setContentsMargins(6, 0, 0, 0)
            line.setSpacing(LABEL_SPACING)
            text = QtWidgets.QLabel(sub or obj.Label)
            text.setToolTip("%s %s" % (obj.Label, sub))
            remove = QtWidgets.QToolButton()
            remove.setObjectName("ReferenceClear")
            remove.setText("\u2715")
            remove.setAutoRaise(True)
            remove.setToolTip("Remove %s" % (sub or obj.Label))
            remove.setStyleSheet(
                "QToolButton { border: none; background: transparent; color: %s; }"
                "QToolButton:hover { color: %s; }" % (c.muted.name(), c.text.name()))
            remove.clicked.connect(lambda _checked=False, i=index: self.slot.remove(i))
            line.addWidget(text, 1)
            line.addWidget(remove)
            item.setSizeHint(QtCore.QSize(0, self.selector.line_height() - 4))
            self.rows.addItem(item)
            self.rows.setItemWidget(item, row)
        count = len(self.slot.picks)
        self.rows.setStyleSheet("QListWidget#ReferenceRows { background: %s; border-radius: 3px; }"
                                % c.field.name())
        row_height = self.selector.line_height() - 4
        self.rows.setFixedHeight(min(count, self.MAX_ROWS) * row_height + (2 if count else 0))
        self.rows.setVisible(count > 0)

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Leave:
            self.slot.broker.highlight(self.slot, False)
        return False


# ---------------------------------------------------------------------- default layout
LINK_TYPES = {"App::PropertyLink": "object", "App::PropertyLinkGlobal": "object",
              "App::PropertyLinkSub": "sub", "App::PropertyLinkSubGlobal": "sub",
              "App::PropertyLinkList": "objects", "App::PropertyLinkSubList": "subs"}


def label_of(name):
    """"TaperAngle" -> "Taper angle", "Length2" -> "Length 2"."""
    words, word = [], ""
    for index, char in enumerate(name):
        boundary = index and (char.isupper() and not name[index - 1].isupper()
                              or char.isdigit() and not name[index - 1].isdigit())
        if boundary:
            words.append(word)
            word = ""
        word += char
    words.append(word)
    return " ".join([words[0]] + [w.lower() if len(w) > 1 and not w.isupper() else w for w in words[1:]])


def field_for(session, name):
    """The field that edits property `name` of the session's object, chosen from the
    property's type, or None for a type with no field."""
    from .selection import ReferenceFilter

    obj, change = session.obj, session.set_property
    type_id = obj.getTypeIdOfProperty(name)
    value = getattr(obj, name)
    if type_id in LINK_TYPES:
        kind = LINK_TYPES[type_id]

        def usable(picked, _sub):
            if picked is obj or obj in picked.OutListRecursive:
                return "%s depends on %s." % (picked.Label, obj.Label)
            return None

        element = "*" if kind in ("sub", "subs") else None
        slot = session.selection.add_slot(name, ReferenceFilter(
            "an object" if element is None else "an object or one of its elements",
            [("App::DocumentObject", element)], usable), multiple=kind in ("objects", "subs"))
        slot.set_link(value)

        def picked(changed):
            if kind == "object":
                link = changed.picks[0][0] if changed.picks else None
            elif kind == "objects":
                link = [o for o, _sub in changed.picks]
            elif kind == "sub":
                link = changed.link_sub()
            else:
                link = changed.link_sub_list()
            change(name, link)

        slot.on_pick = picked
        selector = ReferenceSelector(slot)
        selector.value = lambda: getattr(obj, name)
        return selector
    if isinstance(value, bool):
        return CheckField(obj, name, label_of(name), change)
    if type_id.startswith("App::PropertyEnumeration"):
        choices = [(v, v) for v in obj.getEnumerationsOfProperty(name) if not v.startswith("?")]
        return ChoiceField(name, choices, value, change)
    if isinstance(value, FreeCAD.Units.Quantity):
        unsigned = type_id in ("App::PropertyLength", "App::PropertyArea", "App::PropertyVolume")
        return QuantityField(obj, name, change, 0.0 if unsigned else -1e9)
    if isinstance(value, FreeCAD.Vector):
        return VectorField(obj, name, change)
    if isinstance(value, int):
        return NumberField(obj, name, change, integer=True)
    if isinstance(value, float):
        return NumberField(obj, name, change)
    if isinstance(value, str):
        return TextField(obj, name, change)
    return None


def default_form(session, fields):
    """The layout of an operator without a designed form: one line per declared field.
    `fields` lists property names, or (property, label) pairs. Each field gets FreeCAD's
    own description of the property as its tooltip. Returns (form, group, {property: field})."""
    form = OperatorForm()
    group = form.add_group()
    made = {}
    for entry in fields:
        name, label = entry if isinstance(entry, tuple) else (entry, label_of(entry))
        field = field_for(session, name)
        if field is None:
            FreeCAD.Console.PrintLog("Operator Pane: no field for %s (%s)\n"
                                     % (name, session.obj.getTypeIdOfProperty(name)))
            continue
        widget = getattr(field, "widget", field)
        help_text = session.obj.getDocumentationOfProperty(name)
        if help_text:
            widget.setToolTip(help_text)
        if isinstance(field, CheckField):
            field.widget.setText(label)
            group.add_line(widget)
        else:
            group.add_line((label, widget))
        made[name] = field
    return form, group, made
