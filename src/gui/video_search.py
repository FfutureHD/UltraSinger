"""Searches the videos of the queue's Deezer songs, off the GUI thread.

A song that is a Deezer link is converted from the video that matches its track
(see ``streaming_platform``). The search runs when the song waits in the queue,
one song after the other with a pause in between: the video platform takes many
requests in a row for those of a bot. A sure match is kept with the song, a song
without one waits until the user chooses a video. A search that fails (no
network, the platform's bot check) says nothing about the song: its conversion
searches again.
"""

from __future__ import annotations

import logging
import re
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from modules.Audio.streaming_platform import (
    VideoCandidate,
    VideoSearch,
    deezer_track_id,
    find_videos,
    get_deezer_track,
)
from modules.errors import InputError

from .models import QueueItem, SongAudio
from .queue_manager import QueueManager

logger = logging.getLogger(__name__)

# Between the searches of two songs
PAUSE_MS = 3_000
# After this many searches in a row that failed, the next one waits longer
_MAX_FAILED = 3
_PAUSE_AFTER_FAILURES_MS = 10 * 60_000
# After the platform's bot check, which more requests only prolong
_PAUSE_AFTER_BOT_CHECK_MS = 2 * 60 * 60_000
# A search that runs when the window closes ends with its request; it is waited for this long
_CLOSE_WAIT_S = 1.0


def audio_of_video(video: VideoCandidate, chosen: bool) -> SongAudio:
    """The video of a search as the audio of a song."""
    info = video.info
    return SongAudio(
        source=video.url, source_type="url", title=info.get("title") or "",
        channel=info.get("channel") or info.get("uploader") or "",
        length=float(info.get("duration") or 0), chosen=chosen)


def _plain(message: str) -> str:
    """An error of the command line without its colors and its head."""
    return re.sub(r"\x1b\[[0-9;]*m", "", message).replace("[UltraSinger] ", "").replace("ERROR: ", "")


def search_link(link: str, all_videos: bool = False, cancelled=lambda: False) -> tuple[VideoSearch | None, str]:
    """What the search for the video of a Deezer link found, and why it failed ("" when it did not)."""
    try:
        search = find_videos(get_deezer_track(deezer_track_id(link)), all_videos=all_videos, cancelled=cancelled)
    except InputError as error:
        return None, _plain(str(error))
    except Exception as error:  # a thread must not end silently
        logger.exception("The search for the video of %s failed", link)
        return None, str(error) or repr(error)
    return search, _plain(search.problem)


class VideoSearches(QObject):
    """Searches the videos of the waiting Deezer songs of ``queue``, and at once
    that of a song whose videos the user wants to see."""

    searched = Signal(str, str)  # item_id, why the search failed ("" when it did not)
    said = Signal(str)  # a line for the console

    # From the thread of a search: item_id, whether all videos were searched, VideoSearch | None, problem
    _ended = Signal(str, bool, object, str)

    def __init__(self, queue: QueueManager, parent=None):
        super().__init__(parent)
        self._queue = queue
        self._closed = False
        self._threads: list[threading.Thread] = []
        # The song that is searched in the background, and those searched for the user
        self._current: str | None = None
        self._asked: set[str] = set()
        # Songs whose search failed: their conversion searches them
        self._failed: set[str] = set()
        self._failed_in_a_row = 0
        # Of the songs searched since the last message: found, without a sure video
        self._found = self._unsure = 0
        self._ended.connect(self._on_ended, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._search_next)
        queue.item_added.connect(self._wake)
        queue.item_status_changed.connect(self._wake)
        self._wake()

    def search_now(self, item_id: str):
        """Search all videos of a song at once, for the user to choose from."""
        item = self._item(item_id)
        if item is None or item_id in self._asked or self._closed:
            return
        self._asked.add(item_id)
        self._start(item, all_videos=True)

    def is_searching(self, item_id: str) -> bool:
        """Whether all videos of the song are searched now (see ``search_now``)."""
        return item_id in self._asked

    def shutdown(self):
        """Stop the searches (the window is closing)."""
        self._closed = True
        self._timer.stop()
        deadline = time.monotonic() + _CLOSE_WAIT_S
        for thread in self._threads:
            thread.join(timeout=max(0.0, deadline - time.monotonic()))

    def _item(self, item_id: str) -> QueueItem | None:
        return next((item for item in self._queue.items if item.id == item_id), None)

    def _waits_for_search(self, item: QueueItem) -> bool:
        return (item.status == "pending" and item.named_by_link and item.audio is None and not item.no_sure_video
                and item.id not in self._failed and item.id not in self._asked)

    def _wake(self, *_args):
        """Go on with the next song, unless a search or a pause runs."""
        if not self._closed and self._current is None and not self._timer.isActive():
            self._timer.start(0)

    def _search_next(self):
        if self._closed or self._current is not None:
            return
        item = next((it for it in self._queue.items if self._waits_for_search(it)), None)
        if item is None:
            self._tell_found()
            return
        self._current = item.id
        self._start(item, all_videos=False)

    def _tell_found(self):
        """Say once what the searches since the last message found."""
        if self._unsure:
            self.said.emit(
                f"[Queue] Videos of the Deezer songs searched: {self._found} found, {self._unsure} without a sure "
                f"video. Press Choose... at the orange songs: they are not converted before.")
        elif self._found:
            self.said.emit(f"[Queue] Videos of the Deezer songs searched: {self._found} found")
        self._found = self._unsure = 0

    def _start(self, item: QueueItem, all_videos: bool):
        # A daemon thread, not a QThread: closing the window must not wait for a slow
        # request, and a QThread destroyed while running aborts the application
        thread = threading.Thread(target=self._run, args=(item.id, item.input_source, all_videos),
                                  name="video-search", daemon=True)
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()

    def _run(self, item_id: str, link: str, all_videos: bool):
        search, problem = search_link(link, all_videos, lambda: self._closed)
        if self._closed:
            return
        try:
            self._ended.emit(item_id, all_videos, search, problem)
        except RuntimeError:  # the window is gone meanwhile
            logger.debug("The result of a video search came too late")

    def _on_ended(self, item_id: str, all_videos: bool, search: VideoSearch | None, problem: str):
        """Keep the result with its song (unless it was removed or started meanwhile,
        or the user chose a video), and go on with the next one after a pause."""
        if self._closed:
            return
        if all_videos:
            self._asked.discard(item_id)
        else:
            self._current = None
        item = self._item(item_id)
        if item is not None:
            # (what was listed for the user is not replaced by the shorter list of the background)
            if search is not None and (all_videos or item.search is None or not item.search.complete):
                item.search = search
            if item.status == "pending" and item.audio is None and not item.no_sure_video:
                self._take(item, search, problem)
        if not all_videos:
            self._timer.start(self._pause(search, problem))
        else:
            self._wake()
        self.searched.emit(item_id, problem)

    def _take(self, item: QueueItem, search: VideoSearch | None, problem: str):
        if search is not None and search.sure is not None:
            self._found += 1
            self._queue.set_audio(item.id, audio_of_video(search.sure, chosen=False))
        elif search is not None and not problem:
            self._unsure += 1
            self._queue.set_no_sure_video(item.id)
        else:
            self._failed.add(item.id)
            logger.info("The video of '%s' was not searched: %s", item.title, problem)

    def _pause(self, search: VideoSearch | None, problem: str) -> int:
        """Milliseconds until the next song is searched in the background."""
        self._failed_in_a_row = self._failed_in_a_row + 1 if problem else 0
        if search is not None and search.bot_check:
            pause, why = _PAUSE_AFTER_BOT_CHECK_MS, "the video platform asked to confirm that this is not a bot"
        elif self._failed_in_a_row >= _MAX_FAILED:
            pause, why = _PAUSE_AFTER_FAILURES_MS, problem
        else:
            return PAUSE_MS
        self._failed_in_a_row = 0
        self._failed.clear()  # (tried again after the pause)
        self.said.emit(
            f"[Queue] WARNING: The videos of the Deezer songs cannot be searched now ({why}). The search goes on in "
            f"{pause // 60_000} minutes; a song that is converted before is searched by its conversion.")
        return pause
