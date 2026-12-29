"""Chart page: see and hear the old and the new chart of a song, without knowing which is which.

The numbers of the chart benchmark say how far two charts are from a hand-made
one, not which of them is nicer to sing. This tool writes a page to open in a
browser: the hand-made chart and the two to compare as note bars with their
lyrics, the vocals played along (or the whole song), the notes as tones on top
when wanted, and a list of the places where the two charts differ most.

The comparison is blind: the charts are called 1 and 2, shuffled for each song.
Only after the verdict on a song the page shows which was which, with the
numbers. At the end it has a short text with all verdicts to copy.

    # nine songs of two chart benchmark runs: three that lost the most, three that gained the most, three at random
    python tools/chart_page.py D:/page --runs D:/bench baseline my-change

    # all songs that both runs have, of two work directories, or only some of them
    python tools/chart_page.py D:/page --runs D:/bench baseline my-change --runs D:/other auto my-change --songs all
    python tools/chart_page.py D:/page --runs D:/bench baseline my-change --songs song_007 song_042

    # one song converted twice, with other settings
    python tools/chart_page.py D:/page --charts "D:/a/Artist - Title" "D:/b/Artist - Title" --hand-made chart.txt

The page is a folder: ``index.html`` and its sound files, opened with a double
click. It needs no server and loads nothing from the internet. A benchmark run
keeps no audio, so the vocals of its songs are separated again, with the model
that UltraSinger takes by default; a song folder of UltraSinger has them already
(``#VOCALS``).

The page holds songs of your library. Never check it into git; delete it after
the decision.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import os
import random
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "src"))

from chart_benchmark import (  # noqa: E402
    FRAME_MS,
    ChartLine,
    ChartNote,
    ChartWord,
    SungPitch,
    _check_label,
    _load_songs,
    align_words,
    choose_input,
    evaluate_song,
    fold,
    frame_grid,
    load_lines,
    normalize_word,
    pitch_cache_of_run,
    shift_lines,
    split_lines_at,
)
from chart_review import SAMPLE_RATE, find_chart, find_vocals, load_chart  # noqa: E402

TEMPLATE = Path(__file__).with_suffix(".html")
DATA_MARK = "/*DATA*/null"

# The numbers that decide on a chart change (docs/benchmark-baseline.md) and what the page calls them
NUMBERS = {
    "chart_agreement_pct": "Notes of the hand-made chart that are right",
    "chart_precision_pct": "Notes of its own that are right",
    "pitch_exact_pct": "Exactly the same pitch",
    "lyrics_agreement_pct": "Right word at the right time",
    "line_start_500_pct": "Line starts of the hand-made chart that are found",
    "line_start_precision_500_pct": "Line starts of its own that are right",
}
PICKED = 3  # so many songs that lost the most, that gained the most, and at random
MIN_REF_FIT = 50.0  # the hand-made chart fits the singing from here on, as in the benchmark

# Two charts of one song put a note on the beats of their own #BPM and #GAP: up to here it is the same time
SAME_START_MS = 100.0
SAME_END_MS = 250.0
SAME_WORD_MS = 2000.0  # the same word further apart than this is another place
MIN_OVERLAP = 0.4  # two words left over are at the same place when they share this much of the shorter one
MIN_PITCH_SHARE = 0.2  # of the time a word has in both charts, on another pitch
MIN_PITCH_MS = 60.0
HELD_REST_MS = 1000.0  # a "~" after a longer rest holds no word on
# Neighbouring words that differ are one place, up to this pause and this many words
PLACE_PAUSE_MS = 500.0
PLACE_WORDS = 8

SUNG_STEP_S = 0.03  # between two points of the line that shows what is sung
VOCALS_BITRATE, SONG_BITRATE = "48k", "96k"  # Opus: about 4 MB for a song of four minutes


# ---------------------------------------------------------------------------
# Where two charts differ
# ---------------------------------------------------------------------------

@dataclass
class Word:
    """A word of a chart with its notes; no key: notes without a word."""
    notes: list[ChartNote]
    new_line: bool = False

    @property
    def text(self) -> str:
        return "".join(note.word.strip().lstrip("~") for note in self.notes)

    @property
    def key(self) -> str:
        return normalize_word(self.text)

    @property
    def start(self) -> float:
        return self.notes[0].start_ms

    @property
    def end(self) -> float:
        return max(note.end_ms for note in self.notes)

    @property
    def spoken(self) -> bool:
        return sum(n.end_ms - n.start_ms for n in self.notes if n.freestyle) * 2 > sum(
            n.end_ms - n.start_ms for n in self.notes)


@dataclass
class Difference:
    """One thing that differs at a word; ``size`` is about the seconds of the song it touches."""
    kind: str
    size: float
    amount: float = 0.0  # semitones, or ms (> 0: later in chart 2)
    chart: int = 0  # the chart it is said of (1 or 2)
    counts: tuple[int, int] = (0, 0)


@dataclass
class Place:
    start: float  # ms
    end: float
    words: tuple[list[str], list[str]] = field(default_factory=lambda: ([], []))
    found: list[Difference] = field(default_factory=list)
    count: int = 0

    @property
    def size(self) -> float:
        return sum(difference.size for difference in self.found)

    @property
    def title(self) -> str:
        one, two = (" ".join(filter(None, words)) for words in self.words)
        return " / ".join(dict.fromkeys(filter(None, (one, two)))) or "(no word)"

    @property
    def text(self) -> str:
        """What differs here: the two that weigh the most."""
        sizes: dict[tuple[str, int], float] = {}
        largest: dict[tuple[str, int], Difference] = {}
        for difference in self.found:
            key = (difference.kind, difference.chart if difference.kind == "only" else 0)
            sizes[key] = sizes.get(key, 0.0) + difference.size
            if key not in largest or difference.size > largest[key].size:
                largest[key] = difference
        kinds = sorted(sizes, key=lambda key: (-sizes[key], key))
        return ", ".join(describe(largest[key]) for key in kinds[:2])


def describe(difference: Difference) -> str:
    kind, chart = difference.kind, f"chart {difference.chart}"
    seconds = f"{abs(difference.amount) / 1000:.1f} s"
    if kind == "word":
        return "another word"
    if kind == "no word":
        return f"no word in {chart}"
    if kind == "only":
        return f"only in {chart}"
    if kind == "pitch":
        semitones = int(round(difference.amount))
        return f"{semitones} semitone{'s' if semitones != 1 else ''} apart"
    if kind == "start":
        return f"starts {seconds} later in {chart}"
    if kind == "end":
        return f"ends {seconds} later in {chart}"
    if kind == "spoken":
        return f"spoken in {chart}, sung in the other"
    if kind == "inside":
        return "syllables at other times"
    if kind == "line":
        return f"a line begins here only in {chart}"
    one, two = difference.counts
    return f"{one} note{'s' if one != 1 else ''} in chart 1, {two} in chart 2"


def words_of(lines: list[ChartLine]) -> list[Word]:
    """The words of the lines of one voice with their notes, joined from the syllables as
    ``chart_benchmark.load_words`` does. A "~" that begins a line or comes after a long
    rest holds nothing on: it begins notes without a word."""
    words: list[Word] = []
    for line in lines:
        new_word = True
        for index, note in enumerate(line.notes):
            text = note.word
            held = not text.strip() or text.lstrip().startswith("~")
            if held:
                joins = index > 0 and note.start_ms - words[-1].end <= HELD_REST_MS
            else:
                joins = index > 0 and not new_word and not text[:1].isspace() and bool(words[-1].key)
            if joins:
                words[-1].notes.append(note)
            else:
                words.append(Word([note], index == 0))
            new_word = text[-1:].isspace() or (held and new_word)
    return sorted(words, key=lambda word: word.start)


def pair_words(one: list[Word], two: list[Word]) -> list[tuple[int, int]]:
    """Which word of chart 1 stands for which of chart 2: the same words in their order, then
    those left over that are sung at the same time."""
    keyed = [[(i, ChartWord(word.key, [(word.start, word.end)])) for i, word in enumerate(words) if word.key]
             for words in (one, two)]
    pairs = [(keyed[0][a][0], keyed[1][b][0])
             for a, b in align_words([word for _, word in keyed[0]], [word for _, word in keyed[1]])]
    pairs = [(i, j) for i, j in pairs if abs(one[i].start - two[j].start) <= SAME_WORD_MS]
    left = [sorted(set(range(len(words))) - {pair[side] for pair in pairs}) for side, words in enumerate((one, two))]
    shared = []
    for i in left[0]:
        for j in left[1]:
            a, b = one[i], two[j]
            overlap = min(a.end, b.end) - max(a.start, b.start)
            if overlap > 0 and overlap >= MIN_OVERLAP * min(a.end - a.start, b.end - b.start):
                shared.append((-overlap, i, j))
    taken: tuple[set[int], set[int]] = (set(), set())
    for _, i, j in sorted(shared):
        if i not in taken[0] and j not in taken[1]:
            taken[0].add(i)
            taken[1].add(j)
            pairs.append((i, j))
    return sorted(pairs)


def compare_words(a: Word, b: Word, grid_a: np.ndarray, grid_b: np.ndarray) -> list[Difference]:
    """What differs between a word of chart 1 and the one of chart 2 at its place. The grids
    are the pitches of the two charts, frame by frame."""
    found = []
    seconds = max(a.end - a.start, b.end - b.start) / 1000
    if a.key != b.key:
        found.append(Difference("word", seconds) if a.key and b.key else
                     Difference("no word", seconds, chart=2 if a.key else 1))
    later = b.start - a.start
    if abs(later) >= SAME_START_MS:
        found.append(Difference("start", min(abs(later) / 1000, 2.0), later, 2 if later > 0 else 1))
    longer = b.end - a.end
    if abs(longer) >= SAME_END_MS:
        found.append(Difference("end", min(abs(longer) / 2000, 1.0), longer, 2 if longer > 0 else 1))
    if a.spoken != b.spoken:
        found.append(Difference("spoken", seconds, chart=1 if a.spoken else 2))
    apart = _apart(a, b, grid_a, grid_b)
    off = apart[apart >= 1]
    if len(off) * FRAME_MS >= max(MIN_PITCH_MS, MIN_PITCH_SHARE * len(apart) * FRAME_MS):
        found.append(_pitch_difference(off))
    if len(a.notes) != len(b.notes):
        found.append(Difference("notes", 0.1 * abs(len(a.notes) - len(b.notes)), counts=(len(a.notes), len(b.notes))))
    if a.new_line != b.new_line:
        found.append(Difference("line", 0.2, chart=1 if a.new_line else 2))
    return found


def _apart(a: Word, b: Word, grid_a: np.ndarray, grid_b: np.ndarray) -> np.ndarray:
    """How many semitones (octaves folded) two words are apart, for each frame that both sing."""
    first, last = int(max(a.start, b.start) // FRAME_MS), int(min(a.end, b.end) // FRAME_MS)
    apart = np.abs(fold(grid_b[first:max(first, last)] - grid_a[first:max(first, last)]))
    return apart[~np.isnan(apart)]


def _pitch_difference(off: np.ndarray) -> Difference:
    # one semitone counts half: the games on Easy and Medium still give the points for it
    return Difference("pitch", float(np.minimum(off, 2).sum()) / 2 * FRAME_MS / 1000, float(np.median(off)))


def _inside(a: Word, b: Word, grid_a: np.ndarray, grid_b: np.ndarray) -> Difference:
    """What differs between two words that ``compare_words`` finds alike, but not their notes: a short
    note on another pitch, or syllables that share the word's time in another way."""
    apart = _apart(a, b, grid_a, grid_b)
    off = apart[apart >= 1]
    return _pitch_difference(off) if len(off) * FRAME_MS >= MIN_PITCH_MS else Difference("inside", 0.1)


@dataclass
class Compared:
    """Two charts of one part: the places where they differ, the largest first; the notes (by their
    ``id()``) whose bar and whose text the other chart has too; and the note of chart 1 that a note of
    chart 2 lies beside. A note that is not the same always lies in one of the places."""
    places: list[Place] = field(default_factory=list)
    same_bar: set[int] = field(default_factory=set)
    same_text: set[int] = field(default_factory=set)
    beside: dict[int, ChartNote] = field(default_factory=dict)


def compare_charts(one: list[ChartLine], two: list[ChartLine]) -> Compared:
    words = words_of(one), words_of(two)
    notes = [[note for word in chart for note in word.notes] for chart in words]
    n_frames = int(max((note.end_ms for chart in notes for note in chart), default=0.0) // FRAME_MS) + 1
    grids = [frame_grid(chart, n_frames) for chart in notes]
    pairs = pair_words(*words)
    compared = Compared()
    items: list[tuple[float, float, Word | None, Word | None, list[Difference]]] = []
    for i, j in pairs:
        a, b = words[0][i], words[1][j]
        found = compare_words(a, b, *grids)
        if _mark_same_notes(a, b, compared):
            # (notes that meet a little later, frame by frame: no other pitch)
            found = [difference for difference in found if difference.kind != "pitch"]
        elif not found:
            found = [_inside(a, b, *grids)]
        items.append((min(a.start, b.start), max(a.end, b.end), a, b, found))
    for side, chart in enumerate(words):
        paired = {pair[side] for pair in pairs}
        for index, word in enumerate(chart):
            if index not in paired:
                only = [Difference("only", (word.end - word.start) / 1000, chart=side + 1)]
                items.append((word.start, word.end, None if side else word, word if side else None, only))
    places = compared.places
    going = False  # the word before differed too
    for start, end, first, second, found in sorted(items, key=lambda item: item[:2]):
        if found:
            starts_line = any(word is not None and word.new_line for word in (first, second))
            if (not going or starts_line or places[-1].count >= PLACE_WORDS
                    or start - places[-1].end > PLACE_PAUSE_MS):
                places.append(Place(start, end))
            place = places[-1]
            place.end = max(place.end, end)
            place.count += 1
            for side, here in enumerate((first, second)):
                if here is not None:
                    place.words[side].append(here.text)
            place.found += found
        going = bool(found)
    places.sort(key=lambda place: (-place.size, place.start))
    return compared


def _mark_same_notes(a: Word, b: Word, compared: Compared) -> bool:
    """Which notes of a pair of words are the same in both charts; whether all of them are."""
    left = list(b.notes)
    for note in a.notes:
        other = min(left, key=lambda n: abs(n.start_ms - note.start_ms), default=None)
        if other is None or abs(other.start_ms - note.start_ms) >= SAME_START_MS:
            continue
        left.remove(other)
        compared.beside[id(other)] = note
        if normalize_word(note.word) == normalize_word(other.word):
            compared.same_text.update((id(note), id(other)))
        if (abs(other.end_ms - note.end_ms) < SAME_END_MS and note.freestyle == other.freestyle
                and (note.freestyle or int(fold(other.midi - note.midi)) == 0)):
            compared.same_bar.update((id(note), id(other)))
    for note in left:
        compared.beside[id(note)] = max(a.notes, key=lambda n: min(n.end_ms, note.end_ms) - max(n.start_ms, note.start_ms))
    return all(id(note) in compared.same_bar and id(note) in compared.same_text for note in a.notes + b.notes)


# ---------------------------------------------------------------------------
# What the page shows of a chart
# ---------------------------------------------------------------------------

def to_sung_octave(notes: list[ChartNote], sung: SungPitch) -> dict[int, int]:
    """The pitch of each note (by its ``id()``) in the octave that is sung there: the games score
    without octaves, and older charts count their pitches from another one."""
    times, everywhere = sung.times * 1000, float(np.median(sung.midi)) if len(sung.midi) else 60.0
    out = {}
    for note in notes:
        target = everywhere
        for around in (0.0, 3000.0):
            first, last = np.searchsorted(times, [note.start_ms - around, note.end_ms + around])
            if last - first >= 3:
                target = float(np.median(sung.midi[first:last]))
                break
        out[id(note)] = note.midi + 12 * round((target - note.midi) / 12)
    return out


def shown_range(pitches: list[int], differing: list[int] | None = None) -> tuple[int, int]:
    """The lowest and highest pitch the page has room for: a few notes far off do not flatten the others,
    but there is room for the ``differing`` ones (up to three octaves in all)."""
    if not pitches:
        return 54, 66
    low, high = (int(v) for v in np.percentile(pitches, [2, 98]).round())
    if max([high, *(differing or [])]) - min([low, *(differing or [])]) <= 36:
        low, high = min([low, *(differing or [])]), max([high, *(differing or [])])
    missing = max(0, 12 - (high - low))
    return low - missing // 2 - 1, high + (missing + 1) // 2 + 1


def into_range(pitch: float, low: int, high: int) -> float:
    """The pitch, moved by octaves into the range (which holds at least one octave)."""
    while pitch < low:
        pitch += 12
    while pitch > high:
        pitch -= 12
    return pitch


def sung_line(sung: SungPitch, low: int, high: int) -> list[list[float]]:
    """What is sung as strokes, each ``[time, pitch, time, pitch, ...]``: a new one after a pause or a jump."""
    strokes: list[list[float]] = []
    last_time, last_pitch = -1.0, 0.0
    for time, midi in zip(sung.times, sung.midi):
        pitch = into_range(float(midi), low, high)
        fresh = time - last_time > 0.08 or abs(pitch - last_pitch) > 5
        if not fresh and time - strokes[-1][-2] < SUNG_STEP_S:
            last_time = time
            continue
        if fresh:
            strokes.append([])
        strokes[-1] += [round(float(time), 2), round(pitch, 1)]
        last_time, last_pitch = time, pitch
    return [stroke for stroke in strokes if len(stroke) > 2]


def _note_row(note: ChartNote, pitch: float, same_bar: bool, same_text: bool) -> list:
    """A note as the page reads it: start, end (s), pitch, 0 sung / 1 golden / 2 spoken, text, same bar, same text."""
    kind = 2 if note.freestyle else 1 if note.kind == "*" else 0
    return [round(note.start_ms / 1000, 3), round(note.end_ms / 1000, 3), int(pitch), kind, note.word.strip(),
            int(same_bar), int(same_text)]


def parts_of(one: list[ChartLine], two: list[ChartLine],
             hand: list[ChartLine] | None) -> list[tuple[list[ChartLine], list[ChartLine], list[ChartLine] | None]]:
    """The two charts and the hand-made one, singer by singer when both are duets, else as one part."""
    voices = [sorted({line.voice for line in chart}) for chart in (one, two)]
    if min(len(found) for found in voices) < 2:
        return [(one, two, hand)]

    def of(chart: list[ChartLine], voice: int) -> list[ChartLine]:
        return [line for line in chart if line.voice == voice]

    # a hand-made chart for one singer is shown for both
    return [(of(one, voice), of(two, voice), (of(hand, voice) or hand) if hand else hand)
            for voice in sorted({*voices[0], *voices[1]})]


def part_data(one: list[ChartLine], two: list[ChartLine], hand: list[ChartLine] | None,
              sung: SungPitch) -> dict:
    """One part of a song for the page: the notes of each chart and the places where 1 and 2 differ."""
    compared = compare_charts(one, two)
    charts = [chart for chart in (one, two, hand) if chart is not None]
    notes = [[note for line in chart for note in line.notes] for chart in charts]
    octaves: dict[int, int] = {}
    for chart_notes in notes:
        octaves.update(to_sung_octave(chart_notes, sung))
    for note in notes[1]:
        # as far from the note of chart 1 as the list says, also half an octave from what is sung
        if (other := compared.beside.get(id(note))) is not None:
            octaves[id(note)] = note.midi + 12 * round((octaves[id(other)] - note.midi) / 12)
    low, high = shown_range(list(octaves.values()), [octaves[id(note)] for chart_notes in notes[:2] for note in chart_notes
                                                     if id(note) not in compared.same_bar])
    rows = [[_note_row(note, into_range(octaves[id(note)], low, high), id(note) in compared.same_bar,
                       id(note) in compared.same_text) for note in chart_notes] for chart_notes in notes]
    starts = [[line.start_ms for line in chart] for chart in charts]
    lines = [[[round(start / 1000, 3), int(any(abs(start - other) < SAME_START_MS for other in starts[1 - side]))]
              for start in starts[side]] for side in (0, 1)]
    return {
        "low": low, "high": high, "charts": rows[:2], "lines": lines,
        "hand": rows[2] if hand is not None else None,
        "handLines": [[round(start / 1000, 3), 0] for start in starts[2]] if hand is not None else [],
        "sung": sung_line(sung, low, high),
        "places": [{"start": round(place.start / 1000, 2), "end": round(place.end / 1000, 2),
                    "title": place.title, "text": place.text} for place in compared.places],
    }


# ---------------------------------------------------------------------------
# The songs
# ---------------------------------------------------------------------------

@dataclass
class Song:
    """A song with its old and its new chart."""
    name: str
    charts: tuple[Path, Path]  # old, new
    labels: tuple[str, str]
    audio: Path
    hand: Path | None = None
    vocals: Path | None = None
    rows: tuple[dict, dict] | None = None  # the numbers of the old and the new chart against the hand-made one
    id: str = ""

    @property
    def change(self) -> float:
        """How much the new chart gained: the mean change of the numbers that decide on a chart change."""
        changes = [new - old for old, new in (tuple(row.get(key) for row in self.rows or ()) for key in NUMBERS)
                   if old is not None and new is not None] if self.rows else []
        return statistics.fmean(changes) if changes else 0.0

    @property
    def reliable(self) -> bool:
        """Whether the hand-made chart fits the singing."""
        return self.rows is not None and all(row.get("status") == "ok" for row in self.rows)


def chart_name(chart: Path) -> str:
    headers = load_chart(chart).headers
    return " - ".join(filter(None, (headers.get("ARTIST"), headers.get("TITLE")))) or chart.stem


def shared_name(charts: tuple[Path, Path]) -> str:
    """The song's name when there is no hand-made chart: what the names of both charts begin with, as a
    title note ("... (new)") would tell which is which."""
    names = [chart_name(chart) for chart in charts]
    return names[0] if names[0] == names[1] else os.path.commonprefix(names).rstrip(" ([-_") or "The song"


def runs_songs(workdir: Path, old: str, new: str) -> list[Song]:
    """The songs that two runs of a benchmark work directory have, with their numbers. Both are measured
    against the pitch track of the old run, as ``evaluate --pitch-from`` does."""
    songs = []
    for label in (old, new):
        if not (workdir / "runs" / _check_label(label)).is_dir():
            raise ValueError(f"no runs of {label} in {workdir / 'runs'}")
    failed = 0
    for entry in _load_songs(workdir):
        runs = [workdir / "runs" / label / entry["id"] for label in (old, new)]
        if not all((run / "result.json").exists() for run in runs):
            continue
        pitch = pitch_cache_of_run(runs[0]) or pitch_cache_of_run(runs[1])
        try:
            rows = [evaluate_song(entry, run, MIN_REF_FIT, False, pitch) for run in runs]
        except Exception as error:  # noqa: BLE001 - one broken song must not stop the page
            print(f"{entry['id']} left out: {error!r}")
            continue
        if any(row["status"] == "no_output" for row in rows):
            failed += 1
            continue
        charts = [Path(json.loads((run / "result.json").read_text(encoding="utf-8"))["txt"]) for run in runs]
        hand = Path(entry["txt"])
        songs.append(Song(chart_name(hand), (charts[0], charts[1]), (old, new), choose_input(entry), hand,
                          rows=(rows[0], rows[1]), id=entry["id"]))
    if failed:
        print(f"{failed} song{'s' if failed != 1 else ''} left out: a run has no chart of them")
    return songs


def song_chart(song: Path) -> Path:
    """The chart of a song folder (or the given TXT), not the settings info or the twin of --romanize beside it."""
    charts = [] if song.is_file() else [chart for chart in sorted(song.glob("*.txt")) if not chart.name.endswith("_info.txt")
                                        and not chart.stem.endswith(" [romanized]")]
    return charts[0] if charts else find_chart(song)


def charts_song(old: Path, new: Path, hand: Path | None, audio: Path | None, vocals: Path | None) -> Song:
    """A song of two charts: song folders or TXT files. Its sound comes from their tags when it is not given."""
    charts = song_chart(old), song_chart(new)
    for chart in charts:
        headers = load_chart(chart).headers
        vocals = vocals or find_vocals(chart, headers)
        names = [headers[tag] for tag in ("AUDIO", "MP3", "VIDEO") if headers.get(tag)]
        audio = audio or next((chart.parent / name for name in names if (chart.parent / name).is_file()), None)
    if audio is None:
        raise ValueError("neither chart names a sound file that is there: give it with --audio")
    hand = song_chart(hand) if hand else None
    return Song(chart_name(hand) if hand else shared_name(charts), charts, path_labels(old, new), audio, hand, vocals)


def path_labels(old: Path, new: Path) -> tuple[str, str]:
    """What tells the paths of two charts apart: the first folder or file that differs, not the whole path."""
    return next(((a, b) for a, b in zip(old.resolve().parts, new.resolve().parts) if a != b), (old.name, new.name))


def differs(song: Song) -> bool:
    """Whether the page has a place to show where the two charts differ."""
    parts = parts_of(load_lines(song.charts[0]), load_lines(song.charts[1]), None)
    return any(compare_charts(one, two).places for one, two, _ in parts)


def pick(songs: list[Song], rng: random.Random, count: int = PICKED) -> list[Song]:
    """``count`` songs that lost the most, as many that gained the most and as many at random; all of them when
    there are not more. Songs whose hand-made chart does not fit the singing are left out: their numbers say nothing."""
    ranked = sorted((song for song in songs if song.reliable), key=lambda song: song.change)
    if len(ranked) <= 3 * count:
        return ranked
    middle = ranked[count:-count]
    return ranked[:count] + ranked[-count:] + rng.sample(middle, count)


def choose_songs(songs: list[Song], wanted: list[str], rng: random.Random) -> list[Song]:
    """The songs for the page in a mixed order: those picked, all, or the ones with these IDs. A song
    with the same chart in both runs has nothing to compare."""
    if wanted and wanted != ["all"]:
        unknown = sorted(set(wanted) - {song.id for song in songs})
        if unknown:
            raise ValueError(f"not in both runs: {', '.join(unknown)}")
        songs = [song for song in songs if song.id in wanted]
    different = [song for song in songs if differs(song)]
    if len(different) < len(songs):
        print(f"{len(songs) - len(different)} of {len(songs)} songs left out: both charts are the same")
    chosen = list(different) if wanted else pick(different, rng)
    if not chosen:
        raise ValueError("no song to compare")
    rng.shuffle(chosen)
    return chosen


# ---------------------------------------------------------------------------
# Sound
# ---------------------------------------------------------------------------

def _ffmpeg(source: Path, target: Path, *options: str) -> None:
    done = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", str(source), "-map", "0:a:0",
                           "-map_metadata", "-1", *options, str(target)],
                          capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise ValueError(f"ffmpeg cannot read {source}: {done.stderr.strip()}")


def separate_vocals(song: Path, folder: Path, force_cpu: bool) -> Path:
    """The vocals of a song, separated as UltraSinger does by default."""
    from modules.Audio.separation import DEFAULT_AUDIO_SEPARATOR_MODEL, separate_vocal_from_audio

    stems = separate_vocal_from_audio(str(folder), str(song), True, False, "cpu", DEFAULT_AUDIO_SEPARATOR_MODEL,
                                      force_cpu=force_cpu)
    return Path(stems) / "vocals.wav"


def write_pitch_track(vocals: Path, target: Path) -> Path:
    """The pitch of the vocals, written like the pitch cache of a run. It is the page's own: the track that one
    of the two charts was made from would follow that chart."""
    import librosa

    from modules.Pitcher.Pitcher import get_pitch_with_swift_f0

    audio, rate = librosa.load(str(vocals), sr=SAMPLE_RATE, mono=True)
    pitched = get_pitch_with_swift_f0(audio, int(rate))
    target.write_text(json.dumps({"times": list(pitched.times), "frequencies": list(pitched.frequencies),
                                  "confidence": list(pitched.confidence)}), encoding="utf-8")
    return target


def measure(song: Song, pitch: Path, folder: Path) -> tuple[dict, dict]:
    """The numbers of the two charts of a song, against the page's own pitch track."""
    rows = []
    for number, chart in enumerate(song.charts):
        run = folder / f"run{number}"
        run.mkdir()
        (run / "result.json").write_text(json.dumps({"txt": str(chart)}), encoding="utf-8")
        rows.append(evaluate_song({"id": song.id, "txt": str(song.hand)}, run, MIN_REF_FIT, False, pitch))
    return rows[0], rows[1]


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

def hand_lines(song: Song, sung: SungPitch) -> list[ChartLine] | None:
    """The lines of the hand-made chart, moved in time onto the singing as the benchmark does. A second voice
    that it appends after the end of the song is left out."""
    if song.hand is None:
        return None
    offset = float((song.rows or ({},))[0].get("ref_offset_ms") or 0.0)
    lines = load_lines(song.hand)
    if len({line.voice for line in lines}) == 1 and sung.duration_s:
        lines, _ = split_lines_at(lines, sung.duration_s * 1000)
    return shift_lines(lines, offset)


def seal(data: dict) -> str:
    """What the page shows only after the verdict, so that a look at its source does not tell it either."""
    return base64.b64encode(json.dumps(data).encode("utf-8")).decode("ascii")


def song_data(song: Song, sung: SungPitch, swapped: bool) -> dict:
    """A song for the page; ``swapped``: chart 1 is the new one."""
    order = (1, 0) if swapped else (0, 1)
    lines = [load_lines(song.charts[side]) for side in order]
    parts = parts_of(lines[0], lines[1], hand_lines(song, sung))
    numbers = [[name, *(song.rows[side].get(key) for side in order)] for key, name in NUMBERS.items()] if song.rows else []
    return {
        "name": song.name,
        "fits": song.rows is None or song.reliable,
        "parts": [part_data(one, two, hand, sung) for one, two, hand in parts],
        "sealed": seal({"charts": ["new" if side else "old" for side in order],
                        "labels": [song.labels[side] for side in order], "numbers": numbers}),
    }


def add_song(song: Song, number: int, out: Path, rng: random.Random, force_cpu: bool) -> dict:
    """Write the sound files of a song into the page's folder; its data for the page."""
    with tempfile.TemporaryDirectory(prefix="chart_page_") as name:
        folder = Path(name)
        # one decoding for everything that is heard, seen and measured, so that all of it has the same times
        whole = folder / "song.wav"
        _ffmpeg(song.audio, whole, "-ar", "44100", "-ac", "2")
        if song.vocals is not None:
            vocals = folder / "vocals.wav"
            _ffmpeg(song.vocals, vocals, "-ar", "44100")
        else:
            vocals = separate_vocals(whole, folder, force_cpu)
        pitch = write_pitch_track(vocals, folder / "pitch.json")
        if song.hand is not None and (song.rows is None or song.rows[0].get("ref_fit_pct") is None):
            # (a run without a pitch track did not say where the hand-made chart lies in time)
            song = replace(song, rows=measure(song, pitch, folder))
        data = song_data(song, SungPitch.from_pitch_json(pitch), rng.random() < 0.5)
        opus = ("-c:a", "libopus", "-b:a")
        data["sounds"] = [f"sounds/{number:02d}-vocals.ogg", f"sounds/{number:02d}-song.ogg"]
        (out / "sounds").mkdir(exist_ok=True)
        _ffmpeg(vocals, out / data["sounds"][0], "-ac", "1", *opus, VOCALS_BITRATE)
        _ffmpeg(whole, out / data["sounds"][1], *opus, SONG_BITRATE)
    return data


def page_html(songs: list[dict], page_id: str) -> str:
    """The page with its data. ``page_id`` keeps the verdicts of two pages apart in the browser."""
    data = json.dumps({"id": page_id, "songs": songs}, ensure_ascii=False, separators=(",", ":"))
    before, mark, after = TEMPLATE.read_text(encoding="utf-8").partition(DATA_MARK)
    if not mark:
        raise ValueError(f"{TEMPLATE} has no {DATA_MARK}")
    # (no text of a song can end the script it stands in)
    return before + data.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + after


def page_folder(out: Path) -> Path:
    """The folder of the page: a new or empty one, never inside the repository."""
    if out.resolve().is_relative_to(REPO):
        raise ValueError("the page goes outside the repository: it holds songs of your library")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"{out} is there already: take a new folder")
    return out


def build_page(songs: list[Song], out: Path, rng: random.Random, force_cpu: bool = False) -> Path:
    """Write the page of the songs, in their order; its path."""
    page, made = out / "index.html", not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    data: list[dict] = []
    try:
        for number, song in enumerate(songs, 1):
            print(f"song {number} of {len(songs)}", flush=True)
            try:
                data.append(add_song(song, len(data) + 1, out, rng, force_cpu))
            except Exception as error:  # noqa: BLE001 - one song that fails must not cost the others
                print(f"left out: {error!r}", flush=True)
        if not data:
            raise ValueError("no song could be made ready")
        page.write_text(page_html(data, secrets.token_hex(8)), encoding="utf-8")
    except BaseException:
        # (the folder was new or empty: without a page the next try finds it so again)
        shutil.rmtree(out / "sounds", ignore_errors=True)
        with contextlib.suppress(OSError):
            page.unlink(missing_ok=True)
            if made:
                out.rmdir()
        raise
    return page


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Write a page to see and hear the old and the new chart of songs, "
                                                 "without knowing which is which until the verdict.")
    parser.add_argument("out", type=Path, help="new folder for the page, outside the repository")
    parser.add_argument("--runs", nargs=3, action="append", metavar=("WORKDIR", "OLD", "NEW"),
                        help="a work directory of the chart benchmark and the labels of two runs "
                             "(can be given several times: all of their songs on one page)")
    parser.add_argument("--songs", nargs="+", default=[], metavar="ID",
                        help=f"with --runs: the IDs of the songs (in every work directory), or 'all' (default: {PICKED} songs that lost the most, "
                             f"{PICKED} that gained the most and {PICKED} at random)")
    parser.add_argument("--charts", nargs=2, type=Path, metavar=("OLD", "NEW"),
                        help="instead of --runs: two charts of one song (song folders or UltraStar TXT)")
    parser.add_argument("--hand-made", type=Path, metavar="TXT", help="with --charts: the hand-made chart of the song")
    parser.add_argument("--audio", type=Path, help="with --charts: the song (default: the file its charts name)")
    parser.add_argument("--vocals", type=Path,
                        help="with --charts: its separated vocals (default: the charts' #VOCALS file, else they are separated)")
    parser.add_argument("--force-cpu", action="store_true", help="separate the vocals on the CPU")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if bool(args.runs) == bool(args.charts):
        parser.error("give either --runs or --charts")
    if args.runs and (args.hand_made or args.audio or args.vocals):
        parser.error("--hand-made, --audio and --vocals go with --charts")
    if args.charts and args.songs:
        parser.error("--songs goes with --runs")
    rng = random.Random()
    try:
        out = page_folder(args.out)
        if args.runs:
            found = [song for workdir, before, after in args.runs for song in runs_songs(Path(workdir), before, after)]
            songs = choose_songs(found, args.songs, rng)
        else:
            old, new = args.charts
            songs = [charts_song(old, new, args.hand_made, args.audio, args.vocals)]
        page = build_page(songs, out, rng, args.force_cpu)
    except (OSError, ValueError) as error:
        print(f"Error: {error}")
        return 1
    print(f"open {page} in a browser; delete its folder after the decision")
    return 0


if __name__ == "__main__":
    sys.exit(main())
