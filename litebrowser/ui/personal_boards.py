"""Boards page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import copy
import time
import uuid

from litebrowser.ui.board_canvas import BoardView, InkStrokeItem
from litebrowser.ui.dialogs.common import ghost_button, more_menu, primary_button
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QTimer = QtCore.QTimer
Qt = QtCore.Qt
QBrush = QtGui.QBrush
QColor = QtGui.QColor
QIcon = QtGui.QIcon
QButtonGroup = QtWidgets.QButtonGroup
QCheckBox = QtWidgets.QCheckBox
QColorDialog = QtWidgets.QColorDialog
QComboBox = QtWidgets.QComboBox
QFileDialog = QtWidgets.QFileDialog
QFrame = QtWidgets.QFrame
QGraphicsScene = QtWidgets.QGraphicsScene
QHBoxLayout = QtWidgets.QHBoxLayout
QImage = QtGui.QImage
QInputDialog = QtWidgets.QInputDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QPainter = QtGui.QPainter
QRectF = QtCore.QRectF
QSizePolicy = QtWidgets.QSizePolicy
QSlider = QtWidgets.QSlider
QSpinBox = QtWidgets.QSpinBox
QSplitter = QtWidgets.QSplitter
QStackedWidget = QtWidgets.QStackedWidget
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (life_service)
from litebrowser.ui import components, theme
from litebrowser.ui.personal_support import (_board_row_payload, _color_dot, _count_label, _log)
from litebrowser.ui.personal_widgets import (BOARD_ROW_ROLE, BoardRowDelegate, EdgeItem, ITEM_ACCESSIBLE_TEXT, StickyCardItem)


class BoardsPageMixin:
    """The boards page: sticky cards, ink, edges, snapshots."""

    def _build_boards_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(12)
        l.addWidget(
            components.page_header(
                "Idea Boards",
                "Sticky cards, ink and links on one wall.",
                kicker="Studio",
            )
        )

        # ---- Primary toolbar: the verbs, then the mode those verbs act in. ----
        self._board_toolbar = QWidget()
        self._board_toolbar.setObjectName("BoardToolbar")
        toolbar_layout = QVBoxLayout(self._board_toolbar)
        toolbar_layout.setContentsMargins(0, 0, 0, 8)
        toolbar_layout.setSpacing(6)

        primary = QHBoxLayout()
        primary.setSpacing(6)
        self.btn_add_card = primary_button("Add sticky", "Drop a sticky card at the centre of the canvas")
        self.btn_mode_pan = components.chip("Pan")
        self.btn_mode_draw = components.chip("Draw")
        self.btn_mode_link = components.chip("Link")
        for button, name, tip in (
            (self.btn_mode_pan, "Pan mode", "Pan mode: drag the canvas; cards stay draggable"),
            (self.btn_mode_draw, "Draw mode", "Draw mode: drag on the paper to sketch"),
            (self.btn_mode_link, "Link mode", "Link mode: click a sticky card, then another, to connect them"),
        ):
            button.setAccessibleName(name)
            button.setToolTip(tip)
        self.board_mode_group = QButtonGroup(self)
        self.board_mode_group.setExclusive(True)
        for button in (self.btn_mode_pan, self.btn_mode_draw, self.btn_mode_link):
            self.board_mode_group.addButton(button)
        self.btn_board_undo = ghost_button("Undo", "Undo board change (Ctrl+Z on canvas)")
        self.btn_board_redo = ghost_button("Redo", "Redo board change (Ctrl+Shift+Z on canvas)")
        self.chk_board_grid = QCheckBox("Grid")
        self.chk_board_grid.setChecked(True)
        self.chk_board_grid.setAccessibleName("Show dot grid")
        self.chk_board_grid.setToolTip(
            "Show a faint dot grid on the paper; it is not part of the board"
        )
        primary.addWidget(self.btn_add_card)
        primary.addSpacing(6)
        primary.addWidget(self.btn_mode_pan)
        primary.addWidget(self.btn_mode_draw)
        primary.addWidget(self.btn_mode_link)
        primary.addSpacing(8)
        primary.addWidget(self.btn_board_undo)
        primary.addWidget(self.btn_board_redo)
        primary.addStretch(1)
        primary.addWidget(self.chk_board_grid)
        primary.addSpacing(2)
        primary.addWidget(
            more_menu(
                (
                    ("New board…", self._add_board),
                    ("Delete this board", self._delete_board),
                    (None, None),
                    ("Clear the ink on this board", self._clear_board_ink),
                    ("Clear every link", self._clear_board_links),
                    ("Save board", self._save_current_board_positions),
                    ("Save canvas as a new board…", self._save_board_copy),
                    (None, None),
                    ("Export board as PNG…", self._export_board_png),
                ),
                tooltip="Board chores: create, delete, clear, save, export",
            )
        )
        toolbar_layout.addLayout(primary)

        rule = QFrame()
        rule.setObjectName("BoardToolRule")
        rule.setFixedHeight(1)
        toolbar_layout.addWidget(rule)

        # ---- Row 2: the ink tools. One fixed line. The old wrapping flow
        # changed the toolbar height whenever the width moved — the controls
        # visibly jumped around. These fields now sit at stable positions and
        # only ever dim (outside Draw mode), never reflow. ----
        self.cmb_board_tool = QComboBox()
        for tool in BoardView.TOOLS:
            self.cmb_board_tool.addItem(tool.capitalize(), tool)
        self.cmb_board_tool.setAccessibleName("Drawing tool")
        self.cmb_board_tool.setToolTip("Pen, pencil, translucent marker, stroke eraser and shapes")
        self.cmb_board_tool.setMinimumWidth(92)
        self.cmb_pen_color = QComboBox()
        for label, color in (("Ink", "#292d32"), ("Espresso", "#6f4e37"), ("Coral", "#c75b52"), ("Honey", "#c89331"), ("Forest", "#42795c"), ("Ocean", "#3e799f"), ("Lilac", "#8462b1"), ("White", "#ffffff")):
            self.cmb_pen_color.addItem(QIcon(_color_dot(color)), label, color)
        self.cmb_pen_color.setAccessibleName("Pen color preset")
        self.cmb_pen_color.setToolTip("Ink colour for new strokes")
        self.cmb_pen_color.setMinimumWidth(98)
        self.btn_pen_custom = ghost_button("Color", "Choose any drawing color")
        self.cmb_pen_width = QComboBox()
        for label, value in (("1 px", 1.0), ("3 px", 3.0), ("6 px", 6.0), ("12 px", 12.0), ("24 px", 24.0)):
            self.cmb_pen_width.addItem(label, value)
        self.cmb_pen_width.setCurrentIndex(1)
        self.cmb_pen_width.setAccessibleName("Stroke size")
        self.cmb_pen_width.setToolTip("Width of new strokes")
        # Opacity: one slider gesture instead of a spin box whose step buttons
        # clipped at this row height.
        self.sld_board_opacity = QSlider(Qt.Horizontal)
        self.sld_board_opacity.setRange(5, 100)
        self.sld_board_opacity.setValue(100)
        self.sld_board_opacity.setFixedWidth(94)
        self.sld_board_opacity.setAccessibleName("Ink opacity")
        self.sld_board_opacity.setToolTip("Opacity of new strokes")
        self.lbl_board_opacity = QLabel("100%")
        self.lbl_board_opacity.setObjectName("BoardToolLabel")
        self.lbl_board_opacity.setFixedWidth(40)
        self.btn_canvas_color = ghost_button("Paper", "Choose the canvas background color")
        self.btn_canvas_color.setEnabled(False)

        self._board_settings = QWidget()
        self._board_settings.setObjectName("BoardSettings")
        tools_row = QHBoxLayout(self._board_settings)
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.setSpacing(8)
        opacity_field = QWidget()
        opacity_field.setObjectName("BoardToolField")
        opacity_row = QHBoxLayout(opacity_field)
        opacity_row.setContentsMargins(0, 0, 0, 0)
        opacity_row.setSpacing(5)
        opacity_caption = QLabel("Opacity")
        opacity_caption.setObjectName("BoardToolLabel")
        opacity_row.addWidget(opacity_caption)
        opacity_row.addWidget(self.sld_board_opacity)
        opacity_row.addWidget(self.lbl_board_opacity)
        for caption, control in (
            ("Tool", self.cmb_board_tool),
            ("Ink", self.cmb_pen_color),
            ("", self.btn_pen_custom),
            ("Size", self.cmb_pen_width),
        ):
            tools_row.addWidget(self._board_tool_field(caption, control))
        tools_row.addWidget(opacity_field)
        tools_row.addWidget(self._board_tool_field("", self.btn_canvas_color))
        tools_row.addStretch(1)
        toolbar_layout.addWidget(self._board_settings)
        l.addWidget(self._board_toolbar)

        # ---- Shelf + canvas. The canvas gets the stretch; the shelf is
        # resizable but never collapses to nothing. ----
        split = QSplitter(Qt.Horizontal)
        self._boards_splitter = split
        split.setHandleWidth(8)
        split.setChildrenCollapsible(False)

        list_pane = QWidget()
        list_pane.setObjectName("BoardListPane")
        shelf = QVBoxLayout(list_pane)
        shelf.setContentsMargins(0, 0, 0, 0)
        shelf.setSpacing(4)
        self.btn_new_board = components.chip("+ New", checkable=False)
        self.btn_new_board.setToolTip("Create a new board")
        self.btn_new_board.setAccessibleName("New board")
        self._boards_header = components.section_header("Boards", "No boards yet", action=self.btn_new_board)
        self._boards_header_subtitle = getattr(self._boards_header, "_subtitle", None)
        shelf.addWidget(self._boards_header)
        self.boards_list = QListWidget()
        self.boards_list.setObjectName("CafeList")
        self.boards_list.setAccessibleName("Boards")
        self.boards_list.setMinimumWidth(148)
        self.boards_list.setMaximumWidth(320)
        self.boards_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.boards_list.setTextElideMode(Qt.ElideRight)
        self.boards_list.setItemDelegate(BoardRowDelegate(self.boards_list, base_dir=self.base_dir))
        self.boards_list.setUniformItemSizes(True)
        self.boards_list.currentItemChanged.connect(self._load_selected_board)
        shelf.addWidget(self.boards_list, 1)
        split.addWidget(list_pane)

        canvas_pane = QWidget()
        canvas_pane.setObjectName("BoardCanvasPane")
        stage = QVBoxLayout(canvas_pane)
        stage.setContentsMargins(0, 0, 0, 0)
        stage.setSpacing(4)

        # The open board's name and the zoom cluster share one quiet line above
        # the paper, so the canvas itself stays unobstructed.
        head = QWidget()
        head.setObjectName("BoardHead")
        self._board_head = head
        head_row = QHBoxLayout(head)
        head_row.setContentsMargins(2, 0, 2, 0)
        head_row.setSpacing(6)
        self.lbl_board_title = QLabel("No board open")
        self.lbl_board_title.setObjectName("BoardTitle")
        # "Ignored" lets a long board name yield to the zoom cluster instead of
        # pushing it off the edge; the full name stays in the tooltip.
        title_policy = getattr(QSizePolicy, "Ignored", None) or getattr(QSizePolicy.Policy, "Ignored", None)
        self.lbl_board_title.setSizePolicy(title_policy, QSizePolicy.Preferred)
        self.lbl_board_title.setAccessibleName("Open board")
        head_row.addWidget(self.lbl_board_title, 1)
        self.btn_board_zoom_out = ghost_button("−", "Zoom out")
        self.btn_board_zoom_out.setAccessibleName("Zoom out")
        self.btn_board_zoom_reset = ghost_button("100%", "Reset canvas zoom")
        self.btn_board_zoom_reset.setAccessibleName("Reset zoom")
        self.btn_board_zoom_reset.setMinimumWidth(58)
        self.btn_board_zoom_in = ghost_button("+", "Zoom in")
        self.btn_board_zoom_in.setAccessibleName("Zoom in")
        self.btn_board_fit = ghost_button("Fit", "Fit the entire canvas")
        self.btn_board_fit.setAccessibleName("Fit canvas")
        for button in (self.btn_board_zoom_out, self.btn_board_zoom_reset, self.btn_board_zoom_in, self.btn_board_fit):
            head_row.addWidget(button)
        stage.addWidget(head)

        self.board_scene = QGraphicsScene(self)
        self.board_scene.setSceneRect(0, 0, 2200, 1400)
        # Paper is white by default, independent from the application theme.
        self.board_scene.setBackgroundBrush(QBrush(QColor("#ffffff")))
        self.board_view = BoardView()
        self.board_view.setScene(self.board_scene)
        # The desk follows the theme; the saved paper colour never does.
        try:
            desk = QColor(theme.palette(base_dir=self.base_dir).get("SURFACE_SUNK", "#b7b8b8"))
            if desk.isValid():
                self.board_view.set_desk_color(desk.darker(104).name())
        except (KeyError, RuntimeError, TypeError) as exc:
            _log.debug("could not paint the board desk colour: %s", exc)
        self.board_view.set_history_callbacks(self._board_snapshot, self._restore_board_snapshot)
        self.board_view.setEnabled(False)
        self.board_view.set_grid_visible(self.chk_board_grid.isChecked())
        self._board_autosave = QTimer(self)
        self._board_autosave.setSingleShot(True)
        self._board_autosave.setInterval(700)
        self._board_autosave.timeout.connect(lambda: self._save_current_board_positions(notify=False))
        self.board_view.stroke_finished.connect(self._board_autosave.start)

        self._board_empty = QFrame()
        self._board_empty.setObjectName("EmptyState")
        empty_box = QVBoxLayout(self._board_empty)
        empty_box.setContentsMargins(24, 28, 24, 28)
        empty_box.setSpacing(8)
        empty_box.setAlignment(Qt.AlignCenter)
        empty_art = QLabel()
        empty_art.setObjectName("EmptyArt")
        empty_art.setAlignment(Qt.AlignCenter)
        empty_art.setPixmap(components.illustration("cards", 60))
        empty_box.addWidget(empty_art, 0, Qt.AlignHCenter)
        self._board_empty_title = QLabel("No boards yet")
        self._board_empty_title.setObjectName("BoardEmptyTitle")
        self._board_empty_title.setAlignment(Qt.AlignCenter)
        self._board_empty_title.setWordWrap(True)
        empty_box.addWidget(self._board_empty_title)
        self._board_empty_hint = QLabel("A board is a wall for one idea — sticky cards, ink and arrows. Create one to start sketching.")
        self._board_empty_hint.setObjectName("BoardEmptyHint")
        self._board_empty_hint.setAlignment(Qt.AlignCenter)
        self._board_empty_hint.setWordWrap(True)
        empty_box.addWidget(self._board_empty_hint)
        empty_actions = QHBoxLayout()
        empty_actions.setSpacing(8)
        empty_actions.addStretch(1)
        self.btn_empty_new_board = primary_button("New board", "Create a board and open its canvas")
        empty_actions.addWidget(self.btn_empty_new_board)
        empty_actions.addStretch(1)
        empty_box.addLayout(empty_actions)

        self._board_stack = QStackedWidget()
        self._board_stack.setObjectName("BoardStage")
        self._board_stack.addWidget(self.board_view)
        self._board_stack.addWidget(self._board_empty)
        self._board_stack.setCurrentIndex(1)
        stage.addWidget(self._board_stack, 1)

        self.lbl_board_hint = QLabel("")
        self.lbl_board_hint.setObjectName("BoardHint")
        self.lbl_board_hint.setAccessibleName("Board status")
        self.lbl_board_hint.setWordWrap(True)
        self.lbl_board_hint.hide()
        stage.addWidget(self.lbl_board_hint)

        split.addWidget(canvas_pane)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([210, 900])
        l.addWidget(split, 1)

        self.btn_add_card.setEnabled(False)
        self.btn_add_card.clicked.connect(self._add_board_card)
        self.btn_mode_pan.clicked.connect(lambda: self._set_board_mode("pan"))
        self.btn_mode_draw.clicked.connect(lambda: self._set_board_mode("draw"))
        self.btn_mode_link.clicked.connect(lambda: self._set_board_mode("link"))
        self.cmb_pen_color.currentIndexChanged.connect(self._apply_board_pen)
        self.cmb_pen_width.currentIndexChanged.connect(self._apply_board_pen)
        self.sld_board_opacity.valueChanged.connect(self._on_board_opacity_changed)
        self.cmb_board_tool.currentIndexChanged.connect(self._select_board_tool)
        self.btn_pen_custom.clicked.connect(self._choose_pen_color)
        self.btn_canvas_color.clicked.connect(self._choose_canvas_color)
        self.chk_board_grid.toggled.connect(self.board_view.set_grid_visible)
        self.btn_new_board.clicked.connect(self._add_board)
        self.btn_empty_new_board.clicked.connect(self._add_board)
        self.btn_board_undo.clicked.connect(self.board_view.undo)
        self.btn_board_redo.clicked.connect(self.board_view.redo)
        self.btn_board_undo.setEnabled(False)
        self.btn_board_redo.setEnabled(False)
        self.board_view.history_changed.connect(lambda undo, redo: (self.btn_board_undo.setEnabled(undo), self.btn_board_redo.setEnabled(redo)))
        self.btn_board_zoom_out.clicked.connect(lambda: self.board_view.set_zoom(self.board_view.transform().m11() / 1.2))
        self.btn_board_zoom_in.clicked.connect(lambda: self.board_view.set_zoom(self.board_view.transform().m11() * 1.2))
        self.btn_board_zoom_reset.clicked.connect(lambda: self.board_view.set_zoom(1.0))
        self.btn_board_fit.clicked.connect(self.board_view.fit_canvas)
        self.board_view.zoom_changed.connect(self._on_board_zoom_changed)
        self.board_view.link_created.connect(self._add_board_edge)
        self.btn_mode_pan.setChecked(True)
        self._apply_board_pen()
        return w

    def _board_tool_field(self, caption: str, control) -> QWidget:
        """A caption + control kept together as one field of the tools row."""
        field = QWidget()
        field.setObjectName("BoardToolField")
        row = QHBoxLayout(field)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)
        if caption:
            label = QLabel(caption)
            label.setObjectName("BoardToolLabel")
            row.addWidget(label)
        row.addWidget(control)
        return field

    def _on_board_opacity_changed(self, value: int):
        self.lbl_board_opacity.setText(f"{int(value)}%")
        self._apply_board_pen()

    def _export_board_png(self):
        """Export the whole open wall as a PNG image."""
        if not self.current_board_id:
            return
        rect = self.board_scene.itemsBoundingRect()
        if rect.width() <= 0 or rect.height() <= 0:
            rect = self.board_scene.sceneRect()
        rect = rect.adjusted(-24, -24, 24, 24)
        image = QImage(int(rect.width()), int(rect.height()), QImage.Format.Format_ARGB32)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        self.board_scene.render(
            painter, QRectF(0, 0, rect.width(), rect.height()), rect
        )
        painter.end()
        name = (self.lbl_board_title.text() or "board").strip()
        path, _chosen = QFileDialog.getSaveFileName(
            self, "Export board as PNG", f"{name}.png", "PNG image (*.png)"
        )
        if not path:
            return
        saved = image.save(path)
        self.lbl_board_hint.setText(
            f"Board exported to {path}." if saved else "The board could not be exported."
        )
        self.lbl_board_hint.setVisible(True)

    def _on_board_zoom_changed(self, value: int):
        self.btn_board_zoom_reset.setText(f"{value}%")
        self.btn_board_zoom_reset.setToolTip(f"Canvas zoom {value}% · reset to 100%")

    def _update_paper_swatch(self, color: str):
        """Show the open board's saved paper colour on the Paper… control."""
        if not hasattr(self, "btn_canvas_color"):
            return
        self.btn_canvas_color.setIcon(QIcon(_color_dot(color)))
        self.btn_canvas_color.setToolTip(f"Paper {str(color).upper()} · choose the canvas background color")

    def _refresh_boards(self):
        current = self.current_board_id
        if current and not self._save_current_board_positions(notify=False):
            return
        boards = life_service.load_boards(self.base_dir)
        self.boards_list.blockSignals(True)
        self.boards_list.clear()
        for board in boards:
            title = board.get("title") or "Untitled board"
            payload = _board_row_payload(board)
            # Empty DisplayRole: the delegate paints the title from the payload
            # (an item that also carried it rendered two stacked copies).
            item = QListWidgetItem("")
            item.setData(ITEM_ACCESSIBLE_TEXT, title)
            item.setData(Qt.UserRole, board.get("id", ""))
            item.setData(BOARD_ROW_ROLE, payload)
            item.setToolTip(f"{title}\n{payload['meta']}")
            self.boards_list.addItem(item)
        self.boards_list.blockSignals(False)
        if self._boards_header_subtitle is not None:
            count = len(boards)
            self._boards_header_subtitle.setText(_count_label(count, "board", "boards") if count else "No boards yet")
        if current and current == getattr(self, "_board_loaded_id", None):
            # Refresh metadata without destroying the live undo stack/canvas.
            self.boards_list.blockSignals(True)
            for index in range(self.boards_list.count()):
                if self.boards_list.item(index).data(Qt.UserRole) == current:
                    self.boards_list.setCurrentRow(index)
                    break
            self.boards_list.blockSignals(False)
        elif current:
            self.open_life_item("board", current)
        elif self.boards_list.count() > 0 and self.boards_list.currentRow() < 0:
            self.boards_list.setCurrentRow(0)
        else:
            self._load_selected_board(None, None)

    def _add_board(self):
        title, ok = QInputDialog.getText(self, "New board", "Board title:")
        if not ok:
            return
        if not self._save_current_board_positions(notify=False):
            return
        board = life_service.add_board(self.base_dir, title.strip() or "Idea board")
        self.board_view.cancel_gesture()
        self.board_view._clear_link_start()
        self.current_board_id = None
        self.board_scene.clear()
        self.board_view.set_background("#ffffff")
        self.board_view.reset_history()
        self.current_board_id = board["id"]
        self._refresh_boards()
        self._refresh_overview()

    def _save_board_copy(self):
        if not self.current_board_id:
            return
        title, ok = QInputDialog.getText(self, "Save board copy", "New board title:", text="Idea board copy")
        if not ok:
            return
        snapshot = self._board_snapshot()
        try:
            board = life_service.add_board(self.base_dir, title.strip() or "Idea board copy")
            board.update(snapshot)
            life_service.update_board(self.base_dir, board)
        except (OSError, ValueError, RuntimeError) as error:
            self.lbl_board_hint.setText(f"Copy not saved — your canvas is retained: {error}")
            return
        self._board_autosave.stop()
        self.current_board_id = board["id"]
        self._board_loaded_id = board["id"]
        self._board_saved_id = board["id"]
        self._board_disk_snapshot = copy.deepcopy(snapshot)
        self._refresh_boards()
        self.lbl_board_hint.setText("Saved as a separate board · the original is unchanged")

    def _delete_board(self):
        if not self.current_board_id:
            return
        confirm = QMessageBox.question(
            self,
            "Delete board",
            "Delete this board with all its cards, strokes and links?\nThis cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        life_service.remove_board(self.base_dir, self.current_board_id)
        self._board_autosave.stop()
        self.board_view.cancel_gesture()
        self.board_view._clear_link_start()
        self.current_board_id = None
        self._refresh_boards()
        self._refresh_overview()

    def _load_selected_board(self, current, _previous):
        previous_board_id = self.current_board_id
        if previous_board_id and not self._save_current_board_positions(notify=False):
            self.boards_list.blockSignals(True)
            for index in range(self.boards_list.count()):
                if self.boards_list.item(index).data(Qt.UserRole) == previous_board_id:
                    self.boards_list.setCurrentRow(index)
                    break
            self.boards_list.blockSignals(False)
            return
        selected_id = current.data(Qt.UserRole) if current else None
        if selected_id and selected_id == previous_board_id and selected_id == getattr(self, "_board_loaded_id", None):
            return  # Deep links to the open board must not wipe Undo.
        # Cancel any pending autosave: it must not fire against the *new*
        # board after a quick switch (v6.4 saved the wrong board's positions).
        self._board_autosave.stop()
        self.board_view.cancel_gesture()
        self.board_view._clear_link_start()
        self.board_scene.clear()
        self.current_board_id = selected_id
        self._board_loaded_id = self.current_board_id
        self.board_view.reset_history()
        self.board_view.setEnabled(bool(self.current_board_id))
        self.btn_add_card.setEnabled(bool(self.current_board_id))
        self.btn_canvas_color.setEnabled(bool(self.current_board_id))
        self._board_stack.setCurrentIndex(0 if self.current_board_id else 1)
        self.lbl_board_hint.setVisible(bool(self.current_board_id))
        if not self.current_board_id:
            # A blank sheet with no board behind it looked like a broken canvas;
            # the stage now says what it is and offers the one next step.
            self.lbl_board_title.setText("No board open")
            self.lbl_board_title.setToolTip("")
            # The stage's own empty state names the state and offers New board;
            # a second title and a disabled zoom cluster above it add nothing.
            self._board_head.setVisible(False)
            has_boards = self.boards_list.count() > 0
            self._board_empty_title.setText("Choose a board" if has_boards else "No boards yet")
            self._board_empty_hint.setText(
                "Pick one from the shelf to open its canvas."
                if has_boards
                else "A board is a wall for one idea — sticky cards, ink and arrows. Create one to start sketching."
            )
            self.lbl_board_hint.setText("")
            return
        self._board_head.setVisible(True)
        boards = life_service.load_boards(self.base_dir)
        for board in boards:
            if board.get("id") == self.current_board_id:
                title = board.get("title") or "Untitled board"
                self.lbl_board_title.setText(title)
                self.lbl_board_title.setToolTip(title)
                background = board.get("background", "#ffffff")
                self.board_view.set_background(background)
                self._update_paper_swatch(background)
                card_by_id = {}
                for node in board.get("nodes", []):
                    item = StickyCardItem(node)
                    card_by_id[node.get("id")] = item
                    self.board_scene.addItem(item)
                for stroke in board.get("strokes", []):
                    self.board_scene.addItem(InkStrokeItem(stroke))
                for edge in board.get("edges", []):
                    from_item = card_by_id.get(edge.get("from"))
                    to_item = card_by_id.get(edge.get("to"))
                    if from_item and to_item:
                        self.board_scene.addItem(EdgeItem(edge, from_item, to_item))
                self._board_saved_id = self.current_board_id
                self._board_disk_snapshot = {key: copy.deepcopy(board.get(key, "#ffffff" if key == "background" else [])) for key in ("nodes", "strokes", "edges", "background")}
                self.board_view.fit_canvas()
                parts = []
                node_count = len(board.get("nodes", []))
                edge_count = len(board.get("edges", []))
                stroke_count = len(board.get("strokes", []))
                if node_count:
                    parts.append(f"{node_count} sticky card{'s' if node_count != 1 else ''}")
                if edge_count:
                    parts.append(f"{edge_count} link{'s' if edge_count != 1 else ''}")
                if stroke_count:
                    parts.append(f"{stroke_count} ink stroke{'s' if stroke_count != 1 else ''}")
                self.lbl_board_hint.setText(
                    " · ".join(parts) if parts else "A blank sheet — place a sticky or draw a line."
                )
                break

    def _update_board_row(self, board: dict):
        """Refresh one shelf row's title/counts in place."""
        if not hasattr(self, "boards_list"):
            return
        board_id = board.get("id")
        for index in range(self.boards_list.count()):
            item = self.boards_list.item(index)
            if item.data(Qt.UserRole) != board_id:
                continue
            title = board.get("title") or "Untitled board"
            payload = _board_row_payload(board)
            item.setText(title)
            item.setData(BOARD_ROW_ROLE, payload)
            item.setToolTip(f"{title}\n{payload['meta']}")
            return

    def _add_board_card(self):
        if not self.current_board_id:
            QMessageBox.information(self, "Boards", "Create or select a board first.")
            return
        title, ok = QInputDialog.getText(self, "New sticky", "Card title:")
        if not ok:
            return
        before = self._board_snapshot()
        center = self.board_view.mapToScene(self.board_view.viewport().rect().center())
        node = {"id": uuid.uuid4().hex, "title": title or "Card", "kind": "sticky", "payload": "", "x": max(0, min(1980, center.x() - 110)), "y": max(0, min(1280, center.y() - 60)), "color": "#f5e4ad"}
        self.board_scene.addItem(StickyCardItem(node))
        self.board_view.record_change(before)
        self._save_current_board_positions(notify=False)

    def _set_board_mode(self, mode: str):
        self.board_view.set_mode(mode)
        if mode == "draw":
            self.board_view.set_tool(self.cmb_board_tool.currentData())
        # The ink tools only act in Draw mode: dim them elsewhere instead of
        # hiding them (a show/hide made the toolbar jump).
        self._board_settings.setEnabled(mode == "draw")
        self.btn_mode_pan.setChecked(mode == "pan")
        self.btn_mode_draw.setChecked(mode == "draw")
        self.btn_mode_link.setChecked(mode == "link")
        if mode == "draw":
            self.lbl_board_hint.setText("Draw mode is on. Drag on empty canvas to sketch. Sticky cards remain draggable.")
        elif mode == "link":
            self.lbl_board_hint.setText("Link mode: click a sticky card, then another, to draw a connection. Click empty canvas to cancel.")
        elif self.current_board_id:
            self.lbl_board_hint.setText("Pan mode · drag the canvas or cards · Ctrl+wheel to zoom.")
        else:
            self.lbl_board_hint.setText("Create a board to start sketching ideas, tasks, or study maps.")

    def _apply_board_pen(self):
        color = self.cmb_pen_color.currentData() or "#6f4e37"
        width = float(self.cmb_pen_width.currentData() or 3.0)
        self.board_view.set_pen(color, width, self.sld_board_opacity.value() / 100)
        # A swatch carries the current ink; the old "Color #292D32" label made
        # this control the widest thing in the settings row for no benefit.
        self.btn_pen_custom.setText("Color")
        self.btn_pen_custom.setIcon(QIcon(_color_dot(color)))
        self.btn_pen_custom.setToolTip(f"Current ink: {color.upper()} · choose a custom color")

    def _select_board_tool(self):
        self._set_board_mode("draw")

    def _choose_pen_color(self):
        color = QColorDialog.getColor(QColor(self.board_view.pen_color), self, "Drawing color")
        if color.isValid():
            idx = self.cmb_pen_color.findData(color.name())
            if idx < 0:
                self.cmb_pen_color.addItem(QIcon(_color_dot(color.name())), color.name().upper(), color.name())
                idx = self.cmb_pen_color.count() - 1
            self.cmb_pen_color.setCurrentIndex(idx)
            self._apply_board_pen()

    def _choose_canvas_color(self):
        if not self.current_board_id:
            return
        color = QColorDialog.getColor(QColor(self.board_view.background_color), self, "Canvas / paper color")
        if color.isValid():
            before = self._board_snapshot()
            self.board_view.set_background(color.name())
            self._update_paper_swatch(color.name())
            self.board_view.record_change(before)

    def _board_snapshot(self):
        nodes, strokes, edges = [], [], []
        for item in reversed(self.board_scene.items()):
            if isinstance(item, StickyCardItem):
                nodes.append(dict(item.node, x=item.pos().x(), y=item.pos().y()))
            elif isinstance(item, InkStrokeItem):
                strokes.append(copy.deepcopy(item.stroke))
            elif isinstance(item, EdgeItem):
                edges.append(dict(item.edge))
        return {"nodes": nodes, "strokes": strokes, "edges": edges, "background": self.board_view.background_color}

    def _restore_board_snapshot(self, snapshot):
        self.board_view.cancel_gesture()
        self.board_view._clear_link_start()
        self.board_scene.clear()
        background = snapshot.get("background", "#ffffff")
        self.board_view.set_background(background)
        self._update_paper_swatch(background)
        cards = {}
        for node in snapshot["nodes"]:
            card = StickyCardItem(node)
            cards[node["id"]] = card
            self.board_scene.addItem(card)
        for stroke in snapshot["strokes"]:
            self.board_scene.addItem(InkStrokeItem(stroke))
        for edge in snapshot["edges"]:
            if edge.get("from") in cards and edge.get("to") in cards:
                self.board_scene.addItem(EdgeItem(edge, cards[edge["from"]], cards[edge["to"]]))

    def _clear_board_ink(self):
        before = self._board_snapshot()
        removed = False
        for item in list(self.board_scene.items()):
            if isinstance(item, InkStrokeItem):
                self.board_scene.removeItem(item)
                removed = True
        if removed:
            self.board_view.record_change(before)
            self.lbl_board_hint.setText("Ink strokes cleared. Sticky cards are still intact.")
            self._save_current_board_positions(notify=False)

    def _clear_board_links(self):
        before = self._board_snapshot()
        removed = False
        for item in list(self.board_scene.items()):
            if isinstance(item, EdgeItem):
                for card in (item.from_item, item.to_item):
                    if item in card._edges:
                        card._edges.remove(item)
                self.board_scene.removeItem(item)
                removed = True
        if removed:
            self.board_view.record_change(before)
            self.lbl_board_hint.setText("Links cleared. Sticky cards and ink are still intact.")
            self._save_current_board_positions(notify=False)

    def _add_board_edge(self, from_id, to_id):
        if not self.current_board_id or not from_id or not to_id or from_id == to_id:
            return
        card_by_id = {}
        for item in self.board_scene.items():
            if isinstance(item, StickyCardItem):
                card_by_id[item.node.get("id")] = item
        from_item = card_by_id.get(from_id)
        to_item = card_by_id.get(to_id)
        if not from_item or not to_item:
            return
        for item in self.board_scene.items():
            if isinstance(item, EdgeItem):
                pair = {item.edge.get("from"), item.edge.get("to")}
                if pair == {from_id, to_id}:
                    return
        edge = {"id": str(int(time.time() * 1000)), "from": from_id, "to": to_id, "color": "#a36a3c"}
        before = self._board_snapshot()
        self.board_scene.addItem(EdgeItem(edge, from_item, to_item))
        self.board_view.record_change(before)
        self.lbl_board_hint.setText("Linked two cards. Drag either card and the line follows.")
        self._save_current_board_positions(notify=False)

    def _save_current_board_positions(self, notify: bool = True):
        if not self.current_board_id:
            return True
        try:
            board = next((board for board in life_service.load_boards(self.base_dir) if board.get("id") == self.current_board_id), None)
            if board is None:
                raise ValueError("The open board was removed outside this window")
            snapshot = self._board_snapshot()
            disk_snapshot = {key: board.get(key, "#ffffff" if key == "background" else []) for key in snapshot}
            if disk_snapshot == snapshot:
                self._board_saved_id = self.current_board_id
                self._board_disk_snapshot = copy.deepcopy(snapshot)
                return True
            if getattr(self, "_board_saved_id", None) == self.current_board_id and disk_snapshot != self._board_disk_snapshot:
                raise ValueError("Another window changed this board; your local canvas is kept, not overwritten")
            board.update(snapshot)
            saved = life_service.update_board(self.base_dir, board)
            if saved is None:
                raise ValueError("The board disappeared while saving")
            self._board_saved_id = self.current_board_id
            self._board_disk_snapshot = copy.deepcopy(snapshot)
            # Keep the shelf's counts true after a stroke or a new card without
            # rebuilding the list (which would drop the live undo stack).
            self._update_board_row(saved)
            self.lbl_board_hint.setText(f"Saved locally · {len(snapshot['nodes'])} cards · {len(snapshot['strokes'])} strokes · Ctrl+wheel to zoom")
            if notify:
                self._flash("Board saved locally")
            return True
        except (OSError, ValueError, RuntimeError) as error:
            self.lbl_board_hint.setText(f"Board not saved — your canvas is retained. Retry Save: {error}")
            return False
