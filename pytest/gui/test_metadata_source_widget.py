"""Round-trip tests for the "Song Name From" GUI setting (--metadata_source).

ConversionSettingsForm widget -> collect_config() -> UltraSingerRunner.build_args()
-> UltraSinger.py CLI option parsing (init_settings) -> Settings field.
"""

import os
import unittest

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.gui.config import _DEFAULTS
from src.gui.settings_tab import ConversionSettingsForm
from src.gui.ultrasinger_runner import UltraSingerRunner
from src.UltraSinger import init_settings

_app = QApplication.instance() or QApplication([])


def _cli(args: list[str]) -> list[str]:
    return args[args.index("-i"):] if "-i" in args else ["-i", "test.mp3"] + args


class TestMetadataSourceSetting(unittest.TestCase):

    def test_default_auto_is_the_cli_default(self):
        self.assertEqual(_DEFAULTS["metadata_source"], "auto")
        config = ConversionSettingsForm({}).collect_config()
        self.assertEqual(config["metadata_source"], "auto")
        args = UltraSingerRunner().build_args(config, "test.mp3")
        self.assertNotIn("--metadata_source", args)
        self.assertEqual(init_settings(_cli(args)).metadata_source, "auto")

    def test_round_trip(self):
        for value in ("tags", "musicbrainz"):
            with self.subTest(value=value):
                form = ConversionSettingsForm({"metadata_source": value})
                args = UltraSingerRunner().build_args(form.collect_config(), "test.mp3")
                self.assertEqual(args[args.index("--metadata_source") + 1], value)
                self.assertEqual(init_settings(_cli(args)).metadata_source, value)
        init_settings(["-i", "test.mp3"])  # reset the shared settings

    def test_unknown_config_value_shows_the_default(self):
        form = ConversionSettingsForm({"metadata_source": "bogus"})
        self.assertEqual(form.collect_config()["metadata_source"], "auto")

    def test_choices(self):
        choices = ConversionSettingsForm({})._metadata_source
        self.assertEqual([(choices.itemText(i), choices.itemData(i)) for i in range(choices.count())],
                         [("Tags, then file name", "auto"), ("File name only", "musicbrainz"),
                          ("Tags only, no lookup", "tags")])

    def test_tooltip_explains_each_choice(self):
        choices = ConversionSettingsForm({})._metadata_source
        self.assertIn("MusicBrainz", choices.toolTip())
        for i in range(choices.count()):
            self.assertIn(f"'{choices.itemText(i)}'", choices.toolTip())
