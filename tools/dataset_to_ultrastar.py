"""Turn the note annotations of a research dataset into UltraStar charts for the benchmarks.

The chart benchmark (``tools/chart_benchmark.py``) compares UltraSinger's charts
with hand-made charts. A research dataset with sung-note annotations gives such
charts without anybody charting a song: this tool writes one UltraStar song
folder per song into the ``research`` source of the song library
(``docs/benchmark-library.md``)::

    uv run python tools/dataset_to_ultrastar.py vocadito ~/datasets/vocadito <library> --limit 12
    uv run python tools/dataset_to_ultrastar.py csd ~/datasets/CSD <library> --language english

Datasets (the audio comes in the download of both; nothing is downloaded here):

``vocadito``
    40 short solo excerpts, CC BY 4.0 (https://zenodo.org/records/5578807).
    Notes by two annotators (``--annotator``), lyrics only per phrase.
``csd``
    Children's Song Dataset, English and Korean, CC BY-NC-SA 4.0
    (https://zenodo.org/records/4785016). Notes with MIDI pitch.

Neither dataset has words that belong to single notes, and the benchmark
measures notes and timing, so every note gets the syllable ``~``. A song with
fewer pitched notes than ``--min-notes`` (the benchmark skips charts below its
own minimum, ``MIN_PITCHED_NOTES``) is joined with the excerpts that follow it
of the same language (not only the next ones of the dataset) into one song, a second of silence between
them. A joined song is a stitching of excerpts: it says so in its folder name.

The library folder is outside the repository: the tool refuses a location in it.
It prints the ``licences.csv`` row of every song it wrote; it does not write
that file, which names songs and stays in the library.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import re
import shutil
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

BPM = 600.0  # an UltraStar beat of 25 ms (15 / BPM seconds): fine enough not to move notes
UNSUNG_PITCH_BASE = 60  # MIDI note of UltraStar pitch 0 (C4)
PHRASE_GAP_S = 0.8  # a pause between notes from which a new phrase line begins
JOIN_GAP_S = 1.0  # silence between joined excerpts
MIN_NOTES = 100  # as MIN_PITCHED_NOTES of tools/chart_benchmark.py

LICENCES = {
    "vocadito": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/",
                 "https://zenodo.org/records/5578807", "vocadito (Bittner et al.), notes of annotator {annotator}"),
    "csd": ("CC BY-NC-SA 4.0", "https://creativecommons.org/licenses/by-nc-sa/4.0/",
            "https://zenodo.org/records/4785016", "Children's Song Dataset (Choi et al.), notes of the dataset"),
}
LICENCE_FIELDS = ("folder", "source", "licence", "licence_url", "audio_url", "chart_origin")


@dataclass(frozen=True)
class Track:
    """One recording of a dataset with its sung notes (start s, end s, MIDI pitch)."""
    key: str  # sort key within the dataset, e.g. "003"
    group: str  # tracks of one group may be joined (language)
    language: str
    audio: Path
    notes: tuple[tuple[float, float, int], ...]


@dataclass(frozen=True)
class Song:
    """A song to write: one track, or several joined."""
    title: str
    language: str
    tracks: tuple[Track, ...]

    @property
    def n_notes(self) -> int:
        return sum(len(t.notes) for t in self.tracks)


# ---------------------------------------------------------------------------
# Readers
# ---------------------------------------------------------------------------

def hz_to_midi(hz: float) -> int:
    return int(round(69 + 12 * math.log2(hz / 440.0)))


def _numeric_key(name: str) -> str:
    return f"{int(name):05d}"


def read_vocadito(root: Path, annotator: int = 1) -> list[Track]:
    """The excerpts of an extracted vocadito download (``Audio/``, ``Annotations/``)."""
    meta_path = root / "vocadito_metadata.csv"
    if not meta_path.is_file() or not (root / "Annotations" / "Notes").is_dir():
        raise SystemExit(f"{root} is not an extracted vocadito download (no vocadito_metadata.csv, Annotations/Notes)")
    with open(meta_path, newline="", encoding="utf-8") as f:
        meta = {row["track_id"]: row for row in csv.DictReader(f)}
    tracks = []
    for track_id, row in meta.items():
        audio = root / "Audio" / f"vocadito_{track_id}.wav"
        notes_path = root / "Annotations" / "Notes" / f"vocadito_{track_id}_notesA{annotator}.csv"
        if not audio.is_file() or not notes_path.is_file():
            raise SystemExit(f"vocadito track {track_id}: {audio.name} or {notes_path.name} is missing")
        notes = []
        with open(notes_path, newline="", encoding="utf-8") as f:
            for start, hz, duration in csv.reader(f):
                notes.append((float(start), float(start) + float(duration), hz_to_midi(float(hz))))
        tracks.append(Track(_numeric_key(track_id), row["language"], row["language"], audio, tuple(sorted(notes))))
    return sorted(tracks, key=lambda t: t.key)


def read_csd(root: Path, language: str | None = None) -> list[Track]:
    """The songs of an extracted Children's Song Dataset (``english/``, ``korean/``)."""
    if (root / "CSD").is_dir():
        root = root / "CSD"
    languages = sorted(p.name for p in root.iterdir() if (p / "csv").is_dir()) if root.is_dir() else []
    if not languages:
        raise SystemExit(f"{root} is not an extracted CSD download (no <language>/csv folders)")
    if language is not None:
        if language not in languages:
            raise SystemExit(f"CSD has no language {language!r} (found: {', '.join(languages)})")
        languages = [language]
    tracks = []
    for lang in languages:
        for csv_path in sorted((root / lang / "csv").glob("*.csv")):
            audio = root / lang / "wav" / f"{csv_path.stem}.wav"
            if not audio.is_file():
                raise SystemExit(f"CSD song {csv_path.stem}: {audio} is missing")
            with open(csv_path, newline="", encoding="utf-8") as f:
                notes = [(float(r["start"]), float(r["end"]), int(float(r["pitch"]))) for r in csv.DictReader(f)]
            tracks.append(Track(csv_path.stem, lang, lang, audio, tuple(sorted(notes))))
    return tracks


# ---------------------------------------------------------------------------
# Songs
# ---------------------------------------------------------------------------

def make_songs(tracks: list[Track], min_notes: int = MIN_NOTES) -> list[Song]:
    """Songs from tracks: a track with too few notes is joined with the ones after it of its group."""
    songs: list[Song] = []
    pending: list[Track] = []
    tracks = sorted((t for t in tracks if t.notes), key=lambda t: t.group)  # stable: ids stay in order in a group

    def flush() -> None:
        if not pending:
            return
        if sum(len(t.notes) for t in pending) < min_notes and songs and songs[-1].tracks[0].group == pending[0].group:
            pending[:0] = songs.pop().tracks  # the rest joins the song before it
        keys = [t.key for t in pending]
        title = keys[0] if len(keys) == 1 else f"{keys[0]}-{keys[-1]} joined"
        songs.append(Song(f"{pending[0].language} {title}", pending[0].language, tuple(pending)))
        pending.clear()

    for track in tracks:
        if pending and track.group != pending[0].group:
            flush()
        pending.append(track)
        if sum(len(t.notes) for t in pending) >= min_notes:
            flush()
    flush()
    for song in songs:
        if song.n_notes < min_notes:
            print(f"left out: {song.title} has {song.n_notes} notes (under {min_notes})", file=sys.stderr)
    return [s for s in songs if s.n_notes >= min_notes]


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def _wav_params(path: Path):
    with wave.open(str(path), "rb") as w:
        return w.getnchannels(), w.getsampwidth(), w.getframerate()


def join_wavs(paths: list[Path], target: Path, gap_s: float = JOIN_GAP_S) -> None:
    """Write the WAV files one after the other, ``gap_s`` of silence between them."""
    params = {_wav_params(p) for p in paths}
    if len(params) != 1:
        raise SystemExit(f"cannot join WAV files of different formats: {sorted(params)}")
    channels, width, rate = params.pop()
    silence = b"\x00" * (int(round(gap_s * rate)) * channels * width)
    with wave.open(str(target), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(width)
        out.setframerate(rate)
        for i, path in enumerate(paths):
            if i:
                out.writeframes(silence)
            with wave.open(str(path), "rb") as w:
                out.writeframes(w.readframes(w.getnframes()))


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def chart_lines(song: Song, title: str, audio_name: str) -> list[str]:
    """The UltraStar TXT of a song: every note with the syllable ``~``, a phrase line after each long pause."""
    notes: list[tuple[float, float, int]] = []
    offset = 0.0
    for track in song.tracks:
        notes += [(s + offset, e + offset, m) for s, e, m in track.notes]
        offset += _wav_duration(track.audio) + JOIN_GAP_S
    gap_ms = int(round(notes[0][0] * 1000))
    origin = notes[0][0]
    lines = ["#VERSION:1.0.0", f"#ARTIST:{title.split(' - ')[0]}", f"#TITLE:{title.split(' - ', 1)[1]}",
             f"#LANGUAGE:{song.language}", f"#MP3:{audio_name}", f"#BPM:{BPM:g}", f"#GAP:{gap_ms}"]
    previous_end = 0
    latest_end_s = None
    for start_s, end_s, midi in notes:
        start = max(int(round((start_s - origin) * BPM / 15)), previous_end)
        end = max(int(round((end_s - origin) * BPM / 15)), start + 1)  # a note that starts in the one before starts where it ends, and ends on time
        length = end - start
        if latest_end_s is not None and start_s - latest_end_s >= PHRASE_GAP_S:
            lines.append(f"- {previous_end}")
        lines.append(f": {start} {length} {midi - UNSUNG_PITCH_BASE} ~")
        previous_end, latest_end_s = start + length, max(end_s, latest_end_s or 0.0)
    lines.append("E")
    return lines


def _safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", name).strip()


def link_or_copy(source: Path, target: Path) -> None:
    """Hard link (a song of the library lives once); a copy when the folders are on different file systems."""
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def require_outside_repo(path: Path) -> Path:
    """Refuse locations inside the repository (library data must stay private)."""
    try:
        path.resolve().relative_to(REPO.resolve())
    except ValueError:
        return path
    raise SystemExit("the library must be outside the repository (it holds songs)")


def write_song(song: Song, artist: str, research_dir: Path, *, force: bool = False) -> str | None:
    """Write the song folder; its name, or None when it exists and ``force`` is off."""
    folder_name = _safe(f"{artist} - {song.title}")
    folder = research_dir / folder_name
    if folder.exists():
        if not force:
            return None
        shutil.rmtree(folder)
    partial = research_dir / f".{folder_name}.partial"  # a song that fails halfway leaves no folder to be skipped
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir()
    try:
        audio_name = f"{folder_name}.wav"
        if len(song.tracks) == 1:
            link_or_copy(song.tracks[0].audio, partial / audio_name)
        else:
            join_wavs([t.audio for t in song.tracks], partial / audio_name)
        (partial / f"{folder_name}.txt").write_text(
            "\n".join(chart_lines(song, f"{artist} - {song.title}", audio_name)) + "\n", encoding="utf-8")
        partial.rename(folder)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return folder_name


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dataset", choices=sorted(LICENCES), help="the dataset to convert")
    parser.add_argument("source", type=Path, help="the extracted download of the dataset")
    parser.add_argument("library", type=Path, help="the song library (outside the repository); songs go to songs/research/")
    parser.add_argument("--annotator", type=int, choices=(1, 2), default=1, help="vocadito: whose notes (default 1)")
    parser.add_argument("--language", help="csd: only this language (english, korean)")
    parser.add_argument("--limit", type=int, help="write only the first N songs")
    parser.add_argument("--min-notes", type=int, default=MIN_NOTES,
                        help=f"join excerpts until a song has this many notes (default {MIN_NOTES})")
    parser.add_argument("--force", action="store_true", help="replace song folders that exist")
    args = parser.parse_args(argv)

    require_outside_repo(args.library)
    if not args.library.is_dir():
        raise SystemExit(f"the library {args.library} does not exist (create it first)")
    if args.dataset == "vocadito":
        tracks = read_vocadito(args.source, args.annotator)
    else:
        tracks = read_csd(args.source, args.language)
    songs = make_songs(tracks, args.min_notes)
    if args.limit is not None:
        songs = songs[:args.limit]
    research_dir = args.library / "songs" / "research"
    research_dir.mkdir(parents=True, exist_ok=True)

    licence, licence_url, audio_url, origin = LICENCES[args.dataset]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(LICENCE_FIELDS)
    written = skipped = 0
    for song in songs:
        folder = write_song(song, args.dataset, research_dir, force=args.force)
        if folder is None:
            skipped += 1
            continue
        written += 1
        writer.writerow([folder, "research", licence, licence_url, audio_url, origin.format(annotator=args.annotator)])
    print(f"{written} songs written, {skipped} already there (use --force), "
          f"{len(tracks)} tracks read; add the rows above to licences.csv", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
