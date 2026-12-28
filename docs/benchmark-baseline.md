# Benchmark Baseline

The numbers a chart-changing pull request is compared with (the chart gate of
[CLAUDE.md](../CLAUDE.md)): [chart benchmark](chart-benchmark.md) runs of main
with default settings on the sets of [benchmark-library.md](benchmark-library.md).
The newest baseline comes first; older ones are kept below it. Only overall
numbers are written down: never song names or per-song rows, which name songs
of the owner's library.

## Comparing a branch

Run the branch on the GPU PC under a label of its own, on the full set, or for
a small change on the CPU set, against the label of that set's newest baseline:

```commandline
python tools/remote_benchmark.py run agent/my-step --label my-step --baseline main-b3d2742
python tools/remote_benchmark.py run agent/my-step --label my-step --baseline main-2a7de5c --set cpu-set --args=--force_cpu
python tools/remote_benchmark.py run agent/my-step --label my-step --baseline main-2a7de5c --set research-set
```

Each is a job in the queue of the PC; `fetch my-step` (with the same `--set`)
brings its numbers when it is done ("Running it on the GPU PC" in
[chart-benchmark.md](chart-benchmark.md)).

`main-b3d2742` is a run of the full set only. The other two sets have
`main-2a7de5c` as their baseline, so a comparison on them also holds what #76
and #78 changed, until they are run again.

What decides is the average change per song of six numbers:
`chart_agreement_pct`, `chart_precision_pct`, `pitch_exact_pct`,
`lyrics_agreement_pct`, `line_start_500_pct` and
`line_start_precision_500_pct`. A change passes when none of them falls by more
than 1 point against the newest baseline, and none lies more than 1 point below
`main-b3d2742`, the starting run: it stays the same when newer baselines come,
so that the small losses of several changes do not add up unseen. Otherwise the
owner decides (the rule is the owner's decision, 2026-12-28).

`compare` prints these averages below the medians, over the songs that have the
number in both reports. A run on the full set is compared with its baseline and,
when that is another run (or none is given), with the starting run too: the branch
is evaluated a second time for it, on that run's pitch tracks (`evaluate --pitch-from
main-b3d2742`, into `reports-on-main-b3d2742/`), beside a copy of the starting
run's report. `tools/remote_benchmark.py` has the label of the starting run as well
(`START_RUNS`); only the owner names another one, here and there. The starting run
is of the full set only: a small change that was run on the CPU set alone has the
first limit only, and the next run on the full set shows what it added.

The CPU set runs on the PC in CPU mode (`--force_cpu`, as its baseline did):
on the CPU, Whisper large-v2 held about 7 GB of memory in a run on a 12-core
machine, which barely fits there, and a song took a median of 11 minutes on
the PC's 32 threads (table below). The baseline is made with the default
settings, so a branch is run with no other `--args`; a pull request that
compares other settings says so.

`--jobs 2` converts two songs at once, with the charts of a run with one job
("Several songs at once" in [chart-benchmark.md](chart-benchmark.md)): a branch
may be run with it against a baseline run without. Its conversion times are
the run's total, in its report.

A run chooses by the GPU memory as on a GPU of its own, and its report counts
what its songs chose ("Choices by the GPU memory" in
[chart-benchmark.md](chart-benchmark.md)). The three older baselines were made
before that. Counted from the kept `log.txt` of each (2026-12-22, the full set
on the PC, 99 songs per baseline, the same counts in all three): 97 songs
transcribed with Qwen3-ASR at a batch of 8, none with Whisper, none with a
batch of 2, none aligned in pieces, none with the pitches from the full vocal
stem. The other 2 songs have no transcriber line in their log (not looked
into: no song took Whisper, whose line is always printed), so by what the logs
say no song chose otherwise for want of GPU memory: the three baselines compare
with each other and with a run that pins its choices (Qwen3-ASR at batch 8, the
whole song aligned at once) without a difference from this cause.

Once a chart-changing pull request is merged, main is run again on every set
(`main-b3d2742`, the starting run, is of the full set only) and its numbers go
on top of this page as the new baseline, under the label `main-<commit>`. A
change of the sets (songs or mix) is a new baseline too.

A branch's run names every song as the baseline's run named it, so it makes no
lookup in the song database ("Song names" in [chart-benchmark.md](chart-benchmark.md)).
A new baseline of `main` takes the names of the baseline before it (the owner's
decision, 2026-12-18), so the names stay fixed from baseline to baseline:

```commandline
python tools/remote_benchmark.py run main --label main-<commit> --names-from main-b3d2742
```

On the CPU and the research set the names come from `main-2a7de5c`, the newest
run there.

A new baseline is measured against its own pitch tracks. When the pitch detection
changed since the one before it, compare the two after evaluating the new one
against the tracks of the old one (`evaluate --pitch-from`, see "The sung pitch"
in [chart-benchmark.md](chart-benchmark.md)), into another `--reports-dir`. A run
on the full set does that for the starting run by itself.

`--lookup` looks the songs up anyway, for a step that changes the lookup itself.
The names of `main-b3d2742` and `main-2a7de5c` are those of `main-f85d488`,
whose lookups found them; 62 of its 99 full-set songs got no answer from the
song database and are named after their file, without year and genres.

## main-b3d2742 · 2026-12-28

- **Commit:** b3d2742 (#87). Two pull requests since `main-2a7de5c` change
  charts with the default settings: no pitches outside the singing range (#78),
  and, from MrDix's fork, lyrics lines that are not sung left out (#76; its
  held tones in one octave need a segmentation model, which the defaults do not
  use). The label is `main-b3d2742`, on the GPU PC in `runs/full-set/` of the
  work folder.
- **Settings:** the defaults, as for `main-2a7de5c`; its song names
  (`--names-from`, no lookup in the song database). The choices by the GPU
  memory pinned to the whole GPU, 15.4 GB.
- **Machine:** the GPU PC, `--jobs 2`: the conversion time is the run's total
  with two jobs, as in `main-2a7de5c`.
- **Sets:** the full set only, unchanged since `main-fa2cfbe`. The CPU and the
  research set were not run again.
- **Choices by the GPU memory:** 97 songs Qwen3-ASR, none of them at a batch of
  2 (what the other 2 songs took, their logs do not say), none aligned in
  pieces, none with the pitches from the full vocal: as in `main-2a7de5c`.
- **Against `main-2a7de5c`** (#76 and #78 together). #78 changed the pitch
  detection, so both are measured on the pitch tracks of `main-2a7de5c`
  (`evaluate --pitch-from`). Medians: `chart_agreement_pct` +0.1 (per song 43
  better, 39 worse of 99), `chart_precision_pct` +0.2, `pitch_exact_pct` −0.6,
  `lyrics_agreement_pct` unchanged, `line_start_500_pct` +0.1,
  `line_start_precision_500_pct` +0.8, `onset_hit_100_pct` −0.8,
  `onset_precision_100_pct` +0.6, `repeat_consistency_gen_pct` −0.6,
  `extra_time_pct` +1.2, `freestyle_charted_pct` +0.9, `lyrics_agree_pct` +0.3,
  `median_note_ms` −20, `median_line_ms_gen` +7; the others within 0.2.
- **Average change per song** of the six numbers that decide:
  `chart_agreement_pct` −0.10, `chart_precision_pct` +0.08, `pitch_exact_pct`
  −0.18, `lyrics_agreement_pct` −0.04, `line_start_500_pct` +0.01,
  `line_start_precision_500_pct` +0.21.

Commands, as one job on the PC:

```commandline
python tools/chart_benchmark.py convert WORKDIR --label main-b3d2742 --names-from main-2a7de5c --jobs 2
python tools/chart_benchmark.py evaluate WORKDIR --label main-b3d2742
python tools/chart_benchmark.py evaluate WORKDIR --label main-b3d2742 --pitch-from main-2a7de5c --reports-dir OTHER_DIR
```

| | Full set (GPU) |
|---|---:|
| Songs | 99 |
| In the medians (reliable reference) | 99 |
| Unreliable reference | 0 |
| Failed (no chart) | 0 |
| Conversion time, total (h) | 1.82 |
| Conversion time, median per song (s) | 91 |

Medians, on the run's own pitch tracks:

| | Full set (GPU) |
|---|---:|
| `chart_agreement_pct` | 71.1 |
| `chart_precision_pct` | 50.9 |
| `chart_f1_pct` | 57.6 |
| `onset_hit_50_pct` | 42.3 |
| `onset_hit_100_pct` | 68.2 |
| `onset_precision_100_pct` | 75.5 |
| `note_count_ratio` | 0.92 |
| `median_note_ms` | 224 |
| `short_notes_pct` | 31.0 |
| `pitch_agree_pct` | 87.3 |
| `pitch_exact_pct` | 73.3 |
| `octave_agree_pct` | 97.8 |
| `ref_coverage_pct` | 81.1 |
| `extra_time_pct` | 39.9 |
| `freestyle_charted_pct` | 78.1 |
| `oracle_pitch_pct` | 92.7 |
| `vocal_hits_ref_pct` | 85.8 |
| `vocal_hits_gen_pct` | 83.1 |
| `lyrics_agreement_pct` | 67.8 |
| `lyrics_agree_pct` | 84.3 |
| `lyrics_words_found_pct` | 93.9 |
| `word_start_100_pct` | 77.4 |
| `word_start_250_pct` | 94.5 |
| `syllable_notes_pct` | 0.0 |
| `syllable_extra_pct` | 0.0 |
| `line_first_early_500_pct` | 0.0 |
| `repeat_consistency_gen_pct` | 67.3 |
| `repeat_consistency_ref_pct` | 92.7 |
| `repeat_groups_ref` | 7 |
| `notes_per_word_gen` | 1.23 |
| `notes_per_word_ref` | 1.46 |
| `line_count_ratio` | 1.24 |
| `median_line_ms_gen` | 1678 |
| `median_line_ms_ref` | 1832 |
| `line_start_250_pct` | 76.0 |
| `line_start_500_pct` | 84.1 |
| `line_start_precision_500_pct` | 68.9 |
| `tilde_pct_gen` | 18.4 |
| `tilde_pct_ref` | 8.5 |
| `tilde_same_pitch_pct_gen` | 2.4 |
| `tilde_same_pitch_pct_ref` | 0.0 |
| `tilde_after_rest_pct_gen` | 3.6 |
| `tilde_after_rest_pct_ref` | 0.0 |
| `tilde_line_start_pct_gen` | 0.0 |
| `tilde_line_start_pct_ref` | 0.0 |
| `jumps_10_pct_gen` | 3.5 |
| `jumps_10_pct_ref` | 0.1 |

## main-2a7de5c · 2026-12-24

- **Commit:** 2a7de5c, the merge of T9 (#69), with U3 to U5 (S5): the first
  baseline of all three together. The label is `main-2a7de5c`, on the GPU PC
  in `runs/<set>/` of the work folder.
- **Settings:** the defaults, as for `main-f85d488`; the song names of
  `main-f85d488` (`--names-from`, no lookup in the song database). The choices
  by the GPU memory pinned to the whole GPU (T9): 15.42 GB in each song's
  `result.json`.
- **Machine:** the GPU PC. The full and the research set with `--jobs 2`, then
  the CPU set alone with one job. The full and the research set's conversion
  times are the run's total with two jobs; the CPU set's compare with the
  serial runs of `main-fa2cfbe` and `main-e343a84` (median 672 s against 662 s
  and 674 s), not with `main-f85d488`'s, which waited for the song database.
- **Runs not counted:** a first run (2026-12-23) converted most songs with the
  code of another step, whose session had reset the PC's checkout during it;
  it is kept on the PC as `main-2a7de5c-t7mixed` and was run again in full
  (the owner's decision, 2026-12-24). In the run again, the PC's disk quota
  ran out for a moment: one full-set song failed and another skipped three of
  its refinement steps. Both were converted again alone (the owner's
  decision, 2026-12-24); no other song's log shows it.
- **Sets:** unchanged since `main-fa2cfbe`.
- **Choices by the GPU memory:** full set 97 songs Qwen3-ASR at a batch of 8
  (2 without a transcriber line, as in the older baselines), research set 14
  Qwen3-ASR at a batch of 8, CPU set 13 Whisper (CPU mode); none aligned in
  pieces, none with the pitches from the full vocal. No song chose otherwise
  than in `main-f85d488` (its choices counted from its logs), so the
  comparison below has no difference from this cause.
- **Against `main-f85d488`** (what U3 to U5 do together):
  - Full set: `chart_agreement_pct` −0.3 (per song 42 better, 41 worse of
    99), `chart_f1_pct` −0.2, `pitch_exact_pct` +1.1,
    `repeat_consistency_gen_pct` +0.85, `line_start_500_pct` +0.7,
    `line_start_precision_500_pct` −1.0, `lyrics_agreement_pct` −0.4,
    `onset_hit_100_pct` +0.3, `median_note_ms` +20, `median_line_ms_gen` +17;
    the others within 0.2.
  - CPU set: `chart_agreement_pct` unchanged (9 better, 4 worse of 13),
    `chart_f1_pct` +0.8, `onset_hit_100_pct` −1.2, `pitch_exact_pct` +1.3,
    `freestyle_charted_pct` +3.95, `lyrics_agree_pct` +3.3,
    `word_start_250_pct` +2.05, `lyrics_agreement_pct` +1.3,
    `vocal_hits_gen_pct` +1.3, `tilde_pct_gen` +1.2, same-pitch `~` notes 0.0
    to 0.6 %, `short_notes_pct` +0.7, `repeat_consistency_gen_pct` +0.65,
    `octave_agree_pct` −0.6, `extra_time_pct` −0.6,
    `tilde_after_rest_pct_gen` +0.6; the others within 0.4.
  - Research set: `chart_agreement_pct` +0.4 (8 better, 5 worse of 14),
    `onset_hit_50_pct` +3.05, `short_notes_pct` +2.35,
    `onset_precision_100_pct` +1.35, `onset_hit_100_pct` −1.3,
    `chart_precision_pct` +0.9, `ref_coverage_pct` +0.9, `median_note_ms`
    −9.5, `tilde_pct_gen` −0.5; the others within 0.35.

Commands (from a checkout with `.git/agents/gpu.json`): the lines of
`python tools/remote_benchmark.py run main --label main-2a7de5c --names-from main-f85d488 --jobs 2`
(with `--set research-set`, and `--set cpu-set --args=--force_cpu` without
`--jobs`), started detached on the PC one after the other; the songs
converted again with `chart_benchmark.py convert ... --only <song>`.

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| Songs | 99 | 13 | 14 |
| In the medians (reliable reference) | 99 | 13 | 14 |
| Unreliable reference | 0 | 0 | 0 |
| Failed (no chart) | 0 | 0 | 0 |
| Conversion time, total (h) | 1.92 | 2.63 | 0.23 |
| Conversion time, median per song (s) | 102 | 672 | 36 |

Medians over the songs in the medians, as for `main-f85d488`:

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| `chart_agreement_pct` | 71.0 | 70.2 | 77.85 |
| `chart_precision_pct` | 50.7 | 41.6 | 81.0 |
| `chart_f1_pct` | 57.6 | 51.9 | 78.5 |
| `onset_hit_50_pct` | 41.8 | 37.1 | 42.05 |
| `onset_hit_100_pct` | 69.0 | 65.1 | 69.7 |
| `onset_precision_100_pct` | 74.7 | 62.3 | 84.95 |
| `note_count_ratio` | 0.92 | 1.0 | 0.74 |
| `median_note_ms` | 244 | 216 | 257.5 |
| `short_notes_pct` | 30.8 | 36.3 | 26.05 |
| `pitch_agree_pct` | 87.4 | 85.1 | 93.8 |
| `pitch_exact_pct` | 73.9 | 69.6 | 75.1 |
| `octave_agree_pct` | 97.7 | 96.2 | 100.0 |
| `ref_coverage_pct` | 81.2 | 79.9 | 84.05 |
| `extra_time_pct` | 38.7 | 50.3 | 14.3 |
| `freestyle_charted_pct` | 77.2 | 79.95 | – |
| `oracle_pitch_pct` | 92.5 | 89.5 | 100.0 |
| `vocal_hits_ref_pct` | 85.8 | 83.5 | 93.5 |
| `vocal_hits_gen_pct` | 83.2 | 80.0 | 84.3 |
| `lyrics_agreement_pct` | 67.8 | 70.5 | – |
| `lyrics_agree_pct` | 84.0 | 85.2 | – |
| `lyrics_words_found_pct` | 93.9 | 92.0 | – |
| `word_start_100_pct` | 77.4 | 69.7 | – |
| `word_start_250_pct` | 94.4 | 95.2 | – |
| `syllable_notes_pct` | 0.0 | 0.0 | – |
| `syllable_extra_pct` | 0.0 | 0.0 | – |
| `line_first_early_500_pct` | 0.0 | 0.0 | – |
| `repeat_consistency_gen_pct` | 67.9 | 65.55 | 64.25 |
| `repeat_consistency_ref_pct` | 92.7 | 93.2 | – |
| `repeat_groups_ref` | 7 | 7 | 0.0 |
| `notes_per_word_gen` | 1.23 | 1.22 | 1.25 |
| `notes_per_word_ref` | 1.46 | 1.55 | – |
| `line_count_ratio` | 1.24 | 1.27 | 6.9 |
| `median_line_ms_gen` | 1671 | 1715 | 1726.5 |
| `median_line_ms_ref` | 1832 | 1815 | 14125.0 |
| `line_start_250_pct` | 76.0 | 77.8 | 100.0 |
| `line_start_500_pct` | 84.0 | 81.5 | 100.0 |
| `line_start_precision_500_pct` | 68.1 | 69.7 | 15.7 |
| `tilde_pct_gen` | 18.5 | 18.0 | 16.15 |
| `tilde_pct_ref` | 8.5 | 5.3 | 100.0 |
| `tilde_same_pitch_pct_gen` | 2.4 | 0.6 | 0.0 |
| `tilde_same_pitch_pct_ref` | 0.0 | 0.0 | 15.25 |
| `tilde_after_rest_pct_gen` | 3.7 | 2.4 | 0.0 |
| `tilde_after_rest_pct_ref` | 0.0 | 0.0 | 8.8 |
| `tilde_line_start_pct_gen` | 0.0 | 0.0 | 0.0 |
| `tilde_line_start_pct_ref` | 0.0 | 0.0 | 100.0 |
| `jumps_10_pct_gen` | 3.3 | 4.5 | 0.0 |
| `jumps_10_pct_ref` | 0.1 | 0.5 | 0.0 |

## main-f85d488 · 2026-12-18

- **Commit:** f85d488, the merge of MrDix's #235 to #239 in U11 (#45). All
  three sets are the runs of U11's branch at 5784cae, whose code `main` has
  unchanged at f85d488 (the merge of `origin/main` brought only `steps.md`),
  copied on the GPU PC to the label and evaluated under it (the owner's
  decision, as for `main-e343a84`). The label is `main-f85d488`, on the GPU
  PC in `runs/<set>/` of the work folder.
- **Settings:** the defaults, as for `main-e343a84`. #238's notes without
  lyrics act only with a segmentation model, which the defaults do not use:
  of #238 the joined held notes and the octave passes are in these numbers.
- **Machine:** the GPU PC, as for `main-e343a84`. The full and the CPU set ran
  side by side. The song database answered HTTP 503 most of the time, and
  since U11 a conversion waits for it up to 10 minutes per song (62 of the 99
  full-set songs waited that long): the conversion times are mostly waiting
  and not comparable with those of `main-e343a84`.
- **Sets:** unchanged since `main-fa2cfbe`.
- **New metrics:** #238's `line_first_early_500_pct`, `tilde_*` and
  `jumps_10_pct_*`. `main-e343a84`'s charts evaluated with them are on the PC
  under `main-e343a84-u11metrics` (its other numbers unchanged).
- **Against `main-e343a84`:** same-pitch `~` notes 6.8 % to 2.3 % on the full
  set (0.0 % in the reference charts; the 6.8 is of `main-e343a84-u11metrics`).
  On the full set `line_start_precision_500_pct` +2.1 and
  `repeat_consistency_gen_pct` +1.6, the note metrics within about 1.5 points
  (noise: 28 of the 99 full-set songs had another song-database result than
  in the run of `main-e343a84`); on the research set up to about 4 points
  (`repeat_consistency_gen_pct` +4.0, `short_notes_pct` −3.4).

Commands (from a checkout with `.git/agents/gpu.json`): not run under this
label (see Commit). U11's were
`python tools/remote_benchmark.py run <branch> --label u11 --baseline main-e343a84`,
with `--set cpu-set --args=--force_cpu` for the CPU set and `--set research-set`
for the research set.

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| Songs | 99 | 13 | 14 |
| In the medians (reliable reference) | 99 | 13 | 14 |
| Unreliable reference | 0 | 0 | 0 |
| Failed (no chart) | 0 | 0 | 0 |
| Conversion time, total (h) | 13.93 | 4.01 | 1.34 |
| Conversion time, median per song (s) | 626 | 1137 | 334 |

Medians over the songs in the medians ([metrics](chart-benchmark.md#metrics)) and
conversion times as for `main-fa2cfbe` (also its note on the research set,
whose lines and `~` notes say nothing):

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| `chart_agreement_pct` | 71.3 | 70.2 | 77.45 |
| `chart_precision_pct` | 50.7 | 41.5 | 80.1 |
| `chart_f1_pct` | 57.8 | 51.1 | 78.15 |
| `onset_hit_50_pct` | 41.8 | 37.1 | 39.0 |
| `onset_hit_100_pct` | 68.7 | 66.3 | 71.0 |
| `onset_precision_100_pct` | 74.7 | 62.0 | 83.6 |
| `note_count_ratio` | 0.93 | 0.99 | 0.74 |
| `median_note_ms` | 224 | 216 | 267.0 |
| `short_notes_pct` | 31.0 | 35.6 | 23.7 |
| `pitch_agree_pct` | 87.5 | 84.7 | 93.7 |
| `pitch_exact_pct` | 72.8 | 68.3 | 74.95 |
| `octave_agree_pct` | 97.9 | 96.8 | 100.0 |
| `ref_coverage_pct` | 81.1 | 80.2 | 83.15 |
| `extra_time_pct` | 38.7 | 50.9 | 14.6 |
| `freestyle_charted_pct` | 77.2 | 76.0 | – |
| `oracle_pitch_pct` | 92.5 | 89.5 | 100.0 |
| `vocal_hits_ref_pct` | 85.8 | 83.5 | 93.5 |
| `vocal_hits_gen_pct` | 83.0 | 78.7 | 83.95 |
| `lyrics_agreement_pct` | 68.2 | 69.2 | – |
| `lyrics_agree_pct` | 84.0 | 81.9 | – |
| `lyrics_words_found_pct` | 93.9 | 92.0 | – |
| `word_start_100_pct` | 77.4 | 69.7 | – |
| `word_start_250_pct` | 94.4 | 93.15 | – |
| `syllable_notes_pct` | 0.0 | 0.0 | – |
| `syllable_extra_pct` | 0.0 | 0.0 | – |
| `line_first_early_500_pct` | 0.0 | 0.0 | – |
| `repeat_consistency_gen_pct` | 67.05 | 64.9 | 64.6 |
| `repeat_consistency_ref_pct` | 92.7 | 93.2 | – |
| `repeat_groups_ref` | 7 | 7 | 0.0 |
| `notes_per_word_gen` | 1.23 | 1.2 | 1.26 |
| `notes_per_word_ref` | 1.46 | 1.55 | – |
| `line_count_ratio` | 1.24 | 1.27 | 6.8 |
| `median_line_ms_gen` | 1654 | 1715 | 1726.5 |
| `median_line_ms_ref` | 1832 | 1815 | 14125.0 |
| `line_start_250_pct` | 76.0 | 77.8 | 100.0 |
| `line_start_500_pct` | 83.3 | 81.5 | 100.0 |
| `line_start_precision_500_pct` | 69.1 | 69.7 | 15.95 |
| `tilde_pct_gen` | 18.6 | 16.8 | 16.65 |
| `tilde_pct_ref` | 8.5 | 5.3 | 100.0 |
| `tilde_same_pitch_pct_gen` | 2.3 | 0.0 | 0.0 |
| `tilde_same_pitch_pct_ref` | 0.0 | 0.0 | 15.25 |
| `tilde_after_rest_pct_gen` | 3.8 | 1.8 | 0.0 |
| `tilde_after_rest_pct_ref` | 0.0 | 0.0 | 8.8 |
| `tilde_line_start_pct_gen` | 0.0 | 0.0 | 0.0 |
| `tilde_line_start_pct_ref` | 0.0 | 0.0 | 100.0 |
| `jumps_10_pct_gen` | 3.4 | 4.8 | 0.3 |
| `jumps_10_pct_ref` | 0.1 | 0.5 | 0.0 |

## main-e343a84 · 2026-12-12

- **Commit:** e343a84, the merge of MrDix's line splitting in U9 (#41). The
  full and the CPU set are the runs of U9's branch at 8d16229, whose code
  `main` has unchanged at e343a84 (the merge of `origin/main` brought only
  `steps.md`), copied on the GPU PC to the label and evaluated under it (the
  owner's decision); the research set is a run of `main` at e343a84. The
  label is `main-e343a84`, on the GPU PC in `runs/<set>/` of the work folder.
- **Settings:** the defaults, as for `main-fa2cfbe`: Qwen3-ASR, Mel-Band
  RoFormer and SwiftF0 on the GPU; Whisper large-v2 with `--force_cpu` for
  the CPU set. Line splitting is on (the new default).
- **Machine:** the GPU PC, as for `main-fa2cfbe`. The full and the CPU set
  ran side by side (the CPU set needs no GPU), and the full set at first
  next to two trainings of the owner's: their times are not comparable with
  those of `main-fa2cfbe`.
- **Sets:** unchanged since `main-fa2cfbe`.
- **Against `main-fa2cfbe`:** the lines changed as U9 meant (full set:
  `line_start_250_pct` +11.7, `line_start_500_pct` +12.9,
  `line_start_precision_500_pct` −10.0, `line_count_ratio` 0.97 to 1.24,
  `repeat_consistency_gen_pct` +4.05: repeated lines split alike). The note
  metrics moved by up to about 1 point on the full and the CPU set, up to 2 on
  the research set, although U9 changes no note: the notes of most CPU-set
  songs differ from those of the run of `main-fa2cfbe` from a step before the
  chart is written, with byte-identical transcription and pitch. A difference
  of that size between two runs is noise, not a change.

Commands (from a checkout with `.git/agents/gpu.json`):

```commandline
python tools/remote_benchmark.py run main --label main-e343a84 --set research-set
```

The full and the CPU set were not run under this label (see Commit): U9's
were `python tools/remote_benchmark.py run <branch> --label u9 --baseline main-fa2cfbe`,
with `--set cpu-set --args=--force_cpu` for the CPU set.

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| Songs | 99 | 13 | 14 |
| In the medians (reliable reference) | 99 | 13 | 14 |
| Unreliable reference | 0 | 0 | 0 |
| Failed (no chart) | 0 | 0 | 0 |
| Conversion time, total (h) | 3.86 | 2.43 | 0.25 |
| Conversion time, median per song (s) | 129 | 674 | 66 |

Medians over the songs in the medians ([metrics](chart-benchmark.md#metrics)) and
conversion times as for `main-fa2cfbe` (also its note on the research set,
whose lines say nothing):

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| `chart_agreement_pct` | 71.5 | 70.0 | 77.35 |
| `chart_precision_pct` | 50.5 | 41.9 | 79.25 |
| `chart_f1_pct` | 57.6 | 50.6 | 77.8 |
| `onset_hit_50_pct` | 42.3 | 38.6 | 37.25 |
| `onset_hit_100_pct` | 68.9 | 66.5 | 70.3 |
| `onset_precision_100_pct` | 74.2 | 61.2 | 82.55 |
| `note_count_ratio` | 0.94 | 1.0 | 0.74 |
| `median_note_ms` | 221 | 216 | 257.5 |
| `short_notes_pct` | 31.1 | 36.7 | 27.1 |
| `pitch_agree_pct` | 87.2 | 84.7 | 92.45 |
| `pitch_exact_pct` | 74.1 | 69.1 | 73.7 |
| `octave_agree_pct` | 97.9 | 96.7 | 100.0 |
| `ref_coverage_pct` | 81.4 | 80.5 | 83.05 |
| `extra_time_pct` | 39.3 | 50.8 | 15.25 |
| `freestyle_charted_pct` | 77.6 | 76.35 | – |
| `oracle_pitch_pct` | 92.5 | 89.5 | 100.0 |
| `vocal_hits_ref_pct` | 85.8 | 83.5 | 93.5 |
| `vocal_hits_gen_pct` | 83.0 | 79.8 | 84.1 |
| `lyrics_agreement_pct` | 68.0 | 68.8 | – |
| `lyrics_agree_pct` | 84.0 | 81.8 | – |
| `lyrics_words_found_pct` | 93.9 | 92.0 | – |
| `word_start_100_pct` | 77.1 | 69.65 | – |
| `word_start_250_pct` | 94.3 | 93.15 | – |
| `syllable_notes_pct` | 0.0 | 0.0 | – |
| `syllable_extra_pct` | 0.0 | 0.0 | – |
| `repeat_consistency_gen_pct` | 65.45 | 66.3 | 60.6 |
| `repeat_consistency_ref_pct` | 92.7 | 93.2 | – |
| `repeat_groups_ref` | 7 | 7 | 0.0 |
| `notes_per_word_gen` | 1.24 | 1.22 | 1.27 |
| `notes_per_word_ref` | 1.46 | 1.55 | – |
| `line_count_ratio` | 1.24 | 1.27 | 6.9 |
| `median_line_ms_gen` | 1678 | 1671 | 1715.5 |
| `median_line_ms_ref` | 1832 | 1815 | 14125.0 |
| `line_start_250_pct` | 75.0 | 77.8 | 100.0 |
| `line_start_500_pct` | 82.9 | 82.9 | 100.0 |
| `line_start_precision_500_pct` | 67.0 | 69.7 | 15.7 |

## main-fa2cfbe · 2026-12-07

- **Commit:** the code of c5ad4f9, the merge of MrDix's changes in U1. The
  runs started at fa2cfbe (hence the label) and then at d4486eb; both differ
  from c5ad4f9 only in `steps.md`. The label is `main-fa2cfbe`, on the GPU PC
  in `runs/<set>/` of the work folder.
- **Settings:** the defaults. On the GPU (full and research set) that is
  Qwen3-ASR for the transcription, Mel-Band RoFormer for the vocal separation
  and SwiftF0 for the pitch; the CPU set ran with `--force_cpu`, where the
  transcription is Whisper large-v2 on the CPU (Qwen3-ASR needs a GPU). No
  segmentation model is set by default, so no chart confidence is made.
- **Machine:** the GPU PC (AMD Ryzen 9 3950X, 16 cores / 32 threads, 31 GB;
  NVIDIA RTX 5070 Ti, 16 GB), also for the CPU set. It is in everyday use, so
  the times are a guide, not a measurement.
- **Sets:** as in [benchmark-library.md](benchmark-library.md). Five songs of
  the full set and one of the CPU set had a reference that fitted the vocal
  worse than `--min-ref-fit` (50 %); they were replaced by songs of the same
  traits (language, voice, rap) and converted afterwards under the same commit
  and label, under the same song IDs.
- **Research set:** charts without words and one line per excerpt, so the
  lyrics and the line numbers say nothing there; read its note and timing
  numbers.

Commands (from a checkout with `.git/agents/gpu.json`):

```commandline
python tools/remote_benchmark.py run main --label main-fa2cfbe
python tools/remote_benchmark.py run main --label main-fa2cfbe --set cpu-set --args=--force_cpu
python tools/remote_benchmark.py run main --label main-fa2cfbe --set research-set
```

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| Songs | 99 | 13 | 14 |
| In the medians (reliable reference) | 99 | 13 | 14 |
| Unreliable reference | 0 | 0 | 0 |
| Failed (no chart) | 0 | 0 | 0 |
| Conversion time, total (h) | 4.17 | 2.63 | 0.56 |
| Conversion time, median per song (s) | 138 | 662 | 91 |

Medians over the songs in the medians ([metrics](chart-benchmark.md#metrics)); a
song that has no value for a metric is left out of that metric's median. The
conversion times are the sums and the median of the seconds each conversion
took (the first song of a run also loads the models):

| | Full set (GPU) | CPU set (CPU mode) | Research set (GPU) |
|---|---:|---:|---:|
| `chart_agreement_pct` | 71.3 | 69.6 | 77.35 |
| `chart_precision_pct` | 50.3 | 41.5 | 79.95 |
| `chart_f1_pct` | 57.4 | 50.5 | 78.1 |
| `onset_hit_50_pct` | 41.7 | 38.6 | 37.3 |
| `onset_hit_100_pct` | 69.1 | 66.3 | 69.7 |
| `onset_precision_100_pct` | 74.3 | 62.1 | 81.8 |
| `note_count_ratio` | 0.94 | 0.99 | 0.73 |
| `median_note_ms` | 221 | 216 | 258.0 |
| `short_notes_pct` | 31.6 | 36.4 | 25.05 |
| `pitch_agree_pct` | 87.7 | 83.6 | 93.5 |
| `pitch_exact_pct` | 73.9 | 68.5 | 73.4 |
| `octave_agree_pct` | 97.6 | 96.9 | 100.0 |
| `ref_coverage_pct` | 81.4 | 80.1 | 83.15 |
| `extra_time_pct` | 39.4 | 50.9 | 14.75 |
| `freestyle_charted_pct` | 77.6 | 76.35 | – |
| `oracle_pitch_pct` | 92.5 | 89.5 | 100.0 |
| `vocal_hits_ref_pct` | 85.8 | 83.5 | 93.5 |
| `vocal_hits_gen_pct` | 83.2 | 80.0 | 84.25 |
| `lyrics_agreement_pct` | 68.1 | 69.2 | – |
| `lyrics_agree_pct` | 84.0 | 81.8 | – |
| `lyrics_words_found_pct` | 93.9 | 92.0 | – |
| `word_start_100_pct` | 77.9 | 69.65 | – |
| `word_start_250_pct` | 94.0 | 93.15 | – |
| `syllable_notes_pct` | 0.0 | 0.0 | – |
| `syllable_extra_pct` | 0.0 | 0.0 | – |
| `repeat_consistency_gen_pct` | 61.4 | 60.5 | 62.5 |
| `repeat_consistency_ref_pct` | 92.7 | 93.2 | – |
| `repeat_groups_ref` | 7 | 7 | 0.0 |
| `notes_per_word_gen` | 1.24 | 1.21 | 1.27 |
| `notes_per_word_ref` | 1.46 | 1.55 | – |
| `line_count_ratio` | 0.97 | 1.03 | 5.77 |
| `median_line_ms_gen` | 2334 | 2000 | 2077.0 |
| `median_line_ms_ref` | 1832 | 1815 | 14125.0 |
| `line_start_250_pct` | 63.3 | 63.9 | 100.0 |
| `line_start_500_pct` | 70.0 | 71.4 | 100.0 |
| `line_start_precision_500_pct` | 77.0 | 77.5 | 18.5 |
