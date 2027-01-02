"""The window in which the user chooses the video of a Deezer song."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from modules.Audio.streaming_platform import is_streaming_link

from ..models import QueueItem, SongAudio, is_web_address
from ..video_search import audio_of_video
from .file_drop_zone import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS
from .queue_list import _ElidingLabel


def minutes(seconds: float) -> str:
    """A length as 3:41."""
    return f"{round(seconds) // 60}:{round(seconds) % 60:02d}"


def length_text(length: float, track_length: float) -> str:
    """The length of a video and its difference from the track's: "4:02 (+ 21 s)"."""
    if not length:
        return "length unknown"
    difference = round(length) - round(track_length)
    if not track_length:
        return minutes(length)
    if not difference:
        return f"{minutes(length)} (as long as the track)"
    return f"{minutes(length)} ({'+' if difference > 0 else '\u2212'} {abs(difference)} s)"


def _button(text: str, name: str, tooltip: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tooltip)
    button.setAutoDefault(False)  # (Enter in the link field takes the link, nothing else)
    return button


class VideoChoiceDialog(QDialog):
    """Shows the videos of one song at a time (``show_song``). It blocks nothing:
    a video plays in the browser of the main window while it is open."""

    watch_requested = Signal(str)  # URL
    audio_chosen = Signal(str, object)  # item_id, SongAudio
    next_requested = Signal(str)  # item_id of the song that is skipped

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Choose the Video")
        self.setModal(False)
        self.resize(720, 460)
        self._item: QueueItem | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(8)

        self._heading = QLabel("")
        self._heading.setStyleSheet("font-size: 15px; font-weight: 600; background: transparent;")
        self._heading.setWordWrap(True)
        layout.addWidget(self._heading)
        self._note = QLabel("")
        self._note.setObjectName("caption")
        self._note.setWordWrap(True)
        layout.addWidget(self._note)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self._list = QWidget()
        self._rows = QVBoxLayout(self._list)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(6)
        self._rows.addStretch(1)
        scroll.setWidget(self._list)
        layout.addWidget(scroll, 1)

        # Hidden until "Other link..." is pressed
        self._link_row = QWidget()
        link_layout = QHBoxLayout(self._link_row)
        link_layout.setContentsMargins(0, 0, 0, 0)
        self._link = QLineEdit()
        self._link.setPlaceholderText("Link of a video, e.g. copied from the address of the browser")
        self._link.returnPressed.connect(self._take_link)
        link_layout.addWidget(self._link, 1)
        link_layout.addWidget(self._connected(_button("Take this link", "primaryButton"), self._take_link))
        layout.addWidget(self._link_row)
        self._error = QLabel("")
        self._error.setStyleSheet("font-size: 12px; color: #ffa726; background: transparent;")
        self._error.setWordWrap(True)
        layout.addWidget(self._error)

        buttons = QHBoxLayout()
        buttons.addWidget(self._connected(_button(
            "Own file\u2026", "ghostButton",
            "An audio or video file of your own; the song keeps the name and the cover of the Deezer track"),
            self._choose_file))
        buttons.addWidget(self._connected(_button(
            "Other link\u2026", "ghostButton",
            "The link of another video; the song keeps the name and the cover of the Deezer track"),
            self._show_link_row))
        buttons.addStretch(1)
        self._next = self._connected(_button(
            "", "ghostButton", "Leave this song as it is and go on with the next one without a sure video"),
            self._on_next)
        buttons.addWidget(self._next)
        buttons.addWidget(self._connected(_button("Close", "ghostButton"), self.reject))
        layout.addLayout(buttons)

    @staticmethod
    def _connected(button: QPushButton, slot) -> QPushButton:
        button.clicked.connect(lambda _checked=False: slot())
        return button

    @property
    def item_id(self) -> str:
        """The song that is shown ("" before the first)."""
        return self._item.id if self._item is not None else ""

    def show_song(self, item: QueueItem, others: int, searching: bool, problem: str = "", *,
                  has_account: bool = False):
        """Show the videos of ``item``, as far as they are known: ``searching``, or
        why they could not be searched (``problem``). ``others``: how many more songs
        have no sure video. Those that need an account are only shown when the
        conversion has one (``has_account``)."""
        if self._item is None or self._item.id != item.id:
            self._link.clear()
            self._link_row.hide()
            self._error.hide()
        self._item = item
        track_length = item.search.track.duration if item.search is not None else 0.0
        self._heading.setText(item.shown_title + (f" \u00B7 {minutes(track_length)} on Deezer" if track_length else ""))
        self._heading.setTextFormat(Qt.TextFormat.PlainText)
        found = item.search.to_choose_from(has_account) if item.search is not None else []
        videos = [audio_of_video(video, chosen=True) for video in found]
        taken = item.taken_audio
        if taken is not None and not any(taken.is_same(video) for video in videos):
            videos.insert(0, taken)
        self._note.setText(self._note_text(item, bool(videos), searching, problem))
        self._next.setText(f"Next song ({others} more)")
        self._next.setVisible(others > 0)
        self._fill(videos, track_length, {video.url for video in found if video.needs_account})

    @classmethod
    def _note_text(cls, item: QueueItem, listed: bool, searching: bool, problem: str) -> str:
        if item.status == "done":
            return ("This song is converted. Another video adds it to the queue once more; the finished one stays "
                    f"as it is. {cls._search_text(item, listed, searching, problem)}")
        return cls._search_text(item, listed, searching, problem)

    @staticmethod
    def _search_text(item: QueueItem, listed: bool, searching: bool, problem: str) -> str:
        if searching:
            return "Searching for videos on YouTube Music and YouTube \u2026"
        if problem:
            return f"The videos could not all be searched: {problem}"
        if not listed:
            return "No video comes close. Take a file or a link of your own."
        if item.needs_choice and item.search is not None and item.search.sure is not None:
            # (found for the window of a song that no longer waits)
            return ("The first video has the title, the artist and the length of the track. The song keeps its name "
                    "and cover from Deezer.")
        if item.needs_choice:
            return ("No video is sure to be the recording of this track. These come closest. The song keeps its "
                    "name and cover from Deezer, whichever you take.")
        return "The song keeps its name and cover from Deezer, whichever video it is converted from."

    def _fill(self, videos: list[SongAudio], track_length: float, for_account: set[str]):
        while self._rows.count() > 1:  # (the last one is the stretch)
            entry = self._rows.takeAt(0)
            row = entry.widget() if entry is not None else None
            if row is not None:
                row.hide()
                row.deleteLater()
        for number, video in enumerate(videos):
            self._rows.insertWidget(number, self._row(video, track_length, video.source in for_account))

    def _row(self, video: SongAudio, track_length: float, needs_account: bool) -> QWidget:
        row = QWidget()
        row.setToolTip(video.source)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 2, 0, 2)
        text = QVBoxLayout()
        text.setSpacing(1)
        own_file = video.source_type == "file"
        about = [video.channel, length_text(video.length, track_length)] if not own_file else ["Your file"]
        if needs_account:
            about.append("needs an account")
        for content, style in ((video.title or video.source, "font-size: 13px; color: #f0dfc0;"),
                               (" \u00B7 ".join(part for part in about if part), "font-size: 11px; color: #a09888;")):
            label = _ElidingLabel(content)
            label.setStyleSheet(f"{style} background: transparent;")
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.addWidget(label)
        layout.addLayout(text, 1)
        if not own_file:
            layout.addWidget(self._connected(
                _button("Watch", "ghostButton", "Play it in the browser of the Video tab; this window stays open"),
                lambda: self.watch_requested.emit(video.source)))
        audio = self._item.taken_audio if self._item is not None else None
        taken = audio is not None and audio.is_same(video)
        done = self._item is not None and self._item.status == "done"
        if taken:
            tooltip = f"The song {'was' if done else 'is'} converted from this one"
        else:
            tooltip = "Adds the song to the queue once more, to be converted from this one" if done else ""
        take = _button("Taken" if taken else "Take this one", "primaryButton", tooltip)
        take.setEnabled(not taken)
        layout.addWidget(self._connected(take, lambda: self._take(video)))
        return row

    def _take(self, audio: SongAudio):
        if self._item is not None:
            self.audio_chosen.emit(self._item.id, audio)

    def _choose_file(self):
        extensions = " ".join(f"*{e}" for e in sorted(AUDIO_EXTENSIONS | VIDEO_EXTENSIONS))
        path, _ = QFileDialog.getOpenFileName(
            self, "Select the Audio or Video File of This Song", "",
            f"Audio & Video Files ({extensions});;All Files (*)")
        if not path:
            return
        if path.lower().endswith(".txt"):
            self._show_error("An UltraStar .txt keeps the name of its chart: add it to the queue by itself.")
            return
        self._take(SongAudio(path, "file", title=Path(path).name, chosen=True))

    def _show_link_row(self):
        self._link_row.show()
        self._link.setFocus()

    def _take_link(self):
        link = self._link.text().strip()
        if not is_web_address(link):
            self._show_error("This is no link of a video (https://\u2026).")
        elif is_streaming_link(link):
            self._show_error("A Deezer link has no audio: give the link of a video.")
        else:
            self._take(SongAudio(link, "url", chosen=True))

    def _show_error(self, text: str):
        self._error.setText(text)
        self._error.show()

    def _on_next(self):
        if self._item is not None:
            self.next_requested.emit(self._item.id)
