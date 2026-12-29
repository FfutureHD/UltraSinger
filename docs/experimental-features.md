# Experimental features

## 🧪 Experimental Features

These features are experimental and disabled by default. They may change or be removed in future versions.

### Library Triage Tool

`tools/library_triage.py` scans a song library and moves broken songs (or, optionally, ones that score badly against their own extracted vocals) into a separate directory. It defaults to a safe dry run that changes nothing. Because it **moves files on disk**, read the full documentation before using it:

* 📄 **[Library Triage Tool documentation](library-triage.md)**

### Chart Benchmark Tool

`tools/chart_benchmark.py` converts a reproducible sample of songs from your own UltraStar library and measures how close the generated charts come to the existing hand-made charts (note timing, length, pitch, which passages are charted at all and whether the lyrics sit under the right notes), including game-like piano-roll images. Use it to check whether a pipeline change actually improves the charts — the game score alone cannot tell. All data stays in a work directory outside the repository:

* 📄 **[Chart Benchmark Tool documentation](chart-benchmark.md)**
* 📄 **[Song library for benchmarks](benchmark-library.md)** — where the songs with hand-made charts come from and how the CPU and full sets are made up

### Chart Review Tool

`tools/chart_review.py` lays the chart of a converted song over its separated vocal, so a chart can be looked at without singing it and without a hand-made chart to compare with. It writes pages with the spectrogram of the vocal, its pitch track and the notes, and below each stretch the same as a piano roll (the sung pitch in semitones against the notes, with the lyrics): sung passages show as stacked lines with a calm pitch track, harsh vocals as a cloud without either, a vocal run as steps the notes follow or do not. A report (`review.md`) lists every line of the chart with how much of its notes is sung with a sure pitch and how much of that is on the notes, and names the lines that stand out: scored notes that are sung without a pitch, notes beside the sung pitch, sung pitches without a note of their own, singing between the notes.

```commandline
python tools/chart_review.py "path/to/Artist - Title" path/to/review_folder
python tools/chart_review.py chart.txt review_folder --vocals vocals.wav --from 60 --to 120
```

It needs the separated vocal that UltraSinger writes next to the chart (the file of the `#VOCALS` tag), or one given with `--vocals`.

### Chart Page Tool

`tools/chart_page.py` writes a page to open in the browser that lets you see and hear two charts of the same song next to each other and next to a hand-made one: the notes with their lyrics, the vocals played along, the notes as tones, and a list of the places that differ most. The two charts are shuffled, and only your verdict on a song shows which was which. For the songs of two benchmark runs, or for one song converted with two settings:

* 📄 **[Hearing two charts blind](chart-benchmark.md#hearing-two-charts-blind)**

### LLM Lyric Correction (`--llm_correct`)

Post-corrects WhisperX transcription using an OpenAI-compatible LLM API. The LLM sees sentence-level context and fixes misheard or misspelled words while preserving all timing data. If the API is unreachable or returns an error, the original lyrics are kept unchanged (fail-open). It corrects the words of the local transcription, so it does not run when that is skipped (synced lyrics found before it, or remote speech-to-text of the OpenAI-compatible provider).

Related flags:
* `--llm_api_base_url` -- Base URL of the API (default: `https://api.openai.com/v1`)
* `--llm_api_key` -- API key (can also be set via `LLM_API_KEY` environment variable)
* `--llm_model` -- Model name (default: `gpt-4o-mini`)
* `--llm_no_retry` -- Disable automatic retry on rate limit errors (retry is enabled by default)
* `--llm_retry_wait` -- Seconds to wait between retries (default: `60`)
* `--llm_retry_max` -- Maximum retries per text chunk (default: `3`)

When using free-tier APIs like Groq, you may encounter HTTP 429 (Too Many Requests) errors during peak usage.
By default, UltraSinger automatically waits and retries. The retry status is logged to the console and recorded
in the `ultrasinger_parameter.info` file (if `--write_settings_info` is enabled).

**Model recommendations based on benchmark testing:**

| Scenario | Provider | Model | Notes |
|----------|----------|-------|-------|
| Best quality | Groq | `qwen/qwen3-32b` | 99% accuracy, 0 degradations |
| Fastest | Groq | `meta-llama/llama-4-scout-17b-16e-instruct` | 96% accuracy, 0.2s latency |
| Safe choice | Groq | `llama-3.3-70b-versatile` | 90% accuracy, 0 degradations |
| Default | OpenAI | `gpt-4o-mini` | Good quality, pay-per-use |
| Local (Ollama) | Ollama | >=32B models recommended | ⚠️ 8B models may degrade lyrics |

**Cost:** Groq offers a free plan (no credit card required) that is sufficient for typical UltraSinger usage.
A typical song requires ~5 API requests and ~700 tokens. With the free plan limits for `qwen/qwen3-32b`
(1,000 requests/day, 500K tokens/day as of March 2026), you can process **~200 songs per day** at no cost.
Paid plans are only needed for bulk processing well beyond that. See
[Groq rate limits](https://console.groq.com/docs/rate-limits) for current limits.

```bash
# With Groq (free plan available, recommended)
UltraSinger.py -i song.mp3 --llm_correct \
  --llm_api_base_url https://api.groq.com/openai/v1 \
  --llm_api_key gsk_xxx \
  --llm_model qwen/qwen3-32b

# With OpenAI
UltraSinger.py -i song.mp3 --llm_correct --llm_api_key sk-xxx

# With local Ollama (>=32B model recommended)
UltraSinger.py -i song.mp3 --llm_correct \
  --llm_api_base_url http://localhost:11434/v1 \
  --llm_api_key ollama \
  --llm_model qwen2.5:32b

# API key via environment variable
export LLM_API_KEY=gsk_xxx
UltraSinger.py -i song.mp3 --llm_correct --llm_api_base_url https://api.groq.com/openai/v1
```

### Remote Speech-to-Text (`--remote_stt`)

A service on the internet writes down the sung lyrics. It is **off by default**. When synced lyrics (found or your own) align at the first attempt, it is not asked and no audio is sent. Otherwise the separated vocal track (the whole song when the vocals are not separated) is sent: by the hosted multimodal model only when no found lyrics could be aligned, by the OpenAI-compatible endpoint whenever synced lyrics do not align at the first attempt, also when plain lyrics then make the notes (its words place their lines). Synced lyrics that align only later (after the local transcription corrected the song's language) still make the notes, but the audio may already have been sent then. There are two kinds of provider:

* **The hosted multimodal model** (`--remote_stt_provider gemini`, **the default**): best word error rate in our tests, but it changes few charts when lyrics are found, see [below](#hosted-multimodal-model). To use it, switch remote speech-to-text on and give its API key (an API key for the provider's Generative Language API): `--remote_stt --remote_stt_gemini_api_key <key>`, or the environment variable `ULTRASINGER_REMOTE_STT_GEMINI_API_KEY`.
* **An OpenAI-compatible endpoint** (`--remote_stt_provider openai-compatible`), described first below: it replaces the local transcription, for computers without a capable GPU.

In the GUI: Settings → **Remote Speech-to-Text**. The hosted multimodal model is preselected, so switching it on and entering the API Key is enough; the **?** at the top right of the card explains the providers and our measurements. A saved choice of provider stays as it is. A run with remote speech-to-text on but without a key for the chosen provider says which key is missing and goes on with the local transcription. On the command line, `--remote_stt` without `--remote_stt_provider`, without a key of the hosted model but with one of the OpenAI-compatible endpoint (`--remote_stt_api_key` or `ULTRASINGER_REMOTE_STT_API_KEY`) keeps using that endpoint, as before the default changed, and says so at the start; name the provider to choose explicitly.

**The OpenAI-compatible endpoint** sends the song's audio to an external OpenAI-compatible speech-to-text API (e.g. a hosted Whisper endpoint) instead of running local Whisper transcription. This is meant for machines without a capable GPU, where local Whisper large-v2 can take several minutes per song.

**Text and rough times; the notes are timed locally.** The remote service supplies the transcript *text* and, when it returns them, the rough times of its words and segments. The notes never take these times: the words are placed afterward by the same local wav2vec2 CTC forced-alignment model the reference-lyrics-first pipeline already uses for LRCLIB plain-text lyrics. This matters because prior testing (see the Groq API evaluation in project history) showed remote Whisper timestamps are roughly 3x worse than local wav2vec2 alignment. The remote times only tell that alignment where each line is sung: each remote segment becomes a line, and the remote words give the lines their times as the words of a local transcription give them to plain lyrics (see *Plain lyrics* above) — the lines of the remote text, and those of LRCLIB plain lyrics. On the benchmark of 89 songs, the share of words that start more than 1 s off went from 5.5 % to 3.7 % for the remote text, and from 6.5 % to 5.0 % for plain lyrics. A service that does not return times is asked for the text alone, which is then placed on one path over the whole song.

**Where it fits in the lyrics-source order:**
1. LRCLIB synced lyrics (unchanged, highest priority)
2. LRCLIB plain lyrics + local alignment, their lines placed by the remote words
3. **Remote STT text + local alignment** (only if enabled and no LRCLIB lyrics were found or could be aligned)
4. Local transcription, Qwen3-ASR or Whisper (default fallback, and still the default when remote STT is disabled)

With this provider, the local transcription is skipped: it only runs when none of the sources above could be aligned. The remote service is asked once per song, when synced lyrics did not make the notes at the first attempt (also when synced lyrics were found but could not be aligned); when synced lyrics align at the first attempt, no audio is sent. Synced lyrics that align only later (after the local transcription corrected the language) still make the notes, but the audio was sent before.

Any remote STT failure (network error, timeout, auth error, oversized file, empty response) fails open to the local transcription — a conversion never aborts because of it.

**Privacy note:** enabling this sends the song's audio to a third-party service. Only enable it if you accept your audio leaving your machine, and review the provider's data-retention policy.

**Cost/size note:** the audio is uploaded as 16 kHz mono FLAC (about 1 MB per minute of song). Most OpenAI-compatible providers cap uploads around 25 MB; UltraSinger checks the file size before uploading and falls back to local Whisper if it's too large rather than attempting to chunk it.

Related flags:
* `--remote_stt_provider` -- `gemini` (default) or `openai-compatible`; the flags below up to the model are those of `openai-compatible`
* `--remote_stt_api_base_url` -- Base URL of the API (default: `https://api.groq.com/openai/v1`)
* `--remote_stt_api_key` -- API key (can also be set via `ULTRASINGER_REMOTE_STT_API_KEY` environment variable)
* `--remote_stt_model` -- Model name (default: `whisper-large-v3`)
* `--remote_stt_no_retry` -- Disable automatic retry on rate limit errors (HTTP 429; with the hosted multimodal model also 503) (retry is enabled by default)
* `--remote_stt_retry_wait` -- Seconds to wait between retries (default: `60`)
* `--remote_stt_retry_max` -- Maximum retries (default: `3`)

When using free-tier APIs like Groq, you may encounter HTTP 429 (Too Many Requests) errors during peak usage.
By default, UltraSinger automatically waits and retries — honoring the `Retry-After` response header when the
provider sends one, otherwise waiting `--remote_stt_retry_wait` seconds. This is especially useful for GPU-less
users who would otherwise want to skip a multi-minute local Whisper fallback. The retry status is logged to the
console and recorded in the `ultrasinger_parameter.info` file (if `--write_settings_info` is enabled).

```bash
# With a hosted Whisper endpoint (the reference provider, whisper-large-v3)
UltraSinger.py -i song.mp3 --remote_stt --remote_stt_provider openai-compatible \
  --remote_stt_api_base_url https://api.groq.com/openai/v1 \
  --remote_stt_api_key gsk_xxx \
  --remote_stt_model whisper-large-v3

# API key via environment variable
export ULTRASINGER_REMOTE_STT_API_KEY=gsk_xxx
UltraSinger.py -i song.mp3 --remote_stt --remote_stt_provider openai-compatible
```

<a id="hosted-multimodal-model"></a>

**The hosted multimodal model (`--remote_stt_provider gemini`, the default).** Instead of an OpenAI-compatible endpoint, the vocals can go to a hosted multimodal model (Generative Language API, model `--remote_stt_gemini_model`, default `gemini-flash-latest`), which is asked for the sung lyrics verbatim, one sung line per line (lines that are only a section label, a description or an instrument, such as `[Verse 1]`, `(Chorus x2)` or `(Guitar solo)`, are dropped; sung backing vocals in parentheses stay). On 100 benchmark songs (vocal stems, word error rate against the lyrics of hand-made charts) it heard the lyrics clearly better than the local transcriber: 21.3 % against 26.9 % pooled, 12.6 % against 31.3 % for German songs. On the chart benchmark of 100 songs with the lyrics lookup off, the lyrics agreed 5.3 points better with it, 6.0 points more words were found and word starts were 2 points better; the notes stayed the same. With the lyrics lookup on (the default), it matters little: on the full chart benchmark of 99 songs it was asked for 13 (found lyrics aligned for the other 86), 8 of which used its text and 5 of which failed (503 "high demand" or the 120 s timeout; the local transcription was kept); the median chart agreement went from 71.3 % to 70.8 % (mean 69.4 % to 69.0 %), the median lyrics agreement stayed unchanged at 68.4 %, and the charts of the 8 songs that used its text agreed 3.5 points less on average. Where no lyrics are found it is worth trying; the free tier of a hosted model may refuse requests when the service is busy, and may use submitted audio to improve its products (use a paid key for songs you want kept private). It returns no times at all, so with this provider remote speech-to-text works differently:

* The local transcription runs as without `--remote_stt`: synced lyrics are checked by it, the lines of plain lyrics are placed by its words, and nothing is sent when found lyrics align at the first attempt (found lyrics that align only after the local transcription corrected the language may come after the model was asked).
* Only when no found lyrics could be aligned is the model asked; its text then replaces the text of the local transcription, each line it wrote is a line of the chart, and the words of the local transcription place these lines (the words themselves are placed by the local alignment, as always).
* An answer the provider stops (its filter for reproduced lyrics, `RECITATION`, or its safety filter), an empty answer, an exhausted quota (HTTP 429) or used-up prepaid credit (HTTP 402), and any other HTTP error print one line and keep the local transcription. HTTP 429 and 503 ("overloaded") are tried again with the retry settings above, waiting as long as the provider asks; not when its answer names a daily quota or a quota of zero, or asks for a wait of more than 300 s (another try could not help then).
* The audio goes inline as 16 kHz mono FLAC. A request takes about 20 MB; a longer recording (more than roughly a quarter of an hour) is sent in pieces of at most six minutes, each cut at the quietest moment of the 20 s before that length, and the transcription fails when one piece fails.
* This provider has its own key (`--remote_stt_gemini_api_key`, `ULTRASINGER_REMOTE_STT_GEMINI_API_KEY`, or the GUI's key field while this provider is chosen; kept in the system keyring), so that switching the provider never sends one provider's key to the other's host; `--remote_stt_api_base_url`, `--remote_stt_model` and `--remote_stt_api_key` are not used.

**Privacy note:** with this provider too, the song's vocals leave your machine (when the model is asked); review the provider's terms on how it uses uploaded data.

```bash
# the default provider; its key can also be given with --remote_stt_gemini_api_key
export ULTRASINGER_REMOTE_STT_GEMINI_API_KEY=xxx
UltraSinger.py -i song.mp3 --remote_stt
```

### Syllable-Level Note Splitting (`--syllable_split`)

Splits word-level notes into syllable-level notes using hyphenation (pyhyphen). This produces output closer to how hand-made karaoke charts are usually formatted, where each syllable gets its own note instead of one note per word.

```commandline
-i XYZ --syllable_split
```

### Vocal Gap Fill (`--vocal_gap_fill`)

Detects unrecognized vocal segments between transcribed words -- such as ad-libs, melismas, or sustained vowels ("oohs") -- and fills them with placeholder notes. Uses SwiftF0 pitch confidence to distinguish singing from silence. Gaps are filled with `~` marker notes.

```commandline
-i XYZ --vocal_gap_fill
```

### Pitch-Based Note Generation (`--pitch_notes`)

Generates notes directly from the pitch contour (SwiftF0) instead of the word-level timing boundaries of the transcription. This is best for melismatic songs with runs, slides, and ornaments where word-level timing produces flat, unusable notes (e.g. R&B runs, opera, yodel passages).

Notes are segmented by pitch stability (sustained pitch changes of 2+ semitones held for 80ms+), then split at word boundaries. The transcribed lyrics are overlaid by time alignment, and when lyrics lookup is active, LRCLIB reference lyrics fill remaining placeholder notes.

```commandline
-i XYZ --pitch_notes
```

### Model-Based Note Segmentation (`--segmentation_model`)

Instead of deriving notes from the word timing, a small neural network predicts directly on the separated vocal where notes start, how long they are, and which passages are charted at all (e.g. spoken parts become freestyle, background vocals are left out). The lyrics from the usual sources (synced lyrics or Whisper, with forced alignment) are then split into syllables and placed onto these notes; syllables held over several notes get `~` continuations, and syllables without a note of their own join a neighbouring note of the same line. A freestyle passage (spoken, shouted, screamed) is one stretch for the network, however many words it has; it is cut at the starts of its words, so every word shows when it is said instead of a whole line in one long note.

The network also finds notes that the lyrics have no words for: an intro vocalise, an ad-lib, a hook of the backing vocals that the separation leaves in the vocal stem. Such notes in a gap of the lyrics (at least 0.3 s after the end of the word before and 0.5 s before the next one, and only after the end of a word) may stay without lyrics; a syllable that has no note of its own and would stand right before them goes to the note after them, so they never cut a word in two. They become freestyle `~` notes in lines of their own (a long run of them is split at its pauses and into lines of at most 3 s), which the games show but do not score, instead of the next word being pulled onto the first of them, seconds early, and held on as `~` over the rest (a page with the first word of the song and thirty `~` notes before the song's first line). A run of them costs the placement as much as a word placed 1.2 s off its time (and 50 ms per note), so notes near a word keep it. On 100 benchmark songs the syllables placed more than 1 s before their aligned time fell from 82 to 32; as the notes without lyrics are not scored, the agreement with the reference notes fell by 1.0 point (in the song with the most such notes by 11.8; the benchmark run with all changes of this version, 98 songs). Turn it off with `--disable_notes_without_lyrics` (GUI: Settings → "Notes Without Lyrics").

A `~` note that repeats the pitch of the note before it without a rest only cuts one sung tone in two; hand-made charts write a `~` there for 1 % of their `~` notes, generated charts did so for a quarter. Such notes are joined to the note before (this holds for all notes, not only those of a model). On the benchmark run with all changes of this version (98 songs) such `~` notes fell from 26.7 % to 0.7 % of the `~` notes, but 2.1 points fewer note starts of the reference have a note start within 0.1 s (where the reference starts a syllable, the lyrics placement had held the word before on). Turn it off with `--disable_held_note_joining` (GUI: Settings → "Join Same-Pitch Holds").

No model is shipped with UltraSinger. You train your own on your UltraStar song library with `tools/train_segmentation.py` or with **Train...** next to the Segmentation Model setting in the GUI — the more well-timed charts it sees, the better. Keep the model and the extracted training data private. Measure the result on songs the model was not trained on with the [Chart Benchmark Tool](#chart-benchmark-tool).

#### Which songs to train on

Both trained models (this one and the [pitch context model](#note-pitches-from-their-musical-context---pitch_context)) learn how **hand-made** charts look, so train them on a library of charts made by people, well timed against their recordings: several hundred songs for the segmentation model; for the pitch context model, 80 songs already gave most of the gain of 1255. A folder of songs converted with UltraSinger is no training data: a model would learn the mistakes of the conversion and make the charts worse. Charts whose `#CREATOR` names UltraSinger (as every chart it converts does) or carries the score UltraSinger appends to it (as a chart it re-pitched with a score does) are therefore skipped, by the extraction and again by both trainings (for a work folder extracted before), and the training stops with a message when fewer usable songs are left than 100 for the segmentation model and 50 for the pitch context model (`--min-songs`). Charts edited by hand after a conversion still name UltraSinger and are skipped as well. A chart re-pitched without a score leaves no mark, and charts from other tools are not recognised, so keep them out of the library you train on.

* 📄 **[Segmentation model documentation](segmentation-model.md)**

```commandline
-i XYZ --segmentation_model D:\Models\segmentation.pt
```

GUI: Settings → Experimental Features → "Segmentation Model". Requires vocal separation; if the model file is missing or the step fails, the word-based notes are kept. With a model, the timing refinement (snapping note starts to audio onsets) and the GAP sweep (shifting all notes together to where the game scores them best) are skipped, because the model places note starts more precisely.

To share one model between computers, keep it in a (private) GitHub repository and let UltraSinger download it: `--segmentation_model_repo owner/repo[@ref][/path/model.pt]` (default file `segmentation.pt`; `@ref` is a commit or tag: the files and plugins are then those of that commit, else those at the head of the default branch) with the `ULTRASINGER_MODEL_TOKEN` environment variable (or `--segmentation_model_token <token>`) for private repositories. The model is cached locally and only downloaded again when it changed; a download is only kept when it arrived complete and loads as a model. GUI: "Model Repository" and "Repository Token" (stored in the system keyring).

```commandline
-i XYZ --segmentation_model_repo owner/models-repo
```

**One repository for the models and the plugins:** the same repository also serves the [pitch context model](#note-pitches-from-their-musical-context---pitch_context), the [chart confidence model](#chart-confidence---chart_confidence_model) and, when you switch that on, plugins. Its layout:

```
segmentation.pt                  the segmentation model
pitch_context.npz                the pitch context model
chart_confidence.npz             the chart confidence model
plugins/my_source.lyrics.py      a plugin: a lyrics source
plugins/my_source/words.json     a file a plugin ships for itself
```

- `segmentation.pt` and `pitch_context.npz` in the root are found by their names. `--segmentation_model_repo owner/repo/path/model.pt` and `--pitch_context_model_repo owner/repo/path/model.npz` name other files. A local model file (`--segmentation_model`, `--pitch_context_model`) is used in the place of the one of the repository.
- The folder `plugins` holds the plugins of all kinds side by side. The kind of a plugin is the ending of its file name:

| File name in `plugins/` | Kind of plugin | Used as |
|---|---|---|
| `<name>.lyrics.py` | Lyrics source | A Python file with `find_lyrics(artist, title, duration)`, asked like the files of the local lyrics sources folder |

- Only the files directly in `plugins` are plugins. Its subfolders are downloaded with them, so a plugin can read its own files next to itself (`Path(__file__).parent / "my_source" / "words.json"`). A file whose ending no kind claims is told and not used; a `README.md` there is passed over. A plugin whose name starts with `_` is switched off.
- The plugins are only downloaded and loaded with `--repository_plugins` (GUI: Settings → Experimental Features → "Repository Plugins"), which is off by default and does nothing without a repository. Plugins run with your rights: name a commit or tag (`owner/repo@<commit>`) to run the code you looked at; without one the head of the default branch is run, with a warning, and the commit used is written to the info file. The folder is cached per user and mirrored as a whole: a file is only downloaded when its content changed (each file is checked against its SHA), a file deleted in the repository goes from the cache, and without network access the cached copy is used. Each conversion loads the plugins from a copy of its own of that folder, so a second conversion that updates the cache at the same time does not change the files under it. On a system where files cannot be locked, nothing is cached: models and plugins are downloaded for each conversion. A folder with more than 200 files or more than 20 MB is not taken.

**Plugins are programs that run on your computer with your rights, and everyone who can write to the repository can change them.** Only switch the plugins on for a repository that you control, and keep its access token to yourself.
**Syllables on the notes of a word:** the hyphenation that splits the words knows where a word is broken in print. It leaves short words whole ("only", "baby", "never") and splits off no single letter ("a-way"), so a word sung on two notes showed as `only` `~`. A word is therefore spread over its notes in as many syllables as it is spoken with (counted from its phonemes by eSpeak NG, which comes with UltraSinger): `on` `ly`. The words are placed onto the notes as before (the syllables of the hyphenation are placed; only a word with an apostrophe that the hyphenation cut there, like "you-'re", and the few words whose spoken syllables cut them at other places are placed as one), and a word on one note stays whole. Measured on 100 songs with hand-made reference charts (`syllable_notes_pct` of the [Chart Benchmark Tool](#chart-benchmark-tool), mean over the songs): of the words that a reference chart writes on two or more syllable notes, 83 % have as many in the generated chart (52 % before); in the English songs 81 % (40 %), in the German ones 88 % (86 %), in the 10 Spanish ones 89 % (84 %), in the 3 Italian ones 82 % (68 %). 93 songs gained, none lost; the notes are the same in 97 of the 100 songs (in the other three the note metrics differ by hundredths of a point), and 0.4 points more of the words start within 100 ms of the reference. Where eSpeak NG has no voice for the language of the song, the hyphenation alone splits the words, so a word such as "only" can stay whole. With `--disable_hyphenation` the words are placed whole.

**Lead-vocal pitch** (on by default with a model; `--disable_lead_vocal_pitch`, GUI: "Lead Vocal Pitch"): harmonies, backing vocals and duet parts make the pitch tracker follow the loudest voice. The vocal stem is therefore split once more into lead and backing vocals with a karaoke separation model, and the note pitches are taken from the lead vocal — but only when the lead stem kept at least 80 % of the singing (otherwise the separation misjudged the melody and the full vocal stem is used). The pitch refinement and the game-score report then compare the notes with the lead stem as well. Where the lead stem has no tone, the full vocal stem counts instead (for the refinement in notes without a detected tone, for the game score in every moment without one): the separation takes a chorus sung by several voices for backing vocals, and its notes would otherwise score as all missed. On a 100-song benchmark this raised the median agreement with hand-made charts by about 1.7 points, mainly on songs with several voices. The karaoke model (`mel_band_roformer_karaoke_gabox_v2.ckpt`) keeps more of the lead singing than the one used before: on the same benchmark the lead stem was used in 91 instead of 78 songs, and the mean agreement rose by another 0.5 points (27 songs better, 12 worse), the lyrics unchanged. The separation needs about 2.5 GB of free GPU memory; with less it is skipped, since it would run in shared system memory and take very long, and the note pitches come from the full vocal stem.

### Note Pitches from Their Musical Context (`--pitch_context`)

A note of the [segmentation model](#model-based-note-segmentation---segmentation_model) has the pitch that was **sung**: the upper middle of the pitch frames inside it. A hand-made chart writes the pitch the melody **means**, and that is often the semitone next to it: a note sung flat, scooped into or left early still is the note of the scale it belongs to. Of the generated notes that sit one to one on a note of a hand-made chart, 71 % have exactly its pitch and 16 % are one semitone off.

With `--pitch_context`, a second small model moves single notes by up to two semitones. It judges each note from how its pitch frames lie around its pitch, from the two notes before and after it, and from the song as a whole (how often each pitch class is sung, the best-fitting scale, the tuning). Off by default; there are two strengths:

- `balanced` moves about one note in eighteen. More notes are exactly on the pitch of a hand-made chart, and as many as before within one semitone of it (the tolerance of the games on Medium).
- `strong` moves about one note in nine. It gains the most exact pitches and gives a little of the agreement within one semitone for them.

Measured on 100 songs with hand-made reference charts, with a model trained on 1255 other songs (change against the same charts without the step, in points; the value without the step in brackets):

| | `balanced` | `strong` |
|---|---|---|
| Reference note time with exactly the reference pitch (68.6 %) | +2.3 | +4.5 |
| ... within one semitone of it (82.7 %) | ±0.0 | −0.5 |
| ... within two semitones of it (87.2 %) | ±0.0 | ±0.0 |
| Game score of the original singing, Easy (85.3 %) | −0.1 | −0.2 |
| ... Medium (79.0 %) | −0.3 | −0.6 |
| ... Hard (59.8 %) | −0.4 | −1.0 |
| Notes moved | 5.6 % | 11.1 % |
| Songs with more / fewer exact pitches | 92 / 7 | 96 / 4 |

So the step is a trade, not a pure gain: the chart reads more like a hand-made one, while a moved note leaves the pitch that was actually sung, and the original singing scores a little less on it. The game score is the one UltraSinger prints (the games' own pitch detection on the separated vocal). On 25 other songs it drops by 0.1 (Easy), 0.2 (Medium) and 0.1 (Hard) points with `balanced` and by 0.1, 0.4 and 0.2 with `strong`. Convert a song with and without the step and compare.

No model is shipped. Train your own with **Train...** next to the Pitch Context Model setting (it needs the work folder of a segmentation training, whose **Start Training** extracts the examples) or with `tools/train_pitch_context.py` from the same extracted examples as the segmentation model; it needs no audio and no GPU and takes a few minutes. In the training window, choose where to save the model file under **Model File** (for example `pitch_context.npz` in the work folder). It learns from hand-made charts only, as the segmentation model does (see [Which songs to train on](#which-songs-to-train-on)). Keep the model private.

* 📄 **[Pitch context model documentation](pitch-context-model.md)**

```commandline
-i XYZ --segmentation_model D:\Models\segmentation.pt --pitch_context balanced --pitch_context_model D:\Models\pitch_context.npz
```

With a [model repository](#model-based-note-segmentation---segmentation_model) (`--segmentation_model_repo`, GUI: "Model Repository") the pitch context model can come from it as well: without a local model file, the file `pitch_context.npz` in the root of the repository is downloaded with the same access token, cached, and only kept when it arrived complete and loads as a pitch context model. `--pitch_context_model_repo owner/repo[/path/model.npz]` names another file or repository. Without a usable model the conversion says why and goes on without the step.

```commandline
-i XYZ --segmentation_model_repo owner/models-repo --pitch_context balanced
```

GUI: Settings → Experimental Features → "Pitch Context Model" and "Pitch Context" (also in the settings of a single song). The step only runs for the notes of a segmentation model and is the last one that changes pitches; it is skipped when the ptAKF refit (`--ptakf_refit`, which the `score` chart style switches on) made the notes, whose pitches are then meant to be the ones the games' pitch detection hears. A note keeps its octave. Freestyle notes are never touched, and neither are the notes the pitch refinement moved: it puts a note on the tone the games' pitch detection hears, and moving it back to the sung pitch would undo that. Without a usable model file, or when anything goes wrong, the conversion says so and keeps the note pitches as they are.

### Chart Confidence (`--chart_confidence_model`)

A conversion always produces a chart, but not always a good one: a live recording, a duet or dense backing vocals can throw the notes off. With a [segmentation model](#model-based-note-segmentation---segmentation_model) and a **chart confidence model**, UltraSinger rates the chart it just wrote, without any reference chart:

```
[UltraSinger] Chart confidence: about 84% agreement with a hand-made chart expected - yellow
[UltraSinger] Chart confidence: 3 of 52 lines are doubtful (line number and first words): 7 "first words of", 12 "another line", 40 "and one more"
```

- **The song:** the agreement with a hand-made chart to expect, in percent (the main number of the [chart benchmark](#chart-benchmark-tool)), with a traffic light. **Red** marks the charts the estimator expects among the worst fifth, **yellow** the fifth after that, **green** the rest.
- **The lines:** for each chart line the probability that it is a bad one (less than half of it agrees with a hand-made chart). Lines from 50 % on are listed as doubtful: the places worth a look in an editor.
- The same goes into a small file next to the chart, `<song> [Confidence].json` (per line: number, start beat and time, probability, doubtful or not, first words), and into the settings info file. **The chart itself is never changed**, and the step can never stop a conversion.

The estimator looks at the notes, at the pitch track of the vocal, at what the segmentation model saw (how sure it was of its notes and their starts) and at numbers the conversion knows about its own work (the game score, the share of notes with a well-tracked pitch, how many lyrics lines the transcription confirmed, ...). Measured on charts of songs that no model had seen: of the songs shown as red, about six in ten really are among the worst fifth; of the green ones, about one in twenty. Of the lines listed as doubtful, a bit more than half really are bad, and they are a bit less than half of all bad lines. It is a pointer where to look first, not a verdict.

No model is shipped. A model is a file of plain numbers (`.npz`, read without running any code). Set it with `--chart_confidence_model`, or put it into the root of the [model repository](#model-based-note-segmentation---segmentation_model) as `chart_confidence.npz`: with a repository set and no local file, it is downloaded with the same access token, cached and only kept when it loads as a chart confidence model. The step is on by default and simply says in one line when there is no model; `--disable_chart_confidence` switches it off. It only runs for the notes of a segmentation model made with the default chart style, and needs the SwiftF0 pitch detection.

* 📄 **[Chart confidence documentation](chart-confidence.md)**

```commandline
-i XYZ --segmentation_model D:\Models\segmentation.pt --chart_confidence_model D:\Models\chart_confidence.npz
```

GUI: Settings → Experimental Features → "Chart Confidence" and "Chart Confidence Model" (also in the settings of a single song).

### ptAKF Chart Refit (`--ptakf_refit`)

Rebuilds every note's boundaries and pitch from the **game's own pitch detector** (ptAKF, via [ultrastar-score](https://github.com/MrDix/ultrastar-score)) instead of SwiftF0. The USDX-style scorer samples one ptAKF frame per beat — this pass charts exactly what that detector hears: only voiced beats are charted (breaths, consonants and reverb tails stay note-free), and notes are split at sustained pitch changes. Lyrics, line structure, BPM and GAP are kept; the first sub-note keeps the syllable, continuations become `~`.

This maximizes the score an exact-match singer (or the extracted vocal track itself) can achieve. Benchmark over 10 songs: Medium score 72.8% → 90.0%, Easy 81.1% → 94.2%. The trade-off is a higher note count (roughly +40%, many short `~` notes). Enabled by default (disable with `--disable_ptakf_refit`).

```commandline
-i XYZ --ptakf_refit
```

Notes shorter than `--ptakf_refit_min_note_ms` (default 100) are merged back into a neighbour whenever that loses no score, and then whenever it loses no beat on Medium, where a semitone beside the note still counts: the detector hears a held tone flutter between two semitones (a vibrato, a scoop), and cut it into notes of 70 ms that nobody sings one by one. Such a tone is one note now, on the semitone it is on most; a step that lasts longer stays a step. A short note that is left after that is left out, but for the first note of a syllable. On 100 benchmark songs the notes under 0.1 s fell from 35.6 % to 11.6 % of the pitched notes (714 to 537 notes per song); the notes' time in agreement with hand-made charts rose by 3.8 points and their pitch agreement by 1.0. The game score on the vocal stem went from 96.4 to 95.9 % on Medium and from 97.6 to 96.9 % on Easy. On Hard, which counts only the exact semitone, it went from 90.5 to 75.2 %: the flutter that is one note now was hit beat by beat before. Making every note at least that long was measured too and is not done: leaving out short first notes of syllables as well cost 1.7 points on Medium and 1.2 points of the word starts within 0.1 s of the reference, joining every short note to a neighbour at any loss 5.9 points on Medium. `0` keeps every note:
```commandline
-i XYZ --ptakf_refit --ptakf_refit_min_note_ms 150
```

The game's detector also mishears a tone as another pitch class, a fourth or a fifth off (a harmonic or a subharmonic of the sung tone), most of all high notes: from C6 on they lie above its range. The refit wrote such tones into the chart (an F where a C is held). Where the note that is refit is sure of its pitch (the two pitch tracks of a [segmentation model](#model-based-note-segmentation---segmentation_model) agree on it) or lies that high, a beat that the detector hears a fourth or more from the note's pitch class now counts as heard on the note's; smaller steps are the melody within the note and stay the detector's. On the benchmark, hand-made charts had the pitch class of the sure note in 94 % of the pieces that were a fourth or more off it. The pitch agreement with them rose by another 0.5 points, while the game score, which is measured with the same detector on the vocal stem, fell by another 1.2 points on Medium: a singer who sings the tone that is sung is heard right.

The game's detector often hears a voice an octave low, and the games ignore the octave when they score. So every note keeps the pitch class the detector hears, in the octave of the note it was cut from (whose octave the octave passes before have settled): on one song with wide jumps, the notes an octave off the sung pitch fell from 58 to 12 at the same score.

With `--ptakf_refit_fill`, sung passages that no note covers (ad-libs, vocalises, melisma tails beyond word boundaries) are additionally charted — the chart then covers everything the singer actually sings. These fill notes hold no word, so they are written as freestyle `~` notes in lines of their own, in the octave nearest the note before them (inside a word, where a line of their own would cut the word in two, they are left out). Only uncharted voiced runs of at least `--ptakf_refit_fill_min_ms` (default 300) are filled, so separation bleed and noise stay note-free:
```commandline
-i XYZ --ptakf_refit --ptakf_refit_fill
```

Measured end to end on 100 benchmark songs (score chart style, with the notes without lyrics, the joined holds and the octave and alignment steps described above): about a third fewer notes (2.36 to 1.62 times the notes of the reference charts), jumps of 10 semitones or more between neighbouring notes from 12.8 % to 1.6 % (the references: 1.0 %), lines that begin with a `~` from 10.6 % to none, the notes in the octave of the reference from 93.7 % to 95.3 %, the game score (Medium) from 95.8 % to 96.6 % (96 songs up, 1 down by 0.1); 3.9 points less of the reference notes' time is charted (the notes without lyrics and the short notes left out), while 7.9 points more of the charted time agrees with the reference.

Requires the optional scoring dependency (`pip install "ultrastar-score"` — already included by the install scripts). Without it the pass is skipped gracefully.

### Golden Notes (`--golden_notes`)

Marks held notes as **golden** (`*`) bonus notes, which are worth double score in-game. UltraSinger's charts otherwise never contain any golden notes.

Hand-made professional charts mark only a handful of golden notes per song (typically about ten single notes, whatever the song's length), mostly long held notes spread over the whole song. This pass does the same: it marks 10 normal notes (`note_type == ":"`, held for at least 200ms; a long `~` continuation is a held vowel and counts too), but never more than 15% of all scorable notes (short songs) and at most 3 in each tenth of the song, so they do not pile up in one section — long notes tend to gather at the end of a song. Notes are ranked by duration, weighted by how well the singing stays on the note's pitch (the share of the note's pitch frames that are confident and within one semitone of it, octaves ignored), because a golden note nobody can hit is worse than none; the highest note of a phrase gets a bonus. Freestyle and rap notes are never marked. Runs last, after refinement and the ptAKF chart refit, so it always marks the final note boundaries.

```commandline
-i XYZ --golden_notes
```

Disabled by default, since it changes the in-game score distribution.

### Duet (`--duet`)

A chart has two parts at most (`P1` and `P2` of the UltraStar format), so a duet is a chart of two parts, one for each singer. With this option the singers of the vocal stem are told apart and the notes of the second singer are written as part 2; the singer with most singing is part 1 (the one of the first note when both sing as much). Without it a duet is a chart of one part.

The singers are found by the speaker diarization of pyannote (`pyannote/speaker-diarization-community-1`, which comes with WhisperX). Its model is free but gated: accept its terms once at huggingface.co/pyannote/speaker-diarization-community-1, create a read token at huggingface.co/settings/tokens, and give it as `HF_TOKEN` (or `hf auth login`, or `--hf_token`; the environment keeps it out of the process list). Without a token, or when the model cannot be loaded, the timbre of the notes is clustered into two voices instead; that is cautious (on 9 duets of the library it made a duet of one song, and a wrong one), so without a token most songs stay a chart of one part. A note goes to the singer that sings most of it; a short note between two notes of the other part counts as a wrong cut. The song stays a chart of one part when only one singer is found, or the second sings less than 10% of the sung time.

The format has two parts: a song with more voices (a trio, a band with a lead and a choir) is folded into two parts, the two voices that sing most keeping a part each and every other voice joining the one it sounds like. Voices that sing at the same time, choirs and stacked harmonies stay a weak spot: such a passage goes to one part. The note pitches come from the full vocal stem, not the lead-vocal stem (see `--disable_lead_vocal_pitch`), which would take the second singer for backing. The singers are cached in the cache folder.

How well it works (9 duets of the benchmark library, pyannote): the share of the sung time that gets the right part is 94% for the best song and 60 to 68% for four of them, with the two voices alike or singing together (the notes of a part also split its lines, which the benchmark scores against the hand-made lines). Treat the result as a first draft to correct by hand, not as a finished duet chart.

```commandline
-i XYZ --duet
```

Disabled by default. The GUI has it as "Duet" and "Hugging Face Token" (kept in the system keyring).

### Romanized Chart (`--romanize`)

UltraStar Deluxe shows one text for each note, has no tag for a second line, and its bundled fonts cover few scripts. With this option a second chart, `<name> [romanized].txt`, is written next to the first: the same notes and timing, the lyrics in Latin letters, and a `#TITLE` that ends with `[romanized]` so both show in the song list. Anyone can sing the song without reading its script.

Cyrillic (Russian, Ukrainian, Belarusian, Bulgarian, Serbian, Macedonian), Greek, Chinese, Japanese, Korean and the letters of every other script are changed. Cyrillic is written in the spelling the community charts of such songs use: `zh kh ch sh sch ts yu ya ye`, `'` for the soft sign, `iy` and `yy` for the endings `-ий` and `-ый` (`Тихий` is `Tikhiy`). Letters change with their neighbours, also across the end of a note (`е` after a vowel is `ye`). Greek follows the sound: `αι` is `e`, `ει` `οι` are `i`, `ου` is `ou`, `μπ` `ντ` are `b` `d` at the start of a word and `mb` `nd` inside, `αυ` `ευ` are `af` `ef` or `av` `ev` by the next sound; a mark that keeps two vowels apart (`τσάι`) gives `tsai`. Chinese is written as pinyin with tone marks (`你` and `好` on two notes are `nǐ` and `hǎo`; a character is read by the word it is in, `银行` is `yín` and `háng`, and a note of several characters has them apart by a space: `你好` in one note is `nǐ hǎo`), Korean in Revised Romanization (`사랑해` is `saranghae`; the words are romanized as a whole, but the library does not write every sound change, `같이` stays `gati` where the Revised Romanization has `gachi`). Japanese is written in Hepburn without macrons (`ou`, `aa`, `kyō` is `kyou`): kana as they are, a kanji by the reading of its word (`pykakasi`), shared out over the characters when they are in different notes (`食べる` on three notes is `ta` `be` `ru`), `っ` as the first letter of the next sound (`kitte` is `t` `te` over two notes, `tte` in one), `ー` as the vowel before it, and the particles `は` `へ` as `wa` `e` and `を` as `wo`, `っち` as `cchi` (what the charters of the library write). A `は` or `へ` that the reader joins to the kana after a kanji word (`明日は|きっと`) is read as a particle, and a small table gives the reading a song sings to words that the reader reads as prose (`明日` `ashita` and not `asu`, `私` `watashi`, `君` `kimi`, a lone `日` `hi` and `人` `hito`). The reader gives one reading to a word without its sentence, so another reading of a kanji outside the table is wrong (`夕焼け空` is `yuuyakesora` where it is sung `yuuyakezora`, `月明かりの下` is `getsumeikarinoshita`), and a `は` at the end of a longer kana word is read `wa` even when it is no particle. On 100 hand-made lines it reads 98 right (`cutlet` with the same table 97, which does not pay for its dictionary). Han characters of a song in Korean are left as they are. Every other script (Thai, Arabic, Hebrew, the Indic scripts, Armenian, Georgian, Ethiopic and the rest) is romanized by `uroman` a note at a time, in its generic spelling (`สวัสดี` is `swatdii`, `שלום` is `shlvm`): it is not the spelling the charters of such songs use, and Arabic and Hebrew come without vowels, as they are written (see `--romanize_vowels` below). Lyrics in Latin letters are left as they are; when nothing changes no second chart is written.

```commandline
-i XYZ --romanize
```

Disabled by default. The GUI has it as "Romanized Chart".

### Vowels in Romanized Arabic and Hebrew (`--romanize_vowels`)

Arabic (also Persian and Urdu, which use its letters) and Hebrew leave most vowels out, so their romanized chart is consonants for the most part (`שלום` is `shlvm`). With this option, together with `--romanize`, a phoneme model listens to the separated vocal line by line, and the vowels it hears are put between the written letters of each note; a `v`, `w` or `y` heard as a vowel is written as that vowel (`shalom`). The main chart does not change. Only charts with Arabic or Hebrew letters load the model (`facebook/wav2vec2-lv-60-espeak-cv-ft`, over 1 GB, downloaded once). When it cannot run, the romanized chart is written with the consonants, and the failure is listed in the info file. With an UltraStar txt as input the audio is not listened to, so no vowels are added. `tools/romanize_vowels.py` writes a chart both ways and measures them against a hand-made one.

Treat the result as a draft to correct by hand. It was measured on two songs (Persian and Hebrew) whose charts are in Latin letters, by taking their vowels out and putting the heard ones back: the letters wrong against the chart's own spelling fell from 45.5% to 22.0% and from 47.8% to 28.0%. On ten lines of the Persian song written out in the Persian script, against the same chart's Latin spelling, they fell from 31.7% to 18.3%. The Hebrew script itself has not been measured.

```commandline
-i XYZ --romanize --romanize_vowels
```

Disabled by default. The GUI has it as "Romanized Vowels (experimental)".

### Vocal Runs, Riffs and Acrobatics as Notes (`--vocal_runs_as_notes`)

Singers often sing more than one pitch on a syllable: a step up or down that is held, a run over several pitches, or a quick flip a tone away and back. Depending on the style this is called a melisma, a mordent, a turn, a grace note, a neighbour note, a trill, or a vocal run or riff. UltraSinger charts such a syllable as one held note, or with fewer notes than are sung. With this option the note is split there, and every sung pitch becomes a note of its own (`~`).

**The song becomes noticeably harder to sing.** Professional charts rarely notate singing this finely: at most of these places they keep the one held note, so the option is off by default. Turn it on when the chart should follow the singer as closely as possible. Unlike the `score` [chart style](score.md#chart-style-singable-vs-score---chart_style-gui-settings--post-processing--chart-style), which rebuilds every note from the recording, it keeps the singable chart and only adds these steps and flips.

Two things are found in each note:

- **Steps and runs.** The sung pitch of the note is cut into plateaus, stretches of at least 80 ms on one pitch; each plateau becomes a note. What the singing only passes through is no note: the glide between two pitches, the scoop into a note and the voice falling off at its end (a first or last plateau shorter than 150 ms). A wide vibrato is averaged out first, so its swings are no steps. Pitches count as the games score them, octaves folded, so an octave error of the pitch detection never splits a note; a jump of more than 4 semitones between two plateaus is taken for such an error. The note keeps its pitch on the plateau it has it from, and the other plateaus are charted by their distance to it.
- **Flips.** A quick departure that is too short for a plateau: a pitch change of at least `--vocal_runs_threshold` semitones that lasts 50 to 400 ms inside a note held for at least 350 ms, with the voice steady on the held pitch before and after it. In a note sung with vibrato, a flip has to leave the held pitch by one and a half times the extent of the vibrato. Jumps of more than 4 semitones are ignored. A quick flip is often sung short of its pitch, so the flipped note goes to the nearest note of the song's key within one semitone of what was measured (unless `--disable_quantization` is set).

`--vocal_runs_threshold` (default 1.0, GUI: **Vocal Runs Threshold**) sets how readily both are found: lower finds more and smaller flips, and steps the singing settles on less clearly. The pieces are placed on the beat grid. Freestyle and rap notes are never split. Runs on the final notes, before the golden notes are picked, and only on the separated vocal. The pitch is that of the separated vocal stem itself (the lead vocal when the note pitches come from it, so a backing voice is never charted as a run), not that of the denoised vocal the notes are made from: its noise reduction can smear a quick whole-tone flip to half a tone or less.

With a [segmentation model](#model-based-note-segmentation---segmentation_model) the notes follow runs closely already, and this option adds little.

**Without the option**, notes made from words still get the clearest of these steps (a pitch the singing stays on for long, or far away from the note's) — professional charts have those as notes of their own — and a word-based note that is charted beside the pitch the singing clearly stays on takes the sung pitch. Both compare the notes with the pitch of the separated vocal stem; the word notes themselves are made from the denoised vocal, and the pitch refinement can move a note to a tone the games' pitch detection mishears. On 94 songs with hand-made charts the two raised the agreement of the word-based charts with the hand-made ones by 1.0 points (78 songs gained, 13 lost). The steps are part of the pitch-change split (`--no_pitch_change_split`), the sung pitch of the pitch refinement (`--disable_refine_pitch`). The notes of a segmentation model get neither: they have their pitches and steps from the vocal stem already.

```commandline
-i XYZ --vocal_runs_as_notes
```
