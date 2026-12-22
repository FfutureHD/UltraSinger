"""Links of Deezer in the queue: read in a thread, added as one item per song, dropped on the list."""

import os
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QApplication

from modules.errors import InputError
from src.gui import link_reader
from src.gui.config import _DEFAULTS
from src.gui.queue_manager import QueueManager
from src.gui.widgets.queue_list import QueueListWidget
from src.gui.widgets.sidebar import Sidebar
from src.modules.Audio.streaming_platform import CollectionTrack, DeezerTrack

_app = QApplication.instance() or QApplication([])

_TRACK = "https://www.deezer.com/track/42"


class TestReadLink:
    def test_a_track_is_one_song(self):
        track = DeezerTrack(id=42, artist="Test Band", title="Blue Harbour", title_short="Blue Harbour", duration=200)
        with patch.object(link_reader, "get_deezer_track", return_value=track):
            name, songs = link_reader.read_link(_TRACK)
        assert songs == [(_TRACK, "Test Band - Blue Harbour")]

    def test_a_playlist_is_one_song_per_track(self):
        tracks = [CollectionTrack(1, "A", "One"), CollectionTrack(2, "B", "Two")]
        with patch.object(link_reader, "get_deezer_collection", return_value=("Mix", tracks)) as get:
            name, songs = link_reader.read_link("https://www.deezer.com/en/playlist/7")
        assert get.call_args.args == ("playlist", 7)
        assert name == "Mix"
        assert songs == [("https://www.deezer.com/track/1", "A - One"), ("https://www.deezer.com/track/2", "B - Two")]


class TestLinkReader:
    def _run(self, **patches):
        reader = link_reader.LinkReader("https://www.deezer.com/playlist/7")
        read, failed = MagicMock(), MagicMock()
        reader.songs_read.connect(read)
        reader.failed.connect(failed)
        with patch.object(link_reader, "read_link", **patches):
            reader.run()  # in this thread: the signals arrive at once
        return read, failed

    def test_problems_of_a_partial_read_are_reported_after_the_songs(self):
        def read(link, cancelled, problems):
            problems.append("only the first 2 tracks were read")
            return "Mix", [("l", "t")]

        songs, failed = self._run(side_effect=read)
        songs.assert_called_once()
        failed.assert_called_once_with("https://www.deezer.com/playlist/7", "only the first 2 tracks were read")

    def test_an_interrupted_reader_adds_nothing(self):
        reader = link_reader.LinkReader("https://www.deezer.com/playlist/7")
        read = MagicMock()
        reader.songs_read.connect(read)
        # requestInterruption does nothing while the thread does not run
        with patch.object(reader, "isInterruptionRequested", return_value=True), \
                patch.object(link_reader, "read_link", return_value=("Mix", [("l", "t")])):
            reader.run()
        read.assert_not_called()

    def test_the_songs_are_reported(self):
        read, failed = self._run(return_value=("Mix", [("l", "t")]))
        read.assert_called_once_with("https://www.deezer.com/playlist/7", "Mix", [("l", "t")])
        failed.assert_not_called()

    def test_a_private_playlist_gives_a_message_and_no_items(self):
        read, failed = self._run(side_effect=InputError("Deezer has no such playlist"))
        read.assert_not_called()
        failed.assert_called_once_with("https://www.deezer.com/playlist/7", "Deezer has no such playlist")

    def test_an_unexpected_error_is_reported_too(self):
        read, failed = self._run(side_effect=RuntimeError("boom"))
        read.assert_not_called()
        assert "boom" in failed.call_args.args[1]


class TestQueueListDrops:
    def _mime(self, text=None, urls=()):
        mime = QMimeData()
        if text is not None:
            mime.setText(text)
        if urls:
            mime.setUrls([QUrl(u) for u in urls])
        return mime

    def test_links_of_a_service_are_found_once(self):
        mime = self._mime("https://www.deezer.com/playlist/7 https://example.invalid/x https://www.deezer.com/playlist/7",
                          urls=["https://www.deezer.com/playlist/7"])
        assert QueueListWidget._dropped_links(mime) == ["https://www.deezer.com/playlist/7"]

    def test_a_file_is_no_link(self):
        assert QueueListWidget._dropped_links(self._mime(urls=["file:///tmp/song.mp3"])) == []

    def test_a_video_link_is_not_taken_here(self):
        assert QueueListWidget._dropped_links(self._mime("https://www.youtube.com/watch?v=abc")) == []

    def test_drop_emits_each_link(self):
        widget = QueueListWidget()
        got = []
        widget.link_dropped.connect(got.append)
        event = MagicMock()
        event.mimeData.return_value = self._mime("https://www.deezer.com/track/1\nhttps://www.deezer.com/track/2")
        widget.dropEvent(event)
        assert got == ["https://www.deezer.com/track/1", "https://www.deezer.com/track/2"]
        event.acceptProposedAction.assert_called_once()


class TestSidebarLinkField:
    def test_the_typed_link_is_handed_on_and_the_field_emptied(self):
        sidebar = Sidebar()
        got = []
        sidebar.link_added.connect(got.append)
        sidebar._link_edit.setText("  https://www.deezer.com/track/1 ")
        sidebar._on_link_submitted()
        assert got == ["https://www.deezer.com/track/1"]
        assert sidebar._link_edit.text() == ""
        sidebar._on_link_submitted()  # nothing typed: nothing added
        assert len(got) == 1


class TestRunNextForALink:
    def test_no_video_id_message_for_a_deezer_item(self):
        manager = QueueManager()
        manager._runner.start = MagicMock()
        manager.set_global_config({**_DEFAULTS, "cookie_file": ""})
        manager.set_media_interceptor(MagicMock())
        manager.set_potoken_available(False)
        lines = []
        manager.line_output.connect(lines.append)
        manager.add_item(_TRACK, "url", "Test Band - Blue Harbour")
        manager._run_next()
        assert not any("No video ID" in line for line in lines)
        assert manager._runner.start.call_args.args[0][:2] == ["-i", _TRACK]


class TestMainWindowHandlers:
    """The wiring of MainWindow's link handlers, on a stand-in for the window."""

    def _window(self):
        from src.gui.main_window import MainWindow
        window = MagicMock()
        window._link_readers = []
        window._TAB_CONSOLE = "console"
        return MainWindow, window

    def test_a_link_that_is_no_streaming_link_is_refused(self):
        window_class, window = self._window()
        with patch("src.gui.main_window.LinkReader") as reader:
            window_class._on_add_link(window, "https://www.youtube.com/watch?v=abc")
        reader.assert_not_called()
        assert "no link of a Deezer" in window._queue_tab.append_log.call_args.args[0]
        window._sidebar.set_active.assert_called_once_with("console")

    def test_a_link_starts_a_reader(self):
        window_class, window = self._window()
        with patch("src.gui.main_window.LinkReader") as reader:
            window_class._on_add_link(window, _TRACK)
        reader.return_value.start.assert_called_once()
        assert window._link_readers == [reader.return_value]

    def test_the_songs_read_become_items_one_each(self):
        window_class, window = self._window()
        window_class._on_link_read(window, "l", "Mix", [("a", "A - One"), ("b", "B - Two")])
        assert [c.args for c in window._queue_mgr.add_item.call_args_list] == [
            ("a", "url", "A - One"), ("b", "url", "B - Two")]
        window._update_queue_buttons.assert_called_once()

    def test_a_failed_link_shows_the_console(self):
        window_class, window = self._window()
        window_class._on_link_failed(window, "l", "Deezer has no such playlist")
        assert "no such playlist" in window._queue_tab.append_log.call_args.args[0]
        window._sidebar.set_active.assert_called_once_with("console")
