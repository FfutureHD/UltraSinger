"""Tests for the small helpers run() shares between its two passes: the onset
correction, the syllable split, the vocal gap fill and the rebuilding of the
transcription from notes."""

import inspect
import unittest
from types import SimpleNamespace
from unittest import mock

from src import UltraSinger
from src.modules.Speech_Recognition.TranscribedData import TranscribedData


def _process_data(words=("a", "b")):
    return SimpleNamespace(
        transcribed_data=[TranscribedData(word=w, start=i, end=i + 1) for i, w in enumerate(words)],
        pitched_data="pitch",
        media_info=SimpleNamespace(bpm=120.0),
        process_data_paths=SimpleNamespace(whisper_audio_path="whisper.wav"),
        record_failure=mock.MagicMock(),
    )


class TestCorrectOnsets(unittest.TestCase):

    def test_words_are_snapped_to_the_onsets_of_the_vocals(self):
        process_data = _process_data()
        with mock.patch("modules.Audio.onset_correction.detect_vocal_onsets", return_value=[0.5]) as detect, \
                mock.patch("modules.Audio.onset_correction.snap_to_onsets", return_value=["snapped"]) as snap:
            UltraSinger._correct_onsets(process_data)
        detect.assert_called_once_with("whisper.wav")
        self.assertEqual(snap.call_args.args[1], [0.5])
        self.assertEqual(process_data.transcribed_data, ["snapped"])

    def test_a_failure_is_printed_and_the_words_stay(self):
        process_data = _process_data()
        words = process_data.transcribed_data
        with mock.patch("modules.Audio.onset_correction.detect_vocal_onsets", side_effect=RuntimeError("boom")), \
                mock.patch("builtins.print") as printed:
            UltraSinger._correct_onsets(process_data)
        self.assertIs(process_data.transcribed_data, words)
        self.assertIn("Onset correction skipped: boom", printed.call_args.args[0])
        self.assertEqual(process_data.record_failure.call_args.args[0], "onset correction")


class TestPrintFailures(unittest.TestCase):

    def _printed(self, failures):
        from src.modules.ProcessData import ProcessData
        data = ProcessData(failures=failures)
        with mock.patch("builtins.print") as printed:
            UltraSinger._print_failures(data)
        return [call.args[0] for call in printed.call_args_list]

    def test_nothing_is_printed_without_failures(self):
        self.assertEqual(self._printed([]), [])

    def test_the_count_and_one_line_each(self):
        from src.modules.ProcessData import Failure
        lines = self._printed([Failure("onset correction", "boom", "the words stay"),
                               Failure("vocal gap fill", "bad", "the words stay")])
        self.assertIn("2 steps failed, the chart was made without them", lines[0])
        self.assertTrue(lines[1].endswith("   onset correction: boom -> the words stay"))
        self.assertEqual(len(lines), 3)

    def test_one_failure_is_singular(self):
        from src.modules.ProcessData import Failure
        self.assertIn("1 step failed, the chart was made without it:", self._printed([Failure("a", "b", "c")])[0])


class TestSplitSyllables(unittest.TestCase):

    def test_words_are_split_with_the_bpm_of_the_song(self):
        process_data = _process_data()
        with mock.patch.object(UltraSinger, "split_syllables_into_segments", return_value=["split"]) as split:
            UltraSinger._split_syllables(process_data)
        split.assert_called_once_with(mock.ANY, 120.0)
        self.assertEqual(process_data.transcribed_data, ["split"])


class TestFillVocalGaps(unittest.TestCase):

    def test_gaps_are_filled_from_the_pitch(self):
        process_data = _process_data()
        with mock.patch("modules.Audio.vocal_gap_fill.fill_vocal_gaps", return_value=["filled"]) as fill:
            UltraSinger._fill_vocal_gaps(process_data)
        self.assertEqual(fill.call_args.args[1], "pitch")
        self.assertEqual(process_data.transcribed_data, ["filled"])

    def test_a_failure_is_printed_and_the_words_stay(self):
        process_data = _process_data()
        words = process_data.transcribed_data
        with mock.patch("modules.Audio.vocal_gap_fill.fill_vocal_gaps", side_effect=ValueError("bad")), \
                mock.patch("builtins.print") as printed:
            UltraSinger._fill_vocal_gaps(process_data)
        self.assertIs(process_data.transcribed_data, words)
        self.assertIn("Vocal gap fill skipped: bad", printed.call_args.args[0])
        self.assertEqual(process_data.record_failure.call_args.args[0], "vocal gap fill")


class TestTranscribedDataOf(unittest.TestCase):

    def test_one_word_per_note_with_full_confidence(self):
        notes = [SimpleNamespace(word="la", start=0.0, end=1.0), SimpleNamespace(word="~", start=1.0, end=2.0)]
        data = UltraSinger._transcribed_data_of(notes)
        self.assertEqual([d.word for d in data], ["la", "~"])
        self.assertEqual([d.is_word_end for d in data], [True, False])
        self.assertEqual([d.confidence for d in data], [1.0, 1.0])

    def test_run_does_not_rebuild_the_transcription_by_hand(self):
        self.assertNotIn("TranscribedData(", inspect.getsource(UltraSinger.run))


if __name__ == "__main__":
    unittest.main()
