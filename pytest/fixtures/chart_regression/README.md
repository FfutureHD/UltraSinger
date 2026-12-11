# Chart regression fixtures

For `pytest/test_chart_regression.py`: the charts UltraSinger writes must stay
the same, byte for byte, through the refactors (steps C2 and later).

- `chart_clips.py` makes two synthetic clips of sine tones (English and German,
  about 10 s) and what the slow model stages would find in them. The clips and
  their lyrics are made up for this test: no licence applies. No audio is
  stored; the test writes the clips.
- `<clip>_transcription.json`, `<clip>_pitch.json`, `<clip>_lyrics.json`,
  `<clip>_aligned_words.json`, `<clip>_word_starts.json`: those results, stored
  (the last: the word starts the phoneme model hears earlier, which stands in
  for its 1.2 GB download; the test goes over no network and fails on an attempt). Rewrite them with
  `python pytest/fixtures/chart_regression/chart_clips.py` after a change to `chart_clips.py`.
- `expected/<case>/`: the files `run()` wrote for each case (chart, MIDI, info
  file), compared byte for byte, the text files with Unix line ends. The info
  file names the time and the test's work folder: they are written as `<time>`
  and `<work>` (the paths below it with `/`).

A change that is meant to change charts rewrites `expected/`:

```
UPDATE_CHART_FIXTURES=1 uv run pytest --import-mode=append pytest/test_chart_regression.py
```

and the diff of `expected/` goes into the pull request (the chart gate of
CLAUDE.md applies). The version in the chart header is fixed in the test.

The info file also holds the settings' defaults (models, thresholds): a change
of a default shows up as a change of `expected/en_other_outputs`, on purpose.
The hyphenation dictionaries are not used (pyhyphen downloads them into the
user's folder): `syllable_table` in `chart_clips.py` stands in for them.
