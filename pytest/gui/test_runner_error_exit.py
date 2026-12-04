"""The GUI runs UltraSinger as a subprocess and reads its console text and
exit code: an option error still ends it with a one-line text and code 1."""

import os
import unittest

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from src.gui.ultrasinger_runner import ConversionWorker


class TestRunnerReadsAnOptionError(unittest.TestCase):
    def test_text_and_exit_code_reach_the_gui(self):
        lines, codes = [], []
        worker = ConversionWorker(["-i", "test.mp3", "--bpm", "abc"])
        worker.line_output.connect(lines.append)
        worker.finished.connect(codes.append)
        worker.run()
        self.assertEqual(codes, [1])
        self.assertTrue(any("--bpm must be a positive number, got abc" in line for line in lines), lines)
        self.assertFalse(any("Traceback" in line for line in lines), lines)
