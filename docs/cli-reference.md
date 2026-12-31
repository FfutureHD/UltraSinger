# 📖 How to use the App

_Not all options working now!_
```commandline
    UltraSinger.py [opt] [mode] [transcription] [pitcher] [extra]

    [opt]
    -h      This help text.
    -i      Ultrastar.txt
            audio/video like .mp3, .mp4, .wav, video platform link,
            Deezer track link (audio from YouTube Music or YouTube;
            a playlist or album: add it in the GUI)
    -o      Output folder

    [mode]
    ## if INPUT is audio ##
    default (Full Automatic Mode) - Creates all, depending on command line options
    --interactive - Interactive Mode. All options are asked at runtime for easier configuration

    # Single file creation selection is in progress, you currently getting all!
    (-u      Create ultrastar txt file) # In Progress
    (-m      Create midi file) # In Progress
    (-s      Create sheet file) # In Progress

    ## if INPUT is ultrastar.txt ##
    default  Creates all

    [separation]
    --separator           Vocal separation backend: demucs|audio_separator >> ((default) is audio_separator)
                          audio_separator runs deterministic Roformer-based models (same result every
                          run), Mel-Band-Roformer by default.
    --audio_separator_model  Model for audio-separator. Preset names or filenames from
                          https://github.com/nomadkaraoke/python-audio-separator >> ((default) is model_mel_band_roformer_ep_3005_sdr_11.4360.ckpt)
    --demucs              Demucs model name htdemucs|htdemucs_ft|htdemucs_6s|hdemucs_mmi|mdx|mdx_extra|mdx_q|mdx_extra_q >> ((default) is htdemucs)

    [transcription]
    --transcriber           auto|qwen3|whisper >> ((default) is auto)
                            auto: Qwen3-ASR 1.7B on a GPU with at least 5 GB free, for the 30 languages
                            it knows, else Whisper; qwen3: the same, with a note when Whisper has to
                            take over; whisper: always Whisper. Qwen3-ASR recognizes sung lyrics better
                            and is downloaded once (about 4.4 GB).
    --whisper               Multilingual model > tiny|base|small|medium|large-v1|large-v2|large-v3  >> ((default) is large-v2)
                            English-only model > tiny.en|base.en|small.en|medium.en
                            Choosing a Whisper model chooses Whisper, unless --transcriber is given too.
    --whisper_align_model   Custom wav2vec2 forced-alignment model from HuggingFace
                            (e.g. --whisper_align_model gigant/romanian-wav2vec2)
    --language              Language of the singing (e.g. en, de) for the transcription, the alignment
                            and the hyphenation. Without it the language is detected: by the
                            transcription when it runs (this replaces any earlier guess), else quickly
                            via Whisper tiny (~2-3s). Only when found synced lyrics let the
                            transcription be skipped (without remote speech-to-text of the
                            OpenAI-compatible provider, which replaces the local transcription), the
                            language metadata of a video URL is used instead.
                            WARNING: setting this for non-matching songs will degrade
                            alignment quality (e.g. --language en for German songs).
    --whisper_batch_size    Segments processed in parallel. 'auto' (default) scales to GPU VRAM: 16 (~8GB and larger) / 8 (5-7GB) / 4 (smaller). Lower manually if still low on GPU mem: slower, but transcription is UNCHANGED (the safe lever)
    --whisper_compute_type  Change to "int8" to save more GPU mem at a small accuracy cost; use only if lowering the batch size is not enough >> ((default) is "float16" for cuda devices, "int8" for cpu)
    --keep_numbers          Numbers will be transcribed as numerics instead of as words
    --vad_onset             VAD (Voice Activity Detection) speech activation threshold (0.0-1.0). Lower
                            values capture more vocal segments including soft/breathy singing.
                            >> ((default) is 0.35, WhisperX default: 0.5)
    --vad_offset            VAD speech deactivation threshold (0.0-1.0). Lower values keep segments active
                            longer during vocal dips. >> ((default) is 0.20, WhisperX default: 0.363)
    --no_speech_threshold   No-speech probability threshold (0.0-1.0). Lower values prevent Whisper from
                            classifying singing as silence. >> ((default) is 0.4, WhisperX default: 0.6)
    --ignore_audio          Re-pitch mode: keep the lyrics and timing of an ultrastar.txt input (-i) and
                            only recompute the pitch. Set automatically for a .txt input; with an audio
                            or video input it stops with an error.

    [pitch detection]
    --pitcher               Pitch detection backend: swiftf0|fcpe >> ((default) is swiftf0)
                            swiftf0: ONNX-based, CPU-only, fast and lightweight.
                            fcpe: GPU-accelerated (torchfcpe), more stable pitch contours with fewer
                            outlier jumps. Better for difficult vocals (metal, screamo). Best
                            performance on CUDA, falls back to CPU if unavailable.

    [post-processing]
    --bpm                   Override auto-detected BPM with a manual value (e.g., --bpm 120)
    --octave                Shift all notes by N octaves after pitch detection (e.g., --octave 1 for up, --octave -1 for down)
    --disable_hyphenation   Disable word hyphenation: words are not split into syllables (also not on the
                            notes of a segmentation model). Hyphenation is enabled by default.
    --disable_separation    Disable track separation. Track separation is enabled by default.
    --disable_onset_correction  Disable onset-based timing correction. Enabled by default.
    --disable_phoneme_word_starts  Do not move word starts by their sounds. Enabled by default: a word sung
                            on the held vowel of the word before ("your" for a moment, then "eyes" held)
                            starts where a phoneme recognizer hears its sounds begin, not at the end of
                            the held note. Needs the separated vocal and found lyrics; downloads a
                            phoneme model (about 1.3 GB) on first use.
    --disable_heard_word_starts  Do not start words where the transcription heard them. Enabled by default:
                            with a segmentation model and found lyrics, a word that the alignment of the
                            lyrics starts where no note of the model begins starts where the
                            transcription heard it, when a note begins there.
    --disable_vocal_center  Disable vocal-centre octave correction. Enabled by default.
    --disable_quantization  Disable key quantization. Enabled by default, removes pitch slides and out-of-key notes.
    --syllable_split        Keep syllable-level note splits at pitch changes (experimental). Disabled by default.
    --vocal_gap_fill        Fill un-transcribed vocal gaps with placeholder notes (experimental). Disabled by default.
    --pitch_change_split    Split notes at pitch change boundaries within a syllable. Detects sustained pitch
                            changes (melismas, runs) and creates separate notes for each pitch region. Uses
                            vibrato-aware detection (region median comparison) to avoid false splits. Enabled
                            by default. A word-based note is also split where the singing clearly settles
                            on another pitch in the separated vocal (the clearest steps of
                            --vocal_runs_as_notes).
    --no_pitch_change_split Disable pitch-change splitting (revert to one note per word).
    --pitch_notes           Generate notes from pitch contour instead of word timing (experimental). Best for
                            melismatic songs with runs and slides. Notes are segmented by pitch stability, then
                            split at word boundaries so each word gets its own note. When lyrics lookup is active,
                            reference lyrics fill remaining placeholder notes. Disabled by default.
    --pitch_context         off|balanced|strong, default off. With a segmentation model and a pitch context model
                            (--pitch_context_model): move single notes by up to two semitones, from the pitch that
                            was sung to the pitch a hand-made chart would write, judged from the note's pitch
                            frames, its neighbour notes and the song's key. balanced moves about one note in eighteen:
                            more notes exactly on the charted pitch, as many within one semitone of it. strong
                            moves about one note in nine: the most exact pitches, a few less within one semitone.
                            The octave of a note stays; freestyle notes and the notes the pitch refinement moved
                            are never touched. Without a usable model file the conversion says so and goes on
                            without it.
    --pitch_context_model   Path to a trained pitch context model (.npz). Train your own on the hand-made charts of
                            your UltraStar library with tools/train_pitch_context.py (see docs/pitch-context-model.md).
                            No model is shipped. Only used together with --pitch_context balanced or strong. Without
                            it, the model of the repository is used when one is set (--segmentation_model_repo).
    --pitch_context_model_repo  Repository of the pitch context model, as owner/repo[/path/model.npz] (default file
                            pitch_context.npz). Only needed when the model is not pitch_context.npz in the root
                            of the repository of --segmentation_model_repo.
    --disable_chart_confidence  Do not rate the finished chart. Enabled by default: with a segmentation model and a
                            chart confidence model, the conversion tells how much agreement with a hand-made
                            chart it expects (in percent, with a traffic light: red for the charts it expects
                            among the worst fifth) and which chart lines are doubtful, by line number and first
                            words. The same is written next to the chart as "<song> [Confidence].json". The
                            chart itself is never changed. Without a model the conversion says so in one line.
    --chart_confidence_model  Path to a trained chart confidence model (.npz), made with
                            tools/train_chart_confidence.py (see docs/chart-confidence.md). No model is shipped.
                            Without it, the file chart_confidence.npz of the repository is used when one is
                            set (--segmentation_model_repo).
    --repository_plugins    Download the folder plugins of the repository (--segmentation_model_repo) and load
                            the plugins in it (plugins/name.lyrics.py: a lyrics source). Plugins are programs
                            that run with your rights: only use this with a repository that you control,
                            and name a commit (--segmentation_model_repo owner/repo@<commit>): the plugins
                            are then those you looked at; without one the head of the default branch is run,
                            with a warning. The commit used is shown and written to the info file.
                            Off by default.
    --disable_lyrics_lookup Disable LRCLIB lyrics lookup. Enabled by default, fetches verified reference
                            lyrics to correct Whisper transcription errors. No API key needed. When LRCLIB
                            has no lyrics of the song, far too few, only plain ones, or ones with few of the
                            transcribed words, the lyrics database of music.163.com is asked too.
    --lyrics_file           Your own lyrics of the song: a text file with plain lines or LRC lines with
                            times. Used instead of a lookup. Default: the file next to the input file under
                            its name (Song.mp3: Song.lrc, then Song.txt), if there is one.
    --lyrics_sources_dir    Folder of lyrics sources of your own (Python files with a find_lyrics function).
                            Default: lyrics_sources in the settings folder (~/.ultrasinger).
    --disable_reference_lyrics  Disable the reference-lyrics-first pipeline. When LRCLIB provides synced
                            (timestamped) lyrics, they are used with wav2vec2 forced alignment to obtain
                            precise word-level timing — dramatically improving lyrics coverage and timing
                            accuracy. Without synced lyrics (or when their alignment fails), plain lyrics
                            are aligned the same way, with line times from the transcription's words, then
                            a --remote_stt text. When disabled, or when none of them can be aligned, the
                            notes come from the transcription.
                            Enabled by default.
    --disable_synced_lyrics_check  Use the times of synced lyrics as they are. Enabled by default: the
                            song is transcribed too (also when synced lyrics were found), and its words
                            check the lines: a line sung far from its time moves there, and a sung part
                            the lyrics lack (incomplete lyrics) gets the transcribed words, and a
                            line squeezed in where none of its words is heard is left out. Not with
                            --remote_stt --remote_stt_provider openai-compatible (it runs with the
                            default provider gemini, which keeps the local transcription); turning it
                            off saves the time of the transcription.

    [freestyle detection]
    --disable_freestyle_detection   Chart every note with a pitch. Enabled by default: notes that are sung
                                    without a pitch - screams, growls and other harsh vocals, shouted or
                                    whispered lines - become freestyle notes (displayed but not scored), on
                                    one pitch instead of the arbitrary ones the pitch detection gives them.
                                    A note has a pitch when the pitch detection is sure of one in the
                                    separated vocal, or when partials stand out of its spectrum (several
                                    voices at once); harsh vocals sung on a pitch keep their notes. Needs
                                    the separated vocal.
    --unpitched_as_rap              The notes the freestyle detection finds to be sung without a pitch
                                    become rap notes instead of freestyle notes: the games score them by
                                    rhythm only (any sound at the right time counts, the pitch is ignored).
                                    Notes that are freestyle already (backing vocals) stay freestyle notes.
                                    Off by default; only with the freestyle detection.

    [refinement]
    --disable_refine            Disable the reverse-scoring refinement pass. Refinement is enabled by default
                                and uses the game's C++ ptAKF (the pitch-detection algorithm the karaoke
                                games themselves use to score singing) to find and fix poorly-scoring notes.
    --refine_from_vocal         (legacy) Explicitly enable refinement (now the default)
    --disable_refine_pitch      Disable pitch refinement (enabled by default when refine is on; a note keeps
                                its octave, only its pitch class is corrected; notes from a segmentation
                                model keep a well-tracked pitch unless a second pitch track confirms the
                                correction). Part of it: a word-based note charted beside the pitch the
                                singing clearly stays on (steady and sure in the separated vocal) takes
                                the sung pitch
    --disable_refine_timing     Disable timing refinement (enabled by default when refine is on; always skipped
                                for notes from a segmentation model)
    --disable_refine_gap        Disable the GAP sweep, which shifts all notes together by up to 70 ms to where
                                the game scores them best (enabled by default when refine is on; always
                                skipped for notes from a segmentation model)
    --refine_hit_ratio          Notes below this hit ratio are pitch-corrected (0.0-1.0) >> ((default) is 0.4)
    --refine_timing_threshold   Milliseconds threshold before correcting timing >> ((default) is 30)
    --ptakf_refit               (legacy) Explicitly enable the ptAKF chart refit (now the default)
    --disable_ptakf_refit       Disable the ptAKF chart refit (rebuilds note boundaries and pitches from
                                the game's own pitch detector; enabled by default)
    --ptakf_refit_min_note_ms   Merge refit notes shorter than this into a neighbour when no beat is lost on
                                Medium (a tone that flutters between two semitones); one that is left is
                                left out, but for the first note of a syllable (0: keep all)
                                >> ((default) is 100)
    --ptakf_refit_fill          (legacy) Explicitly enable refit fill (now the default)
    --disable_ptakf_refit_fill  Disable charting sung regions outside all notes (ad-libs, vocalises,
                                melisma tails, as freestyle "~" lines; enabled by default when the refit is on)
    --ptakf_refit_fill_min_ms   Minimum uncharted voiced run length before it is filled >> ((default) is 300)
    --disable_score             Skip the score calculation (internal + game score) at the end of the
                                conversion. Scoring is enabled by default

    [golden notes]
    --golden_notes              Mark 10 held notes per song as golden "*" bonus notes, worth double score
                                in-game, like hand-made charts do (experimental). Disabled by default,
                                since it changes the score distribution. Long notes the singing stays on
                                pitch with are preferred (a golden note nobody can hit is worse than none),
                                with a bonus for the highest note of a phrase. Only normal notes held for
                                at least 200ms are eligible; freestyle and rap notes are never marked. At
                                most 15% of all scorable notes become golden (short songs), and at most 3
                                in each tenth of the song, so they do not pile up in one section.

    [duet]
    --duet                      Tell the singers of a duet apart: the notes of the second singer are written
                                as part P2 of the chart, the main singer as P1. The speaker diarization of pyannote
                                finds the singers (its model needs a free Hugging Face token, see --hf_token);
                                without a token the timbre of the notes is clustered, which tells two voices
                                apart less reliably. More than two voices are grouped into the two parts; choirs
                                and voices singing at once stay a weak spot. A song with a single singer stays
                                a chart of one part. Notes get the full vocal stem's pitch (no lead-vocal
                                pitch), so that the second singer is not lost as backing. Disabled by default.
    --hf_token                  Hugging Face token (read access) for the diarization model of --duet. Accept the
                                terms of huggingface.co/pyannote/speaker-diarization-community-1 once, then
                                create the token at huggingface.co/settings/tokens. Can also be given as HF_TOKEN
                                environment variable, which keeps it out of the process list.

    [romanized chart]
    --romanize                  Write a second chart, "<name> [romanized].txt", next to the first: the same
                                notes and timing, the lyrics in Latin letters, so that a song in a script
                                UltraStar Deluxe does not show well can be sung by anyone. Cyrillic (Russian,
                                Ukrainian, Belarusian, Bulgarian, Serbian, Macedonian) and Greek in the
                                spelling of community charts (zh, kh, ch, sh, ts, yu, ya), Chinese as pinyin
                                with tone marks, Japanese in Hepburn and Korean in Revised Romanization; every
                                other script (Thai, Arabic, Hebrew, Indic ...) in a generic spelling, Arabic and
                                Hebrew without vowels. Lyrics in Latin letters get no second chart. Disabled by default.
    --romanize_vowels           Experimental, with --romanize: put the vowels of Arabic and Hebrew, heard in the
                                vocal, into the romanized chart. A rough draft: in a measurement about a fifth to
                                over a quarter of the letters were still wrong. Needs the separated vocal and a
                                phoneme model (over 1 GB, downloaded once). Disabled by default.

    [vocal runs]
    --vocal_runs_as_notes       Vocal runs, riffs and acrobatics as notes (harder): split a note where the
                                singing goes to another pitch within the syllable - a step that is held,
                                a run over several pitches, or a quick flip to another pitch and back
                                (mordents, turns, grace notes, neighbour notes, trills) - and chart each
                                sung pitch as a note of its own. Makes the song noticeably harder to sing,
                                and professional charts rarely notate singing this finely - they mostly
                                keep the one held note. Unlike --chart_style score, every other note stays
                                as it is. Needs the separated vocal. Disabled by default.
    --vocal_runs_threshold      Semitones the singing has to leave a held note by to count as a flip, and
                                with it how clearly it has to settle on another pitch to count as a step
                                (0.3 to 4.0; lower finds more, also smaller ones) >> ((default) is 1.0)


    [llm lyric correction]
    --llm_correct           Enable LLM-based lyric post-correction (disabled by default)
    --llm_api_base_url      LLM API base URL >> ((default) is https://api.openai.com/v1)
    --llm_api_key           LLM API key (or set LLM_API_KEY env var)
    --llm_model             LLM model name >> ((default) is gpt-4o-mini)
    --llm_no_retry          Disable automatic retry on rate limit (HTTP 429). Retry is enabled by default.
    --llm_retry_wait        Seconds to wait between retries >> ((default) is 60)
    --llm_retry_max         Maximum retries per text chunk >> ((default) is 3)

    [remote speech-to-text]
    --remote_stt                 Enable remote (cloud) speech-to-text (disabled by default): a service
                                  writes down the sung lyrics; not asked when synced lyrics align at
                                  the first attempt.
                                  The notes are always timed locally.
    --remote_stt_provider        gemini|openai-compatible >> ((default) is gemini)
                                  gemini: a hosted multimodal model transcribes the sung lyrics
                                  (text only, its lines placed by the words of the local
                                  transcription, which then still runs; its own API key)
                                  openai-compatible: an "/audio/transcriptions" endpoint that
                                  replaces the local transcription (useful without a capable GPU)
    --remote_stt_gemini_model    Model id for --remote_stt_provider gemini >> ((default) is gemini-flash-latest)
    --remote_stt_gemini_api_key  API key for --remote_stt_provider gemini, its own key (or set the
                                  ULTRASINGER_REMOTE_STT_GEMINI_API_KEY env var)
    --remote_stt_api_base_url    OpenAI-compatible API base URL >> ((default) is
                                  https://api.groq.com/openai/v1)
    --remote_stt_api_key         API key (or set ULTRASINGER_REMOTE_STT_API_KEY env var)
    --remote_stt_model           Remote STT model name >> ((default) is whisper-large-v3)
    --remote_stt_timeout         Seconds to wait for the remote STT response before falling back to
                                  local Whisper >> ((default) is 120)
    --remote_stt_no_retry        Disable automatic retry on rate limit (HTTP 429; with --remote_stt_provider
                                  gemini also on 503 "overloaded"). Retry is enabled by default.
    --remote_stt_retry_wait      Seconds to wait between retries >> ((default) is 60)
    --remote_stt_retry_max       Maximum retries >> ((default) is 3)

    [output]
    --title_note            Text added after the song title, e.g. "[confidence on]" or "(live, 1999 tour)":
                            only in the song folder name, its file names and the chart's #TITLE, so that
                            conversions of one song with other settings can be told apart. Every lookup
                            (song database, cover, lyrics, second lyrics database, LLM correction) and the
                            audio tags keep the title without it. Line breaks are removed. In the folder
                            and file names the note takes at most 30 characters (#TITLE keeps all of
                            it). For an UltraStar txt input the chart's title is kept as it is; when
                            converting an earlier output again, clear or change the note. Off by default
    --format_version        0.3.0|1.0.0|1.1.0|1.2.0 >> ((default) is 1.2.0)
    --linebreak_timing      yass|usdx|after_last_note: when the view changes to the next line >> ((default) is yass)
                            yass: in a pause of 2 s or more the sung line stays 1-2 s after its last note,
                            in shorter pauses the next line comes 2-4 beats before it starts (10 beats after
                            the line in pauses of more than 16 beats);
                            usdx: 2 beats after the line (1 beat in a pause of 2 beats, at the next line's
                            start in shorter pauses); after_last_note: right after the line's last note
    --disable_line_splitting  Keep the lines as the lyrics (or the pauses found) give them. Enabled by
                            default: lines are split at pauses of the singing (0.25 s or more) and lines
                            longer than 3 s at their best pause, and repeated lines are split alike
    --disable_notes_without_lyrics  With a segmentation model: give every note lyrics, as before. Enabled by
                            default: notes in a gap of the lyrics (an intro vocalise, an ad-lib, a backing
                            hook) stay without lyrics, as freestyle "~" notes in lines of their own,
                            instead of pulling the next word onto them seconds early
    --disable_held_note_joining  Keep a "~" note that repeats the pitch of the note before it without a rest.
                            Enabled by default: such a note is joined to the note before
    --disable_karaoke       Disable creation of karaoke txt file. Karaoke is enabled by default.
    --create_audio_chunks   Enable creation of audio chunks. Disabled by default.
    --disable_midi          Disable MIDI file creation. MIDI is created by default.
    --no_metadata_tags      Skip writing ID3/Vorbis tags (title/artist/year/genre/cover) to output
                            audio. Tags are written by default.
    --keep_audio_in_video   Keep full audio (vocals+instrumental) in the output video. Disabled by default.
    --write_settings_info   Write ultrasinger_parameter.info with all settings and scores to output dir.
    --plot                  Enable creation of plots. Disabled by default.
    --keep_cache            Keep the cache folder (intermediate files) in the song folder. Removed by default.
    --cache_folder          Folder for the cache folders of the conversions, never the song folder
                            >> ((default) is %LOCALAPPDATA%\UltraSinger\cache, on Linux/macOS ~/.cache/ultrasinger/cache)

    [denoise]
    --denoise_nr            Noise reduction in dB (0.01-97). Lower preserves more vocal detail. >> ((default) is 20)
    --denoise_nf            Noise floor in dB (-80 to -20) >> ((default) is -80)
    --disable_denoise_track_noise  Disable adaptive noise floor tracking >> ((default) tracking is enabled)

    [yt-dlp / metadata]
    --cookiefile            File name where cookies should be read from and dumped to.
    --download_rate_limit   Highest download speed of a video link in KiB/s, 0 for no limit
                            >> ((default) is 2000, about 16 Mbit/s). The video platform can slow down
                            or block a connection that downloads a lot (also for watching videos on
                            the other devices of the network).
    --max_video_resolution  Highest resolution of the video, e.g. 1080 for 1080p: up to 1920x1080, or
                            1080x1920 for a portrait video. 0 for no limit >> ((default) is 1080).
                            4K videos are large. A soft limit: the best format at or below it is
                            taken, else the smallest one above, so that no video fails for it.
    --max_video_fps         Highest frame rate of the video, 0 for no limit >> ((default) is 60).
                            A soft limit like the resolution, among the formats of the resolution.
    --video_url             Video URL for metadata lookup when -i is a local file.
                            When -i is a video URL, UltraSinger extracts artist/title
                            directly from the video platform. When -i is a local file,
                            UltraSinger searches MusicBrainz for metadata and cover art
                            by the tags of the file or by its name ("Artist - Title.ext"),
                            see --metadata_source. This fails for a file without tags and
                            with a generic name like "video.avi".
                            --video_url provides a fallback: the audio is loaded from the
                            local file (-i), but artist/title are fetched from the video
                            URL instead of relying on the file (the song is looked up and named by them).
                            The cover comes from that lookup, else from the picture in the file (see
                            --metadata_source), else from the video's thumbnail; for a live recording
                            or a cover the thumbnail comes first.
                            The GUI uses this automatically when downloading via the
                            embedded browser (pre-downloaded audio + video platform metadata).
                            Not needed when -i is already a video URL.
                            (--youtube_url is accepted as a deprecated alias.)
    --streaming_url         Link of a Deezer track that names the song of the input (-i), a local audio/video
                            file or a video link: for a track without a matching video, or a video of your
                            own choice. Artist, title and cover are the track's, not those of the tags, the
                            file name or the video (also with --video_url); the year and the genres come from
                            MusicBrainz (not for a local file with --metadata_source tags: only the year, from
                            Deezer). --song_artist and --song_title come before its name. The audio is that of
                            the input: no audio comes from Deezer. When its length differs from the track's by
                            10 seconds or more, a warning says so. Not for an UltraStar .txt, which keeps the
                            name of its chart, nor with a Deezer link as the input, which names the song itself
    --song_artist           The song's artist, when the tags, the file name or the video have it wrong: it
                            stays exactly as given. The song is looked up in the song database (MusicBrainz)
                            by it, for the year, the genres and the cover. Without --song_title, the title is
                            found as usual. For a local file and a link (also with --video_url), not for an
                            UltraStar .txt, which keeps the name of its chart. A local file is not
                            looked up at all with --metadata_source tags
    --song_title            The song's title, as --song_artist: exactly as given, without the mark of a live
                            recording or a cover. Without --song_artist, the artist is found as usual
    --song_year             The song's year (written as #YEAR), with --song_artist or --song_title: it is
                            taken instead of the one found; "" for none
    --song_genre            The song's genres, comma-separated (written as #GENRE), with --song_artist or
                            --song_title: they are taken instead of those found; "" for none
    --metadata_source       auto|tags|musicbrainz - where the name of a local audio or video file
                            comes from (artist, title, year, genre) >> ((default) is auto)
                            auto: the song is looked up in the song database (MusicBrainz) by the
                            artist and title tags of the file (ID3 and the tags of other formats).
                            Its file name is looked up when it does not have both tags, or when
                            nothing is found by them and the name is "Artist - Title". When nothing
                            is found at all, the song keeps such a name, with the year and genre of
                            the tags; any other file is named by each tag it has.
                            tags: the tags name the song (the file name what they lack), no lookup
                            and no cover from it.
                            musicbrainz: the file name is looked up and the tags are ignored, for
                            badly tagged files.
                            A song without a cover from the song database takes the picture in the file
                            (the front cover before others), except with musicbrainz; with --video_url
                            and no readable picture, the video's thumbnail (which comes first for a
                            live recording or a cover).
                            With --video_url the video names the song (the file, when the video's
                            details cannot be read). --song_artist and --song_title come before all of
                            these, then --streaming_url. A link and --video_url are looked up with tags as well
    --yt_po_token           GVS Proof-of-Origin token for yt-dlp (web.gvs). Without it the
                            video platform limits downloads to a reduced format set or blocks
                            them (HTTP 403). The GUI captures this token automatically from its
                            embedded browser while a video plays and passes it through (with the
                            cookies only while signing in is allowed), restoring full-quality
                            downloads. For manual CLI
                            use see yt-dlp's PO token guide
                            (https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide).
                            Can also be given as ULTRASINGER_YT_PO_TOKEN environment
                            variable, which keeps it out of the process list.

    [device]
    --force_cpu             Force all steps to be processed on CPU.
    --force_whisper_cpu     Only the transcription will be forced to cpu (so Whisper transcribes:
                            Qwen3-ASR needs the GPU)

    [paths]
    --musescore_path        Path to MuseScore executable
    --ffmpeg                Path to ffmpeg and ffprobe executable

    [another PC]
    --remote_host           Convert on another PC, reached over SSH (user@host, or a name of the SSH
                            configuration), and bring only the finished song folder back: for a computer
                            without a capable GPU. UltraSinger of the same version has to be installed
                            there, on Linux, and the login has to work without a password (a key).
                            Local files are uploaded, a link is downloaded by the PC. Not with
                            --interactive (see docs/remote-conversion.md)
    --remote_folder         The folder of UltraSinger on that PC, in quotes when it starts with ~
                            >> ((default) is ~/UltraSinger)
    --remote_ignore_gpu_use  Convert there also while most of the memory of its GPU is in use
```

For standard use, you only need to use [opt]. All other options are optional.
