"""Tests for tools/dataset_to_ultrastar.py — research datasets as UltraStar charts.

The datasets are made up here: a few tiny WAV files and annotation files in the
layout of vocadito and CSD.
"""

from __future__ import annotations

import csv
import sys
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import dataset_to_ultrastar as d2u  # noqa: E402
from chart_benchmark import load_chart  # noqa: E402


def _wav(path: Path, seconds: float = 3.0, rate: int = 8000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))


def _vocadito(root: Path, languages: list[str], notes_per_track: int = 40) -> Path:
    (root / "Annotations" / "Notes").mkdir(parents=True)
    rows = ["track_id,singer_id,average_pitch,language"]
    for i, language in enumerate(languages, start=1):
        rows.append(f"{i},S{i},50,{language}")
        _wav(root / "Audio" / f"vocadito_{i}.wav")
        for annotator, hz in ((1, 220.0), (2, 440.0)):
            with open(root / "Annotations" / "Notes" / f"vocadito_{i}_notesA{annotator}.csv", "w", newline="") as f:
                csv.writer(f).writerows((0.1 + 0.07 * n, hz, 0.05) for n in range(notes_per_track))
    (root / "vocadito_metadata.csv").write_text("\n".join(rows) + "\n")
    return root


def _csd(root: Path, notes: int = 120) -> Path:
    for language in ("english", "korean"):
        for name in ("001a", "002a"):
            _wav(root / "CSD" / language / "wav" / f"{name}.wav")
            (root / "CSD" / language / "csv").mkdir(parents=True, exist_ok=True)
            with open(root / "CSD" / language / "csv" / f"{name}.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["start", "end", "pitch", "syllable"])
                w.writerows((0.02 * n, 0.02 * n + 0.015, 60 + n % 12, "ei") for n in range(notes))
    return root


def test_hz_to_midi():
    assert d2u.hz_to_midi(440.0) == 69
    assert d2u.hz_to_midi(261.63) == 60


def test_read_vocadito_picks_the_annotator(tmp_path):
    root = _vocadito(tmp_path / "v", ["Tagalog", "Spanish"])
    first = d2u.read_vocadito(root, annotator=1)
    second = d2u.read_vocadito(root, annotator=2)
    assert [t.language for t in first] == ["Tagalog", "Spanish"]
    assert first[0].notes[0][2] == 57 and second[0].notes[0][2] == 69
    assert first[0].notes[0][:2] == pytest.approx((0.1, 0.15))


def test_read_vocadito_refuses_other_folders(tmp_path):
    with pytest.raises(SystemExit, match="not an extracted vocadito"):
        d2u.read_vocadito(tmp_path)


def test_read_csd_language_filter(tmp_path):
    root = _csd(tmp_path / "csd")
    assert {t.language for t in d2u.read_csd(root)} == {"english", "korean"}
    assert {t.language for t in d2u.read_csd(root, "korean")} == {"korean"}
    with pytest.raises(SystemExit, match="no language"):
        d2u.read_csd(root, "french")


def test_short_excerpts_are_joined_within_a_language(tmp_path):
    tracks = d2u.read_vocadito(_vocadito(tmp_path / "v", ["A", "A", "A", "A", "B", "B"]))
    songs = d2u.make_songs(tracks, min_notes=100)
    assert [(s.language, len(s.tracks)) for s in songs] == [("A", 4)]  # B has 80 notes: too few, dropped
    assert songs[0].title == "A 00001-00004 joined"


def test_leftover_joins_the_song_before_it(tmp_path):
    tracks = d2u.read_vocadito(_vocadito(tmp_path / "v", ["A"] * 4))  # 160 notes: 3 tracks reach 120, 1 is left
    songs = d2u.make_songs(tracks, min_notes=100)
    assert [len(s.tracks) for s in songs] == [4]


def test_long_tracks_stand_alone(tmp_path):
    tracks = d2u.read_csd(_csd(tmp_path / "csd"), "english")
    assert [len(s.tracks) for s in d2u.make_songs(tracks)] == [1, 1]


def test_interleaved_languages_are_grouped(tmp_path):
    tracks = d2u.read_vocadito(_vocadito(tmp_path / "v", ["A", "B", "A", "B", "A", "B"]))
    songs = d2u.make_songs(tracks, min_notes=100)
    assert sorted((s.language, [t.key for t in s.tracks]) for s in songs) == [
        ("A", ["00001", "00003", "00005"]), ("B", ["00002", "00004", "00006"])]


def test_failed_song_leaves_no_folder(tmp_path):
    _wav(tmp_path / "a.wav", rate=8000)
    _wav(tmp_path / "b.wav", rate=16000)
    notes = ((0.0, 1.0, 60),)
    song = d2u.Song("A 1-2 joined", "A", (d2u.Track("1", "A", "A", tmp_path / "a.wav", notes),
                                          d2u.Track("2", "A", "A", tmp_path / "b.wav", notes)))
    with pytest.raises(SystemExit):
        d2u.write_song(song, "vocadito", tmp_path)
    assert list(tmp_path.glob("vocadito*")) == [] and not list(tmp_path.glob(".*partial"))


def test_main_needs_an_existing_library(tmp_path):
    with pytest.raises(SystemExit, match="does not exist"):
        d2u.main(["csd", "/nonexistent", str(tmp_path / "nolib")])


def test_chart_round_trips_through_the_benchmark_parser(tmp_path):
    library = tmp_path / "lib"
    library.mkdir()
    tracks = d2u.read_vocadito(_vocadito(tmp_path / "v", ["A", "A", "A"]))
    (song,) = d2u.make_songs(tracks)
    folder = d2u.write_song(song, "vocadito", library, force=False)
    txt = library / folder / f"{folder}.txt"
    notes = load_chart(txt)
    assert len(notes) == 120
    assert all(n.word == "~" for n in notes)
    assert notes[0].midi == -3  # 220 Hz = A3, UltraStar pitch 0 is C4
    # the second excerpt starts after the first one's 3 s and the second of silence
    assert notes[40].start_ms - notes[0].start_ms == pytest.approx(4000, abs=30)
    assert notes[1].start_ms - notes[0].start_ms == pytest.approx(70, abs=26)
    with wave.open(str(library / folder / f"{folder}.wav")) as w:
        assert w.getnframes() == pytest.approx((3 * 3 + 2) * 8000, abs=2)
    assert f"#MP3:{folder}.wav" in txt.read_text()


def test_single_track_audio_is_linked(tmp_path):
    (song,) = d2u.make_songs(d2u.read_csd(_csd(tmp_path / "csd"), "english"))[:1]
    (tmp_path / "lib").mkdir()
    folder = d2u.write_song(song, "csd", tmp_path / "lib")
    assert (tmp_path / "lib" / folder / f"{folder}.wav").samefile(song.tracks[0].audio)


def test_existing_song_is_kept_unless_forced(tmp_path):
    (song, _) = d2u.make_songs(d2u.read_csd(_csd(tmp_path / "csd"), "english"))
    (tmp_path / "lib").mkdir()
    assert d2u.write_song(song, "csd", tmp_path / "lib") is not None
    assert d2u.write_song(song, "csd", tmp_path / "lib") is None
    assert d2u.write_song(song, "csd", tmp_path / "lib", force=True) is not None


def test_join_refuses_other_wav_formats(tmp_path):
    _wav(tmp_path / "a.wav", rate=8000)
    _wav(tmp_path / "b.wav", rate=16000)
    with pytest.raises(SystemExit, match="different formats"):
        d2u.join_wavs([tmp_path / "a.wav", tmp_path / "b.wav"], tmp_path / "c.wav")


def test_phrase_lines_follow_long_pauses(tmp_path):
    track = d2u.Track("1", "A", "A", tmp_path / "a.wav", ((0.0, 0.5, 60), (0.6, 1.0, 62), (3.0, 3.5, 64)))
    _wav(tmp_path / "a.wav")
    lines = d2u.chart_lines(d2u.Song("A 1", "A", (track,)), "x - A 1", "a.wav")
    assert [line.split()[0] for line in lines[7:]] == [":", ":", "-", ":", "E"]


def test_main_refuses_a_library_in_the_repository():
    with pytest.raises(SystemExit, match="outside the repository"):
        d2u.main(["csd", "/nonexistent", str(d2u.REPO / "library")])


def test_main_prints_the_licence_rows(tmp_path, capsys):
    root = _csd(tmp_path / "csd")
    (tmp_path / "lib").mkdir()
    assert d2u.main(["csd", str(root), str(tmp_path / "lib"), "--language", "english", "--limit", "1"]) == 0
    rows = list(csv.DictReader(capsys.readouterr().out.splitlines()))
    assert len(rows) == 1 and rows[0]["licence"] == "CC BY-NC-SA 4.0" and rows[0]["source"] == "research"
    assert (tmp_path / "lib" / "songs" / "research" / rows[0]["folder"]).is_dir()


def test_overlapping_notes_keep_their_end(tmp_path):
    _wav(tmp_path / "a.wav")
    track = d2u.Track("1", "A", "A", tmp_path / "a.wav", ((0.0, 1.0, 60), (0.5, 1.5, 62), (1.5, 2.0, 64)))
    lines = d2u.chart_lines(d2u.Song("A 1", "A", (track,)), "x - A 1", "a.wav")
    assert lines[7:] == [": 0 40 0 ~", ": 40 20 2 ~", ": 60 20 4 ~", "E"]  # the second starts when the first ends, still ends on time


def test_audio_is_copied_when_linking_fails(tmp_path, monkeypatch):
    _wav(tmp_path / "a.wav")
    monkeypatch.setattr(d2u.os, "link", lambda *a: (_ for _ in ()).throw(OSError("cross-device")))
    d2u.link_or_copy(tmp_path / "a.wav", tmp_path / "b.wav")
    assert (tmp_path / "b.wav").read_bytes() == (tmp_path / "a.wav").read_bytes()
    assert not (tmp_path / "b.wav").samefile(tmp_path / "a.wav")


def test_missing_files_are_reported(tmp_path):
    root = _vocadito(tmp_path / "v", ["A"])
    (root / "Audio" / "vocadito_1.wav").unlink()
    with pytest.raises(SystemExit, match="missing"):
        d2u.read_vocadito(root)
    csd = _csd(tmp_path / "csd")
    (csd / "CSD" / "english" / "wav" / "001a.wav").unlink()
    with pytest.raises(SystemExit, match="missing"):
        d2u.read_csd(csd)


def test_main_min_notes_joins_more(tmp_path, capsys):
    root = _vocadito(tmp_path / "v", ["A"] * 4)
    (tmp_path / "lib").mkdir()
    d2u.main(["vocadito", str(root), str(tmp_path / "lib"), "--min-notes", "40"])
    assert len(list(csv.DictReader(capsys.readouterr().out.splitlines()))) == 4
