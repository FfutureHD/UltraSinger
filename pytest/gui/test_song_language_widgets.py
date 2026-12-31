"""A language set by hand for a song stays as it was set."""

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialogButtonBox

from src.gui.config import _DEFAULTS
from src.gui.models import QueueItem
from src.gui.queue_file import read_queue_file, write_queue_file
from src.gui.queue_manager import QueueManager
from src.gui.settings_dialog import PerSongSettingsDialog

_app = QApplication.instance() or QApplication(sys.argv)

LANGUAGE_KEYS = ("language_mode", "language")


def _dialog(mode="auto", language="en", overrides=None):
    general = {**_DEFAULTS, "language_mode": mode, "language": language}
    return PerSongSettingsDialog(general, overrides or {}, [])


def _language(dialog):
    return {key: value for key, value in dialog.get_overrides().items() if key in LANGUAGE_KEYS}


def _choose(dialog, language):
    """Choose ``language`` in the dropdown as the user does."""
    combo = dialog._form._language_combo
    combo.setCurrentText(language)
    combo.activated.emit(combo.currentIndex())


MANUAL_EN = {"language_mode": "manual", "language": "en"}


class TestLanguageOfOneSong:

    def test_manual_with_the_general_language_is_stored_whole(self):
        dialog = _dialog()  # (auto, and "en" shown)
        dialog._form._lang_manual.click()
        assert _language(dialog) == MANUAL_EN
        later = {**_DEFAULTS, "language": "de", **dialog.get_overrides()}
        assert later["language"] == "en" and later["language_mode"] == "manual"

    def test_untouched_language_follows_the_general_one(self):
        dialog = _dialog(mode="manual")
        dialog._form._title_note.setText("[Live]")
        assert _language(dialog) == {}

    def test_choosing_the_general_value_sets_it(self):
        dialog = _dialog(mode="manual")
        _choose(dialog, "en")
        assert _language(dialog) == MANUAL_EN

    def test_clicking_the_general_mode_sets_it(self):
        dialog = _dialog()
        dialog._form._lang_auto.click()
        assert _language(dialog) == {"language_mode": "auto", "language": "en"}

    def test_reset_of_the_language_sets_it(self):
        dialog = _dialog(mode="manual")
        dialog._form._reset_language()
        assert _language(dialog) == MANUAL_EN

    def test_saving_again_keeps_what_was_set(self):
        # The general setting became the song's in the meantime
        dialog = _dialog(mode="manual", overrides=dict(MANUAL_EN))
        assert _language(dialog) == MANUAL_EN

    def test_a_language_stored_alone_pins_nothing_more_by_saving(self):
        # (as saved by an earlier version; the general mode is auto by now)
        dialog = _dialog(overrides={"language": "de"})
        assert _language(dialog) == {"language": "de"}

    def test_reset_in_auto_detect_sets_nothing(self):
        dialog = _dialog()
        dialog._form._reset_language()
        assert _language(dialog) == {}

    def test_restore_defaults_clears_it(self):
        dialog = _dialog(overrides=dict(MANUAL_EN))
        dialog.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.RestoreDefaults).click()
        assert dialog.get_overrides() == {}


def test_a_set_language_survives_the_queue_file_and_a_clone(tmp_path):
    item = QueueItem(input_source="https://example.org/watch?v=abc", input_type="url",
                     title="Invented Song", settings_overrides=dict(MANUAL_EN))
    write_queue_file(tmp_path / "queue.json", [item])
    read, notes = read_queue_file(tmp_path / "queue.json", imported=True)
    assert not notes and read[0].settings_overrides == MANUAL_EN
    manager = QueueManager()
    manager.add_items(read)
    assert manager.clone_item(read[0].id).settings_overrides == MANUAL_EN
