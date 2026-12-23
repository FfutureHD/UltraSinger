"""The pipeline's helpers get the settings handed over: only convert() (which main() ends the process with) and init_settings() read the
module's ``settings`` (step C6), and a run changes no option of the Settings it is given."""

import ast
import os
import tempfile
import unittest
from unittest.mock import patch

import src.UltraSinger as us
from src.Settings import Settings

# The functions that make the module's settings, and hand them on
OWN_THE_GLOBAL = {"main", "convert", "init_settings"}
SOURCE = os.path.join(os.path.dirname(__file__), "..", "src", "UltraSinger.py")


def _bound_names(function: ast.FunctionDef) -> set[str]:
    names = {a.arg for a in function.args.args + function.args.kwonlyargs + function.args.posonlyargs}
    names |= {n.id for n in ast.walk(function) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    return names


class TestNoHelperReadsTheGlobal(unittest.TestCase):
    def test_settings_is_a_parameter_of_every_function_that_uses_it(self):
        with open(SOURCE, encoding="utf-8") as source:
            tree = ast.parse(source.read())
        found = []
        for function in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            if function.name in OWN_THE_GLOBAL or "settings" in _bound_names(function):
                continue
            found += [(function.name, n.lineno) for n in ast.walk(function)
                      if isinstance(n, ast.Name) and n.id == "settings"]
        self.assertEqual(found, [], "these read the module's settings: hand them over")


class TestInitProcessData(unittest.TestCase):
    def test_what_the_input_decides_is_in_the_process_data_not_in_the_settings(self):
        settings = Settings()
        with tempfile.TemporaryDirectory() as folder:
            chart = os.path.join(folder, "Artist - Song.txt")
            open(chart, "w").close()
            settings.input_file_path = chart
            settings.output_folder_path = os.path.join(folder, "out")
            parsed = ("Artist - Song", os.path.join(folder, "found"), "audio.mp3", object(), "mp3")
            with patch.object(us, "parse_ultrastar_txt", return_value=parsed), \
                    patch.object(us, "from_ultrastar_txt", return_value=us.ProcessData(
                        media_info=us.MediaInfo(title="Song", artist="Artist"))):
                process_data = us.InitProcessData(settings)
        self.assertTrue(process_data.ignore_audio)
        self.assertTrue(process_data.input_file_is_ultrastar_txt)
        self.assertEqual(process_data.output_folder_path, os.path.join(folder, "found"))
        # the user's options stay as they were given
        self.assertFalse(settings.ignore_audio)
        self.assertEqual(settings.output_folder_path, os.path.join(folder, "out"))


class TestHelpersTakeTheSettingsGiven(unittest.TestCase):
    def test_the_repository_comes_from_the_given_settings(self):
        given = Settings()
        given.segmentation_model_repo = "owner/repo"
        other = Settings()
        other.segmentation_model_repo = None
        with patch.object(us, "settings", other):
            self.assertEqual(us._model_repository(given), "owner/repo")
            self.assertIsNone(us._model_repository(other))
