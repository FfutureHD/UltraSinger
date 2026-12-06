import unittest

from modules.ProcessData import Failure, ProcessData, failure_lines


class TestRecordFailure(unittest.TestCase):
    def test_a_failure_is_kept_with_what_was_used_instead(self):
        data = ProcessData()
        data.record_failure("onset correction", RuntimeError("boom"), "the words keep their times")
        self.assertEqual(data.failures, [Failure("onset correction", "boom", "the words keep their times")])

    def test_the_error_is_one_line(self):
        data = ProcessData()
        data.record_failure("step", ValueError("first\n  second\tthird"), "x")
        self.assertEqual(data.failures[0].error, "first second third")

    def test_colour_codes_are_left_out(self):
        data = ProcessData()
        data.record_failure("step", ValueError("\x1b[91mError:\x1b[0m bad"), "x")
        self.assertEqual(data.failures[0].error, "Error: bad")

    def test_an_error_without_text_is_named_by_its_type(self):
        data = ProcessData()
        data.record_failure("step", KeyError(), "x")
        self.assertEqual(data.failures[0].error, "KeyError")

    def test_the_failures_of_two_conversions_are_apart(self):
        first, second = ProcessData(), ProcessData()
        first.record_failure("step", "e", "x")
        self.assertEqual(second.failures, [])


class TestFailureLines(unittest.TestCase):
    def test_one_line_each(self):
        lines = failure_lines([Failure("a", "b", "c"), Failure("d", "e", "f")])
        self.assertEqual(lines, ["a: b -> c", "d: e -> f"])


if __name__ == "__main__":
    unittest.main()
