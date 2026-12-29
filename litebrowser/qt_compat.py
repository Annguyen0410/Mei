"""PyQt5 -> PyQt6 compatibility shim.

Import this module BEFORE any PyQt5 imports (via litebrowser/__init__.py).
It redirects PyQt5 module names to PyQt6 through sys.modules and
monkey-patches enum / API differences so existing PyQt5-style code
works unchanged.

When PyQt6 is not installed the module is a harmless no-op and the
original PyQt5 packages are used as-is.
"""
import os
import sys
import types

PYQT6 = False

try:
    import PyQt6.QtCore
    import PyQt6.QtGui
    import PyQt6.QtNetwork
    import PyQt6.QtPrintSupport
    import PyQt6.QtWebEngineCore
    import PyQt6.QtWebEngineWidgets
    import PyQt6.QtWidgets
    PYQT6 = True
except ImportError:
    # PyQt5-only environment: the legacy path below is what runs.
    PYQT6 = False

if PYQT6:
    # ------------------------------------------------------------------
    # 1. Redirect all "from PyQt5.X import ..." to PyQt6 equivalents
    # ------------------------------------------------------------------
    # We use plain assignment (not setdefault) so this wins even if the
    # PyInstaller frozen loader pre-populated a bogus PyQt5 entry. This shim
    # module itself is imported from ``litebrowser/__init__.py`` before any
    # `from PyQt5.*` import in the package runs.
    import PyQt6
    try:
        import PyQt6.QtWebChannel
        _qt_webchannel = PyQt6.QtWebChannel
    except ImportError:  # PyQt6-WebChannel not installed – not fatal
        _qt_webchannel = None

    _aliases = [
        ("PyQt5", PyQt6),
        ("PyQt5.QtCore", PyQt6.QtCore),
        ("PyQt5.QtWidgets", PyQt6.QtWidgets),
        ("PyQt5.QtGui", PyQt6.QtGui),
        ("PyQt5.QtNetwork", PyQt6.QtNetwork),
        ("PyQt5.QtPrintSupport", PyQt6.QtPrintSupport),
        ("PyQt5.QtWebEngineCore", PyQt6.QtWebEngineCore),
    ]
    if _qt_webchannel is not None:
        _aliases.append(("PyQt5.QtWebChannel", _qt_webchannel))
    for alias, real in _aliases:
        sys.modules[alias] = real

    # QShortcut moved from QtWidgets -> QtGui in PyQt6; re-export so old imports work
    from PyQt6.QtGui import QShortcut as _QShortcut
    if not hasattr(PyQt6.QtWidgets, "QShortcut"):
        PyQt6.QtWidgets.QShortcut = _QShortcut

    # WebEngine: several classes moved from QtWebEngineWidgets -> QtWebEngineCore
    _wew = types.ModuleType("PyQt5.QtWebEngineWidgets")
    _wew.__package__ = "PyQt5"
    from PyQt6.QtWebEngineCore import (
        QWebEnginePage,
        QWebEngineProfile,
        QWebEngineScript,
        QWebEngineSettings,
        QWebEngineUrlRequestInterceptor,
    )
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    _wew.QWebEngineView = QWebEngineView
    _wew.QWebEngineProfile = QWebEngineProfile
    _wew.QWebEngineSettings = QWebEngineSettings
    _wew.QWebEnginePage = QWebEnginePage
    _wew.QWebEngineUrlRequestInterceptor = QWebEngineUrlRequestInterceptor
    # In PyQt5 layout QWebEngineScript lives in QtWebEngineWidgets, so re-export it
    # on the shim so existing "from PyQt5.QtWebEngineWidgets import QWebEngineScript"
    # keeps working when we are actually running on PyQt6.
    _wew.QWebEngineScript = QWebEngineScript
    sys.modules["PyQt5.QtWebEngineWidgets"] = _wew

    # ------------------------------------------------------------------
    # 2. Monkey-patch old-style enum access onto Qt classes
    # ------------------------------------------------------------------
    from PyQt6.QtCore import Qt

    def _patch(cls, mapping):
        for old, new in mapping.items():
            if not hasattr(cls, old):
                setattr(cls, old, new)

    def _patch_enum(cls, enum_name, names=None):
        """Expose a scoped Qt6 enum's members under their Qt5 names.

        Missing members are not cosmetic: PyQt6 turns an AttributeError raised
        inside a reimplemented virtual (``itemChange``, ``paintEvent``…) into
        ``qFatal``, so the whole application aborts instead of logging. Listing
        every member of the enum (rather than the handful in use today) keeps
        the PyQt5 surface complete for code added later.
        """
        enum = getattr(cls, enum_name, None)
        if enum is None:
            return
        for name in (names if names is not None else dir(enum)):
            if name.startswith("_"):
                continue
            value = getattr(enum, name, None)
            # Members only. ``dir()`` of a scoped enum is members today, but a
            # future PyQt that adds descriptors (name/value) must not have them
            # pasted onto the widget class.
            if isinstance(enum, type) and not isinstance(value, enum):
                continue
            if value is not None:
                _patch(cls, {name: value})

    _patch(Qt, {
        # Orientation
        "Horizontal": Qt.Orientation.Horizontal,
        "Vertical": Qt.Orientation.Vertical,
        # AlignmentFlag
        "AlignCenter": Qt.AlignmentFlag.AlignCenter,
        "AlignLeft": Qt.AlignmentFlag.AlignLeft,
        "AlignRight": Qt.AlignmentFlag.AlignRight,
        "AlignTop": Qt.AlignmentFlag.AlignTop,
        "AlignBottom": Qt.AlignmentFlag.AlignBottom,
        "AlignHCenter": Qt.AlignmentFlag.AlignHCenter,
        "AlignVCenter": Qt.AlignmentFlag.AlignVCenter,
        # MouseButton
        "LeftButton": Qt.MouseButton.LeftButton,
        "RightButton": Qt.MouseButton.RightButton,
        "NoButton": Qt.MouseButton.NoButton,
        "MiddleButton": Qt.MouseButton.MiddleButton,
        # CursorShape
        "PointingHandCursor": Qt.CursorShape.PointingHandCursor,
        "CrossCursor": Qt.CursorShape.CrossCursor,
        "OpenHandCursor": Qt.CursorShape.OpenHandCursor,
        "ArrowCursor": Qt.CursorShape.ArrowCursor,
        # Key
        "Key_Return": Qt.Key.Key_Return,
        "Key_Enter": Qt.Key.Key_Enter,
        "Key_Escape": Qt.Key.Key_Escape,
        # ItemDataRole
        "UserRole": Qt.ItemDataRole.UserRole,
        # ContextMenuPolicy
        "CustomContextMenu": Qt.ContextMenuPolicy.CustomContextMenu,
        # ScrollBarPolicy
        "ScrollBarAlwaysOff": Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        # FocusPolicy
        "NoFocus": Qt.FocusPolicy.NoFocus,
        "StrongFocus": Qt.FocusPolicy.StrongFocus,
        "ClickFocus": Qt.FocusPolicy.ClickFocus,
        # WindowType / WindowState
        "Popup": Qt.WindowType.Popup,
        "FramelessWindowHint": Qt.WindowType.FramelessWindowHint,
        "WindowDoesNotAcceptFocus": Qt.WindowType.WindowDoesNotAcceptFocus,
        "WindowMinimized": Qt.WindowState.WindowMinimized,
        "WindowMaximized": Qt.WindowState.WindowMaximized,
        # AspectRatioMode
        "KeepAspectRatio": Qt.AspectRatioMode.KeepAspectRatio,
        # TransformationMode
        "SmoothTransformation": Qt.TransformationMode.SmoothTransformation,
        # GlobalColor
        "white": Qt.GlobalColor.white,
        "black": Qt.GlobalColor.black,
        # PenStyle / PenCapStyle / PenJoinStyle
        "NoPen": Qt.PenStyle.NoPen,
        "SolidLine": Qt.PenStyle.SolidLine,
        "RoundCap": Qt.PenCapStyle.RoundCap,
        "RoundJoin": Qt.PenJoinStyle.RoundJoin,
        # CheckState
        "Checked": Qt.CheckState.Checked,
        "Unchecked": Qt.CheckState.Unchecked,
        # ItemFlag
        "ItemIsUserCheckable": Qt.ItemFlag.ItemIsUserCheckable,
        "NoItemFlags": Qt.ItemFlag(0),
        # WidgetAttribute
        "WA_Hover": Qt.WidgetAttribute.WA_Hover,
    })

    # EasingCurve
    from PyQt6.QtCore import QEasingCurve
    if hasattr(QEasingCurve, "Type"):
        for name in ("Linear", "InQuad", "OutQuad", "InOutQuad", "OutCubic", "InCubic", "InOutCubic"):
            val = getattr(QEasingCurve.Type, name, None)
            if val is not None:
                _patch(QEasingCurve, {name: val})

    # QAbstractAnimation
    from PyQt6.QtCore import QAbstractAnimation
    if hasattr(QAbstractAnimation, "State"):
        for name in ("Stopped", "Paused", "Running"):
            val = getattr(QAbstractAnimation.State, name, None)
            if val is not None:
                _patch(QAbstractAnimation, {name: val})

    # QFrame
    from PyQt6.QtWidgets import QFrame
    if hasattr(QFrame, "Shape"):
        _patch(QFrame, {"NoFrame": QFrame.Shape.NoFrame})

    # TextInteractionFlags
    if hasattr(Qt, "TextInteractionFlag"):
        _patch(Qt, {"TextSelectableByMouse": Qt.TextInteractionFlag.TextSelectableByMouse})

    # TextFormat (Qt.RichText / Qt.PlainText / Qt.AutoText / Qt.MarkdownText)
    if hasattr(Qt, "TextFormat"):
        for _name in ("RichText", "PlainText", "AutoText", "MarkdownText"):
            _val = getattr(Qt.TextFormat, _name, None)
            if _val is not None:
                _patch(Qt, {_name: _val})

    # --- Flatten-every-remaining-enum safety net ---------------------------
    # PyQt6 moved most Qt.* scoped enums into nested enum classes (e.g.
    # Qt.TextFormat.RichText replaces Qt.RichText). Any value we forget to
    # patch above raises AttributeError at first use and, in a windowed EXE,
    # the whole app silently exits. To make that failure mode *impossible*
    # we sweep every nested enum on Qt and re-export its members at the top
    # level when the name isn't already taken. This is idempotent and only
    # adds attributes; it never overrides real ones.
    try:
        import enum as _enum
        for _attr_name in dir(Qt):
            _attr = getattr(Qt, _attr_name, None)
            if not isinstance(_attr, type):
                continue
            if not issubclass(_attr, _enum.Enum):
                continue
            for _member in _attr:
                if not hasattr(Qt, _member.name):
                    try:
                        setattr(Qt, _member.name, _member)
                    except (AttributeError, TypeError):
                        # A read-only enum member is already exposed correctly.
                        continue
    except Exception:
        # justified: this runs at import time before logging is configured; a
        # partial enum shim must never abort interpreter startup.
        pass

    # ApplicationAttribute – may not exist in all Qt6 builds
    if hasattr(Qt, "ApplicationAttribute"):
        for name in ("AA_UseSoftwareOpenGL", "AA_ShareOpenGLContexts",
                      "AA_UseDesktopOpenGL", "AA_UseOpenGLES"):
            val = getattr(Qt.ApplicationAttribute, name, None)
            if val is not None and not hasattr(Qt, name):
                setattr(Qt, name, val)

    # --- QStyle ---
    from PyQt6.QtWidgets import QStyle
    if hasattr(QStyle, "StandardPixmap"):
        for name in ("SP_ArrowBack", "SP_ArrowForward", "SP_BrowserReload",
                      "SP_DirHomeIcon", "SP_DialogCloseButton",
                      "SP_FileDialogContentsView", "SP_MessageBoxInformation",
                      "SP_MessageBoxWarning", "SP_ComputerIcon"):
            val = getattr(QStyle.StandardPixmap, name, None)
            if val is not None:
                _patch(QStyle, {name: val})

    # --- QLineEdit ---
    from PyQt6.QtWidgets import QLineEdit
    _patch(QLineEdit, {
        "Password": QLineEdit.EchoMode.Password,
        "Normal": QLineEdit.EchoMode.Normal,
    })
    if hasattr(QLineEdit, "ActionPosition"):
        _patch(QLineEdit, {"LeadingPosition": QLineEdit.ActionPosition.LeadingPosition,
                           "TrailingPosition": QLineEdit.ActionPosition.TrailingPosition})

    # --- QToolButton ---
    from PyQt6.QtWidgets import QToolButton
    if hasattr(QToolButton, "ToolButtonPopupMode"):
        _patch(QToolButton, {"InstantPopup": QToolButton.ToolButtonPopupMode.InstantPopup})

    # --- QSizePolicy ---
    from PyQt6.QtWidgets import QSizePolicy
    _patch(QSizePolicy, {
        "Expanding": QSizePolicy.Policy.Expanding,
        "Preferred": QSizePolicy.Policy.Preferred,
        "Fixed": QSizePolicy.Policy.Fixed,
        "Minimum": QSizePolicy.Policy.Minimum,
        "Maximum": QSizePolicy.Policy.Maximum,
        "MinimumExpanding": QSizePolicy.Policy.MinimumExpanding,
        "Ignored": QSizePolicy.Policy.Ignored,
    })

    # --- QMessageBox ---
    from PyQt6.QtWidgets import QMessageBox
    # Every standard button, not just the three above: QMessageBox.Cancel and
    # friends are used to compose confirmation prompts in the session and
    # profile dialogs.
    _patch_enum(QMessageBox, "StandardButton")
    _patch_enum(QMessageBox, "Icon")
    _patch_enum(QMessageBox, "ButtonRole")

    # --- QDialog ---
    from PyQt6.QtWidgets import QDialog
    _patch(QDialog, {
        "Accepted": QDialog.DialogCode.Accepted,
        "Rejected": QDialog.DialogCode.Rejected,
    })

    # --- QFont ---
    from PyQt6.QtGui import QFont
    _patch(QFont, {
        "Bold": QFont.Weight.Bold,
        "DemiBold": QFont.Weight.DemiBold,
    })
    _patch_enum(QFont, "SpacingType")
    _patch_enum(QFont, "StyleStrategy")
    _patch_enum(QFont, "StyleHint")

    # --- QTextCursor ---
    # QTextCursor.MoveAnchor / KeepAnchor are Qt5 spellings of MoveMode
    # members; the note find bar and wiki-link insertion both rely on them.
    from PyQt6.QtGui import QTextCursor as _QTextCursor
    _patch_enum(_QTextCursor, "MoveMode")
    _patch_enum(_QTextCursor, "SelectionType")

    # --- QPainter ---
    from PyQt6.QtGui import QPainter
    if hasattr(QPainter, "RenderHint"):
        _patch(QPainter, {"Antialiasing": QPainter.RenderHint.Antialiasing})

    # --- QCalendarWidget ---
    from PyQt6.QtWidgets import QCalendarWidget
    if hasattr(QCalendarWidget, "VerticalHeaderFormat"):
        _patch(QCalendarWidget, {
            "NoVerticalHeader": QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader,
        })

    # --- QGraphicsView ---
    from PyQt6.QtWidgets import QGraphicsView
    _patch(QGraphicsView, {
        "NoDrag": QGraphicsView.DragMode.NoDrag,
        "ScrollHandDrag": QGraphicsView.DragMode.ScrollHandDrag,
    })
    if hasattr(QGraphicsView, "ViewportAnchor"):
        _patch(QGraphicsView, {"AnchorUnderMouse": QGraphicsView.ViewportAnchor.AnchorUnderMouse})
    if hasattr(QGraphicsView, "ViewportUpdateMode"):
        _patch(QGraphicsView, {"FullViewportUpdate": QGraphicsView.ViewportUpdateMode.FullViewportUpdate})

    # --- QGraphicsItem / QGraphicsRectItem ---
    from PyQt6.QtWidgets import QGraphicsItem
    # Flags are what callers pass to setFlags(); changes are what a subclass
    # receives in itemChange(). Both used to be flat class attributes in Qt5.
    # ItemPositionHasChanged lives in GraphicsItemChange, was never patched, and
    # its absence aborted the app the first time a sticky card was created.
    _patch_enum(QGraphicsItem, "GraphicsItemFlag")
    _patch_enum(QGraphicsItem, "GraphicsItemChange")
    # QGraphicsRectItem inherits QGraphicsItem, so the members above are visible
    # on every item subclass without patching each of them.

    # --- QListWidget / QAbstractItemView ---
    from PyQt6.QtWidgets import QAbstractItemView, QListWidget
    for _view_cls in (QAbstractItemView, QListWidget):
        _patch_enum(_view_cls, "DragDropMode")
        _patch_enum(_view_cls, "SelectionMode")
        _patch_enum(_view_cls, "SelectionBehavior")
        _patch_enum(_view_cls, "EditTrigger")
        _patch_enum(_view_cls, "ScrollMode")

    # --- QCompleter ---
    from PyQt6.QtWidgets import QCompleter
    _patch_enum(QCompleter, "CompletionMode")

    # --- QIODevice ---
    from PyQt6.QtCore import QIODevice
    _patch_enum(QIODevice, "OpenModeFlag")
    _patch_enum(QIODevice, "OpenMode")

    # --- QNetworkProxy ---
    from PyQt6.QtNetwork import QNetworkProxy
    if hasattr(QNetworkProxy, "ProxyType"):
        for name in ("NoProxy", "DefaultProxy", "Socks5Proxy", "HttpProxy",
                      "HttpCachingProxy", "FtpCachingProxy"):
            val = getattr(QNetworkProxy.ProxyType, name, None)
            if val is not None:
                _patch(QNetworkProxy, {name: val})

    # --- QPrinter ---
    from PyQt6.QtPrintSupport import QPrinter
    if hasattr(QPrinter, "PrinterMode"):
        for name in ("HighResolution", "ScreenResolution"):
            val = getattr(QPrinter.PrinterMode, name, None)
            if val is not None:
                _patch(QPrinter, {name: val})

    # ------------------------------------------------------------------
    # 3. WebEngine API compat
    # ------------------------------------------------------------------

    # QWebEngineSettings – attribute enums
    if hasattr(QWebEngineSettings, "WebAttribute"):
        for name in dir(QWebEngineSettings.WebAttribute):
            if name.startswith("_"):
                continue
            _patch(QWebEngineSettings, {name: getattr(QWebEngineSettings.WebAttribute, name)})

    # QWebEngineProfile – cookie / cache enums
    if hasattr(QWebEngineProfile, "PersistentCookiesPolicy"):
        for name in ("NoPersistentCookies", "ForcePersistentCookies", "AllowPersistentCookies"):
            val = getattr(QWebEngineProfile.PersistentCookiesPolicy, name, None)
            if val is not None:
                _patch(QWebEngineProfile, {name: val})
    if hasattr(QWebEngineProfile, "HttpCacheType"):
        for name in ("MemoryHttpCache", "DiskHttpCache", "NoCache"):
            val = getattr(QWebEngineProfile.HttpCacheType, name, None)
            if val is not None:
                _patch(QWebEngineProfile, {name: val})

    # QWebEngineProfile.defaultProfile() – removed in Qt6
    if not hasattr(QWebEngineProfile, "defaultProfile"):
        _compat_dp = [None]
        def _default_profile():
            if _compat_dp[0] is None:
                _compat_dp[0] = QWebEngineProfile()
            return _compat_dp[0]
        QWebEngineProfile.defaultProfile = _default_profile

    # QWebEnginePage – permission enums (deprecated but present in Qt 6.8)
    if hasattr(QWebEnginePage, "PermissionPolicy"):
        for name in ("PermissionGrantedByUser", "PermissionDeniedByUser", "PermissionUnknown"):
            val = getattr(QWebEnginePage.PermissionPolicy, name, None)
            if val is not None:
                _patch(QWebEnginePage, {name: val})
    if hasattr(QWebEnginePage, "Feature"):
        for name in ("Geolocation", "MediaAudioCapture", "MediaVideoCapture",
                      "MediaAudioVideoCapture", "DesktopAudioVideoCapture",
                      "DesktopVideoCapture", "Notifications"):
            val = getattr(QWebEnginePage.Feature, name, None)
            if val is not None:
                _patch(QWebEnginePage, {name: val})

    # QWebEngineDownloadRequest (was QWebEngineDownloadItem in Qt5)
    try:
        from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest
        if hasattr(QWebEngineDownloadRequest, "DownloadState"):
            for name in ("DownloadCompleted", "DownloadCancelled", "DownloadInterrupted",
                          "DownloadRequested", "DownloadInProgress"):
                val = getattr(QWebEngineDownloadRequest.DownloadState, name, None)
                if val is not None:
                    _patch(QWebEngineDownloadRequest, {name: val})
        if not hasattr(QWebEngineDownloadRequest, "setPath"):
            def _set_download_path(self, path):
                self.setDownloadDirectory(os.path.dirname(os.path.abspath(path)))
                self.setDownloadFileName(os.path.basename(path))
            QWebEngineDownloadRequest.setPath = _set_download_path
    except ImportError:
        # justified: the binding may not expose QWebEngineDownloadRequest at
        # all; the download paths then use the Qt6-native accessors directly.
        pass

    # ------------------------------------------------------------------
    # 4. exec_() compat – PyQt6 only has exec(); add exec_() alias
    # ------------------------------------------------------------------
    # Do NOT assign QDialog.exec_ = QDialog.exec — SIP treats exec specially
    # and dlg.exec_() raises: TypeError: exec(self): first argument of unbound
    # method must have type 'QDialog'. Wrappers call .exec() on the instance.
    from PyQt6.QtWidgets import QApplication
    if not hasattr(QApplication, "exec_"):
        def _qapp_exec_(self):
            return self.exec()

        QApplication.exec_ = _qapp_exec_

    if not hasattr(QDialog, "exec_"):
        def _qdialog_exec_(self):
            return self.exec()

        QDialog.exec_ = _qdialog_exec_

    # QMenu inherits QWidget, not QDialog - it needs its own exec_ alias
    # (right-click context menus call menu.exec_(pos) everywhere).
    from PyQt6.QtWidgets import QMenu
    if not hasattr(QMenu, "exec_"):
        def _qmenu_exec_(self, *args):
            return self.exec(*args)

        QMenu.exec_ = _qmenu_exec_

    # --- QEvent (QtCore) – the Type enum members used across the app ---
    from PyQt6.QtCore import QEvent as _QEvent6
    if hasattr(_QEvent6, "Type"):
        for name in ("MouseButtonDblClick", "MouseButtonRelease", "MouseButtonPress",
                      "KeyPress", "KeyRelease", "Resize", "Close", "WindowActivate",
                      "HoverMove", "MouseMove", "Leave", "Enter", "Paint", "Show"):
            val = getattr(_QEvent6.Type, name, None)
            if val is not None:
                _patch(_QEvent6, {name: val})

    # --- QWebEngineScript – injection point / world enums ---
    from PyQt6.QtWebEngineCore import QWebEngineScript as _QWEScript6
    if hasattr(_QWEScript6, "InjectionPoint"):
        for name in ("DocumentCreation", "DocumentReady", "Deferred"):
            val = getattr(_QWEScript6.InjectionPoint, name, None)
            if val is not None:
                _patch(_QWEScript6, {name: val})
    if hasattr(_QWEScript6, "ScriptWorldId"):
        for name in ("MainWorld", "ApplicationWorld", "UserWorld"):
            val = getattr(_QWEScript6.ScriptWorldId, name, None)
            if val is not None:
                _patch(_QWEScript6, {name: val})

    # --- QWebEnginePage – web actions (hard reload etc.) ---
    if hasattr(QWebEnginePage, "WebAction"):
        for name in ("ReloadAndBypassCache", "Reload", "Back", "Forward", "Stop"):
            val = getattr(QWebEnginePage.WebAction, name, None)
            if val is not None:
                _patch(QWebEnginePage, {name: val})

    # --- QSystemTrayIcon – activation reason / message icon ---
    from PyQt6.QtWidgets import QSystemTrayIcon as _Tray6
    if hasattr(_Tray6, "ActivationReason"):
        for name in ("Trigger", "DoubleClick", "MiddleClick", "Context", "Unknown"):
            val = getattr(_Tray6.ActivationReason, name, None)
            if val is not None:
                _patch(_Tray6, {name: val})
    if hasattr(_Tray6, "MessageIcon"):
        for name in ("Information", "Warning", "Critical", "NoIcon"):
            val = getattr(_Tray6.MessageIcon, name, None)
            if val is not None:
                _patch(_Tray6, {name: val})


# ---------------------------------------------------------------------------
# 5. Static QMessageBox prompts render Mei's own dialog (design doc §12d)
# ---------------------------------------------------------------------------
# Every ``QMessageBox.information/question/warning/critical/about`` call used to
# pop the native Windows message box — dark title bar, off-palette icon, Yes/No
# buttons. The static prompts now route through Mei's dialog
# (``litebrowser.ui.dialogs.common.message_dialog``: serif title, brass primary
# on the caller's default button, shared dialog open motion). Call sites and
# tests keep calling — and patching — ``QMessageBox`` exactly as before; only
# the rendering changes. The UI import is lazy: this module runs before the UI
# layer exists, and this root package sits outside the layer rules
# (see tests/test_architecture_boundaries.py).
def _install_mei_prompts():
    try:
        from PyQt5.QtWidgets import QMessageBox
    except Exception:  # noqa: BLE001 - a shim without any Qt stays a no-op
        return
    if getattr(QMessageBox, "_mei_prompts_wrapped", False):
        return

    sb = QMessageBox.StandardButton
    _native = {name: getattr(QMessageBox, name) for name in
               ("information", "question", "warning", "critical", "about")}

    def _dialog(parent, title, text, buttons, default):
        try:
            from litebrowser.ui.dialogs.common import message_dialog
        except Exception:  # noqa: BLE001 - UI layer unavailable: keep the old box
            return None
        return message_dialog(parent, title, text, buttons=buttons, default=default)

    def information(parent, title, text, buttons=sb.Ok, defaultButton=sb.NoButton):
        result = _dialog(parent, title, text, buttons, defaultButton)
        return result if result is not None else _native["information"](parent, title, text, buttons, defaultButton)

    def question(parent, title, text, buttons=sb.Yes | sb.No, defaultButton=sb.NoButton):
        result = _dialog(parent, title, text, buttons, defaultButton)
        return result if result is not None else _native["question"](parent, title, text, buttons, defaultButton)

    def warning(parent, title, text, buttons=sb.Ok, defaultButton=sb.NoButton):
        result = _dialog(parent, title, text, buttons, defaultButton)
        return result if result is not None else _native["warning"](parent, title, text, buttons, defaultButton)

    def critical(parent, title, text, buttons=sb.Ok, defaultButton=sb.NoButton):
        result = _dialog(parent, title, text, buttons, defaultButton)
        return result if result is not None else _native["critical"](parent, title, text, buttons, defaultButton)

    def about(parent, title, text):
        result = _dialog(parent, title, text, sb.Ok, sb.Ok)
        if result is None:
            _native["about"](parent, title, text)

    QMessageBox.information = staticmethod(information)
    QMessageBox.question = staticmethod(question)
    QMessageBox.warning = staticmethod(warning)
    QMessageBox.critical = staticmethod(critical)
    QMessageBox.about = staticmethod(about)
    QMessageBox._mei_prompts_wrapped = True


_install_mei_prompts()
