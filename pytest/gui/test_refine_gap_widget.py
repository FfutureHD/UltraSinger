"""Round-trip tests for the "Refine GAP" GUI setting.

ConversionSettingsForm widget -> collect_config() -> UltraSingerRunner.build_args()
-> UltraSinger.py CLI option parsing (init_settings) -> Settings field.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QPushButton

from src.gui import config as config_module
from src.gui import secrets as secrets_module
from src.gui.config import _DEFAULTS
from src.gui.settings_tab import ConversionSettingsForm
from src.gui.ultrasinger_runner import UltraSingerRunner
from src.UltraSinger import init_settings

_app = QApplication.instance() or QApplication([])


def _cli(args: list[str]) -> list[str]:
    return args[args.index("-i"):] if "-i" in args else ["-i", "test.mp3"] + args


class TestRefineGapSetting(unittest.TestCase):

    def test_default_off_and_no_flag(self):
        self.assertFalse(_DEFAULTS["refine_gap"])
        config = ConversionSettingsForm({"refine_from_vocal": True}).collect_config()
        self.assertFalse(config["refine_gap"])
        args = UltraSingerRunner().build_args(config, "test.mp3")
        self.assertIn("--refine_from_vocal", args)
        self.assertNotIn("--refine_gap", args)
        self.assertFalse(init_settings(_cli(args)).refine_gap)

    def test_on_round_trip(self):
        form = ConversionSettingsForm({"refine_from_vocal": True, "refine_gap": True})
        self.assertTrue(form._refine_gap.isChecked())
        args = UltraSingerRunner().build_args(form.collect_config(), "test.mp3")
        self.assertIn("--refine_gap", args)
        self.assertTrue(init_settings(_cli(args)).refine_gap)
        init_settings(["-i", "test.mp3"])  # reset the shared settings

    def test_settings_saved_while_it_was_on_by_default_keep_it_on(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(config_module, "_CONFIG_DIR", Path(folder)), \
                patch.object(config_module, "_CONFIG_FILE", Path(folder) / "config.json"), \
                patch.object(secrets_module, "_keyring_available", False):
            (Path(folder) / "config.json").write_text('{"refine_from_vocal": true, "refine_gap": true}', encoding="utf-8")
            config = ConversionSettingsForm(config_module.load_config()).collect_config()
        self.assertIn("--refine_gap", UltraSingerRunner().build_args(config, "test.mp3"))

    def test_reset_turns_it_off(self):
        form = ConversionSettingsForm({"refine_from_vocal": True, "refine_gap": True})
        next(button for button in form._refine_gap.parent().findChildren(QPushButton) if button.text() == "\u21BA").click()
        self.assertFalse(form._refine_gap.isChecked())

    def test_not_sent_without_the_refinement(self):
        config = ConversionSettingsForm({"refine_from_vocal": False, "refine_gap": True}).collect_config()
        self.assertNotIn("--refine_gap", UltraSingerRunner().build_args(config, "test.mp3"))

    def test_follows_the_refinement_switch(self):
        form = ConversionSettingsForm({"refine_from_vocal": False})
        self.assertFalse(form._refine_gap.isEnabled())
        form._refine_from_vocal.setChecked(True)
        self.assertTrue(form._refine_gap.isEnabled())
