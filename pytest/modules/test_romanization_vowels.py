"""Tests for the heard vowels of Arabic and Hebrew. Synthetic phonemes; no model is loaded."""

import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from modules import romanization_vowels as rv
from modules.romanization import write_romanized_chart


class TestSemivowels(unittest.TestCase):
    def test_a_written_semivowel_heard_as_a_vowel_is_that_vowel(self):
        self.assertEqual(rv.with_vowels("shlvm", ["ʃ", "a", "l", "oː", "m"], True), "shalom")
        self.assertEqual(rv.with_vowels("dvst", ["d", "uː", "s", "t"], True), "dust")
        self.assertEqual(rv.with_vowels("vm", ["o", "m"], True), "om")
        self.assertEqual(rv.with_vowels("dyr", ["d", "i", "r"], True), "dir")

    def test_a_semivowel_heard_as_a_consonant_stays(self):
        self.assertEqual(rv.with_vowels("vm", ["v", "a", "m"], True), "vam")
        self.assertEqual(rv.with_vowels("yd", ["j", "a", "d"], True), "yad")

    def test_without_the_rule_the_letter_stays(self):
        self.assertIn("v", rv.with_vowels("dvst", ["d", "uː", "s", "t"]))

    def test_only_arabic_and_hebrew_letters_get_vowels(self):
        self.assertTrue(rv.has_these_letters("שלום"))
        self.assertTrue(rv.has_these_letters("سلام"))
        for text in ("สวัสดี", "कमल", "hello", "~", "١٢"):
            self.assertFalse(rv.has_these_letters(text), text)
        self.assertEqual(rv.vowel_texts(["ดี", "סל"], ["dii", "sl"], [["a"], ["s", "a", "l"]]), ["dii", "sal"])


CHART = "#TITLE:x\r\n#BPM:300\r\n#GAP:1000,0\r\n: 0 10 0 של\r\n: 10 10 0 ום\r\n- 30\r\n: 40 10 0 la\r\nE\r\n"


class FakeAligner:
    vocab = {"<pad>": 0, "ʃ": 1, "a": 2, "l": 3, "o": 4, "m": 5}
    chunks: list = []

    def __init__(self, voice, device):
        pass

    def log_probs(self, samples):
        FakeAligner.chunks.append(len(samples))
        frames = np.zeros(len(samples) // 320, int)
        # the line starts 0.5 s before its first note: "ʃ a l" in note 1, "o m" in note 2
        for at, label in ((26, 1), (28, 2), (30, 3), (52, 4), (54, 5)):
            frames[at] = label
        return np.eye(6)[frames]


class TestNoVowelIsDropped(unittest.TestCase):
    def test_a_vowel_against_an_unheard_consonant_is_placed(self):
        for written, heard, want in (("mr", ["m", "a"], "mar"), ("mr", ["a", "ɾ"], "mar"), ("shl", ["ʃ", "a"], "shal"),
                                     ("n", ["a"], "na"), ("l", ["o"], "lo"), ("n", ["i", "n"], "in"),
                                     ("mr br", ["m", "ɾ", "a", "b", "ɾ"], "mra br")):
            self.assertEqual(rv.with_vowels(written, heard, True), want, written)

    def test_a_placeholder_gets_none(self):
        self.assertEqual(rv.with_vowels("~", ["a"], True), "~")
        self.assertEqual(rv.with_vowels(" ", ["a"], False), " a")
        self.assertEqual(rv.vowel_texts(["سل", "\u0640"], ["sl", "~"], [["s", "a", "l"], ["a"]])[1], "~")

    def test_a_note_of_alef_or_ayin_alone_gets_its_vowel(self):
        self.assertEqual(rv.vowel_texts(["ע"], ["'"], [["a"]]), ["'a"])


class TestAddVowels(unittest.TestCase):
    def test_the_times_come_from_the_chart(self):
        times = rv.note_times(CHART.split("\n"))
        self.assertEqual(times[0], (1.0, 1.5, 0))
        self.assertEqual([t[2] for t in times], [0, 0, 1])

    def test_the_lines_with_these_letters_are_listened_to(self):
        FakeAligner.chunks = []
        with tempfile.TemporaryDirectory() as folder, patch.object(rv, "PhonemeAligner", FakeAligner), \
                patch.object(rv, "espeak_voice", return_value="he"), \
                patch("librosa.load", return_value=(np.zeros(16000 * 5, np.float32), 16000)):
            chart = os.path.join(folder, "song.txt")
            with open(chart, "w", encoding="utf-8", newline="") as file:
                file.write(CHART)
            output = write_romanized_chart(chart, "he", lambda lines, texts, romanized: rv.add_vowels(
                lines, texts, romanized, "v.wav", "he")[0])
            with open(output, encoding="utf-8") as file:
                written = file.read()
        self.assertIn(": 0 10 0 shal\n", written)
        self.assertIn(": 10 10 0 om\n", written)
        self.assertEqual(len(FakeAligner.chunks), 1)

    def test_a_chart_without_these_letters_loads_no_model(self):
        with patch.object(rv, "PhonemeAligner", side_effect=AssertionError("loaded")):
            lines = ["#BPM:300", ": 0 10 0 ดี"]
            self.assertEqual(rv.add_vowels(lines, ["ดี"], ["dii"], "v.wav", "th"), (["dii"], None))
