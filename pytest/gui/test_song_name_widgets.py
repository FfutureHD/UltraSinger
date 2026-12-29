"""Artist and title of one song typed in the GUI: two per-song settings at the
top of the song's settings, passed to the conversion as --song_artist and
--song_title only when set, and shown in the queue list at once."""

import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea

from src.gui import queue_file, settings_tab
from src.gui.config import _DEFAULTS
from src.gui.models import QueueItem
from src.gui.queue_manager import QueueManager
from src.gui.settings_dialog import PER_SONG_ONLY, PerSongSettingsDialog, ReadOnlySettingsDialog
from src.gui.settings_tab import ConversionSettingsForm
from src.gui.ultrasinger_runner import UltraSingerRunner
from src.gui.widgets.queue_list import QueueListWidget
from src.UltraSinger import init_settings

_app = QApplication.instance() or QApplication([])

NAME = {"song_artist": "Mira Quill", "song_title": "Paper Boats"}
KEYS = tuple(NAME)


def _names(overrides):
    return {key: value for key, value in overrides.items() if key in KEYS}


def _fields(form):
    return form._song_artist, form._song_title


class TestTheFields:
    @pytest.mark.parametrize("key", KEYS)
    def test_per_song_only(self, key):
        assert _DEFAULTS[key] == ""
        assert key in PER_SONG_ONLY
        assert key in queue_file.PER_SONG_SETTINGS

    def test_above_the_title_note(self):
        form = ConversionSettingsForm({}, per_song=True)
        first = form._main_layout.itemAt(0).widget()
        first.resize(800, first.sizeHint().height())
        first.layout().activate()
        tops = [field.mapTo(first, field.rect().topLeft()).y() for field in (*_fields(form), form._title_note)]
        assert tops == sorted(tops) and len(set(tops)) == 3
        for field in _fields(form):
            assert field.placeholderText() == "Empty: found as usual" and field.isEnabled()
            assert "exactly as typed" in field.toolTip()

    def test_not_in_the_global_settings(self):
        form = ConversionSettingsForm(dict(NAME))
        assert _fields(form) == (None, None)
        # the values of the settings are kept as they are: the dialog of a song compares with them
        assert {key: form.collect_config()[key] for key in KEYS} == NAME

    def test_reset(self):
        form = ConversionSettingsForm(dict(NAME), per_song=True)
        for field in _fields(form):
            assert field.text()
            [button] = [button for button in field.parentWidget().findChildren(QPushButton) if button.text() == "\u21BA"]
            button.click()
            assert field.text() == ""

    def test_overrides_of_the_song(self):
        dialog = PerSongSettingsDialog({**_DEFAULTS, **NAME}, {}, [])  # (a global value is never used)
        assert [field.text() for field in _fields(dialog._form)] == ["", ""]
        assert _names(dialog.get_overrides()) == {}
        dialog._form._song_artist.setText("  Mira   Quill\n")
        assert _names(dialog.get_overrides()) == {"song_artist": "Mira   Quill"}  # (as typed)
        again = PerSongSettingsDialog(dict(_DEFAULTS), NAME, [])
        assert again._form._song_title.text() == "Paper Boats"

    def test_length(self):
        """As long as an imported queue may set."""
        form = ConversionSettingsForm({}, per_song=True)
        form._song_title.insert("x" * 300)
        title = form.collect_config()["song_title"]
        assert len(title) == form.SONG_NAME_MAX
        assert queue_file._checked_setting("song_title", title, imported=True) == (title, None)

    @pytest.mark.parametrize("dialog", [PerSongSettingsDialog, ReadOnlySettingsDialog])
    def test_switched_off_for_an_ultrastar_txt(self, dialog):
        overrides = [dict(NAME)] if dialog is PerSongSettingsDialog else []
        opened = dialog({**_DEFAULTS, **NAME}, *overrides, [], keeps_chart_name=True)
        form = opened.findChild(ConversionSettingsForm)
        for field in _fields(form):
            assert not field.isEnabled() and field.text() == ""
            assert "UltraStar txt" in field.toolTip()
        if dialog is PerSongSettingsDialog:
            assert form._title_note.isEnabled()
            assert _names(opened.get_overrides()) == {}

    def test_the_hint_of_a_field_switched_off_can_be_read(self, request):
        """It is as light as that of the title note, in the style of the app."""
        request.addfinalizer(lambda: _app.setStyleSheet(""))
        _app.setStyleSheet((Path(settings_tab.__file__).parent / "resources" / "styles.qss").read_text(encoding="utf-8"))
        form = ConversionSettingsForm(dict(_DEFAULTS), per_song=True, keeps_chart_name=True)
        request.addfinalizer(form.close)
        form.show()
        _app.processEvents()

        def lightest(field):
            image = field.grab().toImage()
            return max(image.pixelColor(x, y).lightness() for x in range(12, image.width() // 2)
                       for y in range(8, image.height() - 8))
        assert min(lightest(field) for field in _fields(form)) >= lightest(form._title_note) - 12


class TestTheWidthOfTheDialog:
    """The reset buttons at the right edge of the form are in the window as it opens."""

    @pytest.mark.parametrize("make", [
        lambda: PerSongSettingsDialog(dict(_DEFAULTS), {}, []),
        lambda: ReadOnlySettingsDialog(dict(_DEFAULTS), []),
    ])
    @pytest.mark.parametrize("styled", [False, True])
    def test_wide_enough_whatever_the_lyrics_folder(self, make, styled, request, monkeypatch, tmp_path):
        folder = tmp_path / ("a long folder name " * 12)
        monkeypatch.setattr(settings_tab, "lyrics_sources_folder", lambda: folder)
        if styled:  # (as in the app, where the fields are wider than the plain ones)
            request.addfinalizer(lambda: _app.setStyleSheet(""))
            _app.setStyleSheet((Path(settings_tab.__file__).parent / "resources" / "styles.qss").read_text(encoding="utf-8"))
        dialog = make()
        request.addfinalizer(dialog.close)
        dialog.show()
        _app.processEvents()
        form, scroll = dialog.findChild(ConversionSettingsForm), dialog.findChild(QScrollArea)
        assert form.width() <= scroll.viewport().width()
        dialog.resize(100, 100)  # (no narrower than the form)
        _app.processEvents()
        assert form.width() <= scroll.viewport().width()
        label = form.findChild(settings_tab._PathLabel)
        assert "\u2026" in label.text() and str(folder) in label.toolTip()
        label.setSelection(0, 5)
        QTest.keyClick(label, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        assert QApplication.clipboard().text() == str(folder)  # (all of it)


class TestTheConversion:
    def test_passed_only_when_set(self):
        runner = UltraSingerRunner()
        for config in ({}, {"song_artist": "  ", "song_title": ""}, {"song_artist": None}):
            args = runner.build_args(config, "test.mp3")
            assert "--song_artist" not in args and "--song_title" not in args
        args = runner.build_args({"song_artist": "-Mira\0 Quill-"}, "test.mp3")
        assert args[args.index("--song_artist") + 1] == "-Mira  Quill-" and "--song_title" not in args
        settings = init_settings((args := runner.build_args(NAME, "test.mp3"))[args.index("-i"):])
        assert (settings.song_artist, settings.song_title) == ("Mira Quill", "Paper Boats")

    @pytest.mark.parametrize("source, input_type, passed", [
        ("song.mp3", "file", True),
        ("https://video.example/watch?v=x", "url", True),
        ("song.txt", "file", False),  # (the command line refuses it: the chart keeps its name)
    ])
    def test_the_name_of_a_song_goes_to_its_conversion(self, tmp_path, source, input_type, passed):
        manager = QueueManager()
        manager._runner.start = MagicMock()
        manager.set_global_config({**_DEFAULTS, "cookie_file": "", "song_artist": "[from the settings]"})
        if input_type == "file":
            (tmp_path / source).write_bytes(b"x")
            source = str(tmp_path / source)
        song = manager.add_item(source, input_type, "Song")
        song.settings_overrides = {"song_title": "Paper Boats"}
        manager.start_all()
        args = manager._runner.start.call_args.args[0]
        assert "--song_artist" not in args and ("--song_title" in args) == passed
        assert song.resolved_config["song_title"] == ("Paper Boats" if passed else "")


class TestTheQueueList:
    @pytest.mark.parametrize("title, typed, shown", [
        ("Some Channel - Song", {}, "Some Channel - Song"),
        ("Some Channel - Song", NAME, "Mira Quill - Paper Boats"),
        # One alone: with the rest of the old name
        ("Some Channel - Paper Boats (Official Video)", {"song_artist": "Mira Quill"},
         "Mira Quill - Paper Boats (Official Video)"),
        ("03 paper boats final", {"song_artist": "Mira Quill"}, "Mira Quill - 03 paper boats final"),
        ("Mira Quill \u2013 Song", {"song_title": "Paper Boats"}, "Mira Quill - Paper Boats"),
        ("Paper Boats - Mira Quill", {"song_title": "Paper Boats"}, "Mira Quill - Paper Boats"),
        ("Track 13", {"song_title": "Paper Boats"}, "Paper Boats (Track 13)"),
        ("Paper boats", {"song_title": "Paper Boats"}, "Paper Boats"),
        ("Song", {"song_artist": " \n", "song_title": None}, "Song"),
    ])
    def test_the_typed_name(self, title, typed, shown):
        item = QueueItem("/music/song.mp3", "file", title, settings_overrides=typed)
        assert item.shown_title == shown
        assert item.title == title

    def test_the_title_of_a_video_is_split_as_in_its_conversion(self):
        """At a dash without spaces too; a file name is not."""
        for source, input_type, shown in (("https://video.example/watch?v=x", "url", "Mira Quill - Paper Boats"),
                                          ("/music/song.mp3", "file", "Mira Quill - Someone-Paper Boats")):
            item = QueueItem(source, input_type, "Someone-Paper Boats", settings_overrides={"song_artist": "Mira Quill"})
            assert item.shown_title == shown

    def test_not_for_an_ultrastar_txt(self):
        assert QueueItem("/music/Song.TXT", "file", "A - B", settings_overrides=NAME).shown_title == "A - B"

    def test_the_old_name_stays_in_the_tooltip(self):
        """Also of a restored, imported or cloned song, which arrives with its settings."""
        queue = QueueListWidget()
        plain = QueueItem("/music/a.mp3", "file", "Some Channel - Song")
        typed = QueueItem("/music/a.mp3", "file", "Some Channel - Song", settings_overrides=NAME)
        for item in (plain, typed):
            queue.add_item(item)
        rows = [queue._item_widgets[item.id] for item in (plain, typed)]
        before, after = "Some Channel - Song\n/music/a.mp3", "Mira Quill - Paper Boats\nSome Channel - Song\n/music/a.mp3"
        assert [row.toolTip() for row in rows] == [before, after]
        assert [row._title.text() for row in rows] == ["Some Channel - Song", "Mira Quill - Paper Boats"]
        # The settings of the song are saved, then its name is taken out again
        for settings, title, tooltip in ((NAME, "Mira Quill - Paper Boats", after), ({}, "Some Channel - Song", before)):
            plain.settings_overrides = settings
            queue.set_shown_title(plain.id, plain.shown_title)
            assert (rows[0]._title._full_text, rows[0].toolTip()) == (title, tooltip)
        queue.set_shown_title("gone", "x")

    def test_the_dialog_of_a_song_changes_its_row(self, monkeypatch):
        from src.gui import main_window
        item = QueueItem("/music/a.mp3", "file", "Some Channel - Song")
        window, opened = MagicMock(), {}
        window._queue_mgr.items = [item]
        window._config, window._settings_tab.collect_all.return_value = {}, {}

        def dialog(**kwargs):
            opened.update(kwargs)
            return MagicMock(exec=lambda: True, get_overrides=lambda: dict(NAME))
        monkeypatch.setattr(main_window, "PerSongSettingsDialog", dialog)
        main_window.MainWindow._on_per_song_settings(window, item.id)
        assert opened["title"] == "Some Channel - Song" and opened["keeps_chart_name"] is False
        window._sidebar.queue_list.set_shown_title.assert_called_once_with(item.id, "Mira Quill - Paper Boats")


class TestTheQueueFile:
    def test_saved_with_the_queue(self, tmp_path):
        path = tmp_path / "queue.json"
        queue_file.write_queue_file(path, [QueueItem("/music/a.mp3", "file", "Song", settings_overrides=dict(NAME))])
        for imported in (False, True):
            [item], notes = queue_file.read_queue_file(path, imported=imported)
            assert (item.title, item.settings_overrides, notes) == ("Song", NAME, [])

    @pytest.mark.parametrize("key", KEYS)
    def test_an_imported_file_may_set_one_line(self, key):
        assert queue_file._checked_setting(key, "x" * 200, imported=True) == ("x" * 200, None)
        for value in ("two\nlines", "a\0b", "x" * 201):
            assert queue_file._checked_setting(key, value, imported=True)[0] is None
