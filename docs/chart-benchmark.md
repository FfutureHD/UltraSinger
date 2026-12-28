# Chart Benchmark Tool (Experimental)

`tools/chart_benchmark.py` measures how close UltraSinger's generated charts come
to **hand-made reference charts** of the same songs. It answers the question
"did my pipeline change make the charts better?" without anybody having to sing.

Why not just use the game score? The game score only tells how well a voice hits
a chart. A chart that traces every wobble of the extracted vocal scores just as
high as a carefully charted one, yet is far harder to read and sing. Comparing
against reference charts measures what actually matters: are the notes in the
right place, with the right length and pitch, and are the right passages charted
at all?

> **Your data stays yours.** The tool works on your own UltraStar library. All
> samples, converted songs, plots and reports go into a work directory that must
> be **outside** this repository. It contains file names from your library and
> copies of your audio — never commit or share it.

---

## Quick start

```commandline
# 1) Pick a reproducible sample of songs from your library
uv run python tools/chart_benchmark.py sample "D:\Karaoke\Songs" "D:\ChartBench" --count 100

# 2) Convert every sampled song with the current pipeline (uses the GPU, ~1 min per song)
uv run python tools/chart_benchmark.py convert "D:\ChartBench" --label baseline

# 3) Measure the generated charts against the reference charts (+ piano-roll images)
uv run python tools/chart_benchmark.py evaluate "D:\ChartBench" --label baseline --plots

# 4) After a code or settings change: convert + evaluate under a new label, then compare
uv run python tools/chart_benchmark.py convert "D:\ChartBench" --label new --args "--chart_style score"
uv run python tools/chart_benchmark.py evaluate "D:\ChartBench" --label new
uv run python tools/chart_benchmark.py compare "D:\ChartBench" baseline new
```

`convert` is resumable: songs that already have a result are skipped. A
conversion stopped by Ctrl-C or SIGTERM leaves no result and ends the batch
(with `--jobs`, once the running conversions have ended); it is converted on
the next run, from the start. When the environment variable `GPU_QUEUE_STOP_FILE`
names a file and that file exists, `convert` starts no more songs, lets those that
run finish and ends with exit code 75 if songs are missing: so a job queue can stop
it between two songs, and the same command goes on with the missing ones. A song
that takes longer than `--timeout` seconds (default 3600, `0` = no limit) is
recorded as failed and the batch continues. All commands refuse a work directory
inside the repository. By default
only the generated TXT and the cached pitch data are kept per song (a few hundred
KB); pass `--keep-audio` to keep stems, audio and video as well.

### Choices by the GPU memory

Some choices of the pipeline go by the free GPU memory: Qwen3-ASR or Whisper
and its batch size (8 from 7 GB free, else 2), the reference lyrics aligned
whole or in pieces, and the lead vocal or the full stem for the pitches. The
GPU of the benchmark PC is also the owner's everyday GPU, so a run made while
it was in use could have songs transcribed by Whisper, and nothing showed it.

* **Every `convert` chooses alike.** It makes these choices as on a GPU of its
  own: by the whole memory of the first GPU (`nvidia-smi`) less 0.5 GB for the
  CUDA context, not by what is free at the moment, `--jobs 1` included. Without
  `nvidia-smi`, or with `--args --force_cpu`, nothing is pinned. A run that
  wants the choices by the memory free at the moment (a card that is shared on
  purpose) passes `--choose-by-free-memory`. By default a song can run out of
  memory when the owner's own programs hold more of the GPU than at the run's
  start: a run on the GPU PC starts when its queue finds the GPU free, which says
  nothing about what starts later.
  Other programs on the GPU then no longer change the choices but can make a
  conversion fall back (Qwen3-ASR to Whisper, the whole-song alignment to
  pieces, the lead stem to the full vocal) after an out-of-memory error; the
  recorded choices show it. The counts also include reasons that are not
  memory (a language Qwen3-ASR does not transcribe, a lead stem that keeps too
  little singing).
* **What was chosen is recorded.** `result.json` of each song has `gpu_gib` (the
  memory it chose by, `null` when not pinned) and `choices`, read from the
  song's `log.txt` (and, where the log does not say, from the names of the
  cache files): `transcriber` (`qwen3` or `whisper`), `qwen_batch` (8 or 2),
  `aligned_in_pieces` and `pitch_from` (`lead` or `full`). The report of
  `evaluate` counts them in one line, and `compare` says in how many songs the
  two labels chose differently.
* **Runs made before** carry no `choices`: `chart_benchmark.py choices WORKDIR
  LABEL` counts them from the kept `log.txt` files, without song names.

### Several songs at once

`convert --jobs N` converts up to N songs at once (default 1: one after the
other). A conversion keeps the GPU busy for only part of its time (the start of
the process, the song lookup, loading the models and much of the work run on
one CPU core), so the jobs start a minute apart, at different stages.

* **The charts are those of a run with one job.** Some choices of the pipeline
  go by the free GPU memory: Qwen3-ASR or Whisper and its batch size, the
  lead-vocal separation, the alignment over the whole song or in pieces. In a
  parallel run every job makes them as on a GPU of its own (see "Choices by
  the GPU memory"; with `--choose-by-free-memory`, by the memory that was free
  when the run started), not by what the other jobs hold at that moment.
  Whisper transcribes at a batch size of 8 (unless `--args` gives
  `--whisper_batch_size`): a smaller batch takes longer but finds the same
  words, and the default of 16 would take memory from the other jobs (a run
  with `--force_cpu` keeps it). The memory a job takes as free is that of the
  run's start less about 0.5 GB for its CUDA context, close to what a
  conversion alone would find: a song right at one of the limits may still
  choose otherwise. A job whose alignment runs out of memory aligns in pieces,
  and its `log.txt` says so.
* **A job starts only when the memory holds it.** Each job reserves its peak
  for as long as it runs, as the others take theirs later: about 7 GB of GPU
  memory, more for a song longer than about 5 minutes (the alignment over the
  whole song grows with its length), and 4.2 GB of RAM. A song that the free
  memory does not hold next to the running jobs waits for them; one it does not
  hold even alone runs when no other does. On a 16-GB card, about two jobs run
  at once. With `--args --force_cpu` only the RAM counts.
* **Times.** The per-song times of a parallel run do not compare with those of
  a serial one. Each `convert` writes the number of jobs, the songs it
  converted and its total time to `runs/<label>/convert.json`, and the report
  of `evaluate` gives them (one entry for each start, when a run was stopped).
* **Stopping.** When a job queue asks the run to stop (see "Quick start"), no more
  songs start, and the run ends when all of those in progress have ended.

The free GPU memory is read with `nvidia-smi` (the first GPU); without it,
`--jobs` needs `--args --force_cpu`.

---

## Running it on the GPU PC

`tools/remote_benchmark.py` runs the benchmark of a branch on a second PC with
a GPU and brings only the overall numbers back. It uses that PC through the
command of a job queue only: a run is one job. It starts when the PC is free,
makes room between two songs when the PC is wanted for something else, and
nothing here has to stay connected meanwhile.

```commandline
# once per set: pick the songs (the sets themselves stay fixed; --resample picks again)
python tools/remote_benchmark.py sample --set full-set   # cpu-set, full-set or research-set

# the baseline, then a branch against it, on the first 3 songs of the set
python tools/remote_benchmark.py run main --label baseline --count 3
python tools/remote_benchmark.py run agent/my-step --label my-step --baseline baseline --count 3

# when the job is done: its numbers
python tools/remote_benchmark.py fetch my-step
```

* `sample` is a small job that picks the songs of a set; `run` needs it once.
* `run` puts the job in line, prints its number and ends. The branch must be
  pushed; the job gets the commit it is at now, whatever is pushed while it
  waits. On the PC the job
  1. checks that the set's sample, the runs of `--baseline` and those the names
     come from are there, and that the label has no songs of another commit;
  2. makes a checkout of its own with its own environment, so that several
     branches can wait side by side. It switches the PyTorch index to the CUDA
     12.8 wheels the way `install/CUDA/linux_cuda_gpu.sh` does (torch 2.8.0
     with CUDA 12.8 is what the RTX 50 series needs), runs `uv sync` and checks
     that torch sees the GPU;
  3. runs `convert` and `evaluate` under the label, `compare` against
     `--baseline`, and on the full set also against the starting run (see
     [benchmark-baseline.md](benchmark-baseline.md)), on that run's pitch tracks;
  4. removes the checkout. A job that failed keeps it, for the next run of the
     same label.

  `--count N` takes the first N songs of the set, `--args`, `--jobs` and
  `--choose-by-free-memory` are passed on to `convert`. With `--args=--force_cpu`
  the job does not ask for the GPU. A run that failed goes on with the same
  command. Use a new label for a different number of songs (`evaluate` reports
  every song that has a result under the label) and after a push to the branch.
* A run with `--baseline` names every song as the baseline's run named it (see
  "Song names" below), `--names-from LABEL` as the run of another label did (a
  new baseline of `main`: the baseline before it), `--lookup` (not with
  `--names-from`) looks the songs up in the song database anyway (for a step
  that changes the lookup itself). The run is also measured against the
  baseline's pitch tracks (see "The sung pitch" below).
* `fetch LABEL` prints the comparisons of a run that is done and copies them
  (`<set>-<baseline>-vs-<label>.txt`) and the report (`<set>-<label>.md` and
  `.json`) to `../UltraSinger-benchmark-reports` (`--dest`, never inside the
  repository). It is a small job too, so it may have to wait for its turn. The
  reports hold medians and anonymous song IDs, no song names and no audio.

On the PC everything lives in one work folder: `library/` (the sets of
[benchmark-library.md](benchmark-library.md)), `runs/<set>/` (one benchmark work
directory per set), `repo/` (a clone, where the checkouts come from),
`checkouts/<set>-<label>/` and `cache/` (the models). The jobs make all but the
work folder and the library.

**The queue** is named by a private file, `.git/benchmark-pc.json`, which is never
committed (`--config` for another one). Its place of before,
`.git/agents/gpu.json`, is still read, but it needs the `queue` too:

```json
{
  "queue": "~/bin/my-queue",
  "submit_options": "",
  "work_folder": "~/ultrasinger-benchmark"
}
```

`queue` is a command on this computer that passes jobs on to the PC, and
`work_folder` the folder there. The command takes

* `submit --name NAME --mem GB --hours H [--gpu] [--resumable --knows-stop-file
  --grace MINUTES] --cwd DIR --sh SCRIPT`: puts a bash script in line and prints
  the number of its job. `--mem` is the memory (RAM) the job needs, `--hours`
  about how long it takes, `--gpu` says that it uses the GPU. `submit_options`
  (may be left out) are options of your queue that every job gets.
* `wait NUMBER` returns when the job has ended, `log NUMBER` prints what it wrote.

The queue is what keeps a run from a GPU that is in use: nothing in the job looks
at that. When the queue needs the PC while a `--resumable` job runs, it makes the
file that the job finds in the environment variable `GPU_QUEUE_STOP_FILE`. The job
ends with exit code 75 once the songs in progress are done, which takes up to
`--grace` minutes, and the queue starts the same script again later. A job that is
killed instead loses only the songs in progress. A branch from before `convert`
knew the stop file is refused: merge `main` into it first.

The label to compare with, and how a branch is run against it on each set,
are in [benchmark-baseline.md](benchmark-baseline.md).

The PC is somebody's everyday machine: what runs there is agreed with its owner,
and nothing is installed there beyond the work folder.

---

## Which songs are used

`sample` walks the library and keeps every song folder that has

* exactly one UltraStar `.txt` (solo — duets are skipped),
* at least 100 pitched notes,
* the audio (`#AUDIO`/`#MP3`) or video (`#VIDEO`) file the chart refers to.

The sample is drawn with a fixed `--seed`, so the same library always yields the
same songs. `--prefer-video` converts from the video file when one exists, which
mimics converting a downloaded music video.

Each input file is **copied** into the work directory before conversion, so the
reference chart lying next to the original audio can never influence the result.
The copy is named `Artist - Title` after the chart's `#ARTIST`/`#TITLE`, like a
properly named download, because UltraSinger looks a song up by the tags of the
input file and by its name, and searches the lyrics by what it finds.

### Song names

Converting a local file, UltraSinger looks it up in the song database
(MusicBrainz) by its tags and its name for the artist, title, year and genres;
the name found decides the lyrics search. The lookups of two runs differ (a song found once and not the
next time, another recording found), and a busy song database keeps a run
waiting for every song. `convert --names-from LABEL` hands each song the name
that the run of `LABEL` gave it: the `#ARTIST`, `#TITLE`, `#YEAR` and `#GENRE`
of its chart, through UltraSinger's `--song_artist`, `--song_title`,
`--song_year` and `--song_genre`. The conversion then makes no lookup in the
song database and takes no cover from it (no metric reads the cover); the
lyrics search still goes online, with the same name. A song that the label has
no chart of is looked up as before. `result.json` records the arguments of the
conversion and the label the name came from. A run cannot take the names of
its own label, nor names from a label made with `--title_note`, whose note
its `#TITLE` has (as far as its `result.json` files record the arguments,
which the runs made before this option do not). The names stay fixed from baseline to baseline, including those
that the lookup of an earlier baseline could not find (the file name then, without
year and genres).

Extra UltraSinger arguments are passed with `--args`, e.g.
`--args --syllable_split` or `--args "--chart_style score"`. To forward a name the
benchmark uses itself (such as `--keep-audio` or `--timeout`), write `--args=...`.
On Windows, backslashes in paths are kept as they are
(`--args "--segmentation_model D:\Seg\model.pt"`); put a path with spaces in
single quotes inside the argument (`--args "--segmentation_model 'D:\My Models\model.pt'"`).

The quality of your reference charts matters. `evaluate` aligns each reference
chart to the sung pitch of the separated vocal (it searches a time offset of up
to ±1.2 s) and reports how well the two fit (`ref_fit_pct`). Songs whose
reference fits worse than `--min-ref-fit` (default 50 %) are marked
`unreliable_reference` and left out of the summary — typically charts with bad
timing, a different song version, or a voice the pitch tracker cannot follow.

**The sung pitch** is the pitch track of the denoised vocal the notes were made
from, as UltraSinger keeps it in the `cache` folder of the run
(`<pitcher>_..._aligned_<key>.json`), not that of the separated stem
(`..._separated_<key>.json`). A branch that changes the pitch detection would
so be measured against another track than the baseline, and `ref_fit_pct`,
`oracle_pitch_pct`, the vocal hits and the offset of the reference would move
for reasons other than the chart. `evaluate --pitch-from LABEL` measures the
run against the pitch tracks of the runs of `LABEL` instead, which must be on
the same songs; `remote_benchmark.py run` does so with its `--baseline`. A song
that `LABEL` has no pitch track of is measured against its own, and counted;
without any of its songs there `evaluate` stops. The report names the label.
`compare` warns when two reports are not measured against the tracks of one
label, as when the baseline's own report was made with `--pitch-from`: evaluate
the baseline again without it first.

Some charts are duets flattened into one track that list the second voice
**after** the end of the song (the notes go on for about another song length
after the audio ends). `evaluate` detects this (at least 20 pitched notes and at
least 10 % of the pitched note time starting after the end of the audio), fits
the appended part onto the song on its own and then scores the generated chart
against **either voice**: a frame counts as agreeing when the generated note
matches one of them. A part that fits the vocal worse than `--min-ref-fit` is
dropped instead, as notes after the end of the audio cannot be measured. Such
songs carry `appended_voice` (`folded`/`dropped`), `appended_offset_ms` and
`appended_fit_pct` in the report. The lyrics metrics compare the first voice
only, as a chart has one text track.

A **real duet** — parts marked `P1`/`P2` — is compared part by part when the
reference and the generated chart both have them (a duet song is only a
reference once duets are admitted to the library; today this is for charts of
UltraSinger's own duet output): part *n* of the generated chart is scored
against part *n* of the reference, for the notes, the lyrics and the lines. The
song's numbers pool the parts (counts added up; the numbers that describe the
generated chart — its precision, note lengths, the `*_gen` style numbers —
averaged with its notes in each part as weights, all others with the reference's
notes; a median is averaged, so only approximate); the report row also has
`duet_parts` and `parts`, each part's own numbers under its number (`1` = `P1`).
A part only one of the charts has is not scored and is listed in
`parts_left_out`; a part marked `P3` counts as a part of its own. Against a
chart with one voice (or a chart with no part in common) the notes of all parts
count as one track, as before.

---

## Metrics

Each song gets one row; the summary reports the **median** over reliable songs.
Octaves are folded everywhere, as the games ignore the octave when scoring.

`compare` prints the medians of two reports side by side and below them the
**average change per song** of the six metrics that decide on a chart change
(see [benchmark-baseline.md](benchmark-baseline.md)), over the songs that have the
metric in both reports, reliable or not (it says of how many songs of the second
report: one whose conversion failed is in no average). A median can stand still while many
songs change; the average shows it. A metric that no song has in both (the lyrics
of a set without words) is left out.

| Metric | Meaning |
|---|---|
| `chart_agreement_pct` | **Primary metric.** Share of the reference's pitched note time on which the generated chart also has a note within ±1 semitone. Equals the score a singer who sings the *generated* chart perfectly would get on the reference chart (Medium). Generated notes where the reference has none do not lower it — see the precision. |
| `chart_precision_pct` | Share of the generated pitched note time that agrees with the reference (±1 semitone). Equals the score a singer who sings the *reference* perfectly would get on the generated chart, as the games divide by the chart's own note time. Notes that run past the reference notes, or that chart backing vocals, lower the precision but not the agreement. |
| `chart_f1_pct` | Harmonic mean of agreement and precision — rewards charts that cover the reference *without* padding it. |
| `onset_hit_50_pct` / `onset_hit_100_pct` | Reference note starts that have a generated note start within 50 / 100 ms. |
| `onset_precision_100_pct` | Generated note starts that have a reference note start within 100 ms. Low values mean extra or split notes. |
| `note_count_ratio` | Generated / reference pitched notes (1.0 = same number). |
| `median_note_ms`, `short_notes_pct` | Generated note lengths (short = under 150 ms). |
| `pitch_agree_pct` | Where both charts have a note: pitch within ±1 semitone. |
| `pitch_exact_pct` | The same without tolerance: the same pitch class (octave folded). This is what a singer on the hardest game level needs. |
| `octave_agree_pct` | Where the pitch agrees: share in the same octave as the reference, once the generated chart is moved by the whole number of octaves that fits best (a frame that agrees with several voices fits the octave of each of them). The score ignores octaves, but the games draw them — a low value means notes that jump between octaves on screen. |
| `ref_coverage_pct` | Reference note time covered by any generated note. |
| `extra_time_pct` | Generated note time where the reference has no pitched note (backing vocals, ad-libs, echoes). |
| `freestyle_charted_pct` | Reference freestyle/rap time the generated chart covers with pitched notes. |
| `oracle_pitch_pct` | Pitch accuracy the pitch tracker would reach with the reference's own note boundaries. If this is high while `chart_agreement_pct` is low, the loss is in note segmentation, not in pitch detection. |
| `vocal_hits_ref_pct` / `vocal_hits_gen_pct` | Share of sung frames inside notes that hit the reference / generated chart. Similar values do **not** mean similar chart quality — that is exactly why the game score is not used as the target. |

### Lyrics

The lyrics are compared word by word: syllables are joined into words the way the
games display them, so a different hyphenation is not an error. Case, accents,
apostrophes and punctuation are ignored.

| Metric | Meaning |
|---|---|
| `lyrics_agreement_pct` | **Main lyrics metric.** Share of the reference's sung time (notes with text) on which the generated chart sings the same word — is the text under the right notes? |
| `lyrics_agree_pct` | The same, counted only where both charts have a note. The difference to `lyrics_agreement_pct` is the time the generated chart leaves out. |
| `lyrics_words_found_pct` | Reference words that occur in the generated lyrics, in order (low = transcription errors, a different song version or missing lines). |
| `word_start_100_pct` / `word_start_250_pct` | Found words whose generated start lies within 100 / 250 ms of the reference start. |
| `line_first_early_500_pct` | Of the found words that start a line of the generated chart, those that start more than 500 ms before the same word of the reference. A first word stretched back over the end of the line before shows here. |

### Lines and style

A line is the run of notes between two `-` line breaks of the chart. Repeats and
the style numbers use the reference's first voice only, as the generated chart has a
single voice: a duet's second voice (the lines after a `P2` marker; a duet marker also
ends a line) and a second voice appended after the end of the song (a line that runs
into it is cut where it starts) are left out. Both count as an extra voice, so their
line starts can still match generated line starts. Two duets are the exception:
each part is compared on its own (see above).

| Metric | Meaning |
|---|---|
| `repeat_consistency_gen_pct` / `repeat_consistency_ref_pct` | Hand-made charts chart a repeated line (e.g. a chorus) the same way each time. Lines with at least 3 words are grouped by their text (syllables joined into words and normalized like the lyrics, within each line; each chart by its own text); a text that occurs at least twice forms a group. Every pair of occurrences gets a similarity score (see below); a group scores the mean over its pairs and the song the mean over its groups. Empty (`None`) when the chart has no repeated line. |
| `repeat_groups_ref` | Number of such groups in the reference (`repeat_groups_gen` in the per-song rows for the generated chart). |
| `notes_per_word_gen` / `notes_per_word_ref` | Notes (pitched and freestyle) per lyric word, both counted on the same lines (for the reference: its first voice). |
| `line_count_ratio` | Generated / reference lines (1.0 = same number). |
| `median_line_ms_gen` / `median_line_ms_ref` | Median line length, from the first note's start to the last note's end. |
| `line_start_250_pct` / `line_start_500_pct` | Reference line starts (start of the line's first note, after the offset fit) with a generated line start within 250 / 500 ms. A line start of an appended second voice counts too. |
| `line_start_precision_500_pct` | Generated line starts with a reference line start within 500 ms. |
| `tilde_pct_gen` / `tilde_pct_ref` | Share of the pitched notes that are `~` notes (a note whose text starts with `~`: it holds the syllable before it on). |
| `tilde_same_pitch_pct_gen` / `_ref` | Of the `~` notes, those on the pitch of the note before with a rest shorter than 0.3 s: one sung tone cut in two. Hand-made charts hardly ever do this. |
| `tilde_after_rest_pct_gen` / `_ref` | Of the `~` notes, those after a rest of 0.3 s or more: a hold that holds nothing on. |
| `tilde_line_start_pct_gen` / `_ref` | Of the lines, those that begin with a pitched `~` note (freestyle `~` lines, notes without lyrics, do not count). |
| `jumps_10_pct_gen` / `_ref` | Of the neighbouring pitched notes at most 1 s apart, those 10 or more semitones apart (octaves not folded: they show on screen). |

Together with `note_count_ratio` and `median_note_ms`, the style numbers tell a
chart that is done *differently* (longer lines, more notes per word) from one
that is done *wrong*.

The `~` and jump numbers use the first voice of the reference (and the one voice of
the generated chart), like the other style numbers.

**Similarity of two occurrences** (0–100): one line is laid onto the other at the
time shift that pairs the start of one of its first three notes with one of the
other's, and the best of these shifts counts, so a single moved first note does not
misplace the rest of the line. The notes are then paired in order: two starts pair
when they lie within 100 ms (the most pairs, and among those the closest). The
tolerance is the same fixed 100 ms for both charts, as the beat length differs
widely between charts. Each pair scores one third for pairing, one third when the
note lengths differ by no more than 100 ms, and one third when the pitch agrees:
both notes pitched and the same pitch class once the whole line is transposed by
the interval most pairs share (a repeat sung a key higher still counts as the same
pattern), or both unpitched (freestyle). The sum is divided by the note count of
the longer line, so missing, extra or split notes lower the score. Identical
patterns score 100.

Reports are written to `<workdir>/reports/<label>.json` and `<label>.md`
(`evaluate --reports-dir` writes them elsewhere, `compare --reports-dir` reads
them from there). `compare` counts the songs that got better or worse on the
primary metric; `--metric` counts higher and lower values of another one instead,
e.g. `--metric lyrics_agreement_pct`.
Song IDs in reports are anonymous (`song_001`, …); the mapping to library folders
is kept only in `<workdir>/songs.json`.

---

## Songs in more than one language

A conversion takes one language for the whole song. `tools/mixed_language_benchmark.py`
shows what that costs the lines in another one:

```commandline
# charts whose lines are clearly in two languages (reads the charts only; none that UltraSinger made)
uv run python tools/mixed_language_benchmark.py find D:/Songs

# songs.json written by hand, as chart_benchmark's sample writes it, with "languages": ["fa", "en"] per song
uv run python tools/mixed_language_benchmark.py label D:/MixedBench

# one run as usual, one with each language set, then the numbers
uv run python tools/chart_benchmark.py convert D:/MixedBench --label auto
uv run python tools/chart_benchmark.py convert D:/MixedBench --label en --args="--language en"
uv run python tools/mixed_language_benchmark.py score D:/MixedBench --labels auto en
```

`label` guesses the language of each line of the reference chart from its
script and its function words and writes it to `mixed/<song>.txt` in the work
directory. Check that file before scoring: `en?` is a guess, `fa+en` (by hand)
a line that mixes both, `?` a line that is not counted. A corrected file is
kept (`--again` writes it anew).

`score` pools the lines in the language the conversion took (`#LANGUAGE` of its
chart), those in another one and the mixed ones, and lists every song. The report
is printed and written to `mixed/report.md` in the work directory:

| Column | Meaning |
|---|---|
| right | words of the lines that are in the chart and start within 0.25 s of the reference: the one number to compare runs by |
| heard | words that the kept transcription has (`-`: none was made) |
| in the chart | words that the generated chart has |
| lines missing | lines without any word in the chart |
| line start 0.25 s | lines whose first word starts within 0.25 s |
| start 0.1 s, 0.25 s, over 1 s off | how far the words found start from the reference |
| in its line 0.1 s | the same without what the whole line is off, for lines with three known starts or more |
| syllables | words with as many notes with text as in the reference |
| romanized otherwise | notes in the language's own script that `--romanize` writes otherwise in the chart's language than in theirs |

A second table counts what became of each word, so that the losses can be
compared: right, on a line more than 1 s off, missing, split into single
letters (each a note of its own), inside a note that starts with another word,
on a line less than 1 s off, or off by itself.

A reference in Latin letters for a language that the chart has in its own
script (romanized Japanese, say) is compared by letters, with the chart
romanized as `--romanize` does; so are the words heard, and lines in a script
without spaces (Japanese, Chinese, Thai), where every note of the reference
counts as a word. Some letters agree in any text: with the chart of another
song, this finds a tenth to a quarter of the words.

Two runs in the same language differ: by less than 1 % of a song's words in
seven of nine songs, by 6 % in the other two. Compare runs over several songs,
and only those with a chart of the same songs (the column `songs`).

Below the tables stand the share of the words in each language, how well the
reference fits the singing, and what the conversion said: the lines aligned at
their time, lyrics rejected for their language, the language of the syllable
splitting, a missing alignment model. The report has song IDs only.

A run with the language set to that of the lines shows what they gain or lose
when the whole song is taken for it, not what each line would gain by itself:
the lines in the other language can pull them along.

## Piano-roll images

With `--plots`, every song gets game-like images in
`<workdir>/runs/<label>/<song>/plots/`: the reference chart as filled green bars,
the generated chart as red outlines (dotted = freestyle) and the sung pitch of the
separated vocal as black dots, each row showing 12 seconds. Generated notes that
were folded by an octave are labelled `+12`/`-12`.
