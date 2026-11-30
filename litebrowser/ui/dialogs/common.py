"""Shared dialog chrome: the stylesheet hook and one calm button vocabulary.

A dialog used to end in a row of five to seven look-alike push buttons, so the
single action the dialog exists for was impossible to spot. Every dialog now
builds its bottom row through :func:`dialog_footer`: the job's own action on the
right, at most two secondary verbs beside it, and every occasional verb folded
into one "⋯ More" overflow menu. The four roles below map onto object names the
theme paints (``theme.py``, section 6.7), so a dialog can no longer invent its
own button look.
"""

from litebrowser.qt import QtWidgets

# Role -> object name the theme paints. Add a role only together with its QSS.
ROLE_OBJECT_NAMES = {
    "primary": "PrimaryButton",
    "ghost": "GhostButton",
    "quiet": "QuietButton",
    "danger": "DangerButton",
}


def _stylesheet(parent):
    return getattr(parent, "_dialog_stylesheet", lambda: "")()


def role_button(text: str, role: str = "ghost", tooltip: str = "") -> QtWidgets.QPushButton:
    """One button in the shared dialog vocabulary."""
    button = QtWidgets.QPushButton(text)
    button.setObjectName(ROLE_OBJECT_NAMES.get(role, ROLE_OBJECT_NAMES["ghost"]))
    if tooltip:
        button.setToolTip(tooltip)
    button.setAccessibleName(tooltip or text)
    return button


def primary_button(text: str, tooltip: str = "") -> QtWidgets.QPushButton:
    """The one action this dialog exists for (accent-filled, takes Enter)."""
    return role_button(text, "primary", tooltip)


def ghost_button(text: str, tooltip: str = "") -> QtWidgets.QPushButton:
    """A secondary verb that is worth keeping visible."""
    return role_button(text, "ghost", tooltip)


def quiet_button(text: str, tooltip: str = "") -> QtWidgets.QPushButton:
    """Borderless variant: Close, overflow menus, glyph-only controls."""
    return role_button(text, "quiet", tooltip)


def danger_button(text: str, tooltip: str = "") -> QtWidgets.QPushButton:
    """A destructive verb — tinted, never filled, so it cannot be the reflex."""
    return role_button(text, "danger", tooltip)


def icon_button(glyph: str, tooltip: str = "") -> QtWidgets.QPushButton:
    """Square borderless glyph button for actions that belong to a list row.

    Row-level verbs (unsubscribe, remove, refresh) read as part of the list they
    act on instead of adding another look-alike box next to the real actions.
    """
    button = quiet_button(glyph, tooltip)
    button.setProperty("compactIcon", True)
    button.setFixedSize(34, 34)
    return button


def more_menu(
    entries,
    label: str = "⋯  More",
    tooltip: str = "Everything else this dialog can do",
) -> QtWidgets.QPushButton:
    """Fold the occasional verbs into one overflow menu button.

    ``entries`` is a sequence of ``(label, callback)`` pairs; ``(None, None)``
    draws a separator, which is how the destructive verbs stay apart from the
    safe ones.
    """
    button = ghost_button(label, tooltip)
    menu = QtWidgets.QMenu(button)
    menu.setObjectName("DialogOverflowMenu")
    for text, callback in entries:
        if not text:
            menu.addSeparator()
            continue
        action = menu.addAction(text)
        if callback is not None:
            action.triggered.connect(lambda _checked=False, run=callback: run())
    # Keep Qt ownership/modal membership intact. A parentless popup can be
    # blocked by an active modal dialog and does not inherit its stylesheet.
    button._overflow_menu = menu
    button.setMenu(menu)
    menu.aboutToShow.connect(lambda: menu.setStyleSheet(button.window().styleSheet()))
    return button


def menu_action(button: QtWidgets.QPushButton, label: str):
    """The ``QAction`` behind ``label`` in a :func:`more_menu` button, else ``None``.

    Menu verbs carry state too: "Sign out" in a card with no account signed in
    still has to grey out, and this is how the owner of the button reaches it.
    """
    menu = button.menu()
    if menu is None:
        return None
    for action in menu.actions():
        if action.text() == label:
            return action
    return None


def dialog_footer(
    layout,
    *,
    primary: QtWidgets.QPushButton | None = None,
    secondary=(),
    menu=(),
    close=True,
    close_label: str = "Close",
    default: bool = True,
) -> QtWidgets.QHBoxLayout:
    """Build the single bottom row every dialog ends with.

    ``primary``   the action the dialog exists for (right-aligned, accent-filled).
    ``secondary`` widgets worth keeping visible, on the left — rarely more than two.
    ``menu``      ``(label, callback)`` pairs folded into the "⋯ More" menu.
    ``close``     ``True`` for the plain Close button, ``False`` to omit it, a
                  widget to place your own, or a callable to run instead of the
                  dialog's default dismiss.
    ``default``   hand the Enter key to the primary action (turn it off when a
                  text field in the dialog owns Enter — e.g. subscribing to a feed).
    """
    row = QtWidgets.QHBoxLayout()
    row.setSpacing(8)
    for widget in secondary:
        row.addWidget(widget)
    row.addStretch(1)
    if menu:
        row.addWidget(more_menu(menu))
    if primary is not None:
        if default:
            primary.setDefault(True)
        row.addWidget(primary)
    if close:
        if isinstance(close, QtWidgets.QWidget):
            row.addWidget(close)
        else:
            close_button = quiet_button(close_label, "Close this dialog (Esc)")
            if callable(close):
                close_button.clicked.connect(close)
            else:
                host = layout.parentWidget()
                dismiss = getattr(host, "reject", None) if host is not None else None
                close_button.clicked.connect(dismiss or (host.close if host else (lambda: None)))
            row.addWidget(close_button)
    layout.addLayout(row)
    return row


# ---------------------------------------------------------------------------
# Mei's own message dialog — the replacement for a default QMessageBox.
# ---------------------------------------------------------------------------

_STANDARD_BUTTONS = (
    # Qt's standard-button bit order, so a row reads like the native prompt did.
    ("Ok", "OK"),
    ("Save", "Save"),
    ("SaveAll", "Save all"),
    ("Open", "Open"),
    ("Yes", "Yes"),
    ("YesToAll", "Yes to all"),
    ("No", "No"),
    ("NoToAll", "No to all"),
    ("Abort", "Abort"),
    ("Retry", "Retry"),
    ("Ignore", "Ignore"),
    ("Close", "Close"),
    ("Cancel", "Cancel"),
    ("Discard", "Discard"),
    ("Help", "Help"),
    ("Apply", "Apply"),
    ("Reset", "Reset"),
    ("RestoreDefaults", "Restore defaults"),
)

# Buttons that answer a refusal when the caller marked no default.
_REJECT_ROLES = ("No", "NoToAll", "Cancel", "Abort", "Close", "Discard")


def message_dialog(parent, title, text, buttons=None, default=None):
    """The styled replacement for a static ``QMessageBox`` prompt.

    One calm surface instead of the Windows message box: a serif title
    (``DialogTitle``), the caller's message, and the button row with the brass
    primary on the button the caller marked as default. The dialog opens with
    the shared dialog motion (``prefs.motion_duration_ms(..., "dialog")`` — a
    short slide and fade, instant under Reduced/System motion).

    Returns the ``QMessageBox.StandardButton`` that closed it. Esc and the
    window close button answer the default button, or the first refusal
    ("No", "Cancel", …) when the caller marked none — the same answers the
    native prompt gave, so call sites keep their semantics.
    """
    from litebrowser.core import prefs as _prefs
    from litebrowser.qt import QtCore, QtGui, QtWidgets as _QtWidgets

    sb = _QtWidgets.QMessageBox.StandardButton
    if buttons is None:
        buttons = sb.Ok
    if default is None:
        default = sb.NoButton

    safe_parent = parent if isinstance(parent, _QtWidgets.QWidget) else None
    base = getattr(parent, "base_dir", None) or getattr(parent, "profile_dir", None)
    if not base and safe_parent is not None:
        # Pages live inside the shell and the profile sits on an ancestor. A
        # None here once reached prefs.get_accent(None) and the TypeError took
        # the whole app down inside a Qt slot ("Apply UI preferences" closed
        # the browser) — walk up instead of giving up.
        node = safe_parent.parentWidget()
        hops = 0
        while node is not None and hops < 32:
            base = getattr(node, "base_dir", None) or getattr(node, "profile_dir", None)
            if base:
                break
            node = node.parentWidget()
            hops += 1

    dlg = _QtWidgets.QDialog(safe_parent)
    dlg.setWindowTitle(title)
    dlg.setModal(True)
    # Centered on the parent (Qt does this for a child dialog) and never wider
    # than it: the old prompt could run past the parent's right edge on a
    # narrow window.
    min_width = 420
    if safe_parent is not None and 0 < safe_parent.width() < min_width + 24:
        min_width = max(300, safe_parent.width() - 24)
    dlg.setMinimumWidth(min_width)

    style = _stylesheet(parent) if safe_parent is not None else ""
    if not style:
        from litebrowser.ui import theme as _theme

        # Same paper AND the same accent as the workspaces behind the dialog:
        # without the accent the fallback palette drew the primary sage. And a
        # styling hiccup must never kill a dialog — worst case it opens plain.
        try:
            accent = _prefs.get_accent(base) if base else "brass"
            style = _theme.dialog_qss(_theme.resolved_mode(base), accent)
        except Exception:
            style = ""
    dlg.setStyleSheet(style)

    layout = _QtWidgets.QVBoxLayout(dlg)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)

    title_label = _QtWidgets.QLabel(title)
    title_label.setObjectName("DialogTitle")
    title_font = QtGui.QFont("Segoe UI")
    title_font.setPointSize(15)
    title_font.setWeight(QtGui.QFont.Weight.DemiBold)
    title_label.setFont(title_font)
    layout.addWidget(title_label)

    body = _QtWidgets.QLabel(text)
    body.setWordWrap(True)
    body.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
    layout.addWidget(body)

    present = [(name, label) for name, label in _STANDARD_BUTTONS if buttons & getattr(sb, name, 0)]
    if not present:
        present = [("Ok", "OK")]

    primary_name = None
    if default != sb.NoButton:
        for name, _label in present:
            if getattr(sb, name) == default:
                primary_name = name
    if primary_name is None:
        primary_name = present[0][0]

    chosen = {"code": None}

    def _finish(name):
        chosen["code"] = getattr(sb, name)
        dlg.done(int(chosen["code"]))

    row = _QtWidgets.QHBoxLayout()
    row.setSpacing(8)
    for name, label in present:
        if name == primary_name:
            continue
        button = role_button(label, "ghost")
        button.clicked.connect(lambda _checked=False, n=name: _finish(n))
        row.addWidget(button)
    row.addStretch(1)
    for name, label in present:
        if name != primary_name:
            continue
        button = role_button(label, "primary")
        button.setDefault(True)
        button.clicked.connect(lambda _checked=False, n=name: _finish(n))
        row.addWidget(button)
    layout.addLayout(row)

    duration = _prefs.motion_duration_ms(base, "dialog")
    if duration > 0:
        dlg.setWindowOpacity(0.0)

        def _animate():
            try:
                anim = QtCore.QVariantAnimation(dlg)
                anim.setStartValue(0.0)
                anim.setEndValue(1.0)
                anim.setDuration(duration)
                anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
                start = dlg.pos() + QtCore.QPoint(0, -8)

                def _tick(value):
                    try:
                        t = float(value)
                        dlg.setWindowOpacity(t)
                        dlg.move(start + QtCore.QPoint(0, int(round(8 * t))))
                    except RuntimeError:
                        pass  # the dialog is already gone

                anim.valueChanged.connect(_tick)
                anim.finished.connect(anim.deleteLater)
                dlg._open_animation = anim
                anim.start()
            except RuntimeError:
                pass  # the dialog is already gone

        QtCore.QTimer.singleShot(0, _animate)

    dlg.exec()
    if chosen["code"] is not None:
        return chosen["code"]
    # Esc or the window close button: the caller's default, else the first
    # refusal in the row, else the first button — the native prompt's answers.
    if default != sb.NoButton and any(getattr(sb, name) == default for name, _label in present):
        return default
    for name, _label in present:
        if name in _REJECT_ROLES:
            return getattr(sb, name)
    return getattr(sb, present[0][0])
