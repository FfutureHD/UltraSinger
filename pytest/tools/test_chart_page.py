"""Tests for tools/chart_page.py: where two charts differ, what the page knows of them, and that nothing on it
tells the old chart from the new one before the verdict. Invented songs; no sound is made or separated."""

from __future__ import annotations

import base64
import json
import random
import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import chart_page as cp  # noqa: E402
from chart_benchmark import ChartLine, ChartNote, SungPitch  # noqa: E402

HTML = cp.TEMPLATE.read_text(encoding="utf-8")


# ── helpers ──────────────────────────────────────────────────────────────────

def _lines(*lines, voice=0):
    """Lines of notes given as (text, start, end (ms), pitch[, kind])."""
    return [ChartLine([ChartNote(float(n[1]), float(n[2]), n[3], n[4] if len(n) > 4 else ":", n[0], voice)
                       for n in line], voice) for line in lines]


SONG = [[("Pa", 1000, 1300, 60), ("per ", 1300, 1600, 62), ("lan", 1600, 2000, 64), ("tern ", 2000, 2500, 62)],
        [("float ", 5000, 5400, 65), ("a", 5400, 5700, 64), ("way ", 5700, 6500, 60)]]


def _changed(line, note, **changes):
    """SONG with one note changed."""
    keys = ("word", "start", "end", "pitch", "kind")
    song = [[list(n) + ([":"] if len(n) < 5 else []) for n in part] for part in SONG]
    for key, value in changes.items():
        song[line][note][keys.index(key)] = value
    return _lines(*song)


def _without(line, note):
    return _lines(*[[n for j, n in enumerate(part) if (i, j) != (line, note)] for i, part in enumerate(SONG)])


def _places(one, two):
    return [(place.title, place.text) for place in cp.compare_charts(one, two).places]


def _sung(*spans, duration=None):
    """Sure pitch frames every 16 ms: spans of (start, end (s), pitch)."""
    times = np.concatenate([np.arange(a, b, 0.016) for a, b, _ in spans]) if spans else np.array([])
    midi = np.concatenate([np.full(len(np.arange(a, b, 0.016)), float(p)) for a, b, p in spans]) if spans else np.array([])
    return SungPitch(times, midi, duration)


def _write_chart(path, song, bpm=300, gap=0, title="Paper Lantern", headers=(), base=48, version="1.2.0"):
    """A chart file of (text, start, end, pitch) notes; ``song`` may be a dict of singers."""
    beat = 60000 / (bpm * 4)
    out = [f"#VERSION:{version}", "#ARTIST:Zoë Quillfeather", f"#TITLE:{title}", f"#BPM:{bpm}", f"#GAP:{gap}", *headers]
    for singer, lines in (song.items() if isinstance(song, dict) else ((0, song),)):
        out += [f"P{singer}"] if singer else []
        for line in lines:
            end = 0
            for word, start, stop, pitch, *kind in line:
                a, end = round((start - gap) / beat), round((stop - gap) / beat)
                out.append(f"{kind[0] if kind else ':'} {a} {end - a} {pitch - base} {word}")
            out.append(f"- {end + 1}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out[:-1] + ["E"]) + "\n", encoding="utf-8")
    return path


# ── words ────────────────────────────────────────────────────────────────────

def test_syllables_join_to_words():
    words = cp.words_of(_lines(*SONG))
    assert [word.text for word in words] == ["Paper", "lantern", "float", "away"]
    assert [word.new_line for word in words] == [True, False, True, False]
    assert (words[0].start, words[0].end) == (1000, 1600)


def test_a_tilde_holds_the_word_before_it():
    words = cp.words_of(_lines([("low", 0, 300, 60), ("~ ", 300, 600, 62), ("tide", 700, 900, 60)]))
    assert [(word.text, len(word.notes)) for word in words] == [("low", 2), ("tide", 1)]


def test_a_tilde_after_a_long_rest_or_a_line_break_has_no_word():
    words = cp.words_of(_lines([("low ", 0, 300, 60), ("~", 3000, 3300, 62), ("~", 3300, 3500, 60), ("tide", 3600, 3900, 60)],
                               [("~", 5000, 5300, 60)]))
    assert [(word.key, len(word.notes)) for word in words] == [("low", 1), ("", 2), ("tide", 1), ("", 1)]


def test_the_words_of_a_line_begin_anew():
    words = cp.words_of(_lines([("lan", 0, 300, 60)], [("tern", 1000, 1300, 60)]))
    assert [word.text for word in words] == ["lan", "tern"]


# ── where two charts differ ──────────────────────────────────────────────────

def test_the_same_chart_has_no_places():
    compared = cp.compare_charts(_lines(*SONG), _lines(*SONG))
    assert compared.places == []


def test_other_beats_and_another_octave_are_no_difference(tmp_path):
    one = cp.load_lines(_write_chart(tmp_path / "1.txt", SONG, bpm=312, gap=960))
    two = cp.load_lines(_write_chart(tmp_path / "2.txt", SONG, bpm=287.4, gap=880, base=60, version="1.0.0"))
    assert [n.start_ms for line in one for n in line.notes] != [n.start_ms for line in two for n in line.notes]
    assert one[0].notes[0].midi == two[0].notes[0].midi + 60
    assert cp.compare_charts(one, two).places == []


@pytest.mark.parametrize("two, title, text", [
    (_changed(0, 2, word="len"), "lantern / lentern", "another word"),
    (_changed(1, 0, pitch=69), "float", "4 semitones apart"),
    (_changed(1, 0, pitch=66), "float", "1 semitone apart"),
    (_changed(1, 0, start=5200), "float", "starts 0.2 s later in chart 2"),
    (_changed(1, 2, end=7000), "away", "ends 0.5 s later in chart 2"),
    (_changed(1, 0, kind="R"), "float", "spoken in chart 2, sung in the other"),
    (_without(1, 0), "float", "only in chart 1"),
    (_changed(1, 0, word="~"), "float", "no word in chart 2"),
])
def test_what_differs_at_a_word(two, title, text):
    one = _lines(*SONG)
    found = {title_: text_ for title_, text_ in _places(one, two)}
    assert found[title].startswith(text)
    # the other way round it is said of the other chart
    turned = {"chart 1": "chart 2", "chart 2": "chart 1"}
    back = " / ".join(reversed(title.split(" / ")))
    assert dict(_places(two, one))[back].startswith(re.sub("chart [12]", lambda m: turned[m.group()], text))


def test_a_word_on_more_notes():
    held = _lines(SONG[0], [("float ", 5000, 5400, 65), ("a", 5400, 5700, 64), ("way", 5700, 6100, 60), ("~ ", 6100, 6500, 60)])
    assert _places(_lines(*SONG), held) == [("away", "2 notes in chart 1, 3 in chart 2")]


def test_a_line_that_begins_elsewhere():
    one = _lines(SONG[0] + [("on ", 2600, 3000, 60)])
    two = _lines(SONG[0], [("on ", 2600, 3000, 60)])
    assert _places(one, two) == [("on", "a line begins here only in chart 2")]


def test_neighbours_are_one_place_and_a_new_line_another():
    other = _lines(*[[(word, start, end, pitch + 3) for word, start, end, pitch in line] for line in SONG])
    places = cp.compare_charts(_lines(*SONG), other).places
    assert [(place.title, place.count) for place in places] == [("Paper lantern", 2), ("float away", 2)]
    assert places[0].size >= places[1].size
    assert (places[0].start, places[0].end) == (1000, 2500)
    assert places[0].text == "3 semitones apart"


def test_the_largest_place_comes_first():
    two = _changed(0, 1, pitch=65)  # 0.3 s of another pitch
    two[1].notes[2].midi += 4  # 0.8 s
    assert [title for title, _ in _places(_lines(*SONG), two)] == ["away", "Paper"]


def test_a_repeated_word_far_away_is_not_the_same_place():
    one = _lines([("light ", 1000, 1400, 60)])
    two = _lines([("light ", 21000, 21400, 60)])
    assert _places(one, two) == [("light", "only in chart 1"), ("light", "only in chart 2")]


def test_a_tiny_stretch_of_another_pitch_is_none():
    # the notes of a word meet 50 ms later
    two = _changed(0, 0, end=1350)
    two[0].notes[1].start_ms = 1350.0
    assert cp.compare_charts(_lines(*SONG), two).places == []


def test_a_run_of_short_notes_a_little_later_is_the_same():
    run = [("oh", 0, 100, 60), ("~", 100, 200, 62), ("~", 200, 300, 60), ("~ ", 300, 400, 62)]
    assert _places(_lines(run), _lines([(word, start + 30, end + 30, pitch) for word, start, end, pitch in run])) == []


def test_a_short_note_on_another_pitch_and_syllables_at_other_times():
    held = [("ta", 1000, 3000, 60), ("ble ", 3000, 3300, 62)]
    assert _places(_lines(held), _lines([held[0], ("ble ", 3000, 3300, 65)])) == [("table", "3 semitones apart")]
    # (on one pitch, so that nothing else differs)
    one, two = _lines([("hel", 1000, 1200, 60), ("lo ", 1200, 3000, 60)]), _lines([("hel", 1000, 2800, 60), ("lo ", 2800, 3000, 60)])
    assert _places(one, two) == [("hello", "syllables at other times")]


def test_a_chart_is_shown_with_its_own_pitches():
    # a tenth of the word is on another pitch, and the long note of chart 2 begins near the short one of chart 1
    one = _lines([("oh", 0, 700, 60), ("~ ", 700, 4000, 64)])
    two = _lines([("oh", 0, 300, 60), ("~ ", 300, 4000, 64)])
    data = cp.part_data(one, two, None, _sung((0, 4, 60)))
    assert [[note[2] for note in chart] for chart in data["charts"]] == [[60, 64]] * 2
    assert len(data["places"]) == 1


def test_a_note_stays_in_the_octave_of_its_partner():
    # 90 ms later: the short note lies beside the long one, but it is the short one of chart 1
    one, two = _lines([("oh", 0, 80, 60), ("~ ", 90, 500, 70)]), _lines([("oh", 90, 170, 60), ("~ ", 180, 590, 70)])
    data = cp.part_data(one, two, None, _sung((0, 0.6, 62)))
    assert [[note[2] for note in chart] for chart in data["charts"]] == [[60, 58], [60, 58]]


def test_a_differing_note_is_as_far_away_as_the_list_says():
    # six and seven semitones from what is sung: one would fall above it, the other below
    data = cp.part_data(_lines([("oh ", 0, 900, 66)]), _lines([("oh ", 0, 900, 67)]), None, _sung((0, 0.9, 60.4)))
    assert [chart[0][2] for chart in data["charts"]] == [66, 67]
    assert data["places"][0]["text"] == "1 semitone apart"


def test_what_is_the_same_is_known_note_by_note():
    one, two = _lines(*SONG), _changed(0, 1, pitch=65)
    compared = cp.compare_charts(one, two)
    assert [id(note) in compared.same_bar for line in two for note in line.notes] == [True, False] + [True] * 5
    assert all(id(note) in compared.same_text for line in one + two for note in line.notes)
    # a comma is no other word
    compared = cp.compare_charts(one, _changed(1, 0, word="Float, ", pitch=69))
    assert id(one[1].notes[0]) in compared.same_text and id(one[1].notes[0]) not in compared.same_bar
    # another word on the same bar
    compared = cp.compare_charts(one, _changed(1, 0, word="gloat "))
    assert id(one[1].notes[0]) in compared.same_bar and id(one[1].notes[0]) not in compared.same_text


def test_every_coloured_note_lies_in_a_marked_place_and_keeps_its_pitch():
    rng = random.Random(3)
    for _ in range(60):
        two = _lines(*[[(word if rng.random() > 0.2 else "oh ", start + rng.choice([0, 0, 40, 180]), end + rng.choice([0, 0, 90, 300]),
                         pitch + rng.choice([0, 0, 0, 1, 5])) for word, start, end, pitch in line if rng.random() > 0.15] for line in SONG])
        two = [line for line in two if line.notes]
        one = _lines(*SONG)
        compared = cp.compare_charts(one, two)
        for note in (note for line in one + two for note in line.notes):
            if id(note) not in compared.same_bar or id(note) not in compared.same_text:
                assert any(place.start <= note.start_ms and note.end_ms <= place.end for place in compared.places)
        data = cp.part_data(one, two, None, _sung((1, 2.5, 62), (5, 6.5, 63)))
        for chart, shown in zip((one, two), data["charts"]):
            assert [note.midi % 12 for line in chart for note in line.notes] == [note[2] % 12 for note in shown]


# ── what the page is told of a chart ─────────────────────────────────────────

def test_notes_lie_in_the_octave_that_is_sung():
    notes = [ChartNote(0, 1000, 12, ":"), ChartNote(1000, 2000, 74, ":"), ChartNote(9000, 9500, 5, ":")]
    octaves = cp.to_sung_octave(notes, _sung((0, 1, 60), (1, 2, 61)))
    assert [octaves[id(note)] for note in notes] == [60, 62, 65]
    assert cp.to_sung_octave(notes[:1], _sung()) == {id(notes[0]): 60}


def test_a_few_notes_far_off_do_not_flatten_the_others():
    low, high = cp.shown_range([60, 62, 64, 65, 67] * 20 + [30])
    assert (low, high) == (57, 71)
    assert low <= cp.into_range(30, low, high) <= high
    assert cp.shown_range([]) == (54, 66)
    low, high = cp.shown_range([60])
    assert high - low >= 12


def test_the_sung_line_breaks_at_a_pause_and_at_a_jump():
    line = cp.sung_line(_sung((0, 0.5, 60), (0.5, 1, 67), (2, 2.5, 67)), 50, 70)
    assert [(stroke[0], stroke[1]) for stroke in line] == [(0.0, 60.0), (0.5, 67.0), (2.0, 67.0)]
    assert cp.sung_line(_sung((0, 0.5, 90)), 50, 70)[0][1] == 66.0


def test_part_data():
    hand = _lines(*[[(word, start, end, pitch - 48) for word, start, end, pitch in line] for line in SONG])
    data = cp.part_data(_lines(*SONG), _changed(0, 1, pitch=65), hand, _sung((1, 2.5, 62), (5, 6.5, 63)))
    assert data["charts"][0][0] == [1.0, 1.3, 60, 0, "Pa", 1, 1]
    assert data["charts"][1][1] == [1.3, 1.6, 65, 0, "per", 0, 1]
    assert [note[2] for note in data["hand"]] == [note[2] for note in data["charts"][0]]
    assert data["lines"] == [[[1.0, 1], [5.0, 1]]] * 2
    assert [(place["title"], place["text"]) for place in data["places"]] == [("Paper", "3 semitones apart")]
    assert all(data["low"] <= note[2] <= data["high"] for chart in [*data["charts"], data["hand"]] for note in chart)


def test_what_is_the_same_lies_at_one_height():
    # half an octave from what is sung the two charts would fall on either side of it
    one = _lines([("oh ", 1000, 1500, 60)])
    two = _lines([("oh ", 1040, 1540, 72)])
    data = cp.part_data(one, two, None, _sung((1.0, 1.26, 65.9), (1.26, 1.54, 66.1)))
    assert data["charts"][0][0][2] == data["charts"][1][0][2] and data["hand"] is None


def test_kinds_of_notes():
    data = cp.part_data(_lines([("a ", 0, 500, 60, "*"), ("b ", 500, 900, 60, "R"), ("c ", 900, 1300, 60, "F")]),
                        _lines([("a ", 0, 500, 60)]), None, _sung())
    assert [note[3] for note in data["charts"][0]] == [1, 2, 2]


def test_the_singers_of_two_duets_are_compared_apart():
    first, second = _lines(SONG[0]), _lines(SONG[1], voice=1)
    parts = cp.parts_of(first + second, first + second, _lines(SONG[0]))
    assert [[line.voice for line in part[0]] for part in parts] == [[0], [1]]
    assert [len(part[2]) for part in parts] == [1, 1]  # a hand-made chart for one singer stands beside both
    # a duet and a chart for one singer: as one
    assert len(cp.parts_of(first + second, first, None)) == 1


# ── the songs ────────────────────────────────────────────────────────────────

def _bench(tmp_path, changes, labels=("before", "after")):
    """A benchmark work directory: of each song the notes its two runs have, or None for no chart."""
    long = [[(word, start + 8000 * i, end + 8000 * i, pitch + i % 3) for word, start, end, pitch in line] for i in range(12) for line in SONG]
    songs = []
    for number, charts in enumerate(changes, 1):
        song = f"song_{number:03d}"
        hand = _write_chart(tmp_path / "library" / song / "chart.txt", long, title=f"Lantern {number}")
        songs.append({"id": song, "txt": str(hand), "media": str(hand.with_name("song.mp3")), "audio": None})
        for label, change in zip(labels, charts):
            run = tmp_path / "bench" / "runs" / label / song
            txt = run / "out" / "x" / "x.txt"
            if change is not None:
                _write_chart(txt, change(long), title=f"Lantern {number} ({label})")
                frames = [(t / 1000, pitch) for line in long for _, a, b, pitch in line for t in range(a, b, 16)]
                (txt.parent / "cache").mkdir(parents=True)
                (txt.parent / "cache" / "swiftf0_aligned_1.json").write_text(json.dumps(
                    {"times": [t for t, _ in frames], "frequencies": [440 * 2 ** ((p - 69) / 12) for _, p in frames],
                     "confidence": [0.9] * len(frames)}), encoding="utf-8")
            run.mkdir(parents=True, exist_ok=True)
            (run / "result.json").write_text(json.dumps({"txt": str(txt) if change else None}), encoding="utf-8")
    (tmp_path / "bench" / "songs.json").write_text(json.dumps(songs), encoding="utf-8")
    return tmp_path / "bench"


def _wrong(count):
    """The first ``count`` notes are 5 semitones off."""
    def change(song):
        left, out = count, []
        for line in song:
            out.append([(word, a, b, pitch + (5 if (left := left - 1) >= 0 else 0)) for word, a, b, pitch in line])
        return out
    return change


def test_the_songs_of_two_runs(tmp_path, capsys):
    bench = _bench(tmp_path, [(_wrong(20), _wrong(0)), (_wrong(0), _wrong(30)), (_wrong(0), None)])
    songs = cp.runs_songs(bench, "before", "after")
    assert [song.id for song in songs] == ["song_001", "song_002"]
    assert "1 song left out" in capsys.readouterr().out
    # the name is that of the hand-made chart: a title note of a run would tell the run
    assert songs[0].name == "Zoë Quillfeather - Lantern 1"
    assert songs[0].reliable and songs[0].change > 0 > songs[1].change
    with pytest.raises(ValueError, match="no runs of gone"):
        cp.runs_songs(bench, "before", "gone")


def _ranked(changes, reliable=True):
    status = "ok" if reliable else "unreliable_reference"
    return [cp.Song(f"Song {change}", (Path("a"), Path("b")), ("before", "after"), Path("c"),
                    rows=({"status": status, "chart_agreement_pct": 50.0}, {"status": status, "chart_agreement_pct": 50.0 + change}),
                    id=f"song_{i:03d}") for i, change in enumerate(changes)]


def test_the_songs_that_lost_and_gained_the_most_and_others_at_random():
    songs = _ranked([*range(-10, 11)])
    picked = {song.change for song in cp.pick(songs, random.Random(1))}
    assert {-10, -9, -8, 8, 9, 10} < picked and len(picked) == 9
    assert picked != {song.change for song in cp.pick(songs, random.Random(2))}
    assert len(cp.pick(songs[:9], random.Random(1))) == 9
    assert cp.pick(_ranked([1, 2], reliable=False), random.Random(1)) == []


def test_the_change_of_a_song_is_the_mean_of_its_numbers():
    rows = ({"chart_agreement_pct": 50.0, "lyrics_agreement_pct": 40.0, "pitch_exact_pct": None},
            {"chart_agreement_pct": 52.0, "lyrics_agreement_pct": 30.0, "pitch_exact_pct": 9.0})
    song = cp.Song("x", (Path("a"), Path("b")), ("", ""), Path("c"), rows=rows)
    assert song.change == -4.0


def test_songs_with_the_same_chart_are_left_out(monkeypatch, capsys):
    songs = _ranked([0, 1, 2])
    monkeypatch.setattr(cp, "differs", lambda song: song.change > 0)
    assert {song.change for song in cp.choose_songs(songs, ["all"], random.Random(1))} == {1, 2}
    assert "1 of 3 songs left out" in capsys.readouterr().out
    assert [song.id for song in cp.choose_songs(songs, ["song_002"], random.Random(1))] == ["song_002"]
    with pytest.raises(ValueError, match="song_007"):
        cp.choose_songs(songs, ["song_007"], random.Random(1))
    with pytest.raises(ValueError, match="no song"):
        cp.choose_songs(songs[:1], ["all"], random.Random(1))


def test_the_order_on_the_page_is_mixed():
    songs = _ranked([*range(9)])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cp, "differs", lambda song: True)
        orders = {tuple(song.change for song in cp.choose_songs(songs, [], random.Random(seed))) for seed in range(5)}
    assert len(orders) == 5


def test_two_charts_of_one_song(tmp_path):
    headers = ["#MP3:song.mp3", "#VOCALS:vocals.ogg"]
    old = _write_chart(tmp_path / "a" / "chart.txt", SONG, title="Paper Lantern (old settings)", headers=headers)
    new = _write_chart(tmp_path / "b" / "chart.txt", SONG, title="Paper Lantern (new settings)", headers=headers)
    with pytest.raises(ValueError, match="--audio"):
        cp.charts_song(old.parent, new.parent, None, None, None)
    (new.parent / "song.mp3").touch()
    (new.parent / "vocals.ogg").touch()
    song = cp.charts_song(old.parent, new, None, None, None)
    assert (song.charts, song.audio, song.vocals) == ((old, new), new.parent / "song.mp3", new.parent / "vocals.ogg")
    assert song.name == "Zoë Quillfeather - Paper Lantern"
    assert song.labels == ("a", "b")  # not the paths, which the text to copy would carry along
    given = cp.charts_song(old, new, None, tmp_path / "x.wav", tmp_path / "v.wav")
    assert (given.audio, given.vocals) == (tmp_path / "x.wav", tmp_path / "v.wav")


def test_the_chart_of_a_song_folder_is_not_its_romanized_twin(tmp_path):
    for name in ("Lantern [romanized].txt", "Lantern.txt", "Lantern_info.txt"):
        _write_chart(tmp_path / name, SONG)
    assert cp.song_chart(tmp_path) == tmp_path / "Lantern.txt"
    assert cp.song_chart(tmp_path / "Lantern [romanized].txt").name == "Lantern [romanized].txt"  # asked for by its name
    (tmp_path / "empty").mkdir()
    with pytest.raises(FileNotFoundError):
        cp.song_chart(tmp_path / "empty")


# ── the page ─────────────────────────────────────────────────────────────────

def _opened(data):
    return json.loads(base64.b64decode(data["sealed"]))


@pytest.fixture
def no_sound(monkeypatch):
    """The sound files as empty files, and the singing exactly on SONG's notes; the ffmpeg calls are returned."""
    calls = []

    def ffmpeg(source, target, *options):
        calls.append((source, target.name, options))
        target.touch()

    def pitch_track(vocals, target):
        frames = [(t / 1000, pitch) for line in SONG for _, a, b, pitch in line for t in range(a, b, 16)]
        target.write_text(json.dumps({"times": [t for t, _ in frames], "frequencies": [440 * 2 ** ((p - 69) / 12) for _, p in frames],
                                      "confidence": [0.9] * len(frames)}), encoding="utf-8")
        return target

    monkeypatch.setattr(cp, "_ffmpeg", ffmpeg)
    monkeypatch.setattr(cp, "write_pitch_track", pitch_track)
    monkeypatch.setattr(cp, "separate_vocals", lambda song, folder, force_cpu: folder / "separated.wav")
    return calls


def test_nothing_tells_the_new_chart_before_the_verdict(tmp_path, no_sound):
    changed = [[(word, a, b, pitch + 3 * (word == "float ")) for word, a, b, pitch in line] for line in SONG]
    old = _write_chart(tmp_path / "old-label" / "x.txt", SONG, title="Lantern [old]")
    new = _write_chart(tmp_path / "new-label" / "x.txt", changed, title="Lantern [new]")
    hand = _write_chart(tmp_path / "hand" / "x.txt", SONG, title="Lantern")
    songs = [cp.Song("Lantern", (old, new), ("old-label", "new-label"), tmp_path / "song.mp3", hand) for _ in range(12)]
    page = cp.build_page(songs, tmp_path / "page", random.Random(1))
    text = page.read_text(encoding="utf-8")
    data = json.loads(re.search(r"const DATA = (.*);\n", text).group(1))
    orders = [_opened(song)["charts"] for song in data["songs"]]
    assert ["old", "new"] in orders and ["new", "old"] in orders
    for song, order in zip(data["songs"], orders):
        sealed = _opened(song)
        assert sealed["labels"] == [f"{which}-label" for which in order]
        # the numbers go with their chart
        agreement = dict((name, values) for name, *values in sealed["numbers"])[cp.NUMBERS["chart_agreement_pct"]]
        assert agreement[order.index("old")] > agreement[order.index("new")]
        shown = json.dumps({key: value for key, value in song.items() if key != "sealed"})
        assert not re.search(r"old|new|label|_pct", shown), shown
        pitch = [next(note[2] for note in chart if note[4] == "float") for chart in song["parts"][0]["charts"]]
        assert pitch[order.index("new")] == pitch[order.index("old")] + 3
    names = sorted(path.name for path in (tmp_path / "page").rglob("*") if path.is_file())
    assert names == sorted(["index.html", *(f"{i:02d}-{kind}.ogg" for i in range(1, 13) for kind in ("song", "vocals"))])


def test_the_sound_has_one_decoding(tmp_path, no_sound):
    chart = _write_chart(tmp_path / "x.txt", SONG)
    other = _write_chart(tmp_path / "y.txt", SONG[:1])
    cp.build_page([cp.Song("x", (chart, other), ("a", "b"), tmp_path / "song.mp3")], tmp_path / "page", random.Random(1))
    assert [(source.name, target) for source, target, _ in no_sound] == [
        ("song.mp3", "song.wav"), ("separated.wav", "01-vocals.ogg"), ("song.wav", "01-song.ogg")]


def test_the_sound_files_have_no_tags(tmp_path, monkeypatch):
    calls = []

    def run(command, **_):
        calls.append(command)
        return cp.subprocess.CompletedProcess(command, len(calls) - 1, "", "no such file")

    monkeypatch.setattr(cp.subprocess, "run", run)
    cp._ffmpeg(tmp_path / "song.wav", tmp_path / "01-song.ogg", "-b:a", "96k")
    command = calls[0]
    assert command[command.index("-map_metadata") + 1] == "-1" and command[-3:] == ["-b:a", "96k", str(tmp_path / "01-song.ogg")]
    with pytest.raises(ValueError, match="no such file"):
        cp._ffmpeg(tmp_path / "song.wav", tmp_path / "x.ogg")


def test_the_vocals_are_separated_with_the_default_model(tmp_path, monkeypatch):
    separation = pytest.importorskip("modules.Audio.separation")
    calls = []

    def separate(cache, audio, use_separated, karaoke, device, model, **options):
        calls.append((cache, audio, use_separated, model, options))
        return str(tmp_path / "stems")

    monkeypatch.setattr(separation, "separate_vocal_from_audio", separate)
    assert cp.separate_vocals(tmp_path / "song.wav", tmp_path, True) == tmp_path / "stems" / "vocals.wav"
    assert calls == [(str(tmp_path), str(tmp_path / "song.wav"), True, separation.DEFAULT_AUDIO_SEPARATOR_MODEL, {"force_cpu": True})]


def test_the_vocals_that_are_there_are_not_separated_again(tmp_path, no_sound):
    chart = _write_chart(tmp_path / "x.txt", SONG)
    cp.build_page([cp.Song("x", (chart, chart), ("a", "b"), tmp_path / "song.mp3", vocals=tmp_path / "voice.ogg")],
                  tmp_path / "page", random.Random(1))
    assert [(source.name, target) for source, target, _ in no_sound][1:3] == [("voice.ogg", "vocals.wav"), ("vocals.wav", "01-vocals.ogg")]


def test_a_song_that_fails_does_not_cost_the_others(tmp_path, no_sound, monkeypatch, capsys):
    def separate(song, folder, force_cpu, failing=[True, False]):  # noqa: B006
        if failing.pop(0):
            raise ImportError("audio-separator is not installed")
        return folder / "separated.wav"

    monkeypatch.setattr(cp, "separate_vocals", separate)
    chart = _write_chart(tmp_path / "x.txt", SONG)
    songs = [cp.Song(name, (chart, chart), ("a", "b"), tmp_path / "song.mp3") for name in ("One", "Two")]
    page = cp.build_page(songs, tmp_path / "page", random.Random(1))
    assert "audio-separator is not installed" in capsys.readouterr().out
    assert '"name":"Two"' in page.read_text(encoding="utf-8") and '"name":"One"' not in page.read_text(encoding="utf-8")
    assert (tmp_path / "page" / "sounds" / "01-vocals.ogg").is_file()
    monkeypatch.setattr(cp, "separate_vocals", lambda *_: (_ for _ in ()).throw(RuntimeError("again")))
    with pytest.raises(ValueError, match="no song"):
        cp.build_page(songs, tmp_path / "other", random.Random(1))
    assert not (tmp_path / "other").exists()  # the same command can run again


def test_the_hand_made_chart_is_moved_onto_the_singing(tmp_path, no_sound):
    late = [[(word, a + 300, b + 300, pitch) for word, a, b, pitch in line] for line in SONG]
    chart = _write_chart(tmp_path / "x.txt", SONG)
    song = cp.Song("x", (chart, chart), ("a", "b"), tmp_path / "song.mp3", _write_chart(tmp_path / "hand.txt", late))
    (tmp_path / "sounds").mkdir()
    data = cp.add_song(song, 1, tmp_path, random.Random(1), False)
    assert data["fits"] and data["parts"][0]["hand"][0][0] == pytest.approx(1.0, abs=0.05)


def test_a_voice_after_the_end_of_the_song_is_not_shown(tmp_path):
    hand = _write_chart(tmp_path / "hand.txt", SONG)
    song = cp.Song("x", (hand, hand), ("a", "b"), hand, hand, rows=({"ref_offset_ms": 0.0}, {}))
    assert len(cp.hand_lines(song, _sung((1, 2, 60), duration=4.0))) == 1
    assert len(cp.hand_lines(song, _sung((1, 2, 60), duration=9.0))) == 2


def test_the_text_of_a_song_cannot_end_the_script():
    text = cp.page_html([{"name": "</script><b>\u2028"}], "1")
    assert "</script><b>" not in text and "\u2028" not in text
    assert json.loads(re.search(r"const DATA = (.*);\n", text).group(1))["songs"][0]["name"] == "</script><b>\u2028"


def test_the_page_never_goes_into_the_repository_or_over_other_files(tmp_path):
    with pytest.raises(ValueError, match="outside the repository"):
        cp.page_folder(cp.REPO / "page")
    (tmp_path / "file").touch()
    with pytest.raises(ValueError, match="take a new folder"):
        cp.page_folder(tmp_path)
    assert cp.page_folder(tmp_path / "page") == tmp_path / "page"


def test_a_song_folder_of_two_settings_from_the_command_line(tmp_path, no_sound, capsys):
    old = _write_chart(tmp_path / "a" / "x.txt", SONG)
    new = _write_chart(tmp_path / "b" / "x.txt", SONG[:1])
    assert cp.main([str(tmp_path / "page"), "--charts", str(old.parent), str(new.parent)]) == 1
    assert "--audio" in capsys.readouterr().out
    assert cp.main([str(tmp_path / "page"), "--charts", str(old.parent), str(new.parent), "--audio", str(old)]) == 0
    assert (tmp_path / "page" / "index.html").is_file()


def test_songs_of_several_work_directories_from_the_command_line(tmp_path, no_sound, capsys):
    benches = [_bench(tmp_path / name, [(_wrong(0), _wrong(9)), (_wrong(4), _wrong(4))]) for name in ("a", "b")]
    arguments = [part for bench in benches for part in ("--runs", str(bench), "before", "after")]
    assert cp.main([str(tmp_path / "page"), *arguments, "--songs", "all"]) == 0
    assert len(list((tmp_path / "page" / "sounds").iterdir())) == 4
    assert "2 of 4 songs left out: both charts are the same" in capsys.readouterr().out


@pytest.mark.parametrize("arguments", [[], ["--runs", "w", "a", "b", "--charts", "a", "b"],
                                       ["--runs", "w", "a", "b", "--audio", "x"], ["--charts", "a", "b", "--songs", "all"]])
def test_options_that_do_not_go_together(tmp_path, arguments):
    with pytest.raises(SystemExit):
        cp.main([str(tmp_path / "page"), *arguments])


# ── the page's own script ────────────────────────────────────────────────────

def test_the_page_needs_nothing_from_elsewhere():
    assert set(re.findall(r"https?://[^\"' ]+", HTML)) == {"http://www.w3.org/2000/svg"}
    assert not re.search(r"\bfetch\(|XMLHttpRequest|type=\"module\"|createMediaElementSource|innerHTML", HTML)
    assert HTML.count(cp.DATA_MARK) == 1


def test_the_script_only_asks_for_what_the_page_has():
    ids = set(re.findall(r'\bid="([^"]+)"', HTML))
    assert set(re.findall(r'\$\("([^"]+)"\)', HTML)) <= ids


@pytest.fixture(scope="module")
def script():
    """What the page's script without a page answers."""
    qml = pytest.importorskip("PySide6.QtQml")
    core = pytest.importorskip("PySide6.QtCore")
    app = core.QCoreApplication.instance() or core.QCoreApplication([])
    engine = qml.QJSEngine()
    loaded = engine.evaluate(re.search(r'<script id="logic">(.*?)</script>', HTML, re.S).group(1))
    assert not loaded.isError(), loaded.toString()

    def call(expression):
        value = engine.evaluate(f"JSON.stringify({expression})")
        assert not value.isError(), value.toString()
        return json.loads(value.toString())

    yield call
    del engine, app


def test_words_that_would_lie_on_each_other_move_apart_or_are_left_out(script):
    items = [{"x": 0, "w": 20, "ys": [5]}, {"x": 15, "w": 20, "ys": [5]}, {"x": 30, "w": 20, "ys": [5]}, {"x": 70, "w": 9, "ys": [5]}]
    placed = script(f"placeLabels({json.dumps(items)}, 10, 13)")
    assert [label and label["x"] for label in placed] == [0, 24, None, 70]
    # above the bar when there is no room below it
    items[2]["ys"] = [5, 40]
    assert script(f"placeLabels({json.dumps(items)}, 10, 13)")[2] == {"x": 30, "y": 40, "w": 20}


def test_the_notes_to_sound(script):
    notes = [[0, 1, 60, 0, "a"], [1, 2, 60, 2, "spoken"], [2, 3, 60, 1, "golden"]]
    assert script(f"notesBetween({json.dumps(notes)}, 0.5, 2.1, true).map(n => n[4])") == ["a", "golden"]
    assert script(f"notesBetween({json.dumps(notes)}, 0.5, 2.1, false).map(n => n[4])") == ["golden"]


def test_clock(script):
    assert script("[clock(0), clock(65.9), clock(600)]") == ["0:00", "1:05", "10:00"]


def test_the_text_for_the_chat(script):
    songs = [{"name": name} for name in ("One", "Two", "Three", "Four")]
    votes = [{"choice": "0", "note": ""}, {"choice": "1", "note": "the chorus"}, {"choice": "same", "note": ""}, None]
    told = [{"charts": ["new", "old"], "labels": ["b", "a"]}, {"charts": ["new", "old"], "labels": ["b", "a"]},
            {"charts": ["old", "new"], "labels": ["a", "b"]}, None]
    assert script(f"resultText({json.dumps(songs)}, {json.dumps(votes)}, {json.dumps(told)})").splitlines() == [
        "Heard blind, 3 of 4 songs: the new chart is better in 1, the old one in 1, about the same in 1.",
        "(old: a, new: b)", "",
        "1. One: new", "2. Two: old - the chorus", "3. Three: about the same", "4. Four: no verdict"]
