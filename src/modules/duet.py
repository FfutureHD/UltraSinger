"""Duet charts: which singer sings each note.

A chart has two parts at most (UltraStar's ``P1`` and ``P2``). The singers are
told apart by speaker diarization (pyannote, whose model needs a Hugging Face
token), or without a token by a clustering of the notes' timbre. A song with
more voices than two (a trio, a band with a lead singer and a choir) is folded
into two parts: the two voices that sing most keep a part each, every other
voice joins the one it sounds like. A song where no second singer sings enough
stays a chart of one part.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass

import numpy as np

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted, gold_highlighted
from modules.Midi.MidiSegment import MidiSegment

# The share of the sung time each part needs: with less, the second "singer" is
# an echo of the diarization, not a singer, and the chart keeps one part
MIN_PART_SHARE = 0.1
# Most voices the diarization looks for; the ones beyond two join a part
MAX_SPEAKERS = 4
# The cache folder of the pyannote turns; a change of the two above is a new one
PYANNOTE_METHOD = f"pyannote-{MAX_SPEAKERS}"
# A note without a turn of a speaker takes the nearest turn when it is this close (s)
NEAREST_TURN_S = 1.0
# A note this short between two notes of the other part is taken for a wrong cut (s)
FLIP_MAX_S = 0.4
# How far apart the two groups of the clustering have to be (the distance of their
# centres, in the spread within the groups) to be two voices and not one voice
# split in two. Left cautious: on 9 duets of the library the clustering found one
# duet, at chance level, so without a token most songs stay one part.
MIN_SEPARATION = 2.0
# Notes shorter than this carry too little sound for a timbre (s)
MIN_NOTE_FOR_TIMBRE_S = 0.1
SAMPLE_RATE = 16000
PYANNOTE_MODEL = "pyannote/speaker-diarization-community-1"


@dataclass
class SpeakerTurn:
    """A stretch of the audio in which ``speaker`` sings."""
    start: float
    end: float
    speaker: str


@dataclass
class DuetResult:
    method: str             # "pyannote" or "clustering"
    parts: int              # 2: the notes are told to two singers; 1: they stay one part
    shares: dict            # part -> share of the sung time
    note: str = ""          # why the song stays one part, or why the fallback was used


def hf_token(given: str | None) -> str | None:
    """The token to download the model with: the one given, else the one of the
    environment (HF_TOKEN) or of a login of ``hf auth login``; None when there is none."""
    if given:
        return given
    try:
        from huggingface_hub import get_token
        return get_token()
    except ImportError:
        return None


# --- the turns of the singers

def _cache_path(cache_folder: str, audio_path: str, method: str) -> str:
    st = os.stat(audio_path)
    key = hashlib.sha256(f"{os.path.abspath(audio_path)}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
    return os.path.join(cache_folder, "duet", method, f"{key}.json")


def fold_speakers(turns: list[SpeakerTurn], embeddings: dict | None) -> list[SpeakerTurn]:
    """The turns of at most two speakers: the two with the most singing keep theirs,
    every other speaker joins the one whose voice (its embedding) is nearer; without
    embeddings the one it sings next to most often."""
    time_of: dict[str, float] = {}
    for t in turns:
        time_of[t.speaker] = time_of.get(t.speaker, 0.0) + (t.end - t.start)
    if len(time_of) <= 2:
        return turns
    first, second = sorted(time_of, key=lambda s: -time_of[s])[:2]
    target = {first: first, second: second}
    for speaker in time_of:
        if speaker in target:
            continue
        vec = None if not embeddings else embeddings.get(speaker)
        if embeddings and vec is not None and first in embeddings and second in embeddings:
            def distance(other: str) -> float:
                a, b = np.asarray(vec, dtype=float), np.asarray(embeddings[other], dtype=float)
                return 1.0 - float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))
            target[speaker] = min((first, second), key=distance)
        else:
            target[speaker] = first if time_of[first] >= time_of[second] else second
    return [SpeakerTurn(t.start, t.end, target[t.speaker]) for t in turns]


def cached_pyannote_turns(audio_path: str, cache_folder: str) -> list[SpeakerTurn] | None:
    """The turns kept by an earlier run on ``audio_path``; None when there are none (or they cannot be read)."""
    try:
        with open(_cache_path(cache_folder, audio_path, PYANNOTE_METHOD), encoding="utf-8") as f:
            return [SpeakerTurn(**t) for t in json.load(f)]
    except (OSError, ValueError, TypeError):
        return None


def diarize_with_pyannote(audio_path: str, cache_folder: str, token: str | None, device: str = "cpu") -> list[SpeakerTurn]:
    """The turns of the singers of ``audio_path`` by pyannote, at most two speakers
    (see ``fold_speakers``). Cached next to the song. Raises when the model cannot
    be loaded (no access to the gated model, no network) or the diarization fails."""
    cached = cached_pyannote_turns(audio_path, cache_folder)
    if cached is not None:
        return cached
    path = _cache_path(cache_folder, audio_path, PYANNOTE_METHOD)
    from whisperx.diarize import DiarizationPipeline
    from modules.DeviceDetection.device_detection import release_gpu_memory

    release_gpu_memory()
    pipeline = None
    try:
        pipeline = DiarizationPipeline(model_name=PYANNOTE_MODEL, token=token, device=device)
        table, embeddings = pipeline(audio_path, min_speakers=1, max_speakers=MAX_SPEAKERS, return_embeddings=True)
    finally:
        # (also after a failure: its traceback would keep the model in GPU memory)
        del pipeline
        release_gpu_memory()
    turns = fold_speakers([SpeakerTurn(float(r.start), float(r.end), str(r.speaker)) for r in table.itertuples()],
                          embeddings)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump([t.__dict__ for t in turns], f)
    return turns


def two_groups(features: np.ndarray, min_separation: float = MIN_SEPARATION) -> np.ndarray | None:
    """The group (0 or 1) of each row of ``features``, by 2-means; None when the groups
    are no two voices: their centres are not ``min_separation`` apart in the spread
    within the groups, or a group has a single row."""
    n = len(features)
    if n < 4:
        return None
    x = (features - features.mean(axis=0)) / (features.std(axis=0) + 1e-9)
    # The directions that vary most carry the voice; the rest is noise of single notes
    _, _, vt = np.linalg.svd(x, full_matrices=False)
    x = x @ vt[:3].T
    # Start from the two rows that are farthest from each other (deterministic)
    d = ((x[:, None, :] - x[None, :, :]) ** 2).sum(-1)
    i, j = np.unravel_index(np.argmax(d), d.shape)
    centres = np.stack([x[i], x[j]])
    labels = np.zeros(n, dtype=int)
    for _ in range(50):
        labels = ((x[:, None, :] - centres[None]) ** 2).sum(-1).argmin(axis=1)
        if labels.min() == labels.max():
            return None
        new = np.stack([x[labels == k].mean(axis=0) for k in (0, 1)])
        if np.allclose(new, centres):
            break
        centres = new
    if min((labels == 0).sum(), (labels == 1).sum()) < 2:
        return None
    within = np.sqrt(np.mean(((x - centres[labels]) ** 2).sum(-1)))
    between = float(np.linalg.norm(centres[0] - centres[1]))
    return labels if between >= min_separation * within else None


def note_timbres(midi_segments: list[MidiSegment], audio_path: str) -> np.ndarray:
    """One row of timbre features (the mean of the MFCCs 1 to 19 and the spectral
    centroid) per note; a note too short for it takes the row of the nearest note
    that has one (zeros when none has)."""
    import librosa

    audio, sr = librosa.load(audio_path, sr=SAMPLE_RATE, mono=True)
    mfcc = librosa.feature.mfcc(y=audio, sr=sr, n_mfcc=20)[1:]
    centroid = librosa.feature.spectral_centroid(y=audio, sr=sr)
    frames = np.vstack([mfcc, centroid])
    frame_s = 512 / sr  # librosa's default hop
    rows = np.full((len(midi_segments), frames.shape[0]), np.nan)
    for i, ms in enumerate(midi_segments):
        if ms.end - ms.start < MIN_NOTE_FOR_TIMBRE_S:
            continue
        lo, hi = int(ms.start / frame_s), max(int(ms.end / frame_s), int(ms.start / frame_s) + 1)
        window = frames[:, lo:hi]
        if window.size:
            rows[i] = window.mean(axis=1)
    have = np.where(~np.isnan(rows[:, 0]))[0]
    for i in np.where(np.isnan(rows[:, 0]))[0]:
        rows[i] = rows[have[np.abs(have - i).argmin()]] if len(have) else 0.0
    return rows


def cluster_turns(midi_segments: list[MidiSegment], audio_path: str) -> list[SpeakerTurn]:
    """Turns by the timbre of each note, without a model: one turn per note, its group
    the speaker; none when the notes are one voice."""
    sung = [ms for ms in midi_segments if not ms.no_lyrics] or midi_segments
    labels = two_groups(note_timbres(sung, audio_path))
    if labels is None:
        return []
    return [SpeakerTurn(ms.start, ms.end, str(int(k))) for ms, k in zip(sung, labels)]


# --- the parts of the notes

def _speaker_of(ms: MidiSegment, turns: list[SpeakerTurn]) -> str | None:
    """The speaker with the most time inside the note; else the nearest turn when it is close."""
    overlap: dict[str, float] = {}
    for t in turns:
        o = min(ms.end, t.end) - max(ms.start, t.start)
        if o > 0:
            overlap[t.speaker] = overlap.get(t.speaker, 0.0) + o
    if overlap:
        return max(overlap, key=lambda speaker: overlap[speaker])
    mid = (ms.start + ms.end) / 2
    nearest = min(turns, key=lambda t: 0.0 if t.start <= mid <= t.end else min(abs(mid - t.start), abs(mid - t.end)), default=None)
    if nearest is not None and min(abs(mid - nearest.start), abs(mid - nearest.end)) <= NEAREST_TURN_S:
        return nearest.speaker
    return None


def assign_parts(midi_segments: list[MidiSegment], turns: list[SpeakerTurn],
                 min_share: float = MIN_PART_SHARE) -> DuetResult:
    """Sets ``part`` of the notes from the turns of the speakers: the speaker who sings
    most is part 1 (as in the charts of the library, whose first part is the main
    voice), the one of the first note when both sing as much. The notes stay one part (all 1) when the turns have
    fewer than two speakers, or one of the two sings less than ``min_share`` of the
    sung time."""
    notes = [ms for ms in midi_segments if not ms.no_lyrics] or list(midi_segments)
    for ms in midi_segments:
        ms.part = 1
    speakers = [_speaker_of(ms, turns) for ms in notes] if turns else []
    found = sorted({s for s in speakers if s})
    if len(found) < 2:
        return DuetResult("", 1, {1: 1.0}, "only one singer was found")
    order = sorted(range(len(notes)), key=lambda i: notes[i].start)
    time_of = {s: 0.0 for s in found}
    for note, s in zip(notes, speakers):
        if s is not None:
            time_of[s] += note.end - note.start
    first = next(s for s in (speakers[i] for i in order) if s is not None)
    main = max(time_of.values())
    if time_of[first] < main:
        first = max(found, key=lambda s: (time_of[s], s == first))
    parts: list[int | None] = [None if s is None else (1 if s == first else 2) for s in speakers]
    # A note with no speaker takes the part of the note before it; a short note
    # between two notes of the other part is a wrong cut of the turns
    previous = 1
    filled: list[int] = [1] * len(notes)
    for i in order:
        previous = parts[i] or previous
        filled[i] = previous
    for a, b, c in zip(order, order[1:], order[2:]):
        if filled[a] == filled[c] != filled[b] and notes[b].end - notes[b].start < FLIP_MAX_S:
            filled[b] = filled[a]
    sung = {p: sum(n.end - n.start for n, q in zip(notes, filled) if q == p) for p in (1, 2)}
    total = sum(sung.values()) or 1.0
    shares = {p: sung[p] / total for p in sung}
    if min(shares.values()) < min_share:
        return DuetResult("", 1, {1: 1.0}, f"the second singer sings only {min(shares.values()):.0%} of the time")
    for n, p in zip(notes, filled):
        n.part = p
    # A note without lyrics (a "~" placeholder) belongs to the singer of the sung note before it
    sung_notes = sorted(zip((n.start for n in notes), filled))
    for ms in midi_segments:
        if ms.no_lyrics and sung_notes:
            before = [p for start, p in sung_notes if start <= ms.start]
            ms.part = (before or [sung_notes[0][1]])[-1]
    return DuetResult("", 2, shares)


def find_duet_parts(midi_segments: list[MidiSegment], audio_path: str, cache_folder: str,
                    token: str | None = None, device: str = "cpu") -> DuetResult:
    """Tells the notes to two singers (``part`` of each note), by pyannote when there is
    a Hugging Face token and its model can be loaded, else by the notes' timbre."""
    token = hf_token(token)
    turns, method, note = cached_pyannote_turns(audio_path, cache_folder), "clustering", ""
    if turns is not None:
        method = "pyannote"
    elif token:
        try:
            turns, method = diarize_with_pyannote(audio_path, cache_folder, token, device), "pyannote"
        except Exception as e:  # a gated model, no network, a model that fails: the fallback is meant for all of them
            note = f"pyannote failed ({type(e).__name__}: {str(e)[:120]}), the timbre of the notes is used"
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} {note}")
    else:
        note = "no Hugging Face token (--hf_token or HF_TOKEN), the timbre of the notes is used"
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} {note}")
    if turns is None:
        turns = cluster_turns(midi_segments, audio_path)
    result = assign_parts(midi_segments, turns)
    result.method = method
    result.note = result.note or note
    if result.parts == 2:
        print(f"{ULTRASINGER_HEAD} Duet ({method}): " + ", ".join(
            f"part {p} {blue_highlighted(f'{s:.0%}')}" for p, s in result.shares.items()))
    else:
        print(f"{ULTRASINGER_HEAD} No duet: {result.note}")
    return result
