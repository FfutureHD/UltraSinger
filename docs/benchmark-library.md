# Song Library for Benchmarks

The [chart benchmark](chart-benchmark.md) and the chart gate of every
chart-changing pull request compare UltraSinger's charts with **hand-made
charts**. That needs songs whose chart fits their audio exactly. This page says
where such songs come from, how they are laid out on disk, how a song is added
and how the two sets are made up.

> **The songs stay outside the repository.** Audio, charts, the list of songs
> and the licence list are never committed. This page names no song and no
> path of anybody's library; `<library>` stands for the folder you chose.

---

## Sources

Every song comes from one of three sources, and each set draws on all three.

| Source | What it is | What is written down |
|---|---|---|
| `own` | Audio you own, with the chart for the **same recording** from a community chart database | that you own the audio; where the chart came from |
| `open` | Creative Commons or public-domain recordings, with a chart found or made for them | the licence, its version and the link to the recording |
| `research` | Sung-note and lyrics annotations of a research dataset, turned into charts by `tools/dataset_to_ultrastar.py` (step S4) | the dataset, its licence and how its audio was obtained |

Where the songs of each source come from:

* `open` — the `Creative Commons/` folder of the UltraStar project's
  [songs repository](https://github.com/UltraStar-Deluxe/songs): finished
  UltraStar songs, each with a `license.txt`. Only songs with one solo chart
  are taken: the `instrumental.txt` of a song is left out, and so are duets.
  Several of these songs are non-commercial or share-alike: the sets are for
  private benchmarks and are not redistributed.
* `research` — [vocadito](https://zenodo.org/records/5578807) (CC BY 4.0, 40
  short solo excerpts in 7 languages, with notes and lyrics; credit: Bittner
  et al., "vocadito"). Its audio comes in the same download. It has no
  accompaniment, so it tests the notes, not the vocal separation.
* `own` — the community chart database of your choice, for audio you own.

A chart only counts when its `#GAP` and `#BPM` fit the audio you have: a chart
made for another release of the song (a radio edit, a live version, another
mastering) is a different song. The check is the reference fit that
`chart_benchmark.py evaluate` reports (`ref_fit_pct`); songs below
`--min-ref-fit` are left out of its summary, so they are of no use here.

## Layout on disk

The library lies next to the worktrees, outside the repository:

```
<library>/
  downloads/                     # archives and clones as downloaded, kept for their licences
  songs/
    duets/<Artist - Title>/      # two-voice charts, hard-linked audio; for the duet steps, not for the sets
    own/<Artist - Title>/        # UltraStar song folder: .txt, audio, optional video
    open/<Artist - Title>/
    research/<Artist - Title>/
  licences.csv                   # one row per open and research song
  cpu-set/<Artist - Title>/      # hard-linked copies of song folders of songs/
  full-set/<Artist - Title>/
```

* A song folder is a plain UltraStar folder with **one** `.txt` (no duets: the
  benchmark skips them), and the audio or video file that the chart's `#MP3:`
  (or `#AUDIO:`, `#VIDEO:`) line names, under exactly that name. The files may
  be called anything (`Artist - Title.txt`, or `song.txt` and `audio.mp3` as in
  the songs repository). Covers, backgrounds and a second chart such as
  `instrumental.txt` are not needed; a second `.txt` makes the benchmark skip
  the song, so a licence file is called `license.md`, not `license.txt`, and a
  two-voice chart of the same song goes into `songs/duets/` (below).
* A song lives in `songs/` once. The sets hold hard links to its files
  (`cp -al "<library>/songs/own/<Artist - Title>" "<library>/cpu-set/"`), so a
  song in both sets takes the space of one. Not symbolic links: the library
  tools do not follow them into a folder, and `songs/` and the sets must lie on
  the same file system.
* `licences.csv` has the columns `folder`, `source`, `licence`, `licence_url`,
  `audio_url`, `chart_origin`. Songs of `own` need no row. This file names
  songs: it stays in `<library>`.

## Adding a song

1. Put the song folder into `songs/<source>/`, named `Artist - Title` after
   the chart's `#ARTIST` and `#TITLE`.
2. For `open` and `research` songs, add the row to `licences.csv` first. A song
   without a licence row is not added.
3. Check the chart and the audio:

   ```commandline
   # stage 1: parsable chart, notes present, audio decodes (a dry run: nothing is moved)
   uv run python tools/library_triage.py "<library>/songs" "<library>/_corrupt"

   # the chart needs no compatibility fix (a dry run: nothing is changed)
   uv run python tools/fix_ultrastar_compatibility.py "<library>/songs" --dry-run
   ```

   Leave `--apply` out of both: a song that fails is looked at and replaced by
   hand, not moved by a tool. Stage 2 of the triage is not required.
4. Hard-link it into the sets it belongs to (below). Note its traits (language,
   tempo, voice, synced lyrics) in your own notes next to the library, so the
   variety below can be counted.

A song is **accepted** when stage 1 keeps it, the compatibility check has
nothing to change, and (for `open` and `research`) its licence row is there.

## The two sets

| Set | Where it runs | Size | Made up of |
|---|---|---|---|
| **CPU set** | this machine, without a GPU | 10–15 songs | mostly `own`, a few `open`, and `research` once S4 is done |
| **Full set** | the GPU PC | about 100 songs | about 80 `own`, 20 `open`; the `research` songs join when S4 is done |

The mix is a start: if a source cannot deliver its share, the others make it up.
The numbers are not part of any result, so a change of mix is a change of this
page, not a new baseline by itself — but the baseline of the new mix must be
run again (`docs/benchmark-baseline.md`, step S3).

### Variety to cover

The sets are picked so that no trait is carried by one or two songs. The CPU set
covers each line at least once; the full set covers each line with at least
five songs.

* **Languages** — English, German, Spanish and at least one language outside
  the Latin script.
* **Tempo** — slow (below about 80 BPM sung), medium and fast (above about
  140 BPM sung).
* **Voices** — male, female, rap or spoken passages, and a harsh or heavily
  processed voice. Duets are not used.
* **Synced lyrics** — songs for which a synced-lyrics source exists and songs
  for which none does (the lyrics lookup of UltraSinger is then of no help).

### Picking the songs

Picking is done by hand from the traits above. Fix the choice with a seed and
write it in your own notes, so the same pick can be made again:
`chart_benchmark.py sample <library>/full-set <work> --count 100 --seed 1`
takes every qualifying song of the full set, and the CPU set is sampled the
same way with `--count 15`. `sample` keeps only songs with one `.txt`, at least
100 pitched notes and the audio or video the chart names.

## Training

Models are trained on hand-made charts (`tools/train_pitch_context.py`,
`tools/train_segmentation.py`), and a model that has trained on a song scores
too well on it. So the benchmark songs are **never training data**:

* The full set is picked first. Every other solo `own` song that fits its audio
  is the **training pool**, minus other editions of a benchmark song (a live
  version, a remaster, a remix): the pick compares artist and the start of the
  title.
* `open` and `research` songs are not trained on either; they are the part of
  the test data that can be shared.
* The tools take the benchmark's `songs.json` through `--exclude`. Songs added
  to the library later go into the training pool, not into the sets; a change
  of the sets is a new baseline.
* Duets are in neither (until the duet steps).

The pick: songs that fail the checks above are out; then, per language, a
seeded greedy choice that spreads genre, decade, singing speed (notes per
second of the chart) and rap over the chosen songs, with at most three songs
per artist (one in the CPU set). The seed and the choice are written next to
the library, with the pool, as `sets.md` and `training-pool.txt` (they name
songs).

## Done

Both sets are where they run (the CPU set here, the full set on the GPU PC),
every song is accepted, and the traits above are covered. What a run needs on
the PC is in [chart-benchmark.md](chart-benchmark.md) once step S2 is done.
