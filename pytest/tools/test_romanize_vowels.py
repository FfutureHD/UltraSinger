"""Tests for tools/romanize_vowels.py — the heard vowels in romanized Arabic and Hebrew.

Synthetic charts and phonemes; no audio is processed and no model is loaded.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import romanize_vowels as rv  # noqa: E402
from modules import romanization_vowels  # noqa: E402


class TestWithVowels:
    def test_the_vowels_fall_between_the_consonants(self):
        assert rv.with_vowels("mr", ["m", "a", "ɾ"]) == "mar"
        assert rv.with_vowels("shl", ["ʃ", "a", "l"]) == "shal"

    def test_a_vowel_after_the_last_letter_and_before_the_first(self):
        assert rv.with_vowels("hb", ["ħ", "a", "b", "a"]) == "haba"
        assert rv.with_vowels("n", ["i", "n"]) == "in"

    def test_the_written_letters_stay_and_no_vowel_joins_a_written_one(self):
        assert rv.with_vowels("hba", ["h", "a", "b", "a"]) == "haba"
        assert rv.with_vowels("slm", ["s", "a", "l", "aː", "m"]) == "salam"
        assert rv.with_vowels("mr", []) == "mr"

    def test_heard_consonants_are_not_written(self):
        assert rv.with_vowels("mr", ["m", "a", "n", "ɾ"]) == "mar"

    def test_what_has_no_letters_stays(self):
        assert rv.with_vowels("~", ["a"]) == "~"

    def test_vowel_phonemes(self):
        assert romanization_vowels.vowel_of("aː") == "a"
        assert romanization_vowels.vowel_of("aɪ") == "ai"
        assert romanization_vowels.vowel_of("m") is None


class TestFromRomanized:
    def test_the_vowels_are_taken_out_and_the_heard_ones_put_back(self):
        assert rv.without_vowels(" Shálom") == " Shlm"
        assert rv.vowels_back([" ba", "o", "~"], [["b", "a"], ["o"], ["a"]]) == [" ba", "o", "~"]

    def test_a_space_between_words_stays_in_place(self):
        assert rv.with_vowels(" mr ", ["m", "a", "ɾ"]) == " mar "


class TestNotes:
    def test_a_sound_goes_to_its_note_or_the_near_one(self):
        heard = romanization_vowels.heard_by_note([(0, 1), (2, 3)], [(0.5, "m"), (1.9, "a"), (1.5, "x")])
        assert heard == [["m"], ["a"]]

    def test_a_held_note_gives_its_vowel_to_the_note_before(self):
        texts = ["מר", "~", "la"]
        out = rv.vowel_texts(texts, ["mr", "~", "la"], [["m"], ["a", "ɾ"], ["o"]])
        assert out == ["mar", "~", "la"]

    def test_decoding_drops_repeats_and_blanks(self):
        vocab = {"<pad>": 0, "m": 1, "a": 2}
        log_probs = np.eye(3)[[1, 1, 0, 1, 2, 2]]
        assert romanization_vowels.decode(log_probs, vocab) == [(0, "m"), (3, "m"), (4, "a")]

    def test_the_distance_to_a_reference(self):
        assert rv.distance("mr", "mar") == 1
        assert rv.letters_of(["Mar", "~ há"]) == "marha"
        assert rv.reference_distance(["mr"], ["mar"]) == pytest.approx(100 / 3)


CHART = "#TITLE:x\r\n#BPM:300\r\n#GAP:0\r\n: 0 10 0 מר\r\n: 10 10 0 חבא\r\nE\r\n"


class FakeAligner:
    vocab = {"<pad>": 0, "m": 1, "a": 2, "ɾ": 3}

    def __init__(self, voice, device):
        pass

    def log_probs(self, samples):
        frames = np.zeros(int(len(samples) / 320), int)
        frames[[1, 3, 5]] = [1, 2, 3]  # "m a r" at the start
        return np.eye(4)[frames]


def test_both_charts_are_written_outside_the_repository(tmp_path, capsys):
    chart = tmp_path / "song.txt"
    chart.write_bytes(CHART.encode("utf-8"))
    reference = tmp_path / "ref.txt"
    reference.write_bytes(CHART.replace("מר", "mar").replace("חבא", "haba").encode("utf-8"))
    with patch.object(rv, "PhonemeAligner", FakeAligner), patch.object(rv, "espeak_voice", return_value="he"), \
            patch("librosa.load", return_value=(np.zeros(32000, np.float32), 16000)):
        assert rv.main([str(chart), "v.wav", str(tmp_path / "out"), "--language", "he",
                        "--reference", str(reference)]) == 0
    romanized = (tmp_path / "out" / "song [romanized].txt").read_bytes().decode("utf-8")
    vowels = (tmp_path / "out" / "song [vowels].txt").read_bytes().decode("utf-8")
    assert ": 0 10 0 mr\r\n" in romanized and ": 0 10 0 mar\r\n" in vowels
    out = capsys.readouterr().out
    assert "vowels put into 1 of 2 notes" in out and "with vowels" in out


def test_a_romanized_chart_is_its_own_reference(tmp_path, capsys):
    chart = tmp_path / "song.txt"
    chart.write_bytes(CHART.replace("מר", "mar").replace("חבא", "ba").encode("utf-8"))
    with patch.object(rv, "PhonemeAligner", FakeAligner), patch.object(rv, "espeak_voice", return_value="he"), \
            patch("librosa.load", return_value=(np.zeros(32000, np.float32), 16000)):
        assert rv.main([str(chart), "v.wav", str(tmp_path / "out"), "--language", "he", "--from-romanized"]) == 0
    assert ": 0 10 0 mr\r\n" in (tmp_path / "out" / "song [romanized].txt").read_bytes().decode("utf-8")
    assert "with vowels" in capsys.readouterr().out


def test_a_chart_in_a_windows_codepage_is_read(tmp_path):
    chart = tmp_path / "song.txt"
    chart.write_bytes("#TITLE:canción\r\n: 0 10 0 la\r\nE\r\n".encode("cp1252"))
    lines, notes = rv.chart_texts(str(chart))
    assert len(notes) == 1 and "canción" in lines[0]
