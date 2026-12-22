"""Reads the links that the user adds to the queue, off the GUI thread."""

import logging

from PySide6.QtCore import QThread, Signal

from modules.Audio.streaming_platform import (
    deezer_link_kind,
    get_deezer_collection,
    get_deezer_track,
)
from modules.errors import InputError

logger = logging.getLogger(__name__)


def read_link(link: str, cancelled=lambda: False, problems: list[str] | None = None) -> tuple[str, list[tuple[str, str]]]:
    """The name and the ``(track link, title)`` of each song a Deezer link names:
    one for a track, one per track for a playlist or album.

    Raises:
        InputError: for a link that names no song (private, deleted, empty)."""
    kind, link_id = deezer_link_kind(link)
    if kind == "track":
        track = get_deezer_track(link_id)
        return track.title, [(f"https://www.deezer.com/track/{track.id}", f"{track.artist} - {track.title}")]
    name, tracks = get_deezer_collection(kind, link_id, cancelled=cancelled, problems=problems)
    return name, [(track.link, track.display) for track in tracks]


class LinkReader(QThread):
    """Reads one link (the tracks of a playlist, page by page, take a while);
    ``requestInterruption`` stops it between two pages."""

    # link as typed, name of the playlist or album, [(track link, title)]
    songs_read = Signal(str, str, list)
    failed = Signal(str, str)  # link as typed, message

    def __init__(self, link: str, parent=None):
        super().__init__(parent)
        self._link = link

    def run(self):
        problems: list[str] = []
        try:
            name, songs = read_link(self._link, self.isInterruptionRequested, problems)
        except InputError as error:
            self.failed.emit(self._link, str(error))
        except Exception as error:  # a thread must not end silently
            logger.exception("Reading the link %s failed", self._link)
            self.failed.emit(self._link, f"The link could not be read ({error})")
        else:
            if self.isInterruptionRequested():  # the window closes: nothing is added
                return
            self.songs_read.emit(self._link, name, songs)
            for problem in problems:
                self.failed.emit(self._link, problem)
