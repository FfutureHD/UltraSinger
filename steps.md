# Steps

The plan for the work on this fork, by agents and by people. Every step ends
as one pull request; a large step is split into lettered parts (N2a, N2b, …)
that are steps of their own. Read [CLAUDE.md](CLAUDE.md) first: it says how a
step is claimed, worked on, reviewed and merged.

## How to read a step

- **Status:** `todo`, `done` or `dropped`. The pull request that finishes a
  step sets it to `done`. Who works on a step right now is on the board
  (`python3 tools/agent_board.py status`), not here.
- **Depends on:** the steps that must be `done` before this one is started.
- **Areas:** the files and folders the step changes. The board refuses to
  claim a step while another claimed step changes the same files, until the
  two agents have written to each other.
- **Changes charts:** `no` — the charts UltraSinger writes must stay the
  same, byte for byte (`pytest/test_chart_regression.py`). `yes` — the step
  needs a benchmark before it is merged (CLAUDE.md, "Chart gate").
- **Needs the owner:** what only the owner of the project can do or decide.
  Ask in a question dialogue (CLAUDE.md, "Asking the owner").
- **Model:** `Opus` on a step that merges, ports or compares the code of
  another repository (MrDix/UltraSinger, rakuri255/UltraSinger): it is done
  by an Opus session, never a Sonnet one, and its two reviewers are started
  with Opus too (CLAUDE.md, "Pick" and "Review and merge"). The board claims
  it only for an agent registered with that model. Steps without the field
  may be done by any model.

Within a track, the order is the priority: take the first step that is
ready. Between tracks, S comes first, then C, T and U, then R and N, then V.
U1 is listed with Track S: the baseline (S3) waits for it.

## Map

```mermaid
flowchart LR
  S0 --> S2 --> S3
  S1 --> S2
  S1 --> S3
  C7 --> U1 --> S3
  R1 --> U1
  S1 --> S4
  S0 --> T1 --> T5
  S0 --> T2
  S0 --> T3
  S0 --> C1 --> C2 --> C3 --> C4
  C1 --> C5
  C3 --> C6
  C4 --> C6
  C5 --> C6 --> C7
  C1 --> C8
  C3 --> R1
  C4 --> R1
  S0 --> R2
  C1 --> N1
  S3 --> N1
  C1 --> N2a --> N2b --> N2c
  C4 --> N2c
  S3 --> N2c
  N2c --> N2d
  C3 --> N7a
  N5d --> N7a --> N7c --> N7b
  C3 --> N3
  S3 --> N3
  U8 --> N3
  U11 --> N3
  C4 --> N4
  U1 --> U2 --> U7
  U1 --> U8 --> U7
  U8 --> U9
  S3 --> U9
  U8 --> U10
  U9 --> U11
  U10 --> U11
  U11 --> U12
  U11 --> U13
  S3 --> U3
  S3 --> U4
  S3 --> U5
  S3 --> U6
  C5 --> N6a --> N6b --> N6d
  N6a --> N6c --> N6d
  N1 --> N6c
  S3 --> N6c
  S3 --> V1
  U11 --> V1
  U11 --> T6 --> T7
  T8 --> U13
  T6 --> T9 --> S5
  T6 --> S5
  S5 --> U13 --> U12
  S5 --> U6 --> U12
  T6 --> U12
  V1 --> V2a --> V2b
  U13 --> U14 --> V3
  V1 --> V3
  S5 --> U12
  N5c --> T10 --> N1
  N5b --> T10
  T10 --> N5d
  N5b --> N5e
  T10 --> N5e
  N5d --> N5f
  S2 --> N8a --> N8b
  C7 --> N8a
  N6a --> N8a
```

T4 depends on nothing; it runs alone (see the step).

---

## Track S — Foundation

### S0 · A working environment on NixOS

- **Status:** done
- **Depends on:** —
- **Areas:** `shell.nix`, `CLAUDE.md`, `install/README.md`
- **Changes charts:** no
- **Needs the owner:** runs `gh auth login` once in the new shell

Nothing can be tested on this machine yet. `uv sync` stops at `pyhyphen`,
which is built from source and finds no C compiler on NixOS, and the binary
wheels of PyTorch, PySide6/QtWebEngine and onnxruntime need the libraries of
an ordinary Linux at their ordinary paths.

- A `shell.nix` with an FHS environment (`buildFHSEnv`) that has a C
  compiler, git, uv, gh, ffmpeg and the libraries the wheels load
  (libstdc++, zlib, libGL, glib, fontconfig, freetype, X11/xcb, xkbcommon,
  nss, dbus, alsa — the list in `.github/workflows/tests.yml` is the start).
- In it, `uv sync --extra scoring --extra gui` works, and the full test
  suite runs (`QT_QPA_PLATFORM=offscreen uv run pytest --import-mode=append -q pytest/`).
- Tests that fail on main are posted on the board as the baseline, not fixed
  in this step.
- The "Environment" part of CLAUDE.md gets the exact commands.

Done when a fresh worktree gets a working environment with the commands of
CLAUDE.md, and the result of the full suite is on the board.

### S1 · A song library for benchmarks

- **Status:** done
- **Depends on:** —
- **Areas:** `docs/benchmark-library.md`
- **Changes charts:** no
- **Needs the owner:** chooses and gets the songs; songs and charts never go into the repository

The chart gate compares UltraSinger's charts with hand-made ones, so it needs
songs that have a hand-made UltraStar chart fitting their audio exactly. There
is no such library yet. All three sources are wanted:

1. **Own music and community charts** — audio the owner owns, with charts
   from the community chart database for the same recording (GAP and BPM
   fitting this audio).
2. **Openly licensed songs** — Creative Commons or public-domain recordings,
   with charts found or made for them. The licence of each song is written down.
3. **Research datasets** — annotations of the sung notes and lyrics, turned
   into charts by S4.

An agent helps: it writes `docs/benchmark-library.md` (folder layout outside
the repository, how a song is added, the licence list, how the sets were
picked), checks the songs with `tools/library_triage.py` (stage 1) and
`tools/fix_ultrastar_compatibility.py`, and proposes the sets. The owner
decides the sources and gets the songs.

Two sets: a **CPU set** of 10–15 varied songs (languages, tempos, voices,
synced lyrics available or not) on this machine, and a **full set** of about
100 songs on the GPU PC.

Done when both sets are where they run, pass stage 1 of the library triage,
and `docs/benchmark-library.md` says how they are made up (no song names,
no paths of the owner's).

### S2 · Benchmarks on the GPU PC

- **Status:** done
- **Depends on:** S0, S1
- **Areas:** `tools/remote_benchmark.py`, `pytest/tools/test_remote_benchmark.py`, `docs/chart-benchmark.md`
- **Changes charts:** no
- **Needs the owner:** agrees to every SSH session and to everything installed on the PC

The owner's main PC (Arch Linux, RTX 5070 Ti with 16 GB, 32 cores) is
reachable over Tailscale SSH; how is in `.git/agents/gpu.json` (by its IP:
its Tailscale name does not resolve here). Everything goes into
`~/UltraSinger-bench` there (`repo/`, `library/`, `runs/`). One command
that, for a branch:

- fetches the branch into a checkout on the PC and runs `uv sync` with the
  CUDA index there,
- runs `tools/chart_benchmark.py convert` and `evaluate` under a label for
  the branch, and `compare` against the baseline label,
- copies the comparison report back (only numbers: no song names, no audio),
- refuses to start while most of the GPU's memory is in use: it is the
  owner's everyday GPU (15.4 of 16 GB were in use at the first check).

The RTX 50 series needs PyTorch builds for CUDA 12.8 or newer: check that the
CUDA setup of `install/` picks the cu128 wheels of torch 2.8.0.

Done when the command has run a branch against the baseline on a few songs of
the full set, and `docs/chart-benchmark.md` describes it.

### U1 · MrDix's changes merged in

- **Status:** done
- **Depends on:** C7, R1
- **Areas:** `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/common_print.py`, `src/modules/ProcessData.py`, `src/modules/lyrics_placement.py`, `src/modules/post_processing.py`, `src/modules/Confidence/`, `src/modules/Midi/midi_creator.py`, `src/modules/Pitcher/unpitched_notes.py`, `src/modules/Refinement/refine_from_vocal.py`, `src/modules/Segmentation/segmenter.py`, `src/modules/Speech_Recognition/Whisper.py`, `src/modules/Speech_Recognition/phoneme_word_starts.py`, `src/modules/Speech_Recognition/qwen3_asr.py`, `src/modules/Speech_Recognition/reference_lyrics_aligner.py`, `src/gui/config.py`, `src/gui/queue_file.py`, `src/gui/settings_tab.py`, `src/gui/ultrasinger_runner.py`, `tools/chart_benchmark.py`, `tools/train_chart_confidence.py`, `pytest/modules/Confidence/`, `pytest/modules/test_options.py`, `pytest/test_UltraSinger_chart_confidence.py`, `pytest/gui/test_chart_confidence_widget.py`, `pytest/gui/test_repository_plugins_widget.py`, `pytest/gui/test_segmentation_model_widget.py`, `pytest/tools/test_chart_benchmark.py`, `pytest/tools/test_train_chart_confidence.py`, `docs/chart-confidence.md`, `docs/chart-benchmark.md`, `docs/segmentation-model.md`, `README.md`, `CLAUDE.md`
- **Changes charts:** no
- **Needs the owner:** —
- **Model:** Opus — code of another fork

This repository is a fork of MrDix/UltraSinger, itself a fork of
rakuri255/UltraSinger; MrDix's is the one to keep in step with (the
owner's decision). Since the fork point (MrDix #229) MrDix has merged #230
(chart confidence: a rating of the finished chart in a file next to it,
the chart unchanged) and #231 (more scores in the chart benchmark), with no
change of the dependencies.

- A remote `mrdix` for `https://github.com/MrDix/UltraSinger`, and
  `mrdix/main` merged into the branch in one merge (not cherry-picks, so
  that git knows how far the fork is synced).
- #231 (the benchmark tool) merges cleanly. #230 is carried into the code
  as it is now, `run()` split up by C2–C4 included: its options in the
  option table of C7 (and in `NEWER_FLAGS` of
  `pytest/modules/test_options.py`), its settings handed over as C6 does,
  its "not estimated" paths recorded with `process_data.record_failure`
  (R1). MrDix's module and function names are kept, so that later changes
  of MrDix still apply.
- The trained confidence model (`chart_confidence.npz`) stays out of the
  repository, as all library data does.
- `CLAUDE.md` and Track C name MrDix as the fork to sync with, and
  `CLAUDE.md` says that a sync pull request is merged with
  `gh pr merge --merge`, not `--squash`, for the same reason, and that a
  sync branch takes the newer `origin/main` with `git merge origin/main`,
  not with a rebase (a rebase would flatten the merge of `mrdix/main` and
  lose it the same way). The pull request of this step is the first one
  merged so.

Done when `mrdix/main` is an ancestor of `main`, the options of #230 are in
the option table and the help, the C1 test passes (the charts
byte-identical), and the full suite passes.

### S3 · Baseline benchmark of main

- **Status:** done
- **Depends on:** S1, S2, U1
- **Areas:** `docs/benchmark-baseline.md`, `docs/benchmark-library.md`, `docs/chart-benchmark.md`, `tools/remote_benchmark.py`, `pytest/tools/test_remote_benchmark.py`, `CLAUDE.md`
- **Changes charts:** no
- **Needs the owner:** agrees to the runs (the GPU PC, for every set)

Main with default settings, on the full set and the CPU set (run in CPU mode)
and the research set, all on the GPU PC. `docs/benchmark-baseline.md` gets the
commit and the overall numbers of all three — never song names or per-song rows, which name songs of the owner's
library. Every chart-changing pull request compares against the newest
baseline and, once merged, writes the new one.

### S4 · Charts from a research dataset

- **Status:** done
- **Depends on:** S1
- **Areas:** `tools/dataset_to_ultrastar.py`, `pytest/tools/test_dataset_to_ultrastar.py`, `docs/benchmark-library.md`
- **Changes charts:** no
- **Needs the owner:** picks the dataset, accepts its licence and gets its audio

A tool that turns the note and lyrics annotations of a research dataset into
UltraStar charts the chart benchmark can use. Before any code: the dataset's
licence and how its audio is obtained go into the pull request description.

### S5 · A baseline of main with U3 to U5

- **Status:** done
- **Depends on:** T6, T9
- **Areas:** `docs/benchmark-baseline.md`
- **Changes charts:** no
- **Needs the owner:** agrees to the runs on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); chooses the jobs of T6 for them

U3, U4 and U5 change charts and were merged after `main-f85d488`, the newest
baseline, without a run of `main` after them (the rule of S3): U3 and U5 were
measured each alone against `main-e343a84`, U4 on the CPU set only, the three
together never. A step that compares with `main-f85d488` counts their changes
as its own. The owner's decision (2026-12-19): a new baseline before the next
step with a chart gate (U13, U6, U12, V1).

- `main` at or after `d60b1df` (U5) on all three sets, with T9's fixed
  choices and `--names-from main-f85d488` (T8), on top of
  `docs/benchmark-baseline.md` under the label `main-<commit>`.
- Its comparison with `main-f85d488` on the page: the overall numbers and the
  per-song count of `compare`, so that what U3 to U5 do together is written
  down. With T8 the two runs name the songs alike, so the song database adds
  no noise; `main-f85d488` made its choices by free memory, so the songs that
  T9 finds chose otherwise there (another transcriber, Qwen3-ASR's other
  batch size, the alignment in pieces) are reported apart.
- The page notes what T9 found in the older baselines.

Done when the new baseline is on the page with its comparison, and chart-gate
steps are told on the board to compare with it.

---

## Track C — Code health

Every step here keeps the charts byte-identical; C1 is the test that shows it.
Module and function names stay where they are when possible, so changes of
MrDix/UltraSinger, the fork this one syncs with (U1), can still be merged in:
code that moves to a new module keeps its old name importable from its old place.

### C1 · A test that the charts stay the same

- **Status:** done
- **Depends on:** S0
- **Areas:** `pytest/test_chart_regression.py`, `pytest/fixtures/chart_regression`
- **Changes charts:** no
- **Needs the owner:** agrees to the clip (synthetic or openly licensed, its licence next to it)

The refactors below must not change one byte of a chart. A test that runs
`run()` on a short clip with the slow model stages replaced by their stored
results (the cache files of separation, transcription and pitch detection,
named as `transcribe_audio` and `pitch_audio` name them, with
`cache_override_path` pointing at them), the lyrics and song databases
answered from stored responses, and the written chart compared with a stored
copy. A second case takes the synced-lyrics path. It runs in CI in well under
a minute.

Done when it passes on main and fails when one post-processing pass is
changed by a semitone (shown in the pull request).

### C2 · Duplicates out of run()

- **Status:** done
- **Depends on:** C1
- **Areas:** `src/UltraSinger.py`
- **Changes charts:** no
- **Needs the owner:** —

`TranscribedData` is rebuilt by hand three times in `run()` (around lines
491, 613 and 735) while `_transcribed_data_of` does the same. Onset
correction, syllable split and vocal gap fill appear twice (around 437–465
and 690–711). One helper each.

### C3 · Lyrics placement in a module of its own

- **Status:** done
- **Depends on:** C2
- **Areas:** `src/UltraSinger.py`, `src/modules/lyrics_placement.py`, `pytest/test_UltraSinger_pipeline.py`
- **Changes charts:** no
- **Needs the owner:** —

The chain synced lyrics → plain lyrics → remote speech-to-text →
transcription, with its second try after a language correction, is most of
`run()` (about lines 286–750). It goes into one module that returns one
result: the notes, the transcribed data, the language and where it came
from, which source made the notes. That result replaces the ten or so
`_…_used` variables that are handed to `_write_settings_info_file`. The
tests that patch these helpers in `UltraSinger` keep working.

### C4 · Post-processing as a list of passes

- **Status:** done
- **Depends on:** C3
- **Areas:** `src/UltraSinger.py`, `src/modules/post_processing.py`
- **Changes charts:** no
- **Needs the owner:** —

After the notes are made, `run()` applies some fifteen passes (octave
corrections, merge, freestyle, refinement, refit, vocal runs, pitch
context, golden notes), each with its own condition (about lines 865–1127).
One list of named passes, each a condition and a function, run in exactly
today's order, with one place that knows what ran (for the info file and R1).

### C5 · Errors instead of sys.exit in the pipeline

- **Status:** done
- **Depends on:** C1
- **Areas:** `src/UltraSinger.py`, `src/modules/lyrics_sources.py`
- **Changes charts:** no
- **Needs the owner:** —

About 30 `sys.exit` calls in `UltraSinger.py` and some in
`modules/lyrics_sources.py` end the process from deep inside the pipeline.
They raise an error with a message and an exit code instead; `main()` prints
it and exits with that code. The console text and the exit codes stay as they
are: the GUI reads them (`gui/ultrasinger_runner.py`).

### C6 · Settings handed over, not global

- **Status:** done
- **Depends on:** C3, C4, C5
- **Areas:** `src/UltraSinger.py`, `src/Settings.py`, `src/modules/ProcessData.py`
- **Changes charts:** no
- **Needs the owner:** —

`run()` and its helpers read and change a module-level `settings`; values
that describe the conversion (`output_folder_path`, `ignore_audio`,
`input_file_is_ultrastar_txt`, `transcriber_used`) are set in the middle of
it. Those move into `ProcessData`, and the functions get the settings handed
over. One group of functions per commit. Afterwards the pipeline can be
called as a function (running conversions inside the GUI is not part of
this step).

### C7 · One option table for the CLI and the GUI

- **Status:** done
- **Depends on:** C6
- **Areas:** `src/UltraSinger.py`, `src/modules/common_print.py`, `src/gui/ultrasinger_runner.py`, `src/gui/config.py`
- **Changes charts:** no
- **Needs the owner:** —

About 120 options are parsed by hand with `getopt` in `init_settings`
(some 390 lines), explained in `common_print.py`, and mapped once more in
the GUI's `build_args`. One table (option, type, default, help, setting)
that `argparse` and `build_args` both use. Every option keeps working as it
is written today, the deprecated `--youtube_url` and the retired freestyle
options included.

### C8 · The chart test without a model or the network, on Windows too

- **Status:** done
- **Depends on:** C1
- **Areas:** `pytest/test_chart_regression.py`, `pytest/fixtures/chart_regression/`
- **Changes charts:** no
- **Needs the owner:** —

The C1 test still runs one model: in every case with lyrics the phoneme
word-start step (`phoneme_word_starts.py`) loads
`facebook/wav2vec2-lv-60-espeak-cv-ft` (about 1.2 GB from Hugging Face, which
it asks also when the model is cached), and the German copy depends on its
answer; offline, or with Hugging Face out of reach, and without the model in
its cache (CI has none and downloads it on every run), `de_synced_lyrics` and
`en_other_outputs` fail. On Windows the
comparison fails: the info file has backslash paths below the work folder,
and the text files are written with Windows line ends. U7's offer of the test
to MrDix fixes both (the owner's decision, 2026-12-07); the same changes here
keep the two tests alike for later syncs. (The offer's fresh Settings per
case is not needed here: since C6 a run sets nothing in its Settings, and
`transcriber_used` is in `ProcessData`.)

- `chart_clips.py` makes the word starts the phoneme model hears earlier
  (none for English, "Nacht" to 3.033 s for German), stored as
  `<clip>_word_starts.json`; the test stands in for `espeak_voice` and
  `PhonemeAligner` and answers `earlier_starts` with them; moving the notes
  runs as it does.
- A guard notes every attempt to go over the network (`socket.getaddrinfo`,
  `socket.socket.connect`), and the case fails on it (the pipeline goes on
  where a step fails, so a raised error alone would go unnoticed).
- Text files are compared with Unix line ends, and the info file's paths
  below the work folder with `/`, by one helper that every comparison of
  the test reads the stored copies through (C6's test of the settings
  handed to `run()` too); a test of the comparison with Windows line ends
  and backslash paths, as in the offer.
- From the reviews of the offer, so the two stay alike: the log marks the
  way of the notes with "Plain lyrics pipeline:" and "Reference-first
  pipeline:" (not their failure lines), and a check makes sure that every
  stored copy is of a case.

The offer's copies are not taken: they are written on MrDix's `main`, with
his line splitting (U9). Done when the copies are unchanged, the test
passes offline with an empty Hugging Face cache, the comparison's test
passes, and the full suite passes.

---

## Track T — Tooling and hygiene

### T1 · Linting that runs

- **Status:** done
- **Depends on:** S0
- **Areas:** `.github/workflows/pylint.yml`, `pyproject.toml`
- **Changes charts:** no
- **Needs the owner:** — (pylint is already a dev dependency; the owner agreed to it, 2026-12-18)

`pylint.yml` only runs on a push of `none.txt`, and on Python 3.10, which
the project does not support. A lint job on 3.12 for every push and pull
request, starting with the rules the code passes today (errors, undefined
names, unused imports), with what it finds fixed. Formatting is not enforced
on existing files: it would rewrite all of them and make upstream fixes hard
to carry over.

### T2 · Dead code out

- **Status:** done
- **Depends on:** S0
- **Areas:** `src/modules/Speech_Recognition/speech_recognition.py`, `src/modules/timer.py`, `src/modules/Midi/midi_creator.py`
- **Changes charts:** no
- **Needs the owner:** —

`speech_recognition.py` imports a package that is no dependency and is used
nowhere; `timer.py` is used nowhere; `MidiCreator` is an empty class. Search
`src`, `tools`, `pytest`, `colab` and `container` before removing anything.

### T3 · One place for the version

- **Status:** done
- **Depends on:** S0
- **Areas:** `pyproject.toml`, `src/Settings.py`
- **Changes charts:** no
- **Needs the owner:** —

The version is in `pyproject.toml` and in `Settings.APP_VERSION`. One of them
is the source. The version goes into the charts' header, so it must stay the
same text.

### T4 · The README split into pages

- **Status:** done
- **Depends on:** —
- **Areas:** `README.md`, `docs`
- **Changes charts:** no
- **Needs the owner:** —

The README is 136 KB. It keeps the overview, installation and a quick start,
with links; each long section of an option moves to a page in `docs/`.
Links into the README from the GUI, the docs, the install scripts and the
colab notebook keep working. Best done early: until then every step that adds
an option edits the README, and two such steps collide. The board refuses to
claim it while another claimed step has `README.md` in its areas.

### T5 · Type checking for new code

- **Status:** done
- **Depends on:** T1
- **Areas:** `pyproject.toml`, `.github/workflows`
- **Changes charts:** no
- **Needs the owner:** agrees to the type checker as a dependency

A type checker in CI for the files that new steps add (C3, C4, …), not for
the old code.

### T6 · Benchmark songs converted in parallel, as an option

- **Status:** done
- **Depends on:** U11
- **Areas:** `tools/chart_benchmark.py`, `tools/remote_benchmark.py`, `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/DeviceDetection/`, `src/modules/Speech_Recognition/qwen3_asr.py`, `src/modules/Speech_Recognition/reference_lyrics_aligner.py`, `src/modules/Segmentation/lead_vocal.py`, `pytest/`, `docs/chart-benchmark.md`, `docs/benchmark-baseline.md`
- **Changes charts:** no
- **Needs the owner:** agrees to the test runs on the GPU PC (CLAUDE.md, "Benchmarks are asked for")

A benchmark converts one song after the other, each in a process of its own,
and the GPU is busy for about 35-45 s of the 150 s a song takes: the rest is
the start of the process, the song lookup, loading the models and work on one
CPU core. `chart_benchmark.py convert --jobs N` runs N conversions at once,
started about a minute apart so that they are at different stages;
`remote_benchmark.py run` passes it on. `--jobs 1` (the default) converts as
now; the owner chooses per run (their decision, 2026-12-12). With 3 jobs the
full set might take 1.5-2 h instead of 4.2 h (unmeasured).

- What the pipeline chooses by the free GPU memory is decided in a parallel
  run as in a serial one, else a song's chart depends on what the other jobs
  hold at that moment: Qwen3-ASR only with 5 GB or more free, else Whisper
  (also with `--transcriber qwen3`), and its batch size of 8 from 7 GB free,
  else 2 (`qwen3_asr.py`); the lead vocal separated only with 2.5 GB free,
  else the pitches come from the full vocal stem (`lead_vocal.py`); the
  reference lyrics aligned over the whole song or in pieces
  (`reference_lyrics_aligner.py`), also after an out-of-memory error. No
  option pins these today: a setting of the benchmark's own (not in the help)
  makes them as on a GPU of its own, and the jobs are limited so that the
  memory they need is there (Whisper's batch size follows the total memory,
  not the free, and does not change the words). A memory check at a job's
  start alone is not enough: the other jobs take theirs later.
- A job starts only when the RAM (about 4.2 GB per conversion) allows it; the
  GPU is the owner's everyday GPU.
- After U11: MrDix's #239 makes all UltraSinger processes share one pace for
  the song lookup. Without it N jobs ask MusicBrainz N times as often, and a
  refused lookup changes the name the lyrics are searched by.
- Per-song conversion times do not compare between a parallel run and a
  serial one: `convert` writes down how many jobs ran and the total time (next
  to the songs' `result.json`), and the report gives them.

Done when a few songs of the full set give byte-identical charts with
`--jobs 3` and `--jobs 1` on the GPU PC (first checked: two runs with
`--jobs 1` give byte-identical charts, so a difference is not the GPU's own), the option is
documented and tested, and the full suite passes.

### T7 · Benchmark songs converted with the models kept loaded, as an option

- **Status:** todo
- **Depends on:** T6
- **Areas:** `tools/chart_benchmark.py`, `tools/remote_benchmark.py`, `src/UltraSinger.py`, `src/Settings.py`, `src/modules/Audio/`, `src/modules/Speech_Recognition/`, `src/modules/Segmentation/`, `src/modules/Pitcher/`, `src/modules/Confidence/`, `src/modules/DeviceDetection/`, `src/modules/musicbrainz_client.py`, `pytest/`, `docs/chart-benchmark.md`
- **Changes charts:** no
- **Needs the owner:** agrees to the test runs on the GPU PC (CLAUDE.md, "Benchmarks are asked for")

Each song's process imports PyTorch again and loads every model again. Some
stay loaded for the rest of the process (SwiftF0, the segmentation and the
pitch context model); the others are freed after their stage (the vocal
separation, Mel-Band RoFormer about 4 s to load; Qwen3-ASR about 8 s, or
Whisper; the phoneme model; the aligner). A worker mode of
`chart_benchmark.py convert` converts many songs in one process and keeps the models loaded
(`remote_benchmark.py run` passes it on), perhaps 20-40 s less per song
(unmeasured). It is a toggle, off by default: a process per song stays the
default, as it is the safer one (the owner's decision, 2026-12-12, which is
also why T6 comes first). It combines with T6's jobs.

- Everything a song leaves behind is reset before the next: above all the
  module's `settings` of `UltraSinger.py`, which `init_settings` changes in
  place, and the state of the modules (the models kept in `Pitcher/`, the
  chart confidence model, the socket timeout of `musicbrainz_client.py`); what
  is the same for every song (a hyphenator per language) may stay.
- A song that crashes or times out does not end the run: the worker is
  started again.
- The models kept loaded stay within a GPU memory budget.

Done when a few songs of the full set give byte-identical charts with the
worker and with a process per song, the C1 test passes through the worker
too, the option is documented and tested, and the full suite passes.

### T8 · Benchmark runs named as their baseline named the songs

- **Status:** done
- **Depends on:** —
- **Areas:** `tools/chart_benchmark.py`, `tools/remote_benchmark.py`, `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/musicbrainz_client.py`, `pytest/tools/test_chart_benchmark.py`, `pytest/tools/test_remote_benchmark.py`, `pytest/modules/test_options.py`, `pytest/test_UltraSinger_pipeline.py`, `docs/cli-reference.md`, `docs/chart-benchmark.md`, `docs/benchmark-baseline.md`
- **Changes charts:** no — the option is off by default; only benchmark runs set it
- **Needs the owner:** agrees to the test run on the GPU PC (CLAUDE.md, "Benchmarks are asked for")

A benchmark converts local files named "Artist - Title", and the conversion
looks each one up in the song database (MusicBrainz) for its name, year and
genres. The lookups of two runs differ: between `main-fa2cfbe` and
`main-e343a84` 15 of 99 full-set songs got another result, in U11's run 28,
and the name decides the lyrics search, so the difference can mix into the
comparison. With MrDix's retries (U11, U13) a busy song database also keeps a
run waiting, up to 10 or 20 minutes per song: U11's full set took about
14 h. The owner wants the runs named as their baseline named them
(2026-12-18).

- The conversion gets options that hand it the song's name, each part a
  value of its own (artist, title, and the year and genres when there are
  any; no "Artist - Title" string, which splits wrongly at an artist's own
  " - "), and skip the lookup of the name; the cover is not looked up then
  either (the chart has no `#COVER`, which no metric reads). The name goes
  through the same passes as a found one (the suffixes, the cover and live
  marks, which leave a name that has them as it is). Only for an audio or
  video file without `--video_url`, an error otherwise, and not with
  `--title_note`, whose note `#TITLE` already has. In the option table (and
  `NEWER_FLAGS`), the help and `docs/cli-reference.md`, the CLI only.
- `chart_benchmark.py convert --names-from <label>` reads each song's name
  from the `#ARTIST`, `#TITLE`, `#YEAR` and `#GENRE` of that label's chart
  (the one its `result.json` names) and passes it on; a song the label has
  no chart of is looked up as now. `result.json` records the label the
  names came from; the run's own label is refused, and so is a label made
  with `--title_note`.
- `remote_benchmark.py run --baseline <label>` takes the names of that
  label. A new baseline of `main` takes those of the baseline before it
  (owner, 2026-12-18): `run` takes `--names-from <label>` too, and the
  commands of `docs/benchmark-baseline.md` give it. So no run of the
  benchmark waits for the song database, and the names stay fixed from
  baseline to baseline. `--lookup` looks the songs up anyway, whatever else
  is given (a step that changes the lookup itself). Before any GPU time,
  `run` checks that the label of the names has its runs on the PC, as it
  checks the baseline's report.
- A baseline whose lookups often went unanswered (`main-f85d488`: 62 of 99
  full-set songs waited the full 10 minutes) hands on their names from the
  file names, without year and genres. They stay so from run to run.
- The lyrics search (LRCLIB) still goes online, with the same name.
- `docs/chart-benchmark.md` and `docs/benchmark-baseline.md` say that the
  runs take the names of their baseline, and how to look up anyway.

Done when a run of a few full-set songs with `--names-from` the newest
baseline makes no song database request and names every song as the
baseline did, the options are documented and tested, and the full suite
passes.

### T9 · Benchmark runs that choose alike whatever the GPU holds

- **Status:** done
- **Depends on:** T6
- **Areas:** `tools/chart_benchmark.py`, `tools/remote_benchmark.py`, `pytest/tools/test_chart_benchmark.py`, `pytest/tools/test_remote_benchmark.py`, `docs/chart-benchmark.md`, `docs/benchmark-baseline.md`
- **Changes charts:** no — benchmark runs only
- **Needs the owner:** agrees to the test run and to the check of the older baselines on the GPU PC (CLAUDE.md, "Benchmarks are asked for")

Not only parallel jobs make a conversion choose by the GPU memory free at
that moment (T6's list: Qwen3-ASR or Whisper and its batch size, the
reference lyrics aligned whole or in pieces, and with a segmentation model
the lead vocal or the full vocal stem): the GPU PC's GPU is the owner's
everyday GPU (15.4 of 16 GB in use at S2's first check). A run made while the
owner used it may have songs transcribed by Whisper, and nothing in the
report shows it. The owner's decision (2026-12-19): every benchmark run
chooses alike.

- T6's setting of the benchmark, which makes these choices as on a GPU of its
  own, is given by `convert` on every run, `--jobs 1` included; an option of
  `convert` leaves it off, for a run that wants the choices by free memory.
- What each song's conversion chose goes into its `result.json`, read from
  what a run keeps: the song's `log.txt` ("Transcribing with Whisper: …",
  "Loading Qwen3-ASR (<n> GB … free)", from which the batch size follows:
  8 from 7 GB free, else 2; "… aligning it in 30-s pieces"; the lead-vocal
  separation line) and the
  names of the cache files (`qwen3_…`, `whisper_…`). The benchmark runs write
  no info file (`--write_settings_info` is off, and `prune_run_output` keeps
  only `.txt` and `.json`), so the pipeline is not changed for it. `compare`
  says how many songs of the two labels differ in them.
- The runs of the older baselines (`main-fa2cfbe`, `main-e343a84`,
  `main-f85d488`) checked on the PC the same way: how many songs did not take
  Qwen3-ASR, took its batch size of 2, or aligned in pieces. The counts (no song names) go into
  `docs/benchmark-baseline.md`, and S5 says what they mean for the
  comparisons made against them.

Done when a run of a few full-set songs records the choices, the option is
documented and tested, the older baselines are checked, and the full suite
passes.

### T10 · The lock file in the format of today's uv

- **Status:** done
- **Depends on:** N5b, N5c
- **Areas:** `uv.lock`, `CLAUDE.md`
- **Changes charts:** no
- **Needs the owner:** — (the owner's yes to the rewrite, 2026-12-19; no package and no version changes)

`uv.lock` is in the format of uv 0.11 and older (revision 3). The uv of CI and
the install scripts (0.12.24) and newer rewrite the markers of the whole file
on `uv lock` (board #275), so T5 locked with `uvx uv@0.11.6 lock` to keep its
diff to its own packages. N1, N5b, N5c and N5d add dependencies, and each would
carry the rewrite or need the old uv. N5c (merged, #58) and N5b, claimed before
this step was planned, lock with the old uv as T5 did; this step waits for
them. The lock
is written once with the uv of CI, in a pull request of its own: the same packages at the same versions
(`uv export` before and after shows it), no other change. The environment of
`CLAUDE.md` says which uv locks.

Done when the packages and versions are unchanged, CI passes with the new
lock, and the full suite passes.

---

## Track U — From the other forks

MrDix/UltraSinger is the fork this one syncs with (U1, U8, U9, U11);
rakuri255/UltraSinger is the original, which MrDix forked at its pull request
#312 (March 2026), with a history of its own since. Fixes from rakuri255 are
carried over as steps of their own, under their upstream number, each one
benchmarked.

### U2 · The board says when the forks are worth a look

- **Status:** done
- **Depends on:** U1
- **Areas:** `tools/agent_board.py`, `pytest/tools/test_agent_board.py`, `CLAUDE.md`
- **Changes charts:** no
- **Needs the owner:** —
- **Model:** Opus — code of another fork

`status` also shows how far the two forks have moved: `MrDix: 12 commits not
in main`, `rakuri255: 2 merged pull requests since the last check`. MrDix is
counted with U1's remote (`origin/main..mrdix/main`, which the merge of a sync
sets back to 0). rakuri255's history no longer meets main's, so it is fetched
into refs of the board's own and counted from the head last checked; a new
command marks its head as checked (the first: `0f3617d`, of 2026-12-06), and a
checked head that is no longer in its history (a rewrite) counts as a check
due. The fetch (of `origin`, `mrdix` and rakuri255) runs at most once a day
(the time kept in `.git/agents/`), with a short timeout; offline or on an
error, `status` shows the last counts and still works. It also lists the pull
requests offered to MrDix (U7: opened from this repository's `offer/`
branches) with news since they were last checked: a comment, a review, a
merge or a close, not this repository's own (asked with `gh`, once a day as
well; without `gh` or its login, as offline); the command that marks
rakuri255's head as checked marks them too. Past a threshold (10 commits of
MrDix, any merged pull request of rakuri255) or with such news it says a check
is due; the next free Opus agent does the check before taking a step: what is
new, what this fork already has (a pull request of MrDix reverted in a sync is
declined, not new), what is worth taking, with the owner's yes in a question
dialogue, and steps for the yeses (a sync merges all of `mrdix/main` and
reverts in the same pull request what the owner declines, as U7 says; an
answer of MrDix to an offered pull request that asks for work gets a step of
its own); a step for code of another repository gets `Model: Opus` (the owner
may drop it for one step when saying yes). The board shows and checks the
field: `status` marks such steps `[Opus]`, `register` takes the session's
model (`--model`, matched without regard to case, replaced by `register
--again`), and `claim` refuses a step marked Opus unless the agent registered
with `--model opus` (a missing model is refused too, and `--force` does not
skip it). CLAUDE.md's workflow gets the check, and its register command
`--model`.

### U8 · MrDix's remote speech-to-text of a hosted model merged in

- **Status:** done
- **Depends on:** U1
- **Areas:** `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/lyrics_placement.py`, `src/modules/Speech_Recognition/remote_stt.py`, `src/gui/config.py`, `src/gui/queue_file.py`, `src/gui/secrets.py`, `src/gui/settings_tab.py`, `src/gui/ultrasinger_runner.py`, `src/gui/queue_manager.py`, `pytest/test_UltraSinger_pipeline.py`, `pytest/modules/test_lyrics_placement.py`, `pytest/modules/test_options.py`, `pytest/modules/Speech_Recognition/test_remote_stt_gemini.py`, `pytest/gui/test_remote_stt_provider_widget.py`, `pytest/gui/test_queue_result_info.py`, `docs/remote-stt-design.md`, `README.md`
- **Changes charts:** no — at the default settings (C1); with `--remote_stt` the charts can change, which N3 benchmarks (the owner's decision)
- **Needs the owner:** —
- **Model:** Opus — code of another fork

MrDix merged #232 after U1 (taken in the owner's review of 2026-12-06):
remote speech-to-text gets a second provider, a hosted multimodal model
(`--remote_stt_provider gemini`, `--remote_stt_gemini_model`,
`--remote_stt_gemini_api_key` with its own environment variable and keyring
entry). It answers with text only: the local transcription runs as without
remote speech-to-text, its words place the lines, and the remote text makes
the notes only when no found lyrics could be aligned. An OpenAI-compatible
answer without word times now gets the local words too, when the local
transcription ran. No change of the dependencies.

- MrDix's `main` up to #232 (`893779d`) merged into the branch in one merge,
  as U1 (merged with `--merge`; a newer `origin/main` comes in with `git
  merge`). A pull request he merges after it (#233: U9) is not merged
  here, nor reverted: its sync is a step of its own, as U7 says.
- It conflicts in `UltraSinger.py`, `common_print.py` and the GUI runner. #232
  is carried into the code as it is now, the hunks that merge cleanly
  included: its split of `remote_first` (a provider that replaces the
  transcription, or one that gives text only) and its two places that ask the
  provider in `place_lyrics` of `lyrics_placement.py`; its options and their
  help in the option table of C7 (and in `NEWER_FLAGS` of
  `pytest/modules/test_options.py`), as are its changes to the help of
  `--language`, `--disable_synced_lyrics_check` and `--remote_stt_no_retry`,
  `common_print.py` keeping this fork's side; its settings handed over as C6
  does (also where it calls `_remote_stt_endpoint()` without them); its tests
  of `run()` onto the split-up code. MrDix's module and function names are
  kept.
- Failures (R1, the owner's decision): the new provider is treated as the
  existing one. A failed answer (a timeout, an HTTP error, a blocked or empty
  answer, no quota left) is printed, and the info file says it gave no
  usable answer; an exception, in asking it or in aligning its text, is
  recorded with `process_data.record_failure`; an alignment without notes is
  printed.
- N3 then benchmarks remote speech-to-text with both providers.

Done when `893779d` is an ancestor of `main`, the options of #232 are in the
option table and the help, the C1 test passes (the charts byte-identical),
and the full suite passes.

### U7 · Our changes offered to MrDix

- **Status:** done
- **Depends on:** U1, U2, U8
- **Areas:** `steps.md` (its `offer/` branches are not merged into `main`)
- **Changes charts:** no
- **Needs the owner:** reviews MrDix's new pull requests, if there are any, before anything is offered; picks what is offered and which goes first; says yes to each pull request opened in MrDix's repository
- **Model:** Opus — code of another fork

MrDix's fork has none of this fork's own work: the code of this repository's
pull requests #1–#16 and the ports of his #230 and #232 (U1, U8). U7 waits
for U2, which watches the pull requests offered to MrDix (the owner's
decision). His repository takes no issues and no discussions, and all of its
pull requests are his own: what is offered is offered as a pull request. Once
for now (the owner's decision): whether later steps are offered too is
decided when MrDix has answered.

- **Up to date first.** When `mrdix/main` has commits that `main` lacks,
  nothing is offered until the owner has reviewed each of MrDix's new pull
  requests (what it does, where it meets this fork's code) and they are
  synced: a sync step of its own, as U1, merges all of `mrdix/main` (with
  `--merge`) and reverts the ones the owner declines in the same pull
  request, so that git knows the fork is synced and a later sync does not
  bring them back. The pull requests to MrDix are built on his newest `main`.
  His #232 is synced by U8. An exception (the owner's decision): his #233
  (lines split at the pauses of the singing, on by default: it changes
  charts) was merged on 2026-12-07, before the first offer; the owner
  reviewed it (taken), the offer is built on his `main` with it, and U9
  syncs it after S3 without holding the offer up.
- **What there is.** This fork's work as topics, with the agent's proposal
  of what stays out (e.g. the agent board, `steps.md`, `CLAUDE.md`,
  `shell.nix`); the owner picks what is offered and which goes first. The
  C1 chart test, the dead code (T2) and the version in one place (T3) stand
  on their own on MrDix's `main`. The split of `run()` (C2–C6), the option
  table (C7), the failures reported (R1) and the romanized chart (N5a), with
  the ports of #230 and #232 (U1, U8) in them, are a chain: offered in this
  order after C1, each ported onto his `main` as it is then (his #230, #232
  and #233 changed `run()`), not cherry-picked. An offer that ports #233
  before U9 does is the model of U9's port, and the other way round.
- **How.** Each pull request is on a branch `offer/<topic>` of this
  repository, made from `mrdix/main` in a worktree of its own (`git worktree
  add … -b offer/<topic> mrdix/main`, then `uv sync --extra scoring --extra
  gui`: the C1 test needs the scoring extra). The wording of this fork comes
  out (step names, `CLAUDE.md`). Its tests pass there (this fork's CI does
  not run on `offer/` branches); the copies of the C1 test are written anew
  on MrDix's `main`, and every pull request of the chain keeps its charts
  and MIDI files byte-identical (the info file changes only where a step
  changes it, as C6 its `Transcriber` line). The two reviewers review `git
  diff mrdix/main...offer/<topic>`; then it is pushed (`git push -u origin
  offer/<topic>`) and opened with `gh pr create -R MrDix/UltraSinger --head
  FfutureHD:offer/<topic>`, titled and described in MrDix's style, the first
  one with the list of what else there is. The step's own pull request here
  sets its Status.

Done when the first pull request is open in MrDix's repository, with the
list of what else there is; the handover gives its link. What follows (his
answer, his review comments, the next pull requests) U2's check shows on the
board; each answer that asks for work becomes a step of its own with the
owner's yes (`Model: Opus`).

### U9 · MrDix's line splitting merged in

- **Status:** done
- **Depends on:** U8, S3
- **Areas:** `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/Ultrastar/ultrastar_writer.py`, `src/modules/Ultrastar/coverter/ultrastar_txt_converter.py`, `src/gui/config.py`, `src/gui/settings_tab.py`, `src/gui/ultrasinger_runner.py`, `pytest/test_UltraSinger.py`, `pytest/modules/test_options.py`, `pytest/modules/UltraStar/test_ultrastar_writer.py`, `pytest/gui/test_line_splitting_widget.py`, `pytest/fixtures/chart_regression/`, `README.md`
- **Changes charts:** yes — the lines of the charts, not their notes
- **Needs the owner:** agrees to the benchmark run on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); decides on its comparison
- **Model:** Opus — code of another fork

MrDix merged #233 on 2026-12-07 (taken in the owner's review of that day):
the writer splits chart lines at the pauses of the singing (0.25 s or
more), a line longer than 3 s at its best place, and repeated lines alike,
never before a `~` note that holds a word on. It is on by default;
`--disable_line_splitting` (`Settings.split_lines`, GUI "Line Splitting",
the info file's "Line splitting:" line) keeps the lines as before, except
that the 45-character limit no longer cuts before a held `~` note either.
The notes do not change. On his 100 songs the line starts within 0.25 s of
the hand-made charts went from 59 % to 74 %, and their precision within
0.5 s down from 87.5 % to 78.1 % (the number of lines from 0.75 to 1.02 of
the hand-made ones). No change of the dependencies.

- MrDix's `main` up to #233 (`b98d0b0`) merged into the branch in one
  merge, as U1 and U8 (merged with `--merge`; a newer `origin/main` comes in
  with `git merge`). A pull request he merges after it is not merged here,
  nor reverted.
- It conflicts in `UltraSinger.py`, `common_print.py` and the GUI runner.
  #233 is carried into the code as it is now: its option and its help in
  the option table of C7 (and in `NEWER_FLAGS` of
  `pytest/modules/test_options.py`), `common_print.py` keeping this fork's
  side; the GUI runner's argument through `gui_args`; `split_lines` handed
  to the writer and written to the info file with the settings handed over
  (C6). MrDix's module and function names are kept. When an offer of U7
  has ported #233 before, this port is made alike.
- The C1 copies are rewritten (`UPDATE_CHART_FIXTURES=1`); their diff in
  the pull request shows the new lines and the info file's new line, with
  the notes unchanged.
- The chart benchmark of the branch against the newest baseline
  (`docs/benchmark-baseline.md`), on the full set on the GPU PC (CLAUDE.md,
  "Chart gate"); the owner decides on its comparison in a question
  dialogue. A decline still merges `b98d0b0` and reverts #233 in the same
  pull request, as U7 says.

Done when `b98d0b0` is an ancestor of `main`, the benchmark comparison and
the owner's answer are in the pull request, and the full suite passes;
taken, the option is in the option table and the help and the C1 copies
hold the new lines; declined, #233 is reverted and the C1 copies are
unchanged.

### U10 · The language card's text knows the hosted model

- **Status:** done
- **Depends on:** U8
- **Areas:** `src/gui/settings_tab.py`, `pytest/gui/test_remote_stt_provider_widget.py`
- **Changes charts:** no
- **Needs the owner:** —

The info text under the GUI's language card says that the video platform's
language is used only when found synced lyrics let the transcription be
skipped "(without remote speech-to-text)". Since MrDix's #232 (U8) that is
also so with the hosted model, which keeps the local transcription. U8 gave
the "Auto-detect" tooltip above it the exception, worded as the help of
`--language`, but not this text. The text gets the same words (the owner's
decision, 2026-12-07), with a test next to the tooltip's
(`test_the_language_tooltip_knows_the_hosted_model`). U7's first pull
request (MrDix/UltraSinger#234) names it with the third of its fixes for
#232.

Done when the text names the exception, its test passes, and the full suite
passes.

### U11 · MrDix's sung words, song lookup and training buttons merged in

- **Status:** done
- **Depends on:** U9, U10
- **Areas:** `src/UltraSinger.py`, `src/Settings.py`, `src/modules/common_print.py`, `src/modules/options.py`, `src/modules/Midi/`, `src/modules/Segmentation/`, `src/modules/Refinement/ptakf_refit.py`, `src/modules/Pitcher/unpitched_notes.py`, `src/modules/Speech_Recognition/`, `src/modules/Ultrastar/`, `src/modules/musicbrainz_client.py`, `src/modules/name_matching.py`, `src/modules/os_helper.py`, `src/modules/file_lock.py`, `src/modules/lookup_budget.py`, `src/modules/song_database_limit.py`, `src/modules/song_name_memory.py`, `src/modules/Audio/video_platform.py`, `src/gui/`, `tools/chart_benchmark.py`, `run_gui_on_*`, `install/`, `conftest.py`, `pytest/`, `docs/`, `README.md`
- **Changes charts:** yes — the words, the `~` notes and their lines (#238)
- **Needs the owner:** agrees to the benchmark run on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); decides on its comparison
- **Model:** Opus — code of another fork

MrDix merged #235 to #239 after #233 (taken in the owner's check of the
forks, 2026-12-11), all of them without a change of the dependencies:

- #238 puts the words where they are sung: with a segmentation model, notes
  in a gap of the lyrics stay without lyrics, as `~` notes in lines of their
  own, instead of pulling the next word onto them
  (`--disable_notes_without_lyrics`, `Settings.notes_without_lyrics`); a `~`
  note that repeats the pitch before it without a rest joins that note
  (`--disable_held_note_joining`, `Settings.join_held_repeats`); the octave
  passes keep notes of a sure pitch. Both are on by default, in the GUI too.
- #236 and #239 make the song lookup reliable: an unanswered song database
  is tried again, server errors over minutes, at one shared pace for all
  UltraSinger processes (a lock file in the settings folder), the name found
  for a video remembered by its id; a cover keeps its "(… Cover)" mark.
- #235 gives each model a Train button, a per-song title note
  (`--title_note`, for the folder name and `#TITLE` only), and remote
  speech-to-text a preset of the hosted model (still off) with a help
  button.
- #237 starts the GUI, its conversions and trainings with the Python of the
  `.venv` instead of `uv run`, which stays the fallback.

The step:

- MrDix's `main` up to #239 (`c62df42`) merged into the branch in one
  merge, as U1, U8 and U9 (merged with `--merge`; a newer `origin/main`
  comes in with `git merge`). A pull request he merges after it is not
  merged here, nor reverted.
- A trial merge on the `main` of 2026-12-11 conflicts in `UltraSinger.py`,
  `common_print.py`, the GUI runner and two tests (the remote speech-to-text
  widget's, the pipeline's). The new options go into the option table of C7
  (and `NEWER_FLAGS` of `pytest/modules/test_options.py`), the GUI runner's
  arguments through `gui_args`, the new settings into the info file with the
  settings handed over (C6); `common_print.py` keeps this fork's side with
  MrDix's new help. MrDix's module and function names are kept. U10's
  language-card text is kept where #235 rewords the remote speech-to-text
  card. The remote speech-to-text preset changes what N3 benchmarks
  (N3 comes after U11): N3's text is brought up to date in the same pull
  request.
- The C1 copies are rewritten (`UPDATE_CHART_FIXTURES=1`); their diff in the
  pull request shows what #238 changes.
- The chart benchmark of the branch against the newest baseline (after U9's,
  so it measures #238 alone), on the full set on the GPU PC (CLAUDE.md,
  "Chart gate"); the owner decides on its comparison in a question
  dialogue. A decline still merges `c62df42` and reverts #238 in the same
  pull request (or turns its two options off by default, as the owner
  chooses), as U7 says.

Done when `c62df42` is an ancestor of `main`, the benchmark comparison and
the owner's answer are in the pull request, and the full suite passes.

### U13 · MrDix's unsung lines left out, held-tone octaves and lookup memory merged in

- **Status:** done
- **Depends on:** U11, T8, S5
- **Areas:** `src/UltraSinger.py`, `src/Settings.py`, `src/modules/common_print.py`, `src/modules/options.py`, `src/modules/Midi/midi_creator.py`, `src/modules/Refinement/ptakf_refit.py`, `src/modules/Speech_Recognition/lyrics_alignment.py`, `src/modules/Speech_Recognition/reference_lyrics_aligner.py`, `src/modules/Ultrastar/ultrastar_parser.py`, `src/modules/musicbrainz_client.py`, `src/modules/song_lookup.py`, `src/modules/song_name_memory.py`, `src/modules/song_database_limit.py`, `src/modules/lookup_budget.py`, `src/modules/instance_id.py`, `src/modules/Audio/video_platform.py`, `src/gui/browser_tab.py`, `src/gui/settings_tab.py`, `src/gui/song_lookups.py`, `conftest.py`, `pytest/`, `docs/`, `README.md`
- **Changes charts:** yes — the lines placed where they are not sung and the octaves of held tones (#243); with `--chart_style score` also the refit's short notes
- **Needs the owner:** agrees to the benchmark run on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); decides on its comparison
- **Model:** Opus — code of another fork

MrDix merged #240 to #243 after #239 (taken in the owner's check of the
forks, 2026-12-18), all of them without a change of the dependencies:

- #243 leaves out the lyrics lines that are not sung where the alignment
  placed them (a fast line none of whose words the transcription heard, a
  line of plain lyrics that is not heard), and ends a word of more than 2 s
  where other words are heard; the octave passes give the notes of a held
  tone one octave; the score chart refit joins a fluttering tone into one
  note, leaves out short pieces and keeps sure pitch classes.
- #240 tries a busy song database every 15 s for up to 20 minutes (1 minute
  with a name to fall back on) and puts an id per installation into the user
  agent (`instance_id.py`).
- #241 remembers a complete lookup for 24 hours, lets one process at a time
  look up a video (a lock per video in the settings folder), and has the GUI
  look a shown video up in the background (`song_lookup.py`,
  `gui/song_lookups.py`); no test may ask the real song database.
- #242 keeps a "no such song" answer for 24 hours and removes the quick
  lookup (`lookup_budget.py` goes).

The step:

- MrDix's `main` up to #243 (`7a8ddea`) merged into the branch in one
  merge, as U9 and U11 (merged with `--merge`; a newer `origin/main` comes
  in with `git merge`). A pull request he merges after it is not merged
  here, nor reverted.
- A trial merge on U11's branch of 2026-12-18 conflicts in `UltraSinger.py`,
  `common_print.py` and `README.md`. The four add no option: #243's new
  help of `--ptakf_refit_min_note_ms` and `--disable_synced_lyrics_check`
  goes into the option table of C7 (`options.py`) and
  `docs/cli-reference.md`, and `common_print.py` keeps this fork's side;
  his README text goes into the T4 pages under `docs/`. MrDix's module and function names
  are kept.
- The lookup memory, the "no such song" record and the lock per video act
  only on a video (`song_lookup.look_up` with a video id, from
  `--video_url`): a conversion of a local file remembers nothing from run
  to run, and its waits for a busy song database grow to 20 minutes.
- The benchmark does not wait (owner, 2026-12-18): on U11's full-set run 62
  of 99 songs waited the full 10 minutes, about 14 h in all, and 20 minutes
  would make it a day. The branch's runs name the songs as the baseline did
  (T8's `--names-from`), so they make no lookup; T8's option is kept working
  through the merge (the name it hands over goes past `song_lookup.look_up`).
- The C1 copies are rewritten (`UPDATE_CHART_FIXTURES=1`); their diff in the
  pull request shows what #243 changes.
- The chart benchmark of the branch against the newest baseline (S5's or a
  newer one, so it measures #243; its songs named as the baseline's, T8, its choices fixed
  as T9 fixes them), on the full set on the GPU PC (CLAUDE.md, "Chart gate"); the owner decides on its comparison in a
  question dialogue. A decline still merges `7a8ddea` and reverts what the
  owner declines in the same pull request, as U7 says.
- The owner's decision on it (2026-12-27): the lines that are not heard stay
  left out; the rule that ends a stretched word is declined. It is not
  reverted but off (`STRETCHED_WORDS_END` in `lyrics_alignment.py`), with its
  code and tests kept, so that later syncs merge cleanly. A second run on the
  full set measures the branch with it off.
- The owner's decision on the second run (2026-12-27): of plain lyrics only squeezed
  lines are left out, as of synced ones. The half that leaves a plain line out at
  any pace is off the same way (`PLAIN_LINES_AT_ANY_PACE`): all 18 words of the
  lines it left out had been right. The four songs of the set with plain lyrics
  are converted once more before the merge.

Done when `7a8ddea` is an ancestor of `main`, the benchmark comparison and
the owner's answer are in the pull request, and the full suite passes.

### U14 · MrDix's PyTorch 2.11, AMD GPUs and singing aligner merged in

- **Status:** todo
- **Depends on:** U13
- **Areas:** `pyproject.toml`, `uv.lock`, `Dockerfile`, `.gitignore`, `.github/workflows/main.yml`, `colab/UltraSinger.ipynb`, `container/docker.md`, `install/`, `run_on_linux.sh`, `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/common_print.py`, `src/modules/init_interactive_mode.py`, `src/modules/conversion_cache.py`, `src/modules/repository.py`, `src/modules/post_processing.py`, `src/modules/lyrics_placement.py`, `src/modules/Audio/separation.py`, `src/modules/DeviceDetection/`, `src/modules/Speech_Recognition/`, `src/modules/Pitcher/`, `src/modules/Confidence/model.py`, `src/gui/`, `tools/train_singing_aligner.py`, `tools/remote_benchmark.py`, `pytest/`, `docs/`, `README.md`
- **Changes charts:** yes — another PyTorch can move the numbers of every model a little; #246 changes nothing without a trained model
- **Needs the owner:** agrees to the benchmark run on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); decides on its comparison (the change of PyTorch itself has his yes, 2026-12-25)
- **Model:** Opus — code of another fork

MrDix merged #244 to #246 after #243 (taken in the owner's check of the
forks, 2026-12-25):

- #244 moves PyTorch from 2.8 to 2.11 (torchaudio 2.11, torchvision 0.26):
  overrides against the pins of whisperx, and the Demucs stems written with
  soundfile, as torchaudio needs torchcodec for it now. The installers pick a
  ROCm build for AMD GPUs on Linux (Whisper then runs on the CPU) and the CUDA
  12.6 build for NVIDIA GPUs older than compute capability 7.5; the updaters
  keep the build that was installed, but for a CUDA build that has no kernels
  for the GPU, which moves to the other one.
- #245 makes the shell scripts executable in git, with a test.
- #246 adds a word alignment model trained further on singing
  (`--singing_aligner_model`, `--disable_singing_aligner`,
  `tools/train_singing_aligner.py`, a training window in the GUI,
  `docs/singing-aligner.md`), and turns `--pitch_context` from `off` to
  `balanced`. Both do nothing without their models, and none is shipped.

The step:

- MrDix's `main` up to #246 (`21ebb43`) merged into the branch in one merge,
  as U13 (merged with `--merge`; a newer `origin/main` comes in with
  `git merge`). A pull request he merges after it is not merged here, nor
  reverted.
- A trial merge on U13's branch of 2026-12-25 conflicts in `main.yml`,
  `README.md`, `UltraSinger.py`, `common_print.py`, `ultrasinger_runner.py`,
  `Confidence/model.py`, `uv.lock` and two tests. The new options and the new
  default go into the option table (`options.py`), `docs/cli-reference.md` and
  the GUI; his README text into the pages under `docs/`; `run()`'s parts to
  where they live here. MrDix's module and function names are kept.
- `STRETCHED_WORDS_END` and `PLAIN_LINES_AT_ANY_PACE` stay off (declined in
  U13); #246 changes the file
  that reads it (`reference_lyrics_aligner.py`).
- `uv.lock` is locked again with the pinned uv (CLAUDE.md, "Environment"), not
  merged by hand. This fork's own dependencies are checked against PyTorch
  2.11, and the environment of `shell.nix` runs the suite.
- `tools/remote_benchmark.py`, its test and `docs/chart-benchmark.md` name
  torch 2.8 with the `cu128` index: the version changes, the index stays. V1's
  text calls `--pitch_context` opt-in: it is corrected if V1 is still open
  (the model stays opt-in, and V1's benchmark names the option on both sides).
  The first sync
  on the GPU PC downloads the new packages: said when asking for the run.
- The chart benchmark of the branch against the newest baseline, on the full
  set on the GPU PC (CLAUDE.md, "Chart gate"), without any model, so it
  measures PyTorch. The owner decides on its comparison; a decline of #244
  still merges `21ebb43` and reverts it in the same pull request, as U7 says.
  When the numbers move, a new baseline of `main` follows the merge.

Done when `21ebb43` is an ancestor of `main`, the benchmark comparison and the
owner's answer are in the pull request, and the full suite passes.

### U3 · A silence split keeps the word whole (upstream #338)

- **Status:** done
- **Depends on:** S3
- **Areas:** `src/modules/Audio/silence_processing.py`, `pytest/modules/Audio/test_silence_processing.py`
- **Changes charts:** yes
- **Needs the owner:** —
- **Model:** Opus — code of another fork

`remove_silence` splits a syllable at a silence into the syllable and a `~`
piece, and always makes the piece the end of a word: a syllable in the middle
of a word ends the word there, and the next syllable starts a new one. The
piece ends a word only when the syllable it came from did.

### U4 · A merge never shortens the note before it (upstream #326)

- **Status:** done
- **Depends on:** S3
- **Areas:** `src/UltraSinger.py`, `pytest/test_syllable_split.py`
- **Changes charts:** yes
- **Needs the owner:** —
- **Model:** Opus — code of another fork

`merge_syllable_segments` merges a `~` or a syllable of the same pitch into
the note before it by setting that note's end to its own end, which shortens
the note when the merged one ends earlier. As in #326, it merges only a note
that ends after the start of the note before it, and keeps the later of the
two ends. `_absorb_tilde_segments` (with `--syllable_split`, this fork's own)
sets the end the same way and gets the same rule; a `~` it cannot merge is
dropped, as that function leaves no `~` in the chart (and it now gives a
`"~ "`'s word end to the note too, which the chart lost). The rest of #326 is not
taken: here the MIDI export skips a note without length and the writer
(`note_beats`) gives every note at least one beat, so none of them crashes.

### U5 · The key from the whole song (upstream #333)

- **Status:** done
- **Depends on:** S3
- **Areas:** `src/modules/Audio/key_detector.py`, `src/UltraSinger.py`, `src/modules/lyrics_placement.py`, `pytest/modules/Audio/test_key_detector.py`, `pytest/test_UltraSinger_pipeline.py`
- **Changes charts:** yes — the key decides the notes of `quantize_to_key` and of the vocal runs, and is written in `#TAGS`
- **Needs the owner:** —
- **Model:** Opus — code of another fork

`detect_key_from_audio` reads the first 60 seconds of the denoised vocal and
compares their chroma with binary scale templates: a song whose first minute
is quiet or untypical gets a wrong key, and the templates often pick a key
next to the right one. The whole song, without its silent frames, compared
with the Krumhansl-Schmuckler profiles. A major key and its relative minor
allow the same notes, so telling them apart changes only `#TAGS`. The
benchmark decides whether it is merged.

### U6 · No pitches outside the singing range (upstream #334)

- **Status:** done
- **Depends on:** S3, S5
- **Areas:** `src/modules/Pitcher/Pitcher.py`, `src/modules/Midi/midi_creator.py`, `src/UltraSinger.py`, `tools/chart_benchmark.py`, `docs/chart-benchmark.md`, `pytest/modules/Pitcher/test_pitcher.py`, `pytest/modules/Midi/test_midi_creator.py`, `pytest/tools/test_chart_benchmark.py`, `pytest/test_UltraSinger_pipeline.py`
- **Changes charts:** yes
- **Needs the owner:** —
- **Model:** Opus — code of another fork

SwiftF0 runs from 47 to 2094 Hz; above C6 its pitches are mostly harmonics
in screamed, distorted or breathy parts. Frames outside C2–C6 (65–1050 Hz)
get confidence 0. The other half of #334, and the cache:

- A note none of whose frames is left gets the pitch of the note before it.
  Here `create_midi_note_from_pitched_data` would make it a C4 (the fallback
  when every weight is 0); the confidence-weighted choice of #334 is here
  already, as `confidence_weighted_median_note`. The score calculator
  (`ultrastar_score_calculator.py`) keeps its C4, as upstream's does.
- The pitch tracks are cached (`<pitcher>_..._aligned_<key>.json`,
  `swiftf0_separated_<key>.json`): the names change, so a kept cache is not
  reused with the old confidences.

The zeroed frames also count as unvoiced in `unpitched_notes`, so that pass
changes too. The benchmark reads the sung pitch from the run's own pitch
cache (`SungPitch.from_pitch_json`): branch and baseline are both scored
against the baseline's pitch track (the benchmark learns that here, and
`docs/chart-benchmark.md` says which track it uses), or the pitch numbers move
for reasons other than the chart. `find_pitch_cache` takes the first pitch
file by name; with the new names it picks the main track by its name, not the
stem track. The pitch numbers decide, those of loud, screamed songs above
all.
`Segmentation/features.py` runs SwiftF0 for the segmentation model, which
was trained on the full range: it stays as it is.

### U12 · Line splitting tuned for the precision of its line starts

- **Status:** todo
- **Depends on:** U11, U13, U6, T6, S5
- **Areas:** `src/modules/Ultrastar/ultrastar_writer.py`, `pytest/modules/UltraStar/test_ultrastar_writer.py`, `pytest/test_chart_regression.py`, `pytest/fixtures/chart_regression/`, `docs/options.md`
- **Changes charts:** yes — the lines of the charts, not their notes
- **Needs the owner:** agrees to every benchmark run on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); decides on the comparison

MrDix's line splitting (U9) hits more of the line starts of the hand-made
charts, but adds lines where they have none. On the full set, against
`main-fa2cfbe`: `line_start_250_pct` 63.3 to 75.0 and `line_start_500_pct`
70.0 to 82.9, but `line_start_precision_500_pct` 77.0 to 67.0, and
`line_count_ratio` 0.97 to 1.24 (a line of 1678 ms against 1832 ms of the
hand-made charts). The owner keeps it and wants the precision won back
(2026-12-12).

- The thresholds of `_split_lines_at_pauses` are tried on the full set
  against the newest baseline (after S5, U13 and U6; `main-e343a84`, U9's
  own runs, had a precision of 67.0, `main-f85d488` 69.1): `_SPLIT_PAUSE_S` (0.25 s),
  `_SPLIT_LONG_LINE_S` (3 s), `_SPLIT_MIN_PIECE_S` (0.4 s) and
  `_SPLIT_MIDDLE_WEIGHT_S` (0.4 s), a few values each; the aim is `line_start_precision_500_pct` near 77 again,
  most of the gain of `line_start_500_pct` kept, and `line_count_ratio` near
  1. A run takes about 4 h, less with T6's jobs, so the values are chosen
  with the owner before each run. U12 comes after U13 and U6 (the owner's
  decision, 2026-12-19): #243 leaves out lines that are not sung and U6
  changes the pitches, so thresholds tuned before them would be tuned on
  other lines.
- MrDix's names and the shape of his code are kept: the constants change,
  or a rule is added; his tests are kept, with their numbers where they
  name a threshold.
- The notes do not change (the C1 copies keep their note lines).
- It is not offered to MrDix: no more offers (the owner's decision,
  2026-12-19; MrDix/UltraSinger#234 has had no answer).

Done when the owner has chosen values (or kept MrDix's) on the numbers, the
C1 copies and the docs match them (the "Line Splitting" section of
`docs/options.md` with the new thresholds and this fork's numbers, MrDix's
100-song figures named as his), and the full suite passes.

---

## Track R — Robustness and safety

### R1 · Failures that are reported, not only printed

- **Status:** done
- **Depends on:** C3, C4
- **Areas:** `src/UltraSinger.py`, `src/modules/post_processing.py`, `src/modules/lyrics_placement.py`, `src/modules/ProcessData.py`, `src/gui/widgets/queue_list.py`
- **Changes charts:** no
- **Needs the owner:** —

The pipeline goes on when a step fails, and that stays so. But each failure is
one printed line today, and a chart that came out worse for it is hard to
notice. Each failure (step, error, what was used instead) is kept in
`ProcessData`, listed in the settings info file and at the end of the console
output, and counted in the GUI queue's info line.

### R2 · Repository plugins pinned to a commit

- **Status:** done
- **Depends on:** S0
- **Areas:** `src/modules/repository.py`, `src/modules/repository_plugins.py`, `src/Settings.py`, `src/gui/settings_tab.py`, `README.md`
- **Changes charts:** no
- **Needs the owner:** decides whether an unpinned repository still works (with a warning) or is refused

`--repository_plugins` runs the code at the head of the repository's default
branch: the blob SHAs make sure the files arrive whole, not that the code is
the code the user looked at. A repository can be named with a commit or tag
(`owner/repo@<ref>`), and the commit used is shown and written to the info
file. Reviewed with `/security-review` in addition to the two reviews.

---

## Track N — New features

### N1 · Artist and title from the tags of the input file

- **Status:** done
- **Depends on:** C1, S3, T10
- **Areas:** `src/UltraSinger.py`, `src/modules/Audio/metadata_reader.py`, `src/modules/musicbrainz_client.py`, `src/Settings.py`, `src/modules/options.py`, `src/gui/settings_tab.py`, `src/gui/config.py`, `src/gui/ultrasinger_runner.py`, `pytest/modules/test_options.py`, `pytest/modules/test_musicbrainz_client.py`, `README.md` (`pyproject.toml`, `uv.lock` on the owner's yes to mutagen)
- **Changes charts:** yes — the song lookup can find other lyrics
- **Needs the owner:** whether mutagen becomes a dependency of its own (CLAUDE.md, "Dependencies")
- **Model:** Opus — code of another fork

A local file is looked up by its file name (`infos_from_audio_video_input_file`,
"Todo: Read ID3 tags"). `modules/Audio/metadata_reader.py` already reads the
tags, but only the GUI uses it; it stays the one reader of tags. The rules of
upstream #331: artist and title from the tags are the search terms when both
are there, the file name otherwise; when MusicBrainz finds nothing, each tag
there (artist, title, year, genre) is used instead. `search_musicbrainz`
says so (a field of `SongInfo`, so that its other callers keep working):
today it hands the search terms back as if they were a match. The
CLI gets mutagen only through `yt-dlp[default]`; ask the owner whether it
becomes a dependency of its own (CLAUDE.md, "Dependencies"). A new option
`--metadata_source auto|tags|musicbrainz` (default `auto`; `tags` skips the
lookup, `musicbrainz` ignores the tags for badly tagged files), in the GUI
with a tooltip.

Done (owner, 2026-12-27): the tags, then the file name. On 56 tagged songs of
the full set, the rules of #331 named ten worse than their file names (a CD
ripper's "Track 13", the artist twice) and none better, and five of them lost
their lyrics. So when nothing is found by the tags, a file name "Artist - Title"
is looked up too, and when neither is found, the file keeps this name and only
takes the year and genre of its tags. A name without an artist is not looked up
after the tags (a title alone could find any song), and one that only repeats
the artist and the title of the tags in another form ("03. Artist - Title",
"Artist - Album - 03 Title") is not kept: the tags name these files. A CD
ripper's "Track 13" counts as no title: the song database lists such songs, of
an "Unknown Artist". Both lookups together wait for a busy song database no
longer than one. mutagen is a dependency of its own (owner, 2026-12-23).

### N2a · Duet charts in the chart format

- **Status:** done
- **Depends on:** C1
- **Areas:** `src/modules/Ultrastar`
- **Changes charts:** no — no duet is made yet
- **Needs the owner:** —

The writer can write the parts `P1` and `P2` of a duet, and the parser reads
them, so re-pitching a duet chart keeps both parts.

### N2b · Duet charts in the benchmark tools

- **Status:** done
- **Depends on:** N2a
- **Areas:** `tools/compare_ultrastar.py`, `tools/chart_benchmark.py`
- **Changes charts:** no
- **Needs the owner:** —

The comparison and the benchmark compare a duet part by part.

### N2c · Two singers told apart

- **Status:** done
- **Depends on:** N2a, N2b, C4, S3
- **Areas:** `src/modules/duet.py`, `src/modules/Segmentation/lead_vocal.py`, `src/UltraSinger.py`, `README.md`
- **Changes charts:** yes — only with the new option, off by default
- **Needs the owner:** duet songs in the benchmark library (S1); decides on a diarization model that needs an account

Which singer sings each line, by speaker diarization (pyannote comes with
WhisperX; check whether its models need a sign-in), as an option that is off
by default. Today duet parts count as backing vocals.

### N2d · The singers of a duet told apart better

- **Status:** todo
- **Depends on:** N2c
- **Areas:** `src/modules/duet.py`, `tools/chart_benchmark.py`, `tools/compare_ultrastar.py`, `docs/experimental-features.md`
- **Changes charts:** yes — only with `--duet`, off by default
- **Needs the owner:** agrees to every benchmark run on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); decides whether `--duet` stops being experimental

N2c's `--duet` gave the right part to 85 to 94% of the sung time on duets of
clearly different voices, and to 60 to 68% on voices alike or singing
together (9 duets of the library, pyannote); without a Hugging Face token the
timbre clustering made a duet of one song in nine. This step tries ways to do
better, each measured on the same duets, and keeps what helps:

* A measure first: a tool that scores how much of the sung time has the right
  part against the reference, whichever way round P1 and P2 are (the benchmark
  scores part n against part n, which a swapped pair fails entirely), and a
  larger set of duets, with songs of two voices alike and songs with a choir.
* Parts by line, not by note: a vote over each lyric line or each run of notes
  between rests, so a note is not given to the other singer in the middle of
  a line.
* The settings of pyannote: exactly two speakers, the minimum length of a turn
  and of a pause, the segmentation threshold; diarizing the lead-vocal stem
  and the backing stem apart.
* A voice per note: the speaker embedding of each note against the two voices,
  in place of the turns of the diarization; the pitch range of each voice.
* Which singer is part 1: the main singer by sung time now; the singer of the
  first line, or the lower voice, for songs where both sing as much.
* The clustering fallback: its separation threshold (`MIN_SEPARATION`, not
  tuned) and the features (the speaker embedding in place of the MFCCs).

Keep the options that raise the share of the sung time with the right part
without making a one-voice song a duet, and drop the rest; document what was
tried and the numbers.

### N3 · Remote speech-to-text out of experimental

- **Status:** done
- **Depends on:** C3, S3, U8, U11
- **Areas:** `src/modules/Speech_Recognition/remote_stt.py`, `docs/remote-stt-design.md`, `docs/experimental-features.md`, `src/gui/settings_tab.py`, `src/modules/options.py`
- **Changes charts:** yes — only with `--remote_stt`
- **Needs the owner:** an API key of each provider for the benchmark runs; decides whether it stops being experimental

The design document still says "draft". Compare what is built with it, close
the gaps, and benchmark remote speech-to-text, with both providers (the
hosted model, the default since U11 and the GUI's preset, and the
OpenAI-compatible one, which a key of its own alone still keeps), against
local transcription on the CPU set. The benchmark also checks what the
help button of the GUI's Remote Speech-to-Text card says (the hosted model
gives the "best results in our tests"); when the numbers disagree, the help
text is corrected.

Done (owner's decisions, 2026-12-20): the hosted model only, on the GPU PC's
full set (99 songs) at default settings, not the CPU set, and no run of the
OpenAI-compatible provider (no key). It was asked for 13 songs, used for 8;
median chart agreement 71.3 -> 70.8 (mean 69.4 -> 69.0), median lyrics
agreement unchanged at 68.4. The help
text and the docs say so; remote speech-to-text stays experimental. The run
with the lyrics lookup off is N3b.

### N3b · Remote speech-to-text benchmarked with the lyrics lookup off (optional)

- **Status:** todo
- **Depends on:** N3
- **Areas:** `docs/remote-stt-design.md`, `docs/experimental-features.md`, `src/gui/settings_tab.py`
- **Changes charts:** no — benchmark runs and text only
- **Needs the owner:** agrees to the session on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); a Gemini key; whether the numbers change what the help says

N3's runs ask the hosted model for 13 of 99 songs, because found lyrics
align for the rest. Two full-set runs with `--disable_lyrics_lookup`, one
without and one with `--remote_stt` (the hosted model), test the
transcriber itself on the current code, as the earlier 100-song measurement
did. Expect most songs to ask the model: a free key may be refused when
the service is busy (N3: 5 of 13 requests failed), so use a key that is
paid or retry the failed songs. Correct the help text and the docs where
the numbers differ from those in them.

### N4 · Progress in long steps

- **Status:** done
- **Depends on:** C4
- **Areas:** `src/modules/Midi/midi_creator.py`, `src/modules/Ultrastar/ultrastar_parser.py`, `src/modules/Audio/vocal_chunks.py`, `src/gui/ultrasinger_runner.py`
- **Changes charts:** no
- **Needs the owner:** —

The "todo: Progress?" places get progress output. The GUI finds its stages
in the console lines (`_detect_stage`): the lines it looks for stay.

### N5a · Romanized lyrics for Cyrillic and Greek, in a second chart

- **Status:** done
- **Depends on:** —
- **Areas:** `src/modules/romanization.py`, `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `tools/chart_benchmark.py`, `src/gui/settings_tab.py`, `src/gui/config.py`, `src/gui/ultrasinger_runner.py`, `README.md`
- **Changes charts:** no — the chart stays as it is; the option `--romanize` (off by default) writes a second file
- **Needs the owner:** —

USDX shows one text per note and has no tag for a second line, and its
bundled fonts cover few scripts. With `--romanize` a second chart
(`<name> [romanized].txt`) is written next to the first: the same notes and
timing, the lyrics in Latin letters. This step makes the module, the option
and the second file, with letter tables for Cyrillic (Russian, Ukrainian,
Belarusian, Bulgarian, Serbian, Macedonian) and Greek in the spelling the charters of the library
use; text in the Latin script is left as it is.

### N5b · Romanized lyrics for Japanese

- **Status:** done
- **Depends on:** N5a
- **Areas:** `src/modules/romanization.py`, `pyproject.toml`, `uv.lock`, `README.md`
- **Changes charts:** no
- **Needs the owner:** the romanization library (`cutlet` or `pykakasi`, CLAUDE.md "Dependencies"); the CPU run that scores it against the romaji of the library songs

Kana and kanji to romaji, a syllable to each note. The reading of a kanji
depends on the word: scored against the roughly 1700 Japanese songs of
`songs/own`, whose lyrics are romaji already.

### N5c · Romanized lyrics for Chinese and Korean

- **Status:** done
- **Depends on:** N5a
- **Areas:** `src/modules/romanization.py`, `pyproject.toml`, `uv.lock`, `README.md`
- **Changes charts:** no
- **Needs the owner:** the libraries (`pypinyin`, a Korean romanizer; CLAUDE.md "Dependencies")

Chinese as pinyin with tone marks, Korean as Revised Romanization, the way
the library's charters write them.

### N5d · Romanized lyrics for Thai, Arabic, Hebrew and Indic scripts

- **Status:** done
- **Depends on:** N5a, T10
- **Areas:** `src/modules/romanization.py`, `src/modules/Speech_Recognition/phoneme_word_starts.py`, `pyproject.toml`, `uv.lock`, `README.md`
- **Changes charts:** no
- **Needs the owner:** the choice between `uroman`, an LLM and the audio's phonemes (a test run on the library's songs); a generic romanization for every other script

These scripts have no fixed singing spelling, and Arabic and Hebrew leave
the vowels out. The phoneme model of `phoneme_word_starts.py` hears the
vowels; a test on four clips found Thai close to the charters' spelling, and
the model drifting into Mandarin sounds in places. Every script USDX cannot
display gets a romanization.

Done (owner, board #284 and 2026-12-19): `uroman` for every script without a
romanization of its own, a note at a time; no LLM; the phoneme vowels for
Arabic and Hebrew moved to N5f, the library having no song in them.

### N5e · Japanese kanji read in their sentence (`cutlet` against `pykakasi`)

- **Status:** done
- **Depends on:** N5b, T10
- **Areas:** `src/modules/romanization.py`, `pytest/modules/test_romanization.py`, `docs/experimental-features.md`
- **Changes charts:** no (only the text of the optional romanized twin chart; the chart itself stays byte-identical)
- **Needs the owner:** whether `cutlet` and a dictionary (`unidic-lite`, about 50 MB as a wheel and 250 MB installed, or the full `unidic`, about 1 GB) become dependencies and `pykakasi` leaves them (CLAUDE.md, "Dependencies"): the owner agrees to the test before it runs and decides on its result

N5b reads kanji with `pykakasi`, which gives one reading to each word without
its sentence: on the hand-made sample of 40 lines (`JAPANESE_LINES`) it
misses 5, all of them readings of common lyric words (`君` is `kun`, `愛し`
`itoshi`, `夏の日` is read `natsu no nichi` where it is sung `natsu no hi`, `明日は` keeps `ha`). `cutlet` (MIT, on
`fugashi` and a MeCab dictionary) reads a word in its sentence: in a trial
outside the repository it got all five right, but reads `明日` as `asu` and
`私` as `watakushi` (the written readings, where songs sing `ashita` and
`watashi`) and needs its dictionary.

What can be done, to be measured in this order:

1. Fix the miss that is the code's own: `pykakasi` joins the `は` of `明日は
   きっと` to the kana after it (`はきっと`), and the particle rule, which looks
   only at the end of a word, never sees it; it has to find a `は` or `へ`
   that starts a word after a kanji word.
2. Run `cutlet` next to `pykakasi` on the sample and on more lines (the sample
   grows to about 100, hand-made, including lines whose sung reading differs
   from the written one); score both, and the mix: `cutlet`'s word and
   reading for the sentence, a small table of lyric readings (`明日` as
   `ashita`, `私` as `watashi`) over it.
3. If `cutlet` wins by a margin worth its dictionary, it replaces `pykakasi`
   as the reader of kanji (the kana, small kana, `っ`, `ー`, particle and
   note-sharing code of N5b stays), `pykakasi` goes out of the dependencies,
   and the CLI help and docs say which is used. If not, only the table and
   the fix of item 1 are kept.
4. Whatever remains wrong stays in the documentation's list of known
   misreadings. The chart's own audio is not used to choose a reading: the
   phoneme model of N5d could, but only for a hand-picked few songs, and that
   is a step of its own if the owner wants it.

Done when the sample's score is in the pull request for both readers, the
choice follows it, and the suite passes.

### N5f · Arabic and Hebrew with their vowels, from the audio's phonemes

- **Status:** done
- **Depends on:** N5d
- **Areas:** `src/modules/romanization.py`, `src/modules/Speech_Recognition/phoneme_word_starts.py`, `pytest/modules/test_romanization.py`, `docs/experimental-features.md`, and for a new option: `src/modules/options.py`, `src/Settings.py`, `src/UltraSinger.py`, `src/gui/settings_tab.py`, `src/gui/config.py`, `src/gui/ultrasinger_runner.py`, `docs/cli-reference.md`
- **Changes charts:** no
- **Needs the owner:** a few Arabic and Hebrew songs (kept outside the repository, like the library; it has none) and the CPU test run on them (CLAUDE.md, "Benchmarks are asked for"); whether the vowels are kept as an option after the measurement

N5d romanizes these scripts with `uroman`, which writes the consonants only
(`مرحبا` is `mrhba`), as the scripts do. The phoneme model of
`phoneme_word_starts.py` hears the vowels. A test on four clips found Thai
close to the charters' spelling and the model drifting into Mandarin sounds in
places. Measure on the supplied songs whether the vowels it hears, put into
`uroman`'s consonants note by note, read better than the consonants alone; keep
it as an option of `--romanize` only if they do, and say so in the docs
otherwise.

Done when the measurement is in the pull request and the choice follows it.

Done (owner, 2026-12-25): kept as the experimental option `--romanize_vowels`.
Measured on two songs with their vowels taken out of the Latin charts and ten
Persian lines written in the Persian script (numbers in
docs/experimental-features.md); the Hebrew script itself is unmeasured.

### N6a · A song from a Deezer link

- **Status:** done
- **Depends on:** C5
- **Areas:** `src/modules/Audio/streaming_platform.py`, `src/modules/Audio/video_platform.py`, `src/modules/musicbrainz_client.py`, `src/UltraSinger.py`, `src/modules/common_print.py`, `pytest/modules/test_musicbrainz_client.py`, `pytest/test_UltraSinger.py`, `pytest/test_UltraSinger_cli.py`, `README.md`
- **Changes charts:** no — inputs that work today stay byte-identical (C1); a Deezer link is a new input: its check is the matching test, its charts are benchmarked in N6c (owner, board #97: the reference charts fit the library's own audio, not YouTube's)
- **Needs the owner:** the matching test: its list of Deezer links (kept outside the repository, like the library) and its run

A Deezer track link as input (`-i`), on the command line; the GUI gets a
place for links in N6b. The link names the song: Deezer's public API (no
key) gives artist, `title_short` (the title without "Remastered 2011" and
the like), duration, ISRC and album cover. No audio comes from Deezer and
nothing is decrypted — the audio of a streaming service is protected, and
taking it from there breaks its terms and the law against circumventing copy
protection. The audio comes from YouTube Music, then YouTube, through yt-dlp
(`music.youtube.com/search`; candidates listed flat, only the one taken
extracted fully; `--cookiefile` and the PO token as for a video link). A
candidate is taken when `titles_match` holds for the title, the artist
matches (a "Topic" channel through `artist_from_channel` first), it is no
live take (`is_live_title`) and its length is within 3 seconds of the
track's. One that fails to download (blocked in the country, age-restricted,
members only) gives way to the next. YouTube shows no ISRC; it finds the
recording in MusicBrainz (`get_recordings_by_isrc`, through the throttled
requests of `musicbrainz_client`; of several recordings the one of the
track's length, its earliest official release by `_year_of` and
`_is_official`; the genres need a second request with the tags). Its year
and genre come first and `find_song` fills what it lacks; an unknown ISRC
(404) falls through to `find_song` as today, Deezer's album date last (wrong
for compilations). Artist, title and cover are Deezer's;
`download_from_video_platform` takes them as a parameter instead of reading
them from the video's title; without it, a unit test shows, it gives today's
`MediaInfo` (C1 runs no video link). The run says which video it took. When
nothing matches, an `InputError` names what was searched and asks for the
audio as a local file; it never falls back to a video that may be another
version. Links: with or without `www.` and a language
(`deezer.com/<lang>/track/<id>`), query parameters dropped; short links
(`link.deezer.com/s/…`) resolved — first checked with a real link whether
they redirect or serve a page that carries the target — and only
`deezer.com` paths accepted; the old `deezer.page.link` and `dzr.page.link`
links (Firebase, shut down in 2025) end with an `InputError`, not a hang.
Artist, podcast and episode links end with an `InputError`, album and
playlist links too until N6b: the Deezer branch of `InitProcessData` comes
before its `is_url()` branch, and `is_url()` keeps its meaning. Deezer
answers errors with HTTP 200 and an `error` object (800 no data, 4 quota):
the body is checked. The help of `-i` and the README's input section name
the link. The tests replay the answers of the API and the search from
fixtures with made-up songs; no test goes online. Web requests through
`urllib.request`, as `llm_corrector.py` does: no new dependency. The
matching test counts how often the right recording is taken on a
hand-checked list of links; its count (no song names) goes into the pull
request, nothing else of it into the repository.

### N6b · A Deezer playlist or album into the queue

- **Status:** done
- **Depends on:** N6a
- **Areas:** `src/modules/Audio/streaming_platform.py`, `src/gui/link_reader.py`, `src/gui/main_window.py`, `src/gui/queue_manager.py`, `src/gui/widgets/sidebar.py`, `src/gui/widgets/queue_list.py`, `pytest/gui/test_queue_links.py`, `README.md`
- **Changes charts:** no — each song is converted as its track link (N6a)
- **Needs the owner:** —

Links reach the queue today only from the browser tab, which knows YouTube
links (`_VIDEO_URL_RE`), and the drop zones take only local files. The GUI
gets a place for links (a field "Add link", and text links dropped on the
queue): a Deezer track link is one queue item, a public playlist or album
link one item per track, each a track link that N6a converts. The tracks are
read in a worker thread, page by page (`next`), within Deezer's rate limit
(about 50 requests in 5 seconds). A track without a matching video is marked
in the queue with N6a's message and the others go on; a private or deleted
playlist (Deezer's `error` object) gives a message instead of items.
`_run_next` no longer logs "No video ID … falling back to yt-dlp" for an
item that is no YouTube video. The CLI takes one song: a playlist or album
link as `-i` ends with an `InputError` that says to use the GUI. The
README's part on the GUI says so.

### N6c · A local file with a streaming link for its metadata

- **Status:** todo
- **Depends on:** N6a, N1, S3
- **Areas:** `src/UltraSinger.py`, `src/modules/Audio/streaming_platform.py`, `src/Settings.py`, `src/modules/options.py`, `src/gui/settings_tab.py`, `src/gui/settings_dialog.py`, `src/gui/config.py`, `src/gui/queue_manager.py`, `src/gui/queue_file.py`, `src/gui/ultrasinger_runner.py`, `pytest/modules/test_options.py`, `tools/chart_benchmark.py`, `pytest/tools/test_chart_benchmark.py`, `docs/chart-benchmark.md`, `docs/benchmark-library.md`, `README.md`
- **Changes charts:** yes — only with `--streaming_url`
- **Needs the owner:** the Deezer links of the CPU set (kept in the library, outside the repository) and the benchmark run

The way on when N6a finds no video: `-i song.flac --streaming_url <link>`
takes artist, title and cover from Deezer and the rest as N6a does, instead
of the file's tags and name (N1's order otherwise); `--metadata_source` (N1)
decides whether MusicBrainz is asked after it. It also takes a video link as
`-i`, so a video chosen by hand keeps Deezer's metadata (N6d); with
`--video_url` too, the metadata is Deezer's. With an UltraStar `.txt` as
`-i`, the option ends with an `InputError`. The error of N6a names the
option. In the GUI it is a setting of the one song with a tooltip (like
`lyrics_text`, in `PER_SONG_ONLY`), never a value for the whole queue; an
imported queue file never sets it (the README's rule for settings that name
a web address). The benchmark (board #97; N6a's charts are benchmarked
here): the CPU set's local audio with the Deezer link of each song, against
the baseline. The links are kept in the library (`streaming-links.csv`:
folder, link), outside the repository; `chart_benchmark.py convert` passes a
song's link as `--streaming_url` only with a new option (`--streaming-links
<csv>`, read by the song's folder at convert time, so a baseline's workdir
is reused and its label runs without links), and the pages of the library
and the benchmark say so.

### N6d · The match of a streaming link shown and chosen in the GUI

- **Status:** todo
- **Depends on:** N6b, N6c
- **Areas:** `src/gui/queue_manager.py`, `src/gui/queue_tab.py`, `src/gui/models.py`, `src/gui/queue_file.py`, `src/gui/ultrasinger_runner.py`, `src/modules/Audio/streaming_platform.py`, `README.md`
- **Changes charts:** no — a chosen video is converted as `-i <video> --streaming_url <link>` (N6c)
- **Needs the owner:** —

The GUI shows the candidates of a streaming link (title, channel, length and
its difference from the track's; searched in a worker thread) and the user
confirms one or picks another before the conversion starts; for a playlist
(N6b), only the tracks whose match is not certain are asked about. The
choice is kept with the queue item (`QueueItem`, the queue file) and goes to
the CLI as `-i <video> --streaming_url <link>`. When no candidate fits, it
asks for a local file at once and keeps the link for its metadata. The
README's part on the GUI says so.

### N7a · Songs in more than one language: what goes wrong

- **Status:** done
- **Depends on:** C3, N5d
- **Areas:** `tools/chart_benchmark.py`, `tools/compare_ultrastar.py`, `docs/experimental-features.md`
- **Changes charts:** no
- **Needs the owner:** which songs of the library to use (kept outside the repository; ask before any check of it) and every benchmark run (CLAUDE.md, "Benchmarks are asked for")

A song has one language today: `--language`, or one detected for the whole
song. The transcription, the word alignment, the syllable splitting, the
check of synced lyrics, the phoneme word starts and the chart's `#LANGUAGE`
all use it, so the lines of another language are likely read and timed worse.
Convert a few mixed songs (such as one tagged Persian and largely English;
also two languages in Latin letters, and two scripts) and measure,
line by line against the reference, what each step gets wrong in the other
language: words, word starts, syllable splits, which synced lyrics are
rejected, what `#LANGUAGE` should say, and what `--romanize` writes.

Done when the numbers per step are in the pull request and `steps.md` says
what N7b does about each, the step that loses most first.

### N7c · The language of a mixed song, and lyrics in two languages

- **Status:** todo
- **Depends on:** N7a
- **Areas:** `src/UltraSinger.py`, `src/modules/lyrics_placement.py`, `src/modules/ProcessData.py`, `src/modules/Speech_Recognition/text_language.py`, `src/modules/Ultrastar/coverter/ultrastar_txt_converter.py`, `tools/mixed_language_benchmark.py`, `pytest/`, `docs/lyrics.md`, `docs/chart-benchmark.md`
- **Changes charts:** yes — for songs whose unsure guess the transcription does not share and for songs in two languages; every other song stays byte-identical
- **Needs the owner:** decides on the comparison. Decided (2026-12-27): the fifth and the larger part of rule 2, rules 3 and 4, the chart gate and its run; what is marked as this step's is not

The first part of N7b as a step of its own (owner, 2026-12-27), as it gains the
most and needs no new model: 408 words more are right in three of N7a's ten
songs, which takes all ten from 60 to 74 %. That is what their runs with
`--language en` and the same lyrics gave.

1. **An unsure guess gives way to the transcription.** With synced lyrics found
   before the transcription, and when neither `--language` nor the video
   platform names it, the song's language is Whisper tiny's guess
   (`lyrics_placement.py`). The transcription that then checks the line times
   detects one too, but `_words_to_check_synced_lyrics` drops it. A guess under
   `CONFIDENT_AUDIO_LANGUAGE` gives way to it, as every guess does when the
   transcription comes first. This step's own exception, not the owner's: it
   stays when the lyrics speak against the other language, that is, when that
   language can be told (below) and under a fifth of their words are in its
   lines. So lyrics that were kept with the guess pass rule 2 with the new
   language too. 17 songs had such a guess (four of N7a's ten, 13 of the 99 of
   the full set), and in six of them the transcription names another language:
   two take it today already, two of N7a's gain 63 and 198 right words, an
   English song of the full set that is converted as Japanese today (its words
   in single letters) becomes English, and a Finnish one that the transcription
   calls English stays Finnish by the exception. When no transcription checks
   the lyrics (`--disable_synced_lyrics_check`), the guess stays.
2. **Lyrics in two languages stay.** `check_lyrics_language` leaves lyrics out as
   those of another version of the song when their words say another language
   than the sung one. They stay when at least a fifth of their words are in
   lines of the sung language (owner): in the one song of N7a that lost its
   lyrics (194 words) it is a quarter, in one of the full set 27 %. The texts of
   the full set's songs, each taken for lyrics of a song sung in another
   language, stay under a fifth but for two English ones that do have Spanish
   lines (21 %). When the larger part of the lyrics is in a script that the sung
   language's model does not read, they are aligned in the language of that part
   (owner), unless `--language` names one: a Korean song of N7a whose lyrics are
   two thirds English has 1 right word aligned in Korean and 225 in English. A
   part whose language is not told changes nothing: Japanese lyrics in Latin
   letters are left out when they are taken for English (as in one song of the
   full set) and else aligned in Japanese, as today.
3. **`#LANGUAGE` as a charter names it** (owner). The language the words are
   aligned in is not always the song's: that Korean song is aligned best as
   English. A mixed song's chart names the language that is not English as soon
   as a quarter of the words is in its lines, else the one with the most words.
   That is what the charters wrote in 8 of N7a's ten songs (most words alone: 6;
   the language they are aligned in: 5). It is one language, as in practically
   every chart. Of two that are not English it is the one with more words, and
   `--language` is written as the user gave it (both this step's, not the
   owner's). All other steps go on in the language the words are aligned in: the
   header gets a field of its own, and `tools/mixed_language_benchmark.py`,
   which takes the language of a conversion from `#LANGUAGE`, reads it from the
   log, and from `#LANGUAGE` when the log does not say it (older runs, songs in
   one language).
4. **Told in the log and the settings info file** (owner): the languages of a
   mixed song, their shares and the one it is aligned in. Nothing in the GUI.

Rules 1 and 2 count the words of the found lyrics, 3 and 4 those of the chart.
How they are counted is this step's, not the owner's, and may change as long as
the numbers here hold:

- A line is in the language of its script, else in the one it has the most
  function words of (`text_language.py` has them for 12 languages); without any,
  or with as many of two, it is unclear and counts in the total only. It counts
  with its words, two letters of a script without spaces as one.
- `_script_language` tells Japanese, Chinese, Korean and Cyrillic. To add: Greek,
  Hebrew and Thai, and Arabic letters. Lines in Cyrillic or Arabic letters are in
  the song's language when that is written so; else all of them together are told
  by the first of these that has a letter in them: Belarusian (`ў`), Ukrainian
  (`і ї є ґ`), Serbian (`ђ ј љ њ ћ џ`), Russian (`ы э ё`), Bulgarian (`ъ`); Urdu
  (`ٹ ڈ ڑ ں ے`), Persian (`پ چ ژ گ`), Arabic (`ة ى إ`). Without any, their
  language is not told, and they count in the total only: an accepted limit.
  (N7a's Persian is told so, its Bulgarian is not, a short part without an `ъ`.
  With 19 and 24 % of the words of their charts both stay under the quarter.)
- Another language than the song's counts when it is told by its script, or when
  its lines together are clearly in it (`detect_text_language`: from 30 words
  on). Sounds such as "oh" are in none, and languages that `_same_language`
  takes for one count as one.

A first version of this gave the 8 of ten above, and on the 99 songs of the full
set the `#LANGUAGE` of today: five of them have a second language (16 to 23 %),
the others are given none (without the last rule 47 were, one with 16 % of
English for its "oh").

The chart gate (owner, 2026-12-27) is not the full set, but the songs of it that
this step changes, by the logs and charts of its last full run (the English song
of rule 1 and the one of rule 2), together with N7a's ten. The owner agreed to
this run on the GPU PC (well under an hour); it is compared with N7a's numbers
(`tools/mixed_language_benchmark.py score`) and with that full run.

Done when N7a's ten songs have about the 2258 right words (of 3064) of the runs
named above, the two songs of the full set are better, and the rules, applied to
the logs and charts of the last full run, change no other song.

### N7b · Each line of a mixed song in its own language

- **Status:** todo
- **Depends on:** N7c
- **Areas:** `src/modules/lyrics_placement.py`, `src/modules/Speech_Recognition/`, `src/modules/romanization.py`, `src/modules/Segmentation/`, `src/modules/Refinement/ptakf_refit.py`, `src/modules/post_processing.py`, `src/modules/Ultrastar/`, `src/UltraSinger.py`, `pytest/`, `docs/experimental-features.md`, and for a new option: `src/modules/options.py`, `src/Settings.py`, `src/gui/settings_tab.py`, `src/gui/config.py`, `src/gui/ultrasinger_runner.py`, `docs/cli-reference.md`
- **Changes charts:** yes — for songs of more than one language; a song of one language stays byte-identical
- **Needs the owner:** whether the languages are found by themselves or named by the user; a new model or dependency, if one is wanted (CLAUDE.md, "Dependencies"); every benchmark run

The owner (2026-12-25) wants each step of the program not to get confused by
several languages and still to work well. So every step that depends on the language takes it line by line (or finer,
where N7a finds that lines mix too) in place of one for the song, so none of
them is confused by a second language. As N7a's numbers say; a part that does
not pay is left out only with the owner's yes, and one too large becomes a
step of its own. `#LANGUAGE` is one header for the whole chart.

N7a converted ten mixed songs (3064 words) as usual and once in each of their
languages with the same lyrics (`tools/mixed_language_benchmark.py score`).
Right, that is in the chart and within 0.25 s of the reference, were 86 % of
the words in the language the conversion took, 27 % of those in the other one,
60 % of all. The others: 536 on lines more than 1 s off, 326 missing, 157 off
by less or by themselves, 130 split into single letters, 65 inside a longer
note. N7c takes what gains the most, the song's language and lyrics in two
languages; its run of the ten songs is what these parts are measured against,
the one that gains most first, each on its own:

1. **Lines kept at their time, and aligned in their own language** (345 of the
   words left after N7c are on lines more than 0.25 s off). Where a line is in
   a language the model does not know, the path can lose its place, and all
   lines after it slide, in both languages, by up to 30 s. The lines far from
   their LRC times are held there only when the path loses at most `HOLD_LOSS`
   per held line by it, all of them or none (`_held_lines` in
   `lyrics_alignment.py`): of 23 lines not at theirs in one run, 2 moved. The
   offset of the LRC times comes from the path too: in one run lines that had
   slid made it 5 s too late, and 53 of 81 lines stand there. To try, each by
   itself: lines that the transcription confirmed are held whatever that costs,
   and each line is aligned within its window by the model of its own language.
   That the second pays is not shown yet: converted in the other language as a
   whole, its lines got better in four songs (Persian from 23 to 91 % within
   0.25 s) and worse in two, where the path slid. One model for all languages
   would be a new one (ask the owner). U14 brings another aligner: after it,
   N7a's runs are made again first.
2. **Text split by its script, not by the song's language** (about 200 words in
   two songs). `LANGUAGES_WITHOUT_SPACES` goes by the song: in one taken for
   Chinese or Japanese every letter of an English word is a note, in one taken
   for English a whole Japanese or Chinese phrase is.
3. **`--romanize` by the language of the line**: a song aligned as English has
   half of its Persian notes written otherwise than one aligned as Persian. The
   other languages came out the same in these songs, but need not: a Japanese
   word in kanji alone is read as Chinese, and letters such as the Ukrainian "г"
   and the Bulgarian "ъ" are written by the language of the song.

No loss was found in the syllable splitting (the same share of words is right
in every run, whatever its language, but for part 2). The transcription hears
the other language worse (64 against 88 % of the words), which costs words
only where the lyrics lack them, and confirms fewer lines. `#LANGUAGE` stays
what N7c makes it, whatever language a line is aligned in.

Done when the mixed songs of N7a score better than after N7c, and songs of
one language are unchanged.

### N8a · The conversion on another PC, over SSH

- **Status:** todo
- **Depends on:** S2, C7, N6a
- **Areas:** `src/modules/remote_conversion.py` (new), `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/errors.py`, `pytest/modules/test_remote_conversion.py` (new), `pytest/modules/test_options.py`, `docs/remote-conversion.md` (new), `docs/cli-reference.md`, `README.md`
- **Changes charts:** no — without the option nothing changes; with it the chart is the one the PC writes
- **Needs the owner:** agrees to the SSH sessions of the test on the GPU PC, and to an UltraSinger installed there in a folder of its own (never `~/UltraSinger-bench/repo`, which the benchmark tool resets)

For a laptop without a capable GPU (owner, 2026-12-25: SSH, no server of our
own): `--remote_host <user@host>` runs the whole conversion in the
UltraSinger installed on that PC (`--remote_folder` says where) and brings
only the finished song folder back. The PC runs Linux, the laptop any system.
Not the remote speech-to-text (N3), which gets only the text from a service.

- The system's `ssh` and `scp`: no new dependency, no `rsync` (Windows has
  none). `BatchMode=yes`, so nothing waits for a password; the host key is
  checked as always; a host that starts with `-` is refused.
- One fixed command starts the PC's side. The arguments and the keys (also
  those the CLI reads from its environment) go to it as data on stdin, never
  in a command line. Its console lines come back as they are printed, so the
  GUI's stages work; paths of the PC in them become those of the laptop, with
  the final name of the song folder there (the GUI opens the folder they name).
- Each job has a folder of its own on the PC, removed at its end. When the
  connection ends (a cancel, a killed laptop process, a lost network, noticed
  by a keepalive) the PC's side ends its whole process group and removes the
  folder: the GUI may kill the CLI outright (on Windows it always does), so the
  laptop's side cannot be relied on to do it.
  A lost connection fails the song; taking it up again is not part of this.
- A local input is uploaded under its own name (artist and title may come
  from it), with the lyrics file next to it (`Song.lrc`, `Song.txt`:
  `sidecar_lyrics`), an UltraStar `.txt` with the files it names. A link is
  downloaded by the PC (the docs page says that for full quality a PO-token
  provider has to run there); a file the GUI's browser has downloaded is a local input.
- Every option that names a path is marked in the option table as uploaded
  (`--lyrics_file`, `--lyrics_sources_dir`, `--cookiefile`,
  `--segmentation_model`, `--pitch_context_model`, `--chart_confidence_model`,
  and `--whisper_align_model` when it names a local folder), replaced (`-i`,
  `-o`) or left to the PC (`--ffmpeg`, `--musescore_path`, `--cache_folder`);
  a test fails for one without a mark. The laptop's default folder of lyrics
  sources (`~/.ultrasinger/lyrics_sources`) is uploaded like a named one.
  `--interactive` with `--remote_host` is a `UsageError`.
- The result is copied into a temporary folder and moved into place when it
  is complete; a song folder that is there already is treated as in a local
  run.
- An error of its own for each: PC offline, login refused, host key unknown,
  no UltraSinger in the folder, another version than the laptop's (both are
  named), and most of the GPU's memory in use (with a way to start anyway).
- It starts before the requirements are checked and any model is loaded, and
  its module imports no PyTorch, a first part of a light install
  (`UltraSinger.py` itself imports the heavy modules at its top).

Done when a song converted from the laptop gives the same chart as the same
command run on the PC, a cancel leaves neither process nor job folder there,
names with spaces and non-ASCII letters work, and the docs page says how to
set up the PC.

### N8b · The conversion on another PC in the GUI

- **Status:** todo
- **Depends on:** N8a
- **Areas:** `src/gui/settings_tab.py`, `src/gui/config.py`, `src/gui/ultrasinger_runner.py`, `src/gui/queue_manager.py`, `src/gui/queue_file.py`, `src/modules/options.py`, `pytest/gui/`, `docs/gui.md`, `docs/remote-conversion.md`
- **Changes charts:** no
- **Needs the owner:** agrees to the SSH sessions of the test on the GPU PC

A settings card "Convert on another PC" with a switch, the host and the
folder, tooltips, and a button "Test connection" that runs in a worker thread
and shows N8a's errors as they are; for a PC whose GPU is in use it offers
N8a's way to start anyway. The per-song settings, which use the same form, do
not show the card. The queue starts the local CLI as today,
with `--remote_host`, so the console, the stages, the cancel and the finished
song's folder keep working. The setting is for the whole queue, never for one
song, and an imported queue file never sets it (`_GLOBAL_ONLY` in
`queue_file.py`): it would send songs and keys to someone else's PC.

Done when a queue with a local file and a link is converted on the PC from
the GUI, one song cancelled in between, and the songs open from the queue
like local ones.

---

## Track V — Models trained on the library

Models trained on the owner's own song library. They derive from it: they
stay outside the repository, like the library.

### V1 · Segmentation and pitch context models from the training pool

- **Status:** todo
- **Depends on:** S3, U11
- **Areas:** `docs/segmentation-model.md`, `docs/pitch-context-model.md`
- **Changes charts:** no — the models are opt-in (`--segmentation_model`, `--pitch_context`); the defaults and the C1 copies stay as they are. Using them as a default would be a step of its own, with the chart gate.
- **Needs the owner:** agrees to every session on the GPU PC (what runs, about how long, which folder; CLAUDE.md, "Benchmarks are asked for"); decides what is trained next after the benchmark

The two models the plan's tools can train, from the training pool as it stands (about
1300 songs) on the GPU PC (`~/UltraSinger-bench/library/training-pool/`). The
pool excludes the benchmark songs (`docs/benchmark-library.md`, "Training");
no song is added to it in this step. The chart confidence model is not part
of it: it trains from benchmark output, not from the pool.

- When to run it: after U11, so that the segmentation model is trained and
  benchmarked against the pipeline that relies on it (MrDix's #238 makes it
  decide the notes without lyrics, and touches `src/modules/Segmentation/`).
  Before the first extract, read #238's diff for a change of what `extract`
  writes: if it changes, an extract run before U11 is lost. U3 to U6 change
  charts, not what the models learn from (the extract runs its own SwiftF0
  over the full range, and the pitch context model works out its scale from
  the notes itself, not from the detected key). U3 to U5 were merged without
  a baseline of their own, which S5 makes: the benchmark below is against
  S5's baseline or a newer one, so V1 waits for S5 before it (the extract and
  the training do not).
- Before anything: the name check of `docs/benchmark-library.md` (no folder
  of `training-pool/` has the name of one of `full-set/` or `cpu-set/`).
- `tools/train_segmentation.py extract` on the pool, on the GPU PC (about
  20-40 s per song, so 7-14 hours for the pool: a night or a little more; free GPU memory
  checked first). `extract` continues where it stopped when it is run again,
  and skips the charts UltraSinger made, so fewer than 1295 songs may be
  usable; `--limit N` takes only the first N songs, for a first trial.
- `train_segmentation.py train` (about 30 minutes on the GPU for 1000 songs), then `train_pitch_context.py` (CPU, a few
  minutes) from the same extract.
- The model files stay outside the repository, on the GPU PC in the folder
  the owner names for each run. They derive from the library.
- The benchmark of both models on the full set, against the newest baseline
  (`docs/benchmark-baseline.md`), on the GPU PC; the overall numbers go into
  the pull request.
- The recipe goes into the two model pages: the sizes, the times, the
  held-out numbers and the benchmark comparison, never song names.

Done when both models are trained and benchmarked (against S5's baseline or
a newer one), their pages hold the
recipe and the numbers, and the owner has the comparison to decide what to
train next (more songs from `songs/own`, in chunks, or another model).

### V2a · Tables to train the chart confidence model from

- **Status:** todo
- **Depends on:** V1
- **Areas:** `src/UltraSinger.py`, `src/Settings.py`, `src/modules/options.py`, `src/modules/Confidence/`, `tools/chart_benchmark.py`, `tools/confidence_tables.py`, `pytest/modules/Confidence/`, `pytest/modules/test_options.py`, `pytest/tools/test_chart_benchmark.py`, `pytest/tools/test_confidence_tables.py`, `docs/chart-confidence.md`, `docs/chart-benchmark.md`
- **Changes charts:** no — the features are written next to the chart only when the benchmark asks for them
- **Needs the owner:** agrees to the test run with V1's model on the GPU PC (CLAUDE.md, "Benchmarks are asked for")

MrDix's chart confidence (#230, U1) rates a chart only with a segmentation
model and a trained `chart_confidence.npz`, and #238's notes without lyrics
(U11) act only with a segmentation model. No model is shipped, no model
repository is set by default, and this fork has trained no confidence model
of its own (V1 leaves it out). `tools/train_chart_confidence.py` does not
read charts: it takes two tables (`--songs`, `--lines`) of the features the
conversion computes for a chart (`modules/Confidence/features.py`) with their
targets, and "no tool builds the tables yet" (`docs/chart-confidence.md`,
"Training").

- The conversion writes the features it rates a chart with to a file next to
  the chart when a setting of the benchmark asks for it (not in the help, as
  T6's), also without a confidence model; `convert` keeps the file. The
  features need the frames of a segmentation model
  (`chart_confidence.estimate`, `features.chart_features`), so they are
  written only with one: V2a comes after V1, whose model its run uses.
- A tool (`tools/confidence_tables.py`) builds `songs.npz` and `lines.npz`
  from a benchmark run: the
  features, `chart_agreement_pct` per song and the F1 per line against the
  reference charts, the fold of each song, as `docs/chart-confidence.md`
  describes the tables.
- Tests with made-up charts and frames; the tool refuses to write into the repository,
  as the other library tools do; the training page says how the tables are
  made.

Done when a run of a few songs gives tables that `train_chart_confidence.py`
reads, the tool is tested, and the full suite passes.

### V2b · The chart confidence model trained

- **Status:** todo
- **Depends on:** V2a
- **Areas:** `docs/chart-confidence.md`, `docs/segmentation-model.md`
- **Changes charts:** no — the models stay opt-in; the defaults and the C1 copies stay as they are
- **Needs the owner:** agrees to every session on the GPU PC (CLAUDE.md, "Benchmarks are asked for"); chooses the charts to learn from; decides what follows from the numbers

The tool trains on 100 songs or more (`MIN_TRAINING_SONGS`), and a chart must
come from a segmentation model that never saw its song
(`docs/chart-confidence.md`, "The charts to learn from"). The full set has 99
songs. The owner chooses, asked before the runs: the full and the research
set converted with V1's segmentation model (it did not train on them: the
pool excludes the benchmark songs; the research set's charts have no words
and its reference lines say nothing, so its 14 songs give no lyrics features
and no line targets of the full set's kind, and the step says how they are
taken), or more charts from the pool, converted
by segmentation models each trained without a part of it, as the page
describes.

- The runs with V2a's features, the tables, `train_chart_confidence.py` on
  the GPU PC, in the folder the owner names (the model derives from the
  library and stays outside the repository).
- Its cross-validated numbers: how well its red, yellow and green match the
  benchmark's numbers of the same charts.
- The recipe and the numbers go into `docs/chart-confidence.md`, never song
  names.

Done when the model is trained and scored, its page holds the recipe and
the numbers, and the owner has them to decide whether the segmentation and
the confidence model become their own defaults (a step of its own, with the
chart gate).

### V3 · Word alignment models trained on singing, English and German

- **Status:** todo
- **Depends on:** V1, U14
- **Areas:** `tools/chart_benchmark.py`, `pytest/tools/test_chart_benchmark.py`, `docs/chart-benchmark.md`, `docs/singing-aligner.md`
- **Changes charts:** no — the models are opt-in (`--singing_aligner_model`); the defaults and the C1 copies stay as they are
- **Needs the owner:** agrees to every session on the GPU PC (what runs, about how long, which folder; CLAUDE.md, "Benchmarks are asked for"); decides whether he uses the models after the benchmark

The word times come from an alignment model trained on read speech. MrDix's
#246 (U14) trains it further on the words of hand-made charts; on his 100
benchmark songs the word starts within 0.1 s of the chart went from 85.3 % to
88.2 %, and the words more than 1 s off from 2.4 % to 1.1 %. The owner wants a
model for English and one for German (2026-12-25).

- The training uses the work folder of V1's extract. The extract keeps no
  vocals, so they are separated once more and stored (20-40 s and about 4 MB
  per song: 7-14 hours and about 5 GB for the whole pool, less for the songs
  of the two languages; the disk quota is checked first). It continues where
  it stopped.
- `tools/train_singing_aligner.py --language en`, then `de` (MrDix gives 5 to
  15 minutes each on a GPU with 12 GB). It refuses fewer than 100 songs of a
  language: when the pool has fewer in German, the owner decides.
- The pool excludes the benchmark songs (V1's name check).
- The benchmark on the full set against the newest baseline, with and without
  the models on the same code; the overall numbers go into the pull request.
  The word starts decide (`word_start_100_pct`, `word_start_250_pct`) and the
  words more than 1 s off, a metric the benchmark does not have yet, overall
  and by the language of the reference chart (`#LANGUAGE`, else the one the
  conversion found; its spellings, such as "Deutsch", read as one), a split it
  does not have either: both are added here,
  with tests. A language with few songs in the full set says how many.
- The model files stay outside the repository, on the GPU PC in the folder the
  owner names. The base model of English has the MIT licence, that of German
  CC BY-NC 4.0: a model trained from it is not for commercial use either.
- The recipe and the numbers go into `docs/singing-aligner.md`, never song
  names.

Done when both models are trained (or the owner has decided about German) and
benchmarked, the page holds the recipe and the numbers, and the owner has the
comparison.

---

## Not planned yet

- **Shipped models.** The segmentation and pitch context models are trained
  on the user's own library. A model for everyone would be derived from
  community charts and their songs; it is no step until the owner decides.
- **A light install for the laptop** (after N8a): without PyTorch and the
  models, for a computer that only converts on another PC. It changes the
  dependencies, so it is a question for the owner.
- **Conversions inside the GUI process** instead of a subprocess: possible
  after C6.
- **Ideas of rakuri255's open pull request #328** (not its code: one pull
  request of 14,000 lines that the maintainer asked to split, with dependency
  conflicts): a de-reverb filter after the vocal separation, MMS forced
  alignment next to wav2vec2, and the `#GAP` checked against the onset of the
  singing.
- **The Silero VAD for Whisper** (rakuri255's #340, owner 2026-12-18): its
  `--whisper_vad_onset`/`--whisper_vad_offset` are here already as
  `--vad_onset`/`--vad_offset` (0.35/0.20, lowered for singing); only the
  choice of `silero` next to `pyannote` is new. Not now: Whisper transcribes
  only where Qwen3-ASR does not fit (on the CPU, and on a GPU without the
  memory for it). Revisit as a `--vad_method` option,
  tested on the CPU set with `--transcriber whisper`, if Whisper matters
  more again.
- **`Ultrastar/coverter` stays as it is.** rakuri255 renamed it to
  `converter`; MrDix, which this fork syncs with, keeps `coverter`. Revisit
  if MrDix renames it.
- **Spotify links** (after N6a–N6d): not now (owner, board #97). Since
  February 2026 an app of one's own runs in Spotify's Development Mode: its
  owner needs Premium, it has at most five users, and it reads the tracks
  only of the user's own and collaborative playlists. Its Developer Policy
  (III.5) forbids products "integrated with streams or content from another
  service", which may cover finding a Spotify track's audio on YouTube.
  Revisit when the terms change.
