import dataclasses
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from modules.Confidence import pipeline_numbers
from modules.lyrics_placement import LyricsSource, PlacementSteps, place_lyrics
from modules.ProcessData import MediaInfo, ProcessData
from Settings import Settings


def _steps(**overrides) -> PlacementSteps:
    steps = PlacementSteps(**{f.name: MagicMock(name=f.name) for f in dataclasses.fields(PlacementSteps)})
    steps.lyrics_wanted.return_value = False
    steps.transcribed_data_of.side_effect = lambda segments: list(segments)
    for name, value in overrides.items():
        setattr(steps, name, value)
    return steps


def _settings(**values) -> Settings:
    settings = Settings()
    defaults = dict(language="en", remote_stt=False, disable_reference_lyrics=False,
                    quantize_to_key=False, onset_correction=False, vocal_gap_fill=False, pitch_notes=False,
                    check_synced_lyrics=False)
    for name, value in {**defaults, **values}.items():
        setattr(settings, name, value)
    return settings


def _process_data(**values) -> ProcessData:
    return ProcessData(media_info=MediaInfo(title="Song", artist="Artist"), **values)


class TestFailures(unittest.TestCase):
    def test_a_failed_early_lookup_is_kept(self):
        data = _process_data()
        steps = _steps(lyrics_wanted=MagicMock(return_value=True),
                       lookup_lyrics=MagicMock(side_effect=RuntimeError("no network")))
        steps.transcribe_audio.return_value = SimpleNamespace(transcribed_data=[], detected_language="en")
        try:
            place_lyrics(data, _settings(), steps, "C", "major")
        except Exception:  # noqa: BLE001 - what the doubles make of the rest is not the test's matter
            pass  # the lookup failed first: it is what the test looks at
        self.assertEqual([failure.step for failure in data.failures], ["early lyrics lookup"])
        self.assertEqual(data.failures[0].error, "no network")


class TestSource(unittest.TestCase):
    def test_the_notes_of_an_ultrastar_txt(self):
        data = _process_data(ignore_audio=True)
        steps = _steps()
        steps.create_repitched_midi_segments_from_ultrastar_txt.return_value = ["note"]
        placement = place_lyrics(data, _settings(), steps, "C", "major")

        self.assertEqual(placement.source, LyricsSource.UPLOADED_NOTES)
        self.assertEqual(data.midi_segments, ["note"])
        steps.transcribe_audio.assert_not_called()

    def test_the_transcription_when_no_lyrics_are_wanted(self):
        data = _process_data()
        steps = _steps()
        steps.transcribe_audio.return_value = (None, None)
        steps.create_midi_segments_from_transcribed_data.return_value = ["note"]
        placement = place_lyrics(data, _settings(), steps, "C", "major")

        self.assertEqual(placement.source, LyricsSource.TRANSCRIPTION)
        self.assertFalse(placement.reference_first_used)
        self.assertFalse(placement.whisper_skipped)
        self.assertEqual(placement.lang_source, "manual")
        self.assertEqual(data.midi_segments, ["note"])

    def test_synced_lyrics_skip_the_transcription(self):
        data = _process_data()
        found = SimpleNamespace(synced_lyrics="[00:01.00] la", plain_lyrics=None, duration=None, source="LRCLIB")
        steps = _steps(lyrics_wanted=MagicMock(return_value=True), lookup_lyrics=MagicMock(return_value=found),
                       lyrics_language_check=MagicMock(return_value=(True, None)))
        steps.align_synced_lyrics.return_value = ["note"]
        placement = place_lyrics(data, _settings(), steps, "C", "major")

        self.assertEqual(placement.source, LyricsSource.SYNCED_LYRICS)
        self.assertTrue(placement.reference_first_used)
        self.assertTrue(placement.whisper_skipped)
        self.assertEqual(placement.lang_source, "manual")
        steps.transcribe_audio.assert_not_called()

    def test_found_synced_lyrics_are_noted_for_the_chart_confidence(self):
        found = SimpleNamespace(synced_lyrics="[00:01.00] la", plain_lyrics=None, duration=None, source="LRCLIB")
        for lyrics, noted in ((None, False), (found, True)):
            with self.subTest(noted=noted):
                pipeline_numbers.reset()
                steps = _steps(lyrics_wanted=MagicMock(return_value=True), lookup_lyrics=MagicMock(return_value=lyrics),
                               lyrics_language_check=MagicMock(return_value=(True, None)))
                steps.align_synced_lyrics.return_value = ["note"]
                steps.transcribe_audio.return_value = (None, None)
                steps.create_midi_segments_from_transcribed_data.return_value = ["note"]
                place_lyrics(_process_data(), _settings(), steps, "C", "major")
                self.assertEqual(pipeline_numbers.SYNCED_LYRICS_FOUND in pipeline_numbers.snapshot(), noted)
        pipeline_numbers.reset()

    def test_plain_lyrics_when_the_synced_ones_do_not_align(self):
        data = _process_data()
        found = SimpleNamespace(synced_lyrics="[00:01.00] la", plain_lyrics="la", duration=None, source="LRCLIB")
        steps = _steps(lyrics_wanted=MagicMock(return_value=True), lookup_lyrics=MagicMock(return_value=found),
                       lyrics_language_check=MagicMock(return_value=(True, None)))
        steps.align_synced_lyrics.return_value = []
        placement_info = SimpleNamespace(line_by_line=False)
        steps.align_plain_lyrics.return_value = (["note"], placement_info, False)
        placement = place_lyrics(data, _settings(), steps, "C", "major")

        self.assertEqual(placement.source, LyricsSource.PLAIN_LYRICS)
        self.assertTrue(placement.plain_lyrics_used)
        self.assertIs(placement.plain_lyrics_placement, placement_info)
        self.assertFalse(placement.remote_stt_words_used)

    def test_a_failing_alignment_falls_back_to_the_transcription(self):
        data = _process_data()
        found = SimpleNamespace(synced_lyrics="[00:01.00] la", plain_lyrics=None, duration=None, source="LRCLIB")
        steps = _steps(lyrics_wanted=MagicMock(return_value=True), lookup_lyrics=MagicMock(return_value=found),
                       lyrics_language_check=MagicMock(return_value=(True, None)))
        steps.align_synced_lyrics.side_effect = RuntimeError("no alignment")
        steps.transcribe_audio.return_value = (None, None)
        steps.create_midi_segments_from_transcribed_data.return_value = ["note"]
        placement = place_lyrics(data, _settings(), steps, "C", "major")

        self.assertEqual(placement.source, LyricsSource.TRANSCRIPTION)
        self.assertFalse(placement.whisper_skipped)
        steps.transcribe_audio.assert_called_once()

    def test_the_text_of_a_provider_without_word_times_after_the_transcription(self):
        data = _process_data()
        steps = _steps()
        steps.transcribe_audio.return_value = (None, None)
        steps.notes_of_remote_text.return_value = (["note"], "answered", "manual")
        settings = _settings(remote_stt=True, remote_stt_provider="gemini")
        placement = place_lyrics(data, settings, steps, "C", "major")

        self.assertEqual(placement.source, LyricsSource.REMOTE_STT)
        self.assertEqual((placement.remote_stt_used, placement.remote_stt_answer), (True, "answered"))
        self.assertFalse(placement.whisper_skipped)
        steps.transcribe_audio.assert_called_once()
        steps.notes_of_remote_text.assert_called_once_with(data, settings, "manual", None)
        steps.transcribe_remote.assert_not_called()
        self.assertEqual(data.midi_segments, ["note"])

    def test_a_provider_without_word_times_is_not_asked_when_lyrics_make_the_notes(self):
        data = _process_data()
        found = SimpleNamespace(synced_lyrics="[00:01.00] la", plain_lyrics=None, duration=None, source="LRCLIB")
        steps = _steps(lyrics_wanted=MagicMock(return_value=True), lookup_lyrics=MagicMock(return_value=found),
                       lyrics_language_check=MagicMock(return_value=(True, None)))
        steps.align_synced_lyrics.return_value = ["note"]
        placement = place_lyrics(data, _settings(remote_stt=True, remote_stt_provider="gemini"), steps, "C", "major")

        self.assertEqual(placement.source, LyricsSource.SYNCED_LYRICS)
        self.assertIsNone(placement.remote_stt_answer)
        steps.notes_of_remote_text.assert_not_called()
        steps.transcribe_remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
