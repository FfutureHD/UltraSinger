"""Tests for modules/errors.py: the errors that end a run."""

import unittest

from modules.errors import (
    EarlyExit, InputError, MissingToolError, NoNotesError, UltraSingerError, UsageError,
)


class TestErrors(unittest.TestCase):
    def test_message_and_exit_code(self):
        error = UltraSingerError("no luck", 3)
        self.assertEqual((error.message, error.exit_code, str(error)), ("no luck", 3, "no luck"))

    def test_exit_code_is_1_unless_given(self):
        self.assertEqual(UltraSingerError("no luck").exit_code, 1)

    def test_the_kinds_end_with_1_and_are_ultrasinger_errors(self):
        for kind in (UsageError, InputError, MissingToolError, NoNotesError):
            with self.subTest(kind=kind.__name__):
                error = kind("text")
                self.assertIsInstance(error, UltraSingerError)
                self.assertEqual((error.message, error.exit_code), ("text", 1))

    def test_early_exit_is_no_failure_and_has_no_message(self):
        error = EarlyExit()
        self.assertEqual((error.message, error.exit_code), ("", 0))

    def test_a_given_exit_code_wins(self):
        self.assertEqual(UsageError("text", 2).exit_code, 2)
