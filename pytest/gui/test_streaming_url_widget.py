"""The Deezer link that names one song in the GUI: a per-song setting at the top
of the song's settings, passed to the conversion as --streaming_url only when
set, never set by an imported queue file; and the warning on the song's row when
its audio is not as long as the track."""

import os
from unittest.mock import MagicMock

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from src.gui import queue_file
from src.gui.config import _DEFAULTS
from src.gui.models import QueueItem
from src.gui.queue_manager import QueueManager
from src.gui.settings_dialog import PER_SONG_ONLY, PerSongSettingsDialog, ReadOnlySettingsDialog
from src.gui.settings_tab import ConversionSettingsForm
from src.gui.ultrasinger_runner import UltraSingerRunner
from src.gui.widgets.queue_list import QueueListWidget
from src.UltraSinger import init_settings

_app = QApplication.instance() or QApplication([])

LINK = "https://www.deezer.com/track/9"
OTHER_LINK = "https://www.deezer.com/track/8"
LENGTH = ("the audio is 35 s longer than the Deezer track (215 s, the track 180 s): it may be another version "
          "of the song")


class TestTheField:
    def test_per_song_only(self):
        assert _DEFAULTS["streaming_url"] == "" and "streaming_url" in PER_SONG_ONLY
        assert ConversionSettingsForm({"streaming_url": LINK})._streaming_url is None

    def test_between_the_title_and_its_note(self):
        form = ConversionSettingsForm({}, per_song=True)
        first = form._main_layout.itemAt(0).widget()
        first.resize(800, first.sizeHint().height())
        first.layout().activate()
        tops = [field.mapTo(first, field.rect().topLeft()).y()
                for field in (form._song_title, form._streaming_url, form._title_note)]
        assert tops == sorted(tops) and len(set(tops)) == 3
        tooltip = form._streaming_url.toolTip()
        assert "Deezer" in tooltip and "10 seconds" in tooltip

    def test_overrides_of_the_song(self):
        dialog = PerSongSettingsDialog({**_DEFAULTS, "streaming_url": LINK}, {}, [])  # (a global value is never used)
        assert dialog._form._streaming_url.text() == "" and "streaming_url" not in dialog.get_overrides()
        dialog._form._streaming_url.setText(f"  {LINK}\n")
        assert dialog.get_overrides()["streaming_url"] == LINK
        again = PerSongSettingsDialog(dict(_DEFAULTS), {"streaming_url": LINK}, [])
        assert again._form._streaming_url.text() == LINK

    def test_reset(self):
        field = ConversionSettingsForm({"streaming_url": LINK}, per_song=True)._streaming_url
        [button] = [button for button in field.parentWidget().findChildren(QPushButton) if button.text() == "\u21BA"]
        button.click()
        assert field.text() == ""

    @pytest.mark.parametrize("dialog", [PerSongSettingsDialog, ReadOnlySettingsDialog])
    @pytest.mark.parametrize("named, hint", [("keeps_chart_name", "chart"), ("named_by_link", "Deezer link already")])
    def test_switched_off_for_a_song_that_has_its_name(self, dialog, named, hint):
        overrides = [{"streaming_url": LINK}] if dialog is PerSongSettingsDialog else []
        opened = dialog({**_DEFAULTS, "streaming_url": LINK}, *overrides, [], **{named: True})
        form = opened.findChild(ConversionSettingsForm)
        field = form._streaming_url
        assert not field.isEnabled() and field.text() == "" and hint in field.placeholderText()
        assert field.toolTip().startswith("Not for")
        if dialog is PerSongSettingsDialog:
            assert "streaming_url" not in opened.get_overrides()
            # A Deezer link can still have a name of its own
            assert form._song_artist.isEnabled() == (named == "named_by_link")

    @pytest.mark.parametrize("status, dialog", [("pending", "PerSongSettingsDialog"), ("done", "ReadOnlySettingsDialog")])
    @pytest.mark.parametrize("source, named_by_link", [("/music/a.mp3", False), (LINK, True)])
    def test_the_dialog_of_a_song_knows(self, monkeypatch, status, dialog, source, named_by_link):
        from src.gui import main_window
        item = QueueItem(source, "file", "Song", status=status)
        window, opened = MagicMock(), {}
        window._queue_mgr.items = [item]
        window._config, window._settings_tab.collect_all.return_value = {}, {}
        monkeypatch.setattr(main_window, dialog, lambda **kwargs: opened.update(kwargs) or MagicMock(
            exec=lambda: False))
        main_window.MainWindow._on_per_song_settings(window, item.id)
        assert opened["named_by_link"] is named_by_link


class TestTheConversion:
    def test_passed_only_when_set(self):
        runner = UltraSingerRunner()
        for config in ({}, {"streaming_url": "  "}, {"streaming_url": None}):
            assert "--streaming_url" not in runner.build_args(config, "test.mp3")
        args = runner.build_args({"streaming_url": f" {LINK}\0"}, "test.mp3")
        assert init_settings(args[args.index("-i"):]).streaming_url == LINK

    @pytest.mark.parametrize("source, input_type, passed", [
        ("song.mp3", "file", True),
        ("https://video.example/watch?v=x", "url", True),
        # (the command line refuses it for both: they have their name)
        ("song.txt", "file", False),
        (OTHER_LINK, "url", False),
    ])
    def test_the_link_of_a_song_goes_to_its_conversion(self, tmp_path, source, input_type, passed):
        manager = QueueManager()
        manager._runner.start = MagicMock()
        manager.set_global_config({**_DEFAULTS, "cookie_file": "", "streaming_url": OTHER_LINK})
        if input_type == "file":
            (tmp_path / source).write_bytes(b"x")
            source = str(tmp_path / source)
        first, second = (manager.add_item(source, input_type, "Song") for _ in range(2))
        second.settings_overrides = {"streaming_url": LINK}
        manager.start_all()
        # The first song has none of its own: that of the settings is never used
        assert "--streaming_url" not in manager._runner.start.call_args.args[0]
        assert first.resolved_config["streaming_url"] == ""
        manager._on_item_finished(0)
        args = manager._runner.start.call_args.args[0]
        assert ("--streaming_url" in args) == passed
        assert second.resolved_config["streaming_url"] == (LINK if passed else "")

    def test_with_the_stream_of_the_browser(self, tmp_path):
        """The file that the browser downloaded has the video link and the Deezer link."""
        manager = QueueManager()
        manager._runner.start = MagicMock()
        item = manager.add_item("https://video.example/watch?v=x", "url", "Song")
        (audio := tmp_path / "audio.webm").write_bytes(b"x")
        manager._predownload = (item, {**_DEFAULTS, "streaming_url": LINK}, str(audio))
        manager._on_predownload_finished(True, str(audio), "")
        args = manager._runner.start.call_args.args[0]
        assert args[args.index("--video_url") + 1] == item.input_source
        assert args[args.index("--streaming_url") + 1] == LINK


class TestTheQueueFile:
    def test_saved_with_the_queue_and_never_imported(self, tmp_path):
        """An imported file may come from someone else: it sets no web address."""
        path = tmp_path / "queue.json"
        song = QueueItem("/music/a.mp3", "file", "Song", settings_overrides={"streaming_url": LINK, "duet": True})
        queue_file.write_queue_file(path, [song])
        [item], notes = queue_file.read_queue_file(path)
        assert (item.settings_overrides, notes) == ({"streaming_url": LINK, "duet": True}, [])
        [item], [note] = queue_file.read_queue_file(path, imported=True)
        assert item.settings_overrides == {"duet": True}
        assert "'streaming_url' not imported" in note


class TestTheWarning:
    @staticmethod
    def _row(info):
        queue = QueueListWidget()
        item = QueueItem("/music/a.mp3", "file", "Song")
        queue.add_item(item)
        queue.set_result_info(item.id, info)
        row = queue._item_widgets[item.id]
        return row._failures_label, queue

    def test_on_the_row_of_the_song(self):
        label, _queue = self._row({"lyrics_source": "synced", "other_length": LENGTH})
        assert not label.isHidden() and label.text() == "\u26A0 1"
        assert label.toolTip() == "T" + LENGTH[1:]  # (no step failed)

    def test_with_a_failed_step(self):
        label, _queue = self._row({"failures": 1, "failure_lines": ["a: b -> c"], "other_length": LENGTH})
        assert label.text() == "\u26A0 2"
        assert label.toolTip() == ("1 step failed, the chart was made without it:\na: b -> c\n\n" + "T" + LENGTH[1:])

    def test_nothing_to_tell(self):
        label, _queue = self._row({"lyrics_source": "synced"})
        assert label.isHidden()

    def test_read_from_the_console(self):
        manager, item = QueueManager(), QueueItem("/music/a.mp3", "file", "Song")
        manager._current_item = item
        for line in (f"[UltraSinger] Warning: {LENGTH}",
                     "[UltraSinger] Warning: 1 step failed, the chart was made without it:",
                     "[UltraSinger]   a: b -> c", f"[UltraSinger] Warning: {LENGTH}"):
            manager._parse_output_line(line)
        assert item.result_info == {"other_length": LENGTH, "failures": 1, "failure_lines": ["a: b -> c"]}
