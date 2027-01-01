"""Searches the videos of the queue's Deezer songs, off the GUI thread.

A song that is a Deezer link is converted from the video that matches its track
(see ``streaming_platform``). The search runs when the song waits in the queue,
one song after the other with a pause in between: the video platform takes many
requests in a row for those of a bot. A sure match is kept with the song, a song
without one waits until the user chooses a video. The search has no account: a
song whose video needs one is left to its conversion, when that gets the cookies
of the GUI's browser. A search that fails (no
network, a platform that refuses more requests) says nothing about the song: it
is made again later, and by the conversion of the song.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Callable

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
# After this many searches in a row that failed, the next one waits longer, as do those
# that failed before they are made again
_MAX_FAILED = 3
_PAUSE_AFTER_FAILURES_MS = 10 * 60_000
# A song whose search failed this often (a track that Deezer has no more) is left to its conversion
_MAX_TRIES = 3
# After the platform refused this computer (its bot check, too many requests), which more
# requests only prolong
_PAUSE_AFTER_REFUSAL_MS = 2 * 60 * 60_000
_REFUSAL = "the video platform refuses more requests of this computer for now: its check for bots, or too many requests"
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
    # (the platform's own words for a refusal advise to sign in, which downloads do not need)
    return search, _REFUSAL if search.refused else _plain(search.problem)


class VideoSearches(QObject):
    """Searches the videos of the waiting Deezer songs of ``queue``, and at once
    that of a song whose videos the user wants to see."""

    searched = Signal(str, str)  # item_id, why the search failed ("" when it did not)
    said = Signal(str)  # a line for the console

    # From the thread of a search: item_id, whether all videos were searched, VideoSearch | None, problem
    _ended = Signal(str, bool, object, str)

    def __init__(self, queue: QueueManager, parent=None, *, has_account: Callable[[], bool] = lambda: False):
        """``has_account``: whether a conversion gets the cookies of an account."""
        super().__init__(parent)
        self._queue = queue
        self._has_account = has_account
        self._closed = False
        self._threads: list[threading.Thread] = []
        # The song that is searched in the background, and those searched for the user
        self._current: str | None = None
        self._asked: set[str] = set()
        # Songs whose search failed and is made again after the next long pause, how often
        # that of each song failed, and why the last one did
        self._failed: set[str] = set()
        self._tries: dict[str, int] = {}
        self._problem = ""
        self._failed_in_a_row = 0
        # The pause is only for the failed songs: one that is added meanwhile does not wait
        self._only_failed_wait = False
        # Songs that are left to their conversion, which has the account their video needs
        self._left: set[str] = set()
        # Of the songs searched since the last message: found, without a sure video, given up,
        # left to the conversion
        self._found = self._unsure = self._given_up = self._for_account = 0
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
                and item.id not in self._asked | self._left and self._tries.get(item.id, 0) < _MAX_TRIES)

    def _is_next(self, item: QueueItem) -> bool:
        return item.id not in self._failed and self._waits_for_search(item)

    def _wake(self, *_args):
        """Go on with the next song, unless a search or a pause runs."""
        if self._closed or self._current is not None:
            return
        if self._only_failed_wait and any(self._is_next(item) for item in self._queue.items):
            self._only_failed_wait = False
            self._timer.start(0)
        elif not self._timer.isActive():
            self._timer.start(0)

    def _search_next(self):
        if self._closed or self._current is not None:
            return
        if self._only_failed_wait:  # (the pause is over)
            self._only_failed_wait = False
            self._failed.clear()
        songs = [it for it in self._queue.items if self._is_next(it)]
        if not songs:
            self._tell_found()
            again = sum(map(self._waits_for_search, self._queue.items))
            if again:
                self._only_failed_wait = True
                self._failed_in_a_row = 0
                self.said.emit(f"[Queue] WARNING: The videos of {again} Deezer song{'s' if again > 1 else ''} could not "
                               f"be searched ({self._problem}). The next try is in "
                               f"{_PAUSE_AFTER_FAILURES_MS // 60_000} minutes, or by the conversion.")
                self._timer.start(_PAUSE_AFTER_FAILURES_MS)
            return
        # (those that failed before come last: a dead link does not hold up the others)
        item = min(songs, key=lambda it: self._tries.get(it.id, 0))
        self._current = item.id
        self._start(item, all_videos=False)

    def _tell_found(self):
        """Say once what the searches since the last message found."""
        found = [f"{self._found} found"] if self._found else []
        if self._unsure:
            found.append(f"{self._unsure} without a sure video (not converted before you press Choose... at the song)")
        if self._given_up:
            found.append(f"{self._given_up} not searched ({self._problem}): the conversion tries again")
        if self._for_account:
            found.append(f"{self._for_account} with a video that needs an account: the conversion looks at it")
        if found:
            self.said.emit(f"[Queue] Videos of the Deezer songs: {', '.join(found)}")
        self._found = self._unsure = self._given_up = self._for_account = 0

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
            # (a sure video that is found late, for the window, ends the wait for a choice)
            if (item.status == "pending" and item.audio is None
                    and (not item.no_sure_video or search is not None and search.sure is not None)):
                self._take(item, search, problem)
        if all_videos and (search is None or not search.refused or self._current is not None):
            self._wake()
        else:
            self._go_on(search, problem)
        self.searched.emit(item_id, problem)

    def _take(self, item: QueueItem, search: VideoSearch | None, problem: str):
        if search is not None and search.sure is not None:
            self._found += 1
            self._queue.set_audio(item.id, audio_of_video(search.sure, chosen=False))
        elif search is not None and not problem and search.needs_account and self._has_account():
            self._for_account += item.id not in self._left
            self._left.add(item.id)
        elif search is not None and not problem:
            self._unsure += 1
            self._queue.set_no_sure_video(item.id)
        else:
            self._failed.add(item.id)
            self._problem = problem
            if search is None or not search.refused:  # (a refusal says nothing about the song)
                self._tries[item.id] = self._tries.get(item.id, 0) + 1
                self._given_up += self._tries[item.id] >= _MAX_TRIES
            logger.info("The video of '%s' was not searched: %s", item.title, problem)

    def _go_on(self, search: VideoSearch | None, problem: str):
        """Search the next song in the background after a pause."""
        self._failed_in_a_row = self._failed_in_a_row + 1 if problem else 0
        if search is not None and search.refused:
            self._pause_long(_PAUSE_AFTER_REFUSAL_MS, problem)
        elif self._failed_in_a_row >= _MAX_FAILED and any(map(self._waits_for_search, self._queue.items)):
            self._pause_long(_PAUSE_AFTER_FAILURES_MS, problem)
        else:
            self._timer.start(PAUSE_MS)

    def _pause_long(self, pause_ms: int, problem: str):
        """Make no search for a while; those that failed are made again after it."""
        self._failed.clear()
        self._failed_in_a_row = 0
        self._only_failed_wait = False
        if any(map(self._waits_for_search, self._queue.items)):
            self.said.emit(
                f"[Queue] WARNING: Videos of Deezer songs cannot be searched now ({problem}). The search goes on in "
                f"{pause_ms // 60_000} minutes; a song that is converted before is searched by its conversion.")
        self._timer.start(pause_ms)
