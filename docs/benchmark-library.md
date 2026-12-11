# Song Library for Benchmarks

The [chart benchmark](chart-benchmark.md) and the chart gate of every
chart-changing pull request compare UltraSinger's charts with **hand-made
charts**. That needs songs whose chart fits their audio exactly. This page says
where such songs come from, how they are laid out on disk, how a song is added
and how the sets are made up.

> **The songs stay outside the repository.** Audio, charts, the list of songs
> and the licence list are never committed. This page names no song and no
> path of anybody's library; `<library>` stands for the folder you chose.

---

## Sources

Every song comes from one of three sources; the sets draw on all three.

| Source | What it is | What is written down |
|---|---|---|
| `own` | Audio you own, with the chart for the **same recording** from a community chart database | that you own the audio; where the chart came from |
| `open` | Creative Commons or public-domain recordings, with a chart found or made for them | the licence, its version and the link to the recording |
| `research` | Sung-note and lyrics annotations of a research dataset, turned into charts by a converter | the dataset, its licence and how its audio was obtained |

Where the songs of each source come from:

* `open` — the `Creative Commons/` folder of the UltraStar project's
  [songs repository](https://github.com/UltraStar-Deluxe/songs): finished
  UltraStar songs, each with a `license.txt` (renamed to `license.md` when
  added, see Layout). Only songs with one solo chart
  are taken: the `instrumental.txt` of a song is left out, and so are duets.
  Several of these songs are non-commercial or share-alike: the sets are for
  private benchmarks and are not redistributed.
* `research` — [vocadito](https://zenodo.org/records/5578807) (CC BY 4.0, 40
  short solo excerpts in 7 languages, with notes and lyrics; credit: Bittner
  et al., "vocadito"). Its audio comes in the same download. It has no
  accompaniment, so it tests the notes, not the vocal separation.
  [CSD](https://zenodo.org/records/4785016) (the Children's Song Dataset,
  CC BY-NC-SA 4.0, 100 sung songs in English and Korean with MIDI notes; credit:
  Choi et al.) is the second dataset, with audio in the download too.
  `tools/dataset_to_ultrastar.py` turns an extracted download into song folders
  of `songs/research/` (see Research songs below).
* `own` — the community chart database of your choice, for audio you own.

A chart only counts when its `#GAP` and `#BPM` fit the audio you have: a chart
made for another release of the song (a radio edit, a live version, another
mastering) is a different song. The check is the reference fit that
`chart_benchmark.py evaluate` reports (`ref_fit_pct`); songs below
`--min-ref-fit` are left out of its summary, so they are of no use here.

## Layout on disk

The library lies in a folder of your choice, outside the repository:

```
<library>/
  downloads/                     # archives and clones as downloaded, kept for their licences
  songs/
    duets/<Artist - Title>/      # two-voice charts, hard-linked audio; for two-voice work, not for the sets
    own/<Artist - Title>/        # UltraStar song folder: .txt, audio, optional video
    open/<Artist - Title>/
    research/<Artist - Title>/
  licences.csv                   # one row per open and research song
  cpu-set/<Artist - Title>/      # hard-linked copies of song folders of songs/
  full-set/<Artist - Title>/
  research-set/<Artist - Title>/
  training-pool/<Artist - Title>/  # the same, for the songs that are trained on (see Training)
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

## Research songs

```commandline
uv run python tools/dataset_to_ultrastar.py vocadito "<extracted vocadito>" "<library>" [--annotator 2] [--limit N]
uv run python tools/dataset_to_ultrastar.py csd "<extracted CSD>" "<library>" [--language english]
```

The tool reads an extracted download (it downloads nothing; the audio comes
with both datasets), writes `songs/research/<dataset> - <language> <id>[-<id> joined]/` with the chart
and the WAV (hard-linked, copied across file systems), and prints the
`licences.csv` rows to add: it does not write that file, and it refuses a
library inside the repository. A song folder that exists already is skipped
(`--force` replaces it).

* Every note has the syllable `~`: neither dataset has readable words that
  belong to single notes (the syllables of CSD are phoneme codes), and the chart benchmark measures notes and timing.
* The benchmark skips charts under 100 pitched notes, and a vocadito excerpt
  has 25–95. Short excerpts are therefore joined with the following ones of the
  same language (`--min-notes`), a second of silence between them, into one
  audio file: the song's folder name ends in `joined`, and the audio is a
  stitching of excerpts. Excerpts of a language that do not reach the minimum
  are left out (14 songs from vocadito's 40 excerpts with the notes of annotator 1; the tool names the ones it leaves out). CSD songs stand alone when they have enough notes.
* `--annotator` picks whose notes of vocadito are used (it has two).
  Check the songs like any other ([Adding a song](#adding-a-song)).

## Adding a song

1. Put the song folder into `songs/<source>/`, named `Artist - Title` after
   the chart's `#ARTIST` and `#TITLE`.
2. For `open` and `research` songs, add the row to `licences.csv` first. A song
   without a licence row is not added. Rename a `license.txt` to `license.md`.
3. Check the chart and the audio ([library triage](library-triage.md); the
   triage writes its log into the second folder, so name one outside the
   library):

   ```commandline
   # stage 1: parsable chart, notes present, audio decodes (a dry run: nothing is moved)
   uv run python tools/library_triage.py "<library>/songs" "<work>/triage"

   # no audio to convert, every chart is UTF-8 (a dry run: nothing is changed)
   uv run python tools/fix_ultrastar_compatibility.py "<library>/songs" --normalize-encoding --dry-run

   # the benchmark would take it: one chart, at least 100 pitched notes, the audio named in the chart
   uv run python tools/chart_benchmark.py sample "<library>/songs" "<work>/check" --count 100000 --force
   ```

   Do not pass `--apply` to the triage, and keep `--dry-run` on the second
   command (without it the tool converts files): a song that fails is looked at
   and replaced by hand, not moved by a tool. `sample` prints only counts: the
   song it does not count is the one missing from its `songs.json`. Stage 2 of the triage is not required.
   The first two tools do not flag a second `.txt` in a folder, a duet or a
   media name that differs from the chart's by a letter's case (on a
   case-sensitive file system): the last command does, and a song it does not
   count is not accepted. It counts only `:` and `*` lines as pitched notes, so
   a song that is mostly rap can fall below the 100. The triage log makes a
   re-run skip songs it kept: after a song is replaced, name a new second folder.
4. Hard-link it into the sets it belongs to (below). Note its traits (language,
   tempo, voice, synced lyrics) in your own notes next to the library, so the
   variety below can be counted.

A song can be accepted and still drop out of `chart_benchmark.py evaluate` when
its chart fits the vocal worse than `--min-ref-fit`; that needs a conversion
run, so it is checked there.

A song is **accepted** when stage 1 keeps it, the compatibility check has no
audio to convert and no chart in another encoding than UTF-8 (a byte-order mark
or an `#ENCODING:` line it would drop is harmless), `sample` counts it, and (for `open` and `research`) its
licence row is there.

A set folder holds hard links: when a tool or an editor replaces a file of a
song in `songs/` by a new file (a converted chart, a re-download), link the song
into its sets and the training pool again, or the copies keep the old file.

## The sets

| Set | Where it runs | Size | Made up of |
|---|---|---|---|
| **CPU set** | a machine without a GPU | 10–15 songs | mostly `own`, a few `open` |
| **Full set** | a machine with a GPU | about 100 songs | about 80 `own`, 20 `open` |
| **Research set** | a machine with a GPU | every `research` song (today vocadito's 14 joined songs; CSD songs would join it) | `research` |

The mix is a start: if a source cannot deliver its share, the others make it up.
The `research` songs are a set of their own: their charts have no words (every
note is `~`), so in the CPU or the full set they would pull the lyrics medians
down. Their numbers are the note and timing metrics.
Any change of the sets, in mix or in songs, is a new baseline
(the baseline that chart-changing pull requests compare against): earlier
numbers cannot be compared with it.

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

No tool picks the songs: the pick is made by hand or with a script of your own,
and its result is the list of folders in the set. Rules for the pick:

* A song is a candidate when it is accepted (see above) and is not a duet.
* Per language, a share of the set: about half English, the rest spread over the
  other languages in proportion to what the library holds, each language with
  at least one song.
* Within a language, spread genre, decade, singing speed (notes per second of
  the chart) and rap, and take at most three songs per artist (one in the CPU
  set). Of several editions of a song (live, remix, TV cut) take one.
* The CPU set is chosen from the songs of the full set.

Write the list down next to the library (it names songs, so it stays out of the
repository). `chart_benchmark.py sample <library>/full-set <work> --count 1000 --force`
takes every qualifying song of the set as long as `--count` is at least its
size (`--force` replaces an earlier `songs.json`), and writes the `songs.json` the later commands use; the seed only orders
the songs.

## Training

Models are trained on hand-made charts (`tools/train_pitch_context.py`,
`tools/train_segmentation.py`), and a model that has trained on a song scores
too well on it. So the benchmark songs are **never training data**:

* The full set is picked first. Every other solo `own` song that is accepted is
  the **training pool**, minus other editions of a benchmark song (a live
  version, a remaster, a remix).
* The pool is a folder of its own, `training-pool/`, of hard links like the
  sets. `train_segmentation.py extract` is run on that folder (the pitch-context
  tool trains from the examples of that run), so a benchmark song is not in
  their reach. `--exclude` is no safeguard here: `train_segmentation.py` skips
  songs by the path of their folder, and a set folder is another path than the
  song it links to; `train_pitch_context.py` takes names of examples, not the
  `songs.json` of a benchmark.
* `open` and `research` songs are not trained on either; they are the part of
  the test data that can be shared.
* Songs added to the library later go into the pool, not into the sets.
* Duets are in neither.

Before training, check that no folder of `training-pool/` has the name of a
folder of `full-set/` or `cpu-set/`: that catches an edition of a benchmark song
copied into the pool under the same name.
