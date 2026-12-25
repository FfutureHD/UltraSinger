"""Measure which singer each note of a duet goes to, and try ways to tell them apart better.

The chart benchmark compares part n with part n, so a chart whose two parts are
swapped fails entirely. This tool scores the share of the sung time that has
the right part, whichever way round P1 and P2 are.

    score WORKDIR --label L   the duet charts of a chart_benchmark run (label L)
    try WORKDIR               variants of modules/duet.py on the same songs

WORKDIR is a chart_benchmark work directory whose ``songs.json`` lists duets
(written by hand: ``sample`` leaves duets out) and songs of one voice, which
show whether a variant makes a duet of them. ``try`` labels the notes of the
reference chart (``--notes LABEL``: those of the chart that run made), so no
song is converted: it separates the vocals once and diarizes them (pyannote,
HF_TOKEN), both kept in WORKDIR/duet/<song>/. Reports have song IDs only.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "src"))

from chart_benchmark import _check_label, _load_songs  # noqa: E402
from compare_ultrastar import parse_ultrastar  # noqa: E402
from modules import duet  # noqa: E402
from modules.Midi.MidiSegment import MidiSegment  # noqa: E402

FRAME_S = 0.01
# How far the generated chart's time may be off the reference's (its GAP)
OFFSET_SEARCH_S = 2.0
OFFSET_STEP_S = 0.05


@dataclass
class PartNote:
    start: float  # seconds
    end: float
    part: int     # 1 or 2; 3 = both singers (a P3 block)


@dataclass
class Score:
    right: float | None   # share of the sung time with the right part (None: not a duet, or nothing to compare)
    swapped: bool         # P1 and P2 are the other way round than in the reference
    duet: bool            # the reference has two parts
    made_duet: bool       # the chart under test has two parts


def chart_notes(txt: str | Path) -> list[PartNote]:
    return [PartNote(n.start_ms / 1000, n.end_ms / 1000, n.part) for n in parse_ultrastar(txt).notes]


def _grid(notes: list[PartNote], n_frames: int, shift: float = 0.0) -> np.ndarray:
    """Per frame a bit mask of the parts that sing there (1: part 1, 2: part 2)."""
    grid = np.zeros(n_frames, np.int8)
    for n in notes:
        a = max(int(round((n.start + shift) / FRAME_S)), 0)
        b = min(max(int(round((n.end + shift) / FRAME_S)), 0), n_frames)
        grid[a:b] |= {1: 1, 2: 2}.get(n.part, 3)
    return grid


def best_offset(ref: list[PartNote], gen: list[PartNote]) -> float:
    """The shift of the reference (s) with which most of its sung time has a note of ``gen``."""
    if not ref or not gen:
        return 0.0
    n = int((max(x.end for x in ref + gen) + OFFSET_SEARCH_S) / FRAME_S) + 1
    sung = _grid(gen, n) > 0
    steps = int(round(OFFSET_SEARCH_S / OFFSET_STEP_S))
    # Nearest to no shift first: of equally good shifts the smallest wins
    shifts = sorted((k * OFFSET_STEP_S for k in range(-steps, steps + 1)), key=abs)
    return max(shifts, key=lambda s: int(((_grid(ref, n, s) > 0) & sung).sum()))


def score_notes(ref: list[PartNote], gen: list[PartNote], offset: float | None = None) -> Score:
    """How much of the sung time of ``gen`` has the part of the singer of ``ref``.

    Counted are the frames where the reference has exactly one singer and ``gen``
    has a note: where both sing, either part is right and says nothing."""
    duet_ref = {1, 2} <= {n.part for n in ref}
    made_duet = len({n.part for n in gen}) > 1
    if not duet_ref:
        return Score(None, False, False, made_duet)
    offset = best_offset(ref, gen) if offset is None else offset
    n = int((max((x.end for x in ref + gen), default=0.0) + abs(offset)) / FRAME_S) + 1
    r, g = _grid(ref, n, offset), _grid(gen, n)
    one = ((r == 1) | (r == 2)) & (g > 0)
    if not one.any():
        return Score(None, False, True, made_duet)
    same = float(((g[one] & r[one]) > 0).mean())
    mirrored = np.where(g[one] == 1, 2, np.where(g[one] == 2, 1, g[one]))
    other = float(((mirrored & r[one]) > 0).mean())
    return Score(max(same, other), other > same, True, made_duet)


def summarize(scores: dict[str, Score]) -> dict:
    right = [s.right for s in scores.values() if s.right is not None]
    solo = [s for s in scores.values() if not s.duet]
    return {
        "duets": len(right),
        "right_median": round(100 * statistics.median(right), 1) if right else None,
        "right_mean": round(100 * statistics.fmean(right), 1) if right else None,
        "swapped": sum(s.swapped for s in scores.values()),
        "duets_left_one_part": sum(s.duet and not s.made_duet for s in scores.values()),
        "solo_songs": len(solo),
        "solo_made_duet": sum(s.made_duet for s in solo),
    }


def format_report(results: dict[str, dict[str, Score]]) -> str:
    """One row per variant: the summary, then each duet's share."""
    lines = ["| variant | right % (median) | right % (mean) | swapped | duets left one part | solo made duet |",
             "|---|---|---|---|---|---|"]
    for name, scores in results.items():
        s = summarize(scores)
        lines.append(f"| {name} | {s['right_median']} | {s['right_mean']} | {s['swapped']}/{s['duets']} | "
                     f"{s['duets_left_one_part']} | {s['solo_made_duet']}/{s['solo_songs']} |")
    ids = sorted({i for scores in results.values() for i, x in scores.items() if x.right is not None})
    if ids:
        lines += ["", "| variant | " + " | ".join(ids) + " |", "|---" * (len(ids) + 1) + "|"]
        for name, scores in results.items():
            shares = [scores[i].right if i in scores else None for i in ids]
            cells = ["-" if share is None else f"{100 * share:.0f}" for share in shares]
            lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


# --- score: the charts of a run

def cmd_score(args) -> int:
    workdir, label = Path(args.workdir), _check_label(args.label)
    scores = {}
    for song in _load_songs(workdir):
        txt = run_chart(workdir, label, song["id"])
        if txt is None:
            print(f"  {song['id']}: no chart of {label}", file=sys.stderr)
            continue
        scores[song["id"]] = score_notes(chart_notes(song["txt"]), chart_notes(txt))
    print(format_report({label: scores}))
    return 0


def run_chart(workdir: Path, label: str, song_id: str) -> str | None:
    marker = workdir / "runs" / label / song_id / "result.json"
    if not marker.exists():
        return None
    return json.loads(marker.read_text(encoding="utf-8")).get("txt")


# --- try: variants

@dataclass(frozen=True)
class Variant:
    """One way of telling the singers apart; the defaults are modules/duet.py's."""
    name: str
    speakers: tuple[int, int] = (1, duet.MAX_SPEAKERS)  # min and max of the diarization
    threshold: float | None = None     # clustering threshold of the pipeline (None: the model's)
    min_off: float | None = None       # pauses shorter than this do not end a turn (s; None: the model's)
    min_turn: float = 0.0              # turns shorter than this are dropped (s)
    run_gap: float | None = None       # one singer per run of notes, a run ending at a rest this long (s)
    by_voice: bool = False             # each note to the nearer of the two voices (speaker embedding)
    clustering: float | None = None    # the fallback without a model, with this separation
    embeddings: bool = False           # ... on speaker embeddings in place of the MFCCs

    @property
    def diarization(self) -> str:
        """The key of the cached turns: the settings that change what pyannote hears."""
        return f"s{self.speakers[0]}-{self.speakers[1]}_t{self.threshold}_off{self.min_off}"


VARIANTS = [
    Variant("base"),
    Variant("two-speakers", speakers=(2, 2)),
    Variant("threshold-0.5", threshold=0.5),
    Variant("threshold-0.7", threshold=0.7),
    Variant("min-off-0.5", min_off=0.5),
    Variant("min-turn-0.3", min_turn=0.3),
    Variant("min-turn-0.8", min_turn=0.8),
    Variant("runs-0.3", run_gap=0.3),
    Variant("runs-0.8", run_gap=0.8),
    Variant("voice", by_voice=True),
    Variant("voice-runs-0.3", by_voice=True, run_gap=0.3),
    Variant("clustering-2.0", clustering=duet.MIN_SEPARATION),
    Variant("clustering-1.0", clustering=1.0),
    Variant("clustering-emb-2.0", clustering=duet.MIN_SEPARATION, embeddings=True),
    Variant("clustering-emb-1.0", clustering=1.0, embeddings=True),
]


def vote_runs(notes: list[MidiSegment], gap: float) -> None:
    """One part for each run of notes between rests of ``gap`` s: the one with most of its time."""
    runs: list[list[MidiSegment]] = []
    end = 0.0
    for note in sorted(notes, key=lambda n: n.start):
        if not runs or note.start - end >= gap:
            runs.append([])
        runs[-1].append(note)
        end = max(end, note.end) if len(runs[-1]) > 1 else note.end
    for run in runs:
        time_of = {1: 0.0, 2: 0.0}
        for note in run:
            time_of[note.part] += note.end - note.start
        part = 2 if time_of[2] > time_of[1] else 1
        for note in run:
            note.part = part


def nearer_voice(notes: list[MidiSegment], embeddings: np.ndarray) -> None:
    """Each note to the voice it sounds more like; the two voices are the mean embedding
    of the notes of each part. Notes without an embedding (NaN) keep their part."""
    unit = embeddings / (np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-12)
    have = ~np.isnan(unit).any(axis=1)
    centres = []
    for part in (1, 2):
        mine = have & np.array([n.part == part for n in notes])
        if not mine.any():
            return
        centres.append(unit[mine].mean(axis=0))
    for i in np.where(have)[0]:
        notes[i].part = 1 if unit[i] @ centres[0] >= unit[i] @ centres[1] else 2


class Voices:
    """The model work of ``try``, cached per song in WORKDIR/duet/<id>/."""

    def __init__(self, token: str | None, device: str):
        self.token, self.device = token, device
        self._pipeline: Any = None
        self._defaults: dict = {}

    def pipeline(self):
        if self._pipeline is None:
            from whisperx.diarize import DiarizationPipeline
            self._pipeline = DiarizationPipeline(model_name=duet.PYANNOTE_MODEL, token=self.token,
                                                 device=self.device)
            self._defaults = self._pipeline.model.parameters(instantiated=True)
        return self._pipeline

    def vocals(self, song: dict, folder: Path) -> str:
        from modules.Audio.separation import separate_vocal_from_audio
        stems = separate_vocal_from_audio(str(folder), song.get("audio") or song["media"], True, False,
                                          self.device, force_cpu=self.device == "cpu")
        return str(Path(stems) / "vocals.wav")

    def turns(self, variant: Variant, vocals: str, folder: Path) -> list[duet.SpeakerTurn]:
        path = folder / f"turns_{variant.diarization}.json"
        if path.exists():
            return [duet.SpeakerTurn(**t) for t in json.loads(path.read_text(encoding="utf-8"))]
        pipeline = self.pipeline()
        params = {k: dict(v) for k, v in self._defaults.items()}
        if variant.threshold is not None:
            params["clustering"]["threshold"] = variant.threshold
        if variant.min_off is not None:
            params["segmentation"]["min_duration_off"] = variant.min_off
        pipeline.model.instantiate(params)
        table, embeddings = pipeline(vocals, min_speakers=variant.speakers[0], max_speakers=variant.speakers[1],
                                     return_embeddings=True)
        turns = duet.fold_speakers([duet.SpeakerTurn(float(r.start), float(r.end), str(r.speaker))
                                    for r in table.itertuples()], embeddings)
        path.write_text(json.dumps([t.__dict__ for t in turns]), encoding="utf-8")
        return turns

    def embeddings(self, notes: list[MidiSegment], vocals: str) -> np.ndarray:
        """The speaker embedding of each note (of at least a second of audio around it)."""
        import torch
        from whisperx.audio import SAMPLE_RATE, load_audio

        audio = load_audio(vocals)
        model = self.pipeline().model._embedding  # pyannote has no public way to the model of a loaded pipeline
        rows: list[np.ndarray | None] = []
        for note in notes:
            half = max(note.end - note.start, 1.0) / 2
            mid = (note.start + note.end) / 2
            window = audio[max(int((mid - half) * SAMPLE_RATE), 0):int((mid + half) * SAMPLE_RATE)]
            if len(window) < model.min_num_samples:
                rows.append(None)
                continue
            rows.append(np.asarray(model(torch.from_numpy(window.copy())[None, None, :]))[0])
        width = next((len(r) for r in rows if r is not None), 1)
        return np.array([np.full(width, np.nan) if r is None else r for r in rows])


@dataclass
class Song:
    id: str
    ref: list[PartNote]
    notes: list[MidiSegment] = field(default_factory=list)


def label_notes(variant: Variant, song: Song, voices: Voices, vocals: str, folder: Path) -> list[PartNote]:
    """The parts of ``song``'s notes as ``variant`` tells them."""
    notes = [MidiSegment(n.note, n.start, n.end, n.word) for n in song.notes]
    if variant.clustering is not None:
        if variant.embeddings:
            rows = np.nan_to_num(voices.embeddings(notes, vocals))
        else:
            rows = duet.note_timbres(notes, vocals)
        labels = duet.two_groups(rows, variant.clustering)
        turns = [] if labels is None else [duet.SpeakerTurn(n.start, n.end, str(int(k)))
                                           for n, k in zip(notes, labels)]
    else:
        turns = voices.turns(variant, vocals, folder)
        turns = [t for t in turns if t.end - t.start >= variant.min_turn]
    result = duet.assign_parts(notes, turns)
    if result.parts == 2:
        if variant.by_voice:
            nearer_voice(notes, voices.embeddings(notes, vocals))
        if variant.run_gap is not None:
            vote_runs(notes, variant.run_gap)
    return [PartNote(n.start, n.end, n.part) for n in notes]


def load_song(entry: dict, workdir: Path, notes_label: str | None) -> Song | None:
    """The song of ``entry`` with the notes to label; None when the run has no chart of it."""
    txt = entry["txt"] if notes_label is None else run_chart(workdir, notes_label, entry["id"])
    if txt is None:
        return None
    parsed = parse_ultrastar(txt).notes
    if notes_label is None:
        # Both parts in one track, by time: a note both sing is one note
        unique = {(n.start_ms, n.end_ms): n for n in parsed}
        parsed = [unique[k] for k in sorted(unique)]
    notes = [MidiSegment("C4", n.start_ms / 1000, n.end_ms / 1000, n.word) for n in parsed]
    return Song(entry["id"], chart_notes(entry["txt"]), notes)


def cmd_try(args) -> int:
    workdir = Path(args.workdir)
    entries = [e for e in _load_songs(workdir) if not args.only or e["id"] in args.only]
    variants = [v for v in VARIANTS if not args.variants or v.name in args.variants]
    token = duet.hf_token(None)
    if token is None:
        raise SystemExit("no Hugging Face token (HF_TOKEN or hf auth login): pyannote cannot be loaded")
    notes_label = _check_label(args.notes) if args.notes else None
    voices = Voices(token, args.device)
    results: dict[str, dict[str, Score]] = {v.name: {} for v in variants}
    for entry in entries:
        song = load_song(entry, workdir, notes_label)
        if song is None:
            print(f"  {entry['id']}: no chart of {notes_label}", file=sys.stderr)
            continue
        folder = workdir / "duet" / song.id
        folder.mkdir(parents=True, exist_ok=True)
        vocals = voices.vocals(entry, folder)
        for variant in variants:
            gen = label_notes(variant, song, voices, vocals, folder)
            # The reference's own notes need no shift
            results[variant.name][song.id] = score_notes(song.ref, gen, 0.0 if notes_label is None else None)
        print(f"  {song.id} done", file=sys.stderr, flush=True)
    report = format_report(results)
    print(report)
    (workdir / "duet" / "report.md").write_text(report + "\n", encoding="utf-8")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("score", help="the right part's share of the duet charts of a run")
    s.add_argument("workdir")
    s.add_argument("--label", default="baseline")
    s.set_defaults(func=cmd_score)
    t = sub.add_parser("try", help="try variants of the singer assignment on the same songs")
    t.add_argument("workdir")
    t.add_argument("--notes", metavar="LABEL",
                   help="label the notes of the charts of this run (default: the reference's notes)")
    t.add_argument("--variants", nargs="*", choices=[v.name for v in VARIANTS], help="default: all")
    t.add_argument("--only", nargs="*", help="limit to these song IDs")
    t.add_argument("--device", default="cuda", choices=("cuda", "cpu"))
    t.set_defaults(func=cmd_try)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
