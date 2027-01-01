"""Sidebar navigation widget with conversion queue and file drop support."""

import importlib.metadata
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .queue_list import QueueListWidget


class SidebarButton(QPushButton):
    """A sidebar navigation button with icon text and label."""

    def __init__(self, icon_text: str, label: str, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.icon_text = icon_text
        self.label = label
        self.setText(f"  {icon_text}  {label}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)


class Sidebar(QWidget):
    """Sidebar navigation panel with drop zone and conversion queue.

    Layout (top to bottom):
      Logo → Drag Files zone → Convert Queue (fills space) →
      where to convert (only with a PC in the settings) →
      Start/Clear buttons and the export/import menu → Navigation buttons → Version
    """

    # Wide enough for the queue result line + buttons: the width it starts
    # with and its narrowest; it can be dragged wider up to MAX_WIDTH to read
    # long song titles in the queue
    DEFAULT_WIDTH = 300
    MAX_WIDTH = 900

    section_changed = Signal(int)
    start_all_requested = Signal()
    export_queue_requested = Signal()
    import_queue_requested = Signal()
    retry_all_requested = Signal()
    file_dropped = Signal(str)  # file path from drop zone
    link_added = Signal(str)  # link typed into the field or dropped on the queue
    convert_on_pc_chosen = Signal(bool)  # "This computer" or the PC's button was clicked

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(self.DEFAULT_WIDTH)
        self.setMaximumWidth(self.MAX_WIDTH)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Logo image — full width, no margins
        logo = QLabel()
        logo.setObjectName("sidebarLogo")
        logo_path = Path(__file__).parent.parent / "resources" / "icons" / "logo.png"
        if logo_path.exists():
            pixmap = QPixmap(str(logo_path))
            scaled = pixmap.scaledToWidth(
                250, Qt.TransformationMode.SmoothTransformation
            )
            logo.setPixmap(scaled)
        else:
            logo.setText("UltraSinger")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(logo)

        # Content area with side margins
        self._content_layout = QVBoxLayout()
        self._content_layout.setContentsMargins(6, 4, 6, 8)
        self._content_layout.setSpacing(4)
        outer.addLayout(self._content_layout, 1)
        layout = self._content_layout

        # ── Convert Queue (fills available space, accepts file drops) ──
        queue_frame = _SidebarSection("Convert Queue")
        self._queue_list = QueueListWidget()
        self._queue_list.file_dropped.connect(self._on_file_dropped)
        self._queue_list.link_dropped.connect(self.link_added.emit)
        queue_frame.add_widget(self._queue_list, stretch=1)
        layout.addWidget(queue_frame, 1)  # stretch=1 → takes all space

        # ── Add link: a Deezer track, playlist or album ───────────────
        link_row = QHBoxLayout()
        link_row.setSpacing(4)
        link_tip = ("Link of a Deezer track, playlist or album. A track is one song in the "
                    "queue, a public playlist or album one song per track; each is converted "
                    "from the matching video on YouTube Music or YouTube. Links can also be "
                    "dropped on the queue.")
        self._link_edit = QLineEdit()
        self._link_edit.setPlaceholderText("Add link (Deezer track, playlist or album)")
        self._link_edit.setToolTip(link_tip)
        self._link_edit.setClearButtonEnabled(True)
        self._link_edit.returnPressed.connect(self._on_link_submitted)
        link_row.addWidget(self._link_edit, 1)
        self._link_btn = QPushButton("Add")
        self._link_btn.setObjectName("ghostButton")
        self._link_btn.setToolTip(link_tip)
        self._link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._link_btn.clicked.connect(self._on_link_submitted)
        link_row.addWidget(self._link_btn)
        layout.addLayout(link_row)

        # ── Where the queue converts: this computer or the PC of the settings ──
        layout.addWidget(self._build_place_row())

        # ── Queue Action Buttons ──────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)

        self._start_btn = QPushButton("\u25B6  Start All")
        self._start_btn.setObjectName("primaryButton")
        self._start_btn.setMinimumHeight(34)
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.setEnabled(False)
        self._start_btn.clicked.connect(lambda: self.start_all_requested.emit())
        btn_row.addWidget(self._start_btn, 1)

        self._clear_btn = QPushButton("Clear")
        self._clear_btn.setObjectName("ghostButton")
        self._clear_btn.setMinimumHeight(34)
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.setEnabled(False)
        btn_row.addWidget(self._clear_btn)

        # Retry of all failed and cancelled songs, and export / import of the
        # queue as a file (also while it runs)
        self._queue_menu_btn = QPushButton("\u2630")
        self._queue_menu_btn.setObjectName("ghostButton")
        # Selector: the menu is a child of the button and keeps the menu style.
        # In points (18 px at 96 dpi): with a pixel size, Qt warns on every paint
        # of a button with a menu ("QFont::setPointSize: Point size <= 0")
        self._queue_menu_btn.setStyleSheet("QPushButton { font-size: 13.5pt; padding: 0px 10px; }")
        self._queue_menu_btn.setMinimumHeight(34)
        self._queue_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._queue_menu_btn.setToolTip(
            "Let all failed and cancelled songs wait again, export the queue to a file, "
            "or import songs from one"
        )
        queue_menu = QMenu(self._queue_menu_btn)
        queue_menu.setToolTipsVisible(True)
        self._retry_all_action = queue_menu.addAction("Retry Failed and Cancelled")
        self._retry_all_action.setToolTip(
            "Let all failed and cancelled songs wait again, as \u21BB does for one song"
        )
        self._retry_all_action.setEnabled(False)
        self._retry_all_action.triggered.connect(lambda: self.retry_all_requested.emit())
        queue_menu.addSeparator()
        self._export_action = queue_menu.addAction("Export Queue\u2026")
        self._export_action.setToolTip(
            "Save the songs that are not finished, with their per-song settings, to a file"
        )
        self._export_action.triggered.connect(lambda: self.export_queue_requested.emit())
        self._import_action = queue_menu.addAction("Import Queue\u2026")
        self._import_action.setToolTip(
            "Add the songs of a queue file as waiting songs\n"
            "(songs already waiting with the same settings are skipped)"
        )
        self._import_action.triggered.connect(lambda: self.import_queue_requested.emit())
        self._queue_menu_btn.setMenu(queue_menu)
        btn_row.addWidget(self._queue_menu_btn)

        layout.addLayout(btn_row)

        # ── Navigation Buttons (at the bottom) ────────────────────────
        self._nav_container = QVBoxLayout()
        self._nav_container.setSpacing(2)
        layout.addLayout(self._nav_container)

        self._button_group = QButtonGroup(self)
        self._button_group.setExclusive(True)
        self._buttons: list[SidebarButton] = []

    def _build_place_row(self) -> QWidget:
        """The two buttons and the line with the state of the PC; hidden without a PC."""
        self._place_row = QWidget()
        column = QVBoxLayout(self._place_row)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        buttons = QHBoxLayout()
        buttons.setSpacing(4)
        self._here_btn = QPushButton()
        self._here_btn.setToolTip(
            "Convert the queue on this computer. While the queue runs, a song that is on the PC is finished there; "
            "one that waits for the PC is converted here at once."
        )
        self._pc_btn = QPushButton()
        self._place_group = QButtonGroup(self)
        for button, on_pc in ((self._here_btn, False), (self._pc_btn, True)):
            button.setObjectName("placeButton")
            button.setCheckable(True)
            button.setMinimumHeight(34)
            # (a long name of the PC does not make the sidebar wider)
            button.setMinimumWidth(60)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, chosen=on_pc: self._on_place_clicked(chosen))
            self._place_group.addButton(button)
            buttons.addWidget(button, 1)
        column.addLayout(buttons)
        self._pc_line = QLabel()
        self._pc_line.setObjectName("caption")
        self._pc_line.setTextFormat(Qt.TextFormat.PlainText)
        self._pc_line.setWordWrap(True)
        self._pc_line.setContentsMargins(4, 0, 4, 2)
        column.addWidget(self._pc_line)
        self._pc_name = ""
        self._place_row.setVisible(False)
        return self._place_row

    def set_pc(self, name: str, chosen: bool):
        """Show the buttons for the PC ``name`` ("" hides them), one of them chosen."""
        if name != self._pc_name:
            self._pc_name = name
            self.set_pc_line(f"{name}: not asked yet", f"{name} is asked when a song starts, or with a click on it")
            self._pc_btn.setToolTip(
                f"Convert the queue on {name} (Settings \u2192 Convert on Another PC). A click asks whether it is "
                f"ready; while the queue runs, {name} is asked before the next song, and it counts from that one on."
            )
        self._place_row.setVisible(bool(name))
        (self._pc_btn if chosen else self._here_btn).setChecked(True)
        self._show_place()

    def set_pc_line(self, line: str, details: str):
        """What the PC answered last, with the time."""
        self._pc_line.setText(line)
        self._pc_line.setToolTip(details)

    def _on_place_clicked(self, on_pc: bool):
        self._show_place()
        self.convert_on_pc_chosen.emit(on_pc)

    def _show_place(self):
        """The dot marks the chosen one, not the colour alone."""
        for button, text in ((self._here_btn, "This computer"), (self._pc_btn, self._pc_name)):
            # (a "&" of a name would become an underline)
            text = text.replace("&", "&&")
            button.setText(f"\u25CF {text}" if button.isChecked() else text)

    @property
    def queue_list(self) -> QueueListWidget:
        """Access the sidebar's queue list widget."""
        return self._queue_list

    @property
    def clear_button(self) -> QPushButton:
        """Access the Clear button for external wiring."""
        return self._clear_btn

    def add_section(self, icon_text: str, label: str) -> int:
        """Add a navigation section. Returns the section index."""
        btn = SidebarButton(icon_text, label, self)
        index = len(self._buttons)
        self._button_group.addButton(btn, index)
        self._buttons.append(btn)
        self._nav_container.addWidget(btn)
        btn.clicked.connect(
            lambda _checked=False, idx=index: self.section_changed.emit(idx)
        )
        if index == 0:
            btn.setChecked(True)
        return index

    def finalize(self):
        """Call after all sections are added."""
        # Version label at very bottom
        try:
            _version = importlib.metadata.version("ultrasinger")
        except importlib.metadata.PackageNotFoundError:
            _version = "dev"
        version_label = QLabel(f"v{_version}")
        version_label.setObjectName("caption")
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._content_layout.addWidget(version_label)

    def set_active(self, index: int):
        """Programmatically set the active section."""
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)
            self.section_changed.emit(index)

    def update_queue_buttons(self, has_pending: bool, is_running: bool,
                             has_retryable: bool = False):
        """Update Start All / Clear button states, and "Retry Failed and
        Cancelled" (also while the queue runs, as \u21BB)."""
        self._start_btn.setEnabled(has_pending and not is_running)
        self._clear_btn.setEnabled(not is_running)
        self._retry_all_action.setEnabled(has_retryable)
        if is_running:
            self._start_btn.setText("\u23F3  Running...")
        else:
            self._start_btn.setText("\u25B6  Start All")

    def _on_link_submitted(self):
        """Hand the typed link on and empty the field."""
        text = self._link_edit.text().strip()
        if text:
            self._link_edit.clear()
            self.link_added.emit(text)

    def _on_file_dropped(self, path: str):
        """Forward file selection from queue list to parent."""
        self.file_dropped.emit(path)


class _SidebarSection(QFrame):
    """A labeled frame container for sidebar sections."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarSection")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 4, 6, 6)
        self._layout.setSpacing(2)

        label = QLabel(title)
        label.setObjectName("caption")
        label.setStyleSheet(
            "font-size: 11px; font-weight: 600; color: #a09888; "
            "letter-spacing: 0.5px; text-transform: uppercase; "
            "background: transparent;"
        )
        self._layout.addWidget(label)

    def add_widget(self, widget, stretch=0):
        self._layout.addWidget(widget, stretch)
