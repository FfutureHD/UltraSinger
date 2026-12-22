"""Tests for the singers of a duet."""

import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from modules import duet
from modules.duet import SpeakerTurn, assign_parts, fold_speakers, two_groups
from modules.Midi.MidiSegment import MidiSegment


def _notes(spans):
    return [MidiSegment("C4", start, end, "la") for start, end in spans]


class TestAssignParts(unittest.TestCase):
    def test_the_speaker_who_sings_most_is_part_one(self):
        notes = _notes([(0, 1), (1, 4), (4, 5), (5, 8)])
        turns = [SpeakerTurn(0, 1, "B"), SpeakerTurn(1, 4, "A"), SpeakerTurn(4, 5, "B"), SpeakerTurn(5, 8, "A")]
        assign_parts(notes, turns)
        self.assertEqual([n.part for n in notes], [2, 1, 2, 1])

    def test_with_as_much_singing_each_the_speaker_of_the_first_note_is_part_one(self):
        notes = _notes([(0, 1), (1, 2), (2, 3), (3, 4)])
        turns = [SpeakerTurn(0, 1, "B"), SpeakerTurn(1, 2, "A"), SpeakerTurn(2, 3, "B"), SpeakerTurn(3, 4, "A")]
        result = assign_parts(notes, turns)
        self.assertEqual(result.parts, 2)
        self.assertEqual([n.part for n in notes], [1, 2, 1, 2])
        self.assertEqual(result.shares, {1: 0.5, 2: 0.5})

    def test_a_note_goes_to_the_speaker_with_most_time_in_it(self):
        notes = _notes([(0, 2), (2, 4)])
        turns = [SpeakerTurn(0, 1.8, "A"), SpeakerTurn(1.8, 2.5, "B"), SpeakerTurn(2.5, 4, "B")]
        assign_parts(notes, turns)
        self.assertEqual([n.part for n in notes], [1, 2])

    def test_one_singer_leaves_one_part(self):
        notes = _notes([(0, 1), (1, 2)])
        result = assign_parts(notes, [SpeakerTurn(0, 2, "A")])
        self.assertEqual(result.parts, 1)
        self.assertEqual([n.part for n in notes], [1, 1])

    def test_no_turns_leave_one_part(self):
        notes = _notes([(0, 1)])
        self.assertEqual(assign_parts(notes, []).parts, 1)

    def test_a_second_singer_with_too_little_time_is_no_singer(self):
        notes = _notes([(i, i + 1) for i in range(20)])
        turns = [SpeakerTurn(0, 19, "A"), SpeakerTurn(19, 20, "B")]
        result = assign_parts(notes, turns)
        self.assertEqual(result.parts, 1)
        self.assertEqual({n.part for n in notes}, {1})
        self.assertIn("second singer", result.note)

    def test_a_short_note_between_two_of_the_other_part_is_a_wrong_cut(self):
        notes = _notes([(0, 4), (4, 4.2), (4.2, 6), (6, 8), (8, 9)])
        turns = [SpeakerTurn(0, 4, "A"), SpeakerTurn(4, 4.2, "B"), SpeakerTurn(4.2, 6, "A"),
                 SpeakerTurn(6, 9, "B")]
        assign_parts(notes, turns)
        self.assertEqual([n.part for n in notes], [1, 1, 1, 2, 2])

    def test_a_note_without_a_turn_takes_the_nearest_turn_or_the_part_before(self):
        notes = _notes([(0, 1), (1.2, 1.5), (5, 6), (11, 12)])
        turns = [SpeakerTurn(0, 1, "A"), SpeakerTurn(11, 12, "B")]
        assign_parts(notes, turns)
        self.assertEqual([n.part for n in notes], [1, 1, 1, 2])

    def test_old_parts_are_reset(self):
        notes = _notes([(0, 1)])
        notes[0].part = 2
        assign_parts(notes, [])
        self.assertEqual(notes[0].part, 1)


class TestFoldSpeakers(unittest.TestCase):
    def test_two_speakers_stay(self):
        turns = [SpeakerTurn(0, 1, "A"), SpeakerTurn(1, 2, "B")]
        self.assertEqual(fold_speakers(turns, None), turns)

    def test_a_third_voice_joins_the_one_it_sounds_like(self):
        turns = [SpeakerTurn(0, 10, "A"), SpeakerTurn(10, 20, "B"), SpeakerTurn(20, 22, "C")]
        embeddings = {"A": [1.0, 0.0], "B": [0.0, 1.0], "C": [0.1, 0.9]}
        folded = fold_speakers(turns, embeddings)
        self.assertEqual([t.speaker for t in folded], ["A", "B", "B"])

    def test_without_embeddings_it_joins_the_one_with_more_singing(self):
        turns = [SpeakerTurn(0, 10, "A"), SpeakerTurn(10, 18, "B"), SpeakerTurn(18, 20, "C")]
        self.assertEqual([t.speaker for t in fold_speakers(turns, None)], ["A", "B", "A"])


class TestTwoGroups(unittest.TestCase):
    def test_two_voices_are_told_apart(self):
        rng = np.random.default_rng(0)
        a = rng.normal(0, 0.3, (20, 5))
        b = rng.normal(0, 0.3, (20, 5)) + 6
        labels = two_groups(np.vstack([a, b]))
        self.assertIsNotNone(labels)
        self.assertEqual(len(set(labels[:20])), 1)
        self.assertEqual(len(set(labels[20:])), 1)
        self.assertNotEqual(labels[0], labels[20])

    def test_one_voice_is_not_split(self):
        rng = np.random.default_rng(1)
        self.assertIsNone(two_groups(rng.normal(0, 1, (40, 8))))

    def test_too_few_notes(self):
        self.assertIsNone(two_groups(np.zeros((3, 4))))


class TestFindDuetParts(unittest.TestCase):
    def setUp(self):
        self.notes = _notes([(0, 1), (1, 2), (2, 3), (3, 4)])
        self.turns = [SpeakerTurn(0, 1, "A"), SpeakerTurn(1, 2, "B"), SpeakerTurn(2, 3, "A"), SpeakerTurn(3, 4, "B")]

    def test_pyannote_when_there_is_a_token(self):
        with patch.object(duet, "diarize_with_pyannote", return_value=self.turns) as pyannote:
            result = duet.find_duet_parts(self.notes, "v.wav", "cache", token="hf_x")
        pyannote.assert_called_once_with("v.wav", "cache", "hf_x", "cpu")
        self.assertEqual((result.method, result.parts), ("pyannote", 2))
        self.assertEqual([n.part for n in self.notes], [1, 2, 1, 2])

    def test_the_clustering_without_a_token(self):
        with patch.object(duet, "hf_token", return_value=None), \
                patch.object(duet, "cluster_turns", return_value=self.turns) as clustering:
            result = duet.find_duet_parts(self.notes, "v.wav", "cache")
        clustering.assert_called_once()
        self.assertEqual(result.method, "clustering")
        self.assertIn("no Hugging Face token", result.note)

    def test_the_clustering_when_the_model_cannot_be_loaded(self):
        with patch.object(duet, "diarize_with_pyannote", side_effect=OSError("403 gated")), \
                patch.object(duet, "cluster_turns", return_value=self.turns):
            result = duet.find_duet_parts(self.notes, "v.wav", "cache", token="hf_x")
        self.assertEqual((result.method, result.parts), ("clustering", 2))
        self.assertIn("pyannote failed", result.note)
        self.assertNotIn("hf_x", result.note)

    def test_the_token_given_wins(self):
        with patch.dict(os.environ, {"HF_TOKEN": "env"}):
            self.assertEqual(duet.hf_token("given"), "given")

    def test_the_token_of_the_environment(self):
        with patch.dict(os.environ, {"HF_TOKEN": "env"}):
            self.assertEqual(duet.hf_token(None), "env")


class TestNoLyricsNotes(unittest.TestCase):
    def test_a_placeholder_note_takes_the_part_of_the_note_before_it(self):
        notes = _notes([(0, 4), (4, 5), (5, 9), (9, 10)])
        notes[1].no_lyrics = True
        notes[3].no_lyrics = True
        turns = [SpeakerTurn(0, 4, "A"), SpeakerTurn(5, 9, "B")]
        assign_parts(notes, turns)
        self.assertEqual([n.part for n in notes], [1, 1, 2, 2])

    def test_the_clustering_leaves_them_out(self):
        notes = _notes([(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)])
        notes[2].no_lyrics = True
        with patch.object(duet, "note_timbres", side_effect=lambda segs, path: np.zeros((len(segs), 3))) as timbres:
            duet.cluster_turns(notes, "v.wav")
        self.assertEqual(len(timbres.call_args.args[0]), 4)


class TestCache(unittest.TestCase):
    def test_a_cache_that_cannot_be_read_is_no_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = os.path.join(folder, "v.wav")
            open(audio, "wb").close()
            path = duet._cache_path(folder, audio, duet.PYANNOTE_METHOD)
            os.makedirs(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as f:
                f.write("[{")
            self.assertIsNone(duet.cached_pyannote_turns(audio, folder))

    def test_a_cached_diarization_is_used_without_a_token(self):
        notes = _notes([(0, 1), (1, 2), (2, 3), (3, 4)])
        turns = [SpeakerTurn(0, 1, "A"), SpeakerTurn(1, 2, "B"), SpeakerTurn(2, 3, "A"), SpeakerTurn(3, 4, "B")]
        with patch.object(duet, "hf_token", return_value=None), \
                patch.object(duet, "cached_pyannote_turns", return_value=turns):
            result = duet.find_duet_parts(notes, "v.wav", "cache")
        self.assertEqual((result.method, result.parts), ("pyannote", 2))

    def test_the_turns_are_kept_in_the_cache_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = os.path.join(folder, "v.wav")
            open(audio, "wb").close()
            path = duet._cache_path(folder, audio, duet.PYANNOTE_METHOD)
            os.makedirs(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as f:
                f.write('[{"start": 0, "end": 1, "speaker": "A"}]')
            self.assertEqual(duet.diarize_with_pyannote(audio, folder, None), [SpeakerTurn(0, 1, "A")])
