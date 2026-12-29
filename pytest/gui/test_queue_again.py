"""A finished song queued again (and a waiting one cloned) keeps its own settings."""

import os
from unittest.mock import MagicMock

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.gui import main_window
from src.gui.config import _DEFAULTS
from src.gui.queue_manager import QueueManager
from src.gui.widgets.queue_list import QueueListWidget

_app = QApplication.instance() or QApplication([])

_URL = "https://video.invalid/watch?v=abc"
_SETTINGS = {"song_artist": "Mira Quill", "song_title": "Paper Boats", "title_note": "second try",
             "lyrics_text": "first line\nsecond line", "language_mode": "manual", "language": "de"}


def _manager(**global_settings):
    manager = QueueManager()
    manager._runner.start = MagicMock()
    manager.set_global_config({**_DEFAULTS, "cookie_file": "", **global_settings})
    return manager


def _song(manager, status="done"):
    song = manager.add_item(_URL, "url", "Some Channel - Song")
    song.video_id, song.status, song.settings_overrides = "abc", status, dict(_SETTINGS)
    if status == "done":
        song.exit_code, song.result_info, song.resolved_config = 0, {"language": "en"}, {"language": "en"}
    return song


class TestCloneItem:
    @pytest.mark.parametrize("status", ["pending", "done"])
    def test_a_new_waiting_song_with_the_same_settings(self, status):
        manager = _manager()
        song = _song(manager, status)
        clone = manager.clone_item(song.id)
        assert manager.items == [song, clone] and clone.id != song.id
        assert (clone.input_source, clone.input_type, clone.title, clone.video_id) == (
            _URL, "url", "Some Channel - Song", "abc")
        assert clone.settings_overrides == _SETTINGS
        # Nothing of the run that ended shows as the new song's
        assert (clone.status, clone.exit_code, clone.result_info, clone.resolved_config) == ("pending", None, {}, {})
        assert song.status == status

    def test_the_settings_of_the_two_are_apart(self):
        manager = _manager()
        song = _song(manager)
        song.settings_overrides["nested"] = {"values": [1]}
        clone = manager.clone_item(song.id)
        clone.settings_overrides["nested"]["values"].append(2)
        clone.settings_overrides["language"] = "fr"
        assert song.settings_overrides == {**_SETTINGS, "nested": {"values": [1]}}

    @pytest.mark.parametrize("status", ["running", "failed", "cancelled"])
    def test_not_a_song_that_runs_or_can_be_retried(self, status):
        manager = _manager()
        song = _song(manager, status)
        assert manager.clone_item(song.id) is None and manager.items == [song]

    def test_an_unknown_song(self):
        assert _manager().clone_item("missing") is None

    def test_general_settings_changed_since_then_apply(self):
        manager = _manager(create_karaoke=True, language="en")
        song = manager.add_item(_URL, "url", "Song")
        song.settings_overrides = {"language_mode": "manual", "language": "de"}
        manager.start_all()
        manager._on_item_finished(0)
        assert song.status == "done" and song.resolved_config["create_karaoke"] is True
        manager.set_global_config({**_DEFAULTS, "cookie_file": "", "create_karaoke": False, "language": "en"})
        clone = manager.clone_item(song.id)
        manager.start_all()
        assert clone.status == "running"
        assert (clone.resolved_config["create_karaoke"], clone.resolved_config["language"]) == (False, "de")


class TestQueueAgain:
    """The button of a finished song: a new entry, and its settings open."""

    @pytest.fixture
    def window(self):
        """The window's own methods on a real queue and queue list, the rest of it a mock."""
        window = MagicMock()
        window._config, window._settings_tab.collect_all.return_value = {}, {}
        window._queue_mgr = _manager()
        window._sidebar.queue_list = QueueListWidget()
        window._queue_mgr.item_added.connect(window._sidebar.queue_list.add_item)
        window._on_per_song_settings = lambda item_id: main_window.MainWindow._on_per_song_settings(window, item_id)
        return window

    @staticmethod
    def _queue_again(window, song, monkeypatch, saved=None):
        """Queue ``song`` again; the settings dialog is saved with ``saved``, or cancelled.
        Returns the new song, its row as the dialog opened, and what the dialog got."""
        opened = {}

        def dialog(**kwargs):
            row = window._sidebar.queue_list._item_widgets[window._queue_mgr.items[-1].id]
            opened.update(kwargs, row_title=row._title._full_text, gear=row._gear_btn.toolTip())
            return MagicMock(exec=lambda: saved is not None, get_overrides=lambda: saved)
        monkeypatch.setattr(main_window, "PerSongSettingsDialog", dialog)
        main_window.MainWindow._on_requeue_item(window, song.id)
        return window._queue_mgr.items[-1], opened

    def test_the_settings_open_with_those_of_the_last_time(self, window, monkeypatch):
        song = _song(window._queue_mgr)
        new, opened = self._queue_again(window, song, monkeypatch)
        assert new is not song and opened["overrides"] == _SETTINGS
        # The row has the typed name and the coloured gear from the start
        assert (opened["row_title"], opened["gear"]) == ("Mira Quill - Paper Boats", "Per-song settings (custom)")
        # Cancelled: the song waits with the settings it had
        assert new.status == "pending" and new.settings_overrides == _SETTINGS

    def test_only_the_new_song_is_changed(self, window, monkeypatch):
        song = _song(window._queue_mgr)
        changed = {**_SETTINGS, "language": "fr"}
        new, _ = self._queue_again(window, song, monkeypatch, saved=changed)
        assert new.settings_overrides == changed and song.settings_overrides == _SETTINGS

    def test_restore_defaults_starts_afresh(self, window, monkeypatch):
        song = _song(window._queue_mgr)
        new, _ = self._queue_again(window, song, monkeypatch, saved={})
        row = window._sidebar.queue_list._item_widgets[new.id]
        assert new.settings_overrides == {} and song.settings_overrides == _SETTINGS
        assert row._title._full_text == "Some Channel - Song"
        assert row._gear_btn.toolTip() == "Per-song settings (click to override defaults)"

    def test_a_song_that_is_gone_opens_nothing(self, window, monkeypatch):
        opened = MagicMock()
        monkeypatch.setattr(main_window, "PerSongSettingsDialog", opened)
        main_window.MainWindow._on_requeue_item(window, "missing")
        opened.assert_not_called()
        assert window._queue_mgr.items == []
