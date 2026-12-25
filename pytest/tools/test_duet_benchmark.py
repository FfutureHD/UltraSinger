"""Tests for tools/duet_benchmark.py — which singer each note of a duet goes to.

Small synthetic charts; no audio is processed and no model is loaded.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import duet_benchmark as db  # noqa: E402
from duet_benchmark import PartNote, Variant  # noqa: E402
from modules.duet import SpeakerTurn  # noqa: E402
from modules.Midi.MidiSegment import MidiSegment  # noqa: E402


def _notes(*spans):
    return [PartNote(a, b, p) for a, b, p in spans]


def _segments(*spans):
    out = []
    for start, end, part in spans:
        note = MidiSegment("C4", start, end, "la")
        note.part = part
        out.append(note)
    return out


class TestScore:
    REF = _notes((0, 3, 1), (3, 4, 2))

    def test_the_share_of_the_sung_time_with_the_right_part(self):
        score = db.score_notes(self.REF, _notes((0, 2, 1), (2, 4, 2)), offset=0.0)
        assert score.right == pytest.approx(0.75)
        assert not score.swapped and score.duet and score.made_duet

    def test_swapped_parts_count_the_same(self):
        score = db.score_notes(self.REF, _notes((0, 3, 2), (3, 4, 1)), offset=0.0)
        assert score.right == pytest.approx(1.0)
        assert score.swapped

    def test_where_both_sing_nothing_is_counted(self):
        ref = _notes((0, 2, 1), (1, 2, 2), (2, 3, 3), (3, 4, 2))
        score = db.score_notes(ref, _notes((0, 1, 1), (1, 3, 2), (3, 4, 2)), offset=0.0)
        assert score.right == pytest.approx(1.0)

    def test_time_without_a_generated_note_is_not_counted(self):
        score = db.score_notes(self.REF, _notes((0, 1, 1), (3, 4, 2)), offset=0.0)
        assert score.right == pytest.approx(1.0)

    def test_a_shifted_chart_is_laid_onto_the_reference(self):
        ref = _notes((0, 1, 1), (2, 3, 2), (5, 6, 1))
        gen = _notes((0.5, 1.5, 1), (2.5, 3.5, 2), (5.5, 6.5, 1))
        assert db.best_offset(ref, gen) == pytest.approx(0.5)
        assert db.score_notes(ref, gen).right == pytest.approx(1.0)

    def test_a_song_of_one_voice_only_says_whether_it_became_a_duet(self):
        solo = _notes((0, 1, 1))
        assert db.score_notes(solo, _notes((0, 1, 1))).made_duet is False
        score = db.score_notes(solo, _notes((0, 1, 1), (1, 2, 2)))
        assert score.made_duet and score.right is None and not score.duet

    def test_summary(self):
        scores = {"a": db.Score(0.5, True, True, True), "b": db.Score(0.9, False, True, False),
                  "c": db.Score(None, False, False, True)}
        summary = db.summarize(scores)
        assert summary["right_median"] == 70.0
        assert (summary["duets"], summary["swapped"], summary["duets_left_one_part"]) == (2, 1, 1)
        assert (summary["solo_made_duet"], summary["solo_songs"]) == (1, 1)
        report = db.format_report({"base": scores})
        assert "| base | 70.0 | 70.0 | 1/2 | 1 | 1/1 |" in report
        assert "| base | 50 | 90 |" in report


class TestVariants:
    def test_a_run_takes_the_part_with_most_of_its_time(self):
        notes = _segments((0, 2, 1), (2.1, 2.5, 2), (4, 5, 2), (5, 5.2, 1))
        db.vote_runs(notes, 0.5)
        assert [n.part for n in notes] == [1, 1, 2, 2]

    def test_a_short_gap_does_not_end_a_run(self):
        notes = _segments((0, 1, 1), (1.6, 1.9, 2))
        db.vote_runs(notes, 1.0)
        assert [n.part for n in notes] == [1, 1]

    def test_a_note_goes_to_the_voice_it_sounds_like(self):
        notes = _segments((0, 1, 1), (1, 2, 1), (2, 3, 2), (3, 4, 2), (4, 5, 1), (5, 6, 2))
        rows = np.array([[1, 0], [1, 0], [0, 1], [0, 1], [0, 1], [np.nan, np.nan]], dtype=float)
        db.nearer_voice(notes, rows)
        assert [n.part for n in notes] == [1, 1, 2, 2, 2, 2]

    def test_one_part_without_an_embedding_keeps_all(self):
        notes = _segments((0, 1, 1), (1, 2, 2))
        db.nearer_voice(notes, np.array([[1.0, 0.0], [np.nan, np.nan]]))
        assert [n.part for n in notes] == [1, 2]

    def test_the_turns_of_a_variant_label_the_notes(self):
        song = db.Song("song_001", [], _segments((0, 2, 1), (2, 4, 1), (4, 4.2, 1)))
        turns = [SpeakerTurn(0, 2, "A"), SpeakerTurn(2, 4, "B"), SpeakerTurn(4, 4.2, "B")]
        voices = db.Voices(None, "cpu")
        with patch.object(voices, "turns", return_value=turns):
            base = db.label_notes(Variant("base"), song, voices, "v.wav", Path("."))
            long_turns = db.label_notes(Variant("t", min_turn=3.0), song, voices, "v.wav", Path("."))
        assert [n.part for n in base] == [2, 1, 1]  # B sings most
        assert [n.part for n in long_turns] == [1, 1, 1]
        assert [n.part for n in song.notes] == [1, 1, 1]  # the song's notes are not changed

    def test_cached_turns_need_no_model(self, tmp_path):
        variant = Variant("base")
        (tmp_path / f"turns_{variant.diarization}.json").write_text(
            '[{"start": 0, "end": 1, "speaker": "A"}]', encoding="utf-8")
        assert db.Voices(None, "cpu").turns(variant, "v.wav", tmp_path) == [SpeakerTurn(0, 1, "A")]

    def test_variants_that_hear_the_same_share_their_turns(self):
        keys = {v.name: v.diarization for v in db.VARIANTS}
        assert keys["runs-0.3"] == keys["base"] == keys["min-turn-0.3"]
        assert len({keys["base"], keys["two-speakers"], keys["threshold-0.5"], keys["min-off-0.5"]}) == 4


CHART = """#TITLE:x
#ARTIST:y
#BPM:300
#GAP:0
P1
: 0 20 0 one
P2
: 20 20 0 two
E
"""


class TestCommands:
    def test_the_charts_of_a_run_are_scored(self, tmp_path, capsys):
        ref = tmp_path / "ref.txt"
        ref.write_text(CHART, encoding="utf-8")
        (tmp_path / "songs.json").write_text(json.dumps(
            [{"id": "song_001", "txt": str(ref)}, {"id": "song_002", "txt": str(ref)}]), encoding="utf-8")
        run = tmp_path / "runs" / "duet-on" / "song_001"
        run.mkdir(parents=True)
        (run / "result.json").write_text(json.dumps({"txt": str(ref)}), encoding="utf-8")
        assert db.main(["score", str(tmp_path), "--label", "duet-on"]) == 0
        captured = capsys.readouterr()
        assert "| duet-on | 100.0 | 100.0 | 0/1 | 0 | 0/0 |" in captured.out
        assert "song_002: no chart" in captured.err

    def test_the_reference_notes_are_one_track_by_time(self, tmp_path):
        ref = tmp_path / "ref.txt"
        ref.write_text(CHART.replace(": 20 20 0 two", ": 0 20 0 one\n: 20 20 0 two"), encoding="utf-8")
        song = db.load_song({"id": "song_001", "txt": str(ref)}, tmp_path, None)
        assert [(n.start, n.part) for n in song.notes] == [(0.0, 1), (1.0, 1)]
        assert len(song.ref) == 3

    def test_try_needs_a_token(self, tmp_path):
        (tmp_path / "songs.json").write_text("[]", encoding="utf-8")
        with patch.object(db.duet, "hf_token", return_value=None), pytest.raises(SystemExit):
            db.main(["try", str(tmp_path)])
