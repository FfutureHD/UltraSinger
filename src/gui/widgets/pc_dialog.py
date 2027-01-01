"""The window that asks what to do with a song when the other PC cannot convert it."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from modules.errors import PC_BUSY

from ..remote_pc import CANCEL, CONVERT_HERE, TRY_AGAIN, USE_ANYWAY, PcAnswer


class PcDialog(QDialog):
    """Says why the PC cannot convert and offers what can be done. Without an
    answer the song is converted on this computer. It blocks nothing: the
    console and "Cancel All" go on working behind it."""

    answered = Signal(str)  # one of the answers of remote_pc

    SECONDS = 60

    def __init__(self, answer: PcAnswer, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{answer.name} cannot convert")
        self.setModal(False)
        self._left = self.SECONDS
        self._answered = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        # (plain text: some of it comes from ssh)
        why = QLabel(answer.text if answer.text.endswith((".", "?", ")")) else f"{answer.text}.")
        why.setTextFormat(Qt.TextFormat.PlainText)
        why.setWordWrap(True)
        why.setStyleSheet("font-size: 15px; font-weight: 600;")
        why.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(why)
        self._countdown = QLabel()
        self._countdown.setWordWrap(True)
        layout.addWidget(self._countdown)
        layout.addSpacing(4)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.buttons: dict[str, QPushButton] = {}
        self._add_button(row, CANCEL, "Cancel", "ghostButton",
                         "Stop the queue. The songs that are not converted yet go on waiting.")
        row.addStretch(1)
        self._add_button(row, TRY_AGAIN, "Try Again", "", f"Ask {answer.name} again.")
        if answer.code == PC_BUSY:
            self._add_button(row, USE_ANYWAY, "Use the PC Anyway", "",
                             "Convert there although something else uses the graphics card, also the songs after "
                             "this one until the queue ends. The conversion may run out of memory or slow both down.")
        self._add_button(row, CONVERT_HERE, "Convert Here", "primaryButton",
                         f"Convert this song on this computer. Before each of the next songs, {answer.name} is asked "
                         "again, without this window; when it is ready, it goes on there.")
        layout.addLayout(row)
        self.buttons[CONVERT_HERE].setDefault(True)
        self.buttons[CONVERT_HERE].setFocus()  # (Enter would press the first button, Cancel)
        # (a layout may squeeze a button below the width its text and the style's padding need)
        for button in self.buttons.values():
            button.ensurePolished()
            button.setMinimumWidth(button.sizeHint().width())
        self.setMinimumWidth(600)

        self._show_countdown()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _add_button(self, row: QHBoxLayout, choice: str, text: str, look: str, tooltip: str):
        button = QPushButton(text)
        if look:
            button.setObjectName(look)
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: self._answer(choice))
        row.addWidget(button)
        self.buttons[choice] = button

    def _show_countdown(self):
        seconds = "1 second" if self._left == 1 else f"{self._left} seconds"
        self._countdown.setText(f"Without an answer, the song is converted on this computer in {seconds}.")

    def _tick(self):
        self._left -= 1
        if self._left <= 0:
            self._answer(CONVERT_HERE)
        else:
            self._show_countdown()

    def _answer(self, choice: str):
        if self._answered:
            return
        self._answered = True
        self._timer.stop()
        self.answered.emit(choice)
        self.close()

    def dismiss(self):
        """Close without an answer: none is needed any more."""
        self._answered = True
        self._timer.stop()
        self.close()

    def reject(self):
        """Escape and the window's close button are "Cancel"."""
        self._answer(CANCEL)
        super().reject()
