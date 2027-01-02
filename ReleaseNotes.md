# Version: 0.1.0.dev1
Date: 2026.07.05
- New since 2 December 2026:

  **A song's own language**
  - GUI: once the language mode or the language is chosen in the settings of a song, both stay, also when they equal the general settings; before, such a song followed a later change of the general setting

  **Songs by link**
  - A Deezer track link works as input: Deezer names the song, the audio comes from the matching video on YouTube Music or YouTube
  - GUI: paste or drop a Deezer track, playlist or album link into the queue, one song per track
  - GUI: the videos of Deezer songs are searched in the background as soon as the songs are in the queue. A song without a sure video is marked orange and waits until you choose one (or a file or a link of your own) in a window with the closest videos, instead of failing; the video of any other Deezer song can be looked at, and changed until it is converted; a finished song can be added to the queue once more with another one ([details](docs/gui.md#the-video-of-a-deezer-song))
  - A Deezer track link whose videos cannot be searched (no connection, or the video platform refuses more requests), or whose matching video fails while it is downloaded, ends with an error that says so, not with "no video matches"
  - A Deezer track link can also give your own file or video its artist, title and cover (`--streaming_url`; GUI: the field "Deezer Link" in the settings of a song), for a track without a matching video or a video of your choice. The audio is that of the file or video. A warning tells when the audio is 10 seconds or more longer or shorter than the track ([details](docs/options.md#a-file-or-a-video-named-by-a-deezer-link))
  - A song named by Deezer keeps the cover of its track: the video's thumbnail no longer takes its place when the found lyrics have another length than the audio
  - The song lookup waits much longer for a busy song database, remembers its answers for a day and looks a video up while the GUI shows it; a cover keeps its cover mark in the name. Requests to the song database now carry a random id of your installation

  **Lyrics, lines and notes**
  - Lines are split at pauses of the singing, lines longer than 3 s at their best pause, and repeated lines alike (on by default, `--disable_line_splitting`)
  - With a segmentation model, notes where the lyrics have a gap stay without lyrics instead of pulling the next word early (on by default)
  - A `~` that repeats the pitch of the note before it without a rest joins that note (on by default)
  - Found lyrics lines squeezed into a place where nothing of them is heard are left out (not for Japanese and Chinese)
  - With a segmentation model (or `--octave_consistency`), a held tone keeps one octave
  - The score chart refit joins a fluttering tone into one note
  - A silence inside a word no longer breaks it into two words, and merging notes no longer shortens one
  - The key is detected from the whole song, without its silent parts
  - SwiftF0 pitches outside the singing range (C2 to C6) are ignored; a note left without any takes the pitch before it

  **New options**
  - Convert on another PC over SSH (`--remote_host user@host`), for a computer without a capable graphics card: a PC with Linux that has UltraSinger installed does the whole conversion and only the finished song folder comes back ([how to set it up](docs/remote-conversion.md))
  - Duets (`--duet`, off by default): the second singer's notes are written as part P2; works best with a free Hugging Face token (`--hf_token`). Re-pitching a duet chart keeps both parts
  - Romanized chart (`--romanize`, off by default): a second chart with the lyrics in Latin letters, for Cyrillic, Greek, Chinese, Japanese, Korean and other scripts; `--romanize_vowels` (experimental) adds the vowels of Arabic and Hebrew
  - Chart confidence (with a segmentation model and a chart confidence model of your own): how far the finished chart can be trusted and which lines are doubtful; on by default when a model is there
  - `--title_note` adds a text to the folder name, file names and chart title, to tell conversions of one song apart
  - A local file is looked up by the artist and title in its tags, then by its file name (`--metadata_source`: `auto`, `tags` or `musicbrainz` as before; GUI: Settings → Post-Processing → "Song Name From"). When nothing is found, a file named "Artist - Title" keeps that name and takes the year and genre of its tags
  - Artist and title as given (`--song_artist`, `--song_title`; GUI: the fields "Artist" and "Title" in the settings of a song), for a file or a video with the wrong name: they stay exactly as typed, and the song is looked up by them for its year, genres and cover. For local files and links; one of the two is enough, the other one is found as usual ([details](docs/options.md#artist-and-title-as-given)). `--song_year` and `--song_genre` are taken instead of those found; a local file is not looked up with `--metadata_source tags`
  - A local file without a cover from the song database takes the picture in the file as its cover (ID3, FLAC, Ogg, MP4; not with "File name only"). Given with a video link, a file without a readable picture gets the video's thumbnail; for live recordings and covers the thumbnail still comes first
  - A cover of the song database that cannot be read no longer ends the run of a local file
  - A song with an apostrophe in its title gets the year of its first release, and its cover from the early releases: the song database writes `’` for some recordings and `'` for others, and only one kind counted

  **Remote speech-to-text**
  - A hosted multimodal model (`gemini`, with its own API key) is a second provider and now the default. It only supplies the lyrics text when no found lyrics align; the local transcription still runs. Without a capable GPU, choose `--remote_stt_provider openai-compatible`
  - With only a key for an OpenAI-compatible endpoint, that endpoint is still used

  **GUI**
  - The pitch context model has its own Train button and window; the button next to the chart confidence model explains how that one is trained
  - The settings have the new options for duets (with the token), romanized chart, line splitting, notes without lyrics, joining of held notes, chart confidence and remote speech-to-text provider; the title note is set per song
  - The queue list shows a song under the artist and title typed in its settings, and the old name on hovering
  - A finished song that is queued again keeps its own settings (typed name, title note, own lyrics, language, ...) instead of starting without any
  - An imported queue file can no longer switch on remote speech-to-text or the LLM correction, which use your API key and can cost money, nor change their provider, retry or timeout settings; nor can it switch on the online lyrics lookup. It can still switch all three off. The notes after an import say why a setting was left out
  - The settings of a song open wide enough for all their fields: the reset buttons at the right were outside the window
  - The GUI, its conversions and trainings start with the installed Python environment, without going through uv

  **Tools, installer & fixes**
  - Creating notes and audio chunks and reading a chart print their progress when they take long
  - Steps that fail while a conversion goes on (a lyrics lookup, the onset correction, remote speech-to-text, ...) are listed as the last lines of the console output, in the settings info file and as a count in the GUI queue, no longer only as one printed line each
  - Repository plugins and models can be pinned to a commit or tag (`owner/repo@<commit>`); the plugins' commit is shown and written to the info file
  - The chart comparison compares duet charts part by part
  - NixOS: `shell.nix` provides a working environment

- Changes since 0.0.13dev16 (fork):

  **Chart quality & scoring**
  - ptAKF chart refit (on by default): note boundaries and pitches are rebuilt from the same pitch detector the karaoke games use for scoring — real in-game Medium scores rose from ~73% to ~92-98% on test material
  - Exact-tone segmentation: runs and ornaments become visible note staircases instead of staying flat on one pitch
  - Refit fill (on by default): sung-but-uncharted regions (ad-libs, vocalises) get placeholder notes
  - Unhittable notes (no voiced frame in their window) are marked freestyle instead of counting as guaranteed misses
  - Real game-score report (ptAKF vs. the extracted vocals) for Easy/Medium/Hard after every conversion — in the console, the info file and the GUI queue tooltip; the internal simple/accurate estimate is now fallback-only
  - Syllables are distributed across split notes (nicer karaoke text); golden note generation (`--golden_notes`, opt-in)
  - Weighted-median pitch, octave-error correction passes, vocal-centre safety net, improved BPM detection and linebreaks, onset-based timing correction, `--bpm` and `--octave` overrides, key quantization fixes

  **Pitch & separation pipeline**
  - FCPE added as alternative pitch backend (`--pitcher fcpe`); SwiftF0 remains the default
  - Mel-Band-Roformer is the default separation model (better real-world pipeline results); deterministic separation
  - Separate audio paths for transcription vs. pitch detection; gentler denoising; pitch-frame reuse makes the refinement/scoring phase ~27x faster

  **Lyrics**
  - Reference-lyrics-first pipeline: synced/plain LRCLIB lyrics with local forced alignment take priority over transcription
  - Remote speech-to-text (`--remote_stt`, experimental): an OpenAI-compatible cloud endpoint supplies the text for users without a capable GPU — timing always stays local; with rate-limit retry and a filterable model dropdown in the GUI
  - LLM lyric correction (`--llm_correct`, experimental) with configurable providers; language misdetection on long instrumental intros fixed (VAD-filtered detection), language-aware alignment-model selection
  - Syllable-level note splitting and vocal gap fill (experimental); freestyle detection for unpitchable passages (growls, rap, spoken word)

  **GUI**
  - Full desktop GUI: embedded video browser with quality badge and cookie capture, conversion queue with per-song settings/re-queue/clone, real-time log with stage detection, unified settings page with per-option tooltips, LLM provider manager, yt-dlp one-click updater
  - Full-quality video downloads restored via the bgutil PO-token provider (auto-built by the installer, auto-started by the GUI); provider startup is antivirus-tolerant and logs to .potoken/provider.log

  **Installer & environment**
  - Hardware-aware entry points `install/auto_install.bat|.sh`: GPU auto-detection with CUDA/CPU pick, VRAM-tier advice (CLI flags and GUI paths), ffmpeg check with automatic install on Windows
  - Portable Python fallback: without a system Python 3.12/3.13, uv downloads a self-contained interpreter (app-local store if the global one is broken)
  - Corporate-proxy support: standard proxy variables everywhere, loopback bypass for the local provider, OS certificate store for TLS-inspecting proxies (runtime via truststore, installer via UV_SYSTEM_CERTS auto-enable), GUI proxy settings
  - Persistent CPU/CUDA PyTorch index configuration; hardened install scripts

  **Tools**
  - Library triage tool (experimental, see docs/library-triage.md): moves corrupt or badly-scoring songs out of a library, dry-run by default
  - Library rescore tool (find the weakest generated charts), regression benchmark (real game scores vs. a baseline), UltraStar compatibility fixer, format-aware chart comparison tool

  **Infrastructure & fixes**
  - CI: full pytest suite on every push/PR, with GUI tests genuinely executed (Qt runtime + ffmpeg on the runner); 850+ tests
  - MusicBrainz cover-art embedding compatible with strict players (size-capped, zero padding); routine cover-art 404s are quiet
  - Metadata tags (ID3/Vorbis) for output audio; language hint from video metadata; many CLI/GUI consistency fixes and documentation overhauls

# Version: 0.0.13dev16
Date: 2026.03.04
- Changes:
  - Download Cover from MusicBrainz
  - Fix selection of whisper model
  - Added colab notebook
  - Optimized whisper language check with confidence
  - Improved arguments, so you dont need to use true or false
  - Added interactive mode
  - Use user defined ffmpeg path
  - Show GPU Name and VRAM
  - No linebreak before the last 'E' word for UltraStar txt files
  - Download yt video/audio only once
  - Support for video as input
  - Optimise scale detection
  - Added quantization by key
  - Changed installer to uv
  - Drop crepe for SwiftF0
  - upgrade to python 3.12

# Version: 0.0.12
Date: 2024.12.19
- Changes:
  - Reduce Memory usage by clearing cache in whisper
  - Add lyrics to midi file
  - Split word by note changes
  - Upgrade UltraStar Format to Version 1.2.0 (Use of VIDEOURL)
  - Use yt with cookies
  - Some docker container improvements
  - Fix keep-cache option
  - Fix numbers in lyrics and transcribtion
  - Fix model path option
  - Fix error in PDF sheet generation
  - Fix hypen language download
  - Fix install scripts
  - Some bug fixes and improved error handling and logs

# Version: 0.0.11
Date: 2024.07.06
- Changes:
  - Better linebreak calculation
  - Remove cache folder when finished
  - Remove audio from yt video
  - Added install and start scripts
  - Added Docker support
  - Added sheet music generation

# Version: 0.0.10
Date: 2024.05.01
- Fix:
  - remove whitespace from the beginning and end of title and artist
  - image conversion to jpeg for transparent or RGBA
  - index out of range error in when list is empty from musicbrainz

# Version: 0.0.9
Date: 2024.02.06
- Fix:
  - Re-Pitch mode now re-pitch the audio again
  - Re-Pitch mode now show the text and lines in plot

# Version: 0.0.8
Date: 2024.01.03
- Changes:
  - Plot words
- Fix:
  - Missing word lines in plot

# Version: 0.0.7
Date: 2023.12.29
- Changes:
  - Added format version support for 0.3.0, 1.0.0 and 1.1.0

# Version: 0.0.6
Date: 2023.12.28
- Changes:
  - Optimized the removing of silence in transcription data
  - Mute the processing audio in parts where no singing is detected
  - Plot muted audio

# Version: 0.0.5
Date: 2023.12.23
- Changes:
  - Format GENRE string
  - Extract year from date

# Version: 0.0.4
Date: 2023.12.16
- Changes:
  - Optimized the conversion to Mono
  - Removed limitation to mp3 and wav audio formats
  - Added option float32 to demucs