"""The command line parser of UltraSinger.py as it was before the option table
(modules/options.py): getopt and one long chain of ``elif``. Kept as it was so
that a test can feed old and new the same command lines (the options
keep working as they are written today), until the old parser has proved
itself. Not used by the program."""

import getopt
import math
import os

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted, gold_highlighted, red_highlighted
from modules.errors import EarlyExit, UsageError
from modules.common_print import print_help
from modules.Audio.separation import AudioSeparatorModel, DemucsModel, SeparatorBackend
from modules.Speech_Recognition.Whisper import WhisperModel
from modules.Ultrastar import ultrastar_writer
from modules.Ultrastar.ultrastar_txt import FormatVersion
from src.UltraSinger import PITCH_CONTEXT_STRENGTHS, TRANSCRIBERS, is_url, settings


# Options of the earlier freestyle detection, which had thresholds to set. They
# are still accepted, so a saved command line keeps working, and do nothing.
RETIRED_FREESTYLE_FLAGS = ("--no_freestyle_spectral",)
RETIRED_FREESTYLE_OPTIONS = (
    "--freestyle_harmonicity", "--freestyle_energy", "--freestyle_confidence",
    "--freestyle_pitch_stdev", "--freestyle_spectral_flatness", *RETIRED_FREESTYLE_FLAGS,
)


def _option_number(opt: str, arg: str, kind: type = float):
    """The number given to an option; a UsageError when it is none
    (also for "inf" and "nan")."""
    try:
        value = kind(arg)
        # (an int is finite; a very long one would not even fit a float)
        if kind is int or math.isfinite(value):
            return value
    except ValueError:
        pass
    what = "a whole number" if kind is int else "a number"
    raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {opt} needs {what}, got {blue_highlighted(arg)}")


def _option_limit(opt: str, arg: str) -> int:
    """The limit given to an option, a whole number with 0 for no limit; a
    UsageError for a negative one."""
    value = _option_number(opt, arg, int)
    if value < 0:
        raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {opt} needs 0 (no limit) or more, "
              f"got {blue_highlighted(arg)}")
    return value


def init_settings(argv):
    """Init settings"""
    # settings is a reused module singleton: every run starts from the class
    # defaults, so no option of an earlier run in this process carries over
    vars(settings).clear()
    transcriber_option = None
    long, short = arg_options()
    try:
        opts, args = getopt.getopt(argv, short, long)
    except getopt.GetoptError as e:
        raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {e} (see -h for the options)")
    if len(opts) == 0:
        print_help()
        raise EarlyExit()
    for opt, arg in opts:
        if opt == "-h":
            print_help()
            raise EarlyExit()
        elif opt in ("-i", "--ifile"):
            settings.input_file_path = arg
        elif opt in ("-o", "--ofile"):
            settings.output_folder_path = arg
        elif opt == "--bpm":
            try:
                val = float(arg)
            except ValueError:
                raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} --bpm must be a positive number, got {arg}")
            if not math.isfinite(val) or val <= 0:
                raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} --bpm must be a positive number, got {val}")
            settings.bpm_override = val
        elif opt == "--octave":
            try:
                val = int(arg)
            except ValueError:
                raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} --octave must be an integer, got {arg}")
            settings.octave_shift = val
        elif opt == "--transcriber":
            if arg not in TRANSCRIBERS:
                raise UsageError(
                    f"{ULTRASINGER_HEAD} {red_highlighted('Error: Transcriber')} {blue_highlighted(arg)} "
                    f"{red_highlighted('is not supported, use one of: ' + ', '.join(TRANSCRIBERS))}"
                )
            transcriber_option = arg
        elif opt in ("--whisper"):
            # Choosing a Whisper model chooses Whisper, unless --transcriber says otherwise
            settings.transcriber = "whisper"

            #Addition of whisper model choice. Added error handling for unknown models.
            try:
                settings.whisper_model = WhisperModel(arg)
            except ValueError as ve:
                raise UsageError(f"{ULTRASINGER_HEAD} The model {arg} is not a valid whisper model selection. Please use one of the following models: {blue_highlighted(', '.join([m.value for m in WhisperModel]))}")
        elif opt in ("--whisper_align_model"):
            settings.whisper_align_model = arg
        elif opt in ("--whisper_batch_size"):
            if arg.strip().lower() == "auto":
                settings.whisper_batch_size = None
            else:
                val = _option_number(opt, arg, int)
                if val < 1:
                    raise UsageError(
                        f"{ULTRASINGER_HEAD} Error: --whisper_batch_size must "
                        f"be a positive integer or 'auto', got {val}")
                settings.whisper_batch_size = val
        elif opt in ("--whisper_compute_type"):
            settings.whisper_compute_type = arg
        elif opt in ("--keep_numbers"):
            settings.keep_numbers = True
        elif opt in ("--vad_onset"):
            val = _option_number(opt, arg)
            if not 0.0 <= val <= 1.0:
                raise UsageError(f"{ULTRASINGER_HEAD} Error: --vad_onset must be between 0.0 and 1.0, got {val}")
            settings.vad_onset = val
        elif opt in ("--vad_offset"):
            val = _option_number(opt, arg)
            if not 0.0 <= val <= 1.0:
                raise UsageError(f"{ULTRASINGER_HEAD} Error: --vad_offset must be between 0.0 and 1.0, got {val}")
            settings.vad_offset = val
        elif opt in ("--no_speech_threshold"):
            val = _option_number(opt, arg)
            if not 0.0 <= val <= 1.0:
                raise UsageError(f"{ULTRASINGER_HEAD} Error: --no_speech_threshold must be between 0.0 and 1.0, got {val}")
            settings.no_speech_threshold = val
        elif opt in ("--language"):
            settings.language = arg
        elif opt in ("--plot"):
            settings.create_plot = True
        elif opt in ("--midi"):
            settings.create_midi = True
        elif opt in ("--disable_midi"):
            settings.create_midi = False
        elif opt in ("--disable_hyphenation"):
            settings.hyphenation = False
        elif opt in ("--disable_separation"):
            settings.use_separated_vocal = False
        elif opt in ("--disable_karaoke"):
            settings.create_karaoke = False
        elif opt in ("--create_audio_chunks"):
            settings.create_audio_chunks = True
        elif opt in ("--ignore_audio"):
            settings.ignore_audio = True
        elif opt in ("--force_cpu"):
            settings.force_cpu = True
            os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
        elif opt in ("--force_whisper_cpu"):
            settings.force_whisper_cpu = True
        elif opt == "--linebreak_timing":
            if arg not in ultrastar_writer.LINEBREAK_TIMINGS:
                raise UsageError(
                    f"{ULTRASINGER_HEAD} {red_highlighted('Error: Line break timing')} {blue_highlighted(arg)} "
                    f"{red_highlighted('is not supported, use one of: ' + ', '.join(ultrastar_writer.LINEBREAK_TIMINGS))}"
                )
            settings.linebreak_timing = arg
        elif opt in ("--format_version"):
            if arg == FormatVersion.V0_3_0.value:
                settings.format_version = FormatVersion.V0_3_0
            elif arg == FormatVersion.V1_0_0.value:
                settings.format_version = FormatVersion.V1_0_0
            elif arg == FormatVersion.V1_1_0.value:
                settings.format_version = FormatVersion.V1_1_0
            elif arg == FormatVersion.V1_2_0.value:
                settings.format_version = FormatVersion.V1_2_0
            else:
                raise UsageError(
                    f"{ULTRASINGER_HEAD} {red_highlighted('Error: Format version')} {blue_highlighted(arg)} {red_highlighted('is not supported.')}"
                )
        elif opt in ("--keep_cache"):
            settings.keep_cache = True
        elif opt == "--cache_folder":
            settings.cache_folder = arg or None
        elif opt in ("--musescore_path"):
            settings.musescore_path = arg
        elif opt in ("--separator"):
            try:
                settings.separator_backend = SeparatorBackend(arg)
            except ValueError:
                raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} Unknown separator backend '{arg}'. Use: {blue_highlighted(', '.join([b.value for b in SeparatorBackend]))}")
        elif opt in ("--audio_separator_model"):
            try:
                settings.audio_separator_model = AudioSeparatorModel(arg)
            except ValueError:
                # Allow raw model filename for custom models
                settings.audio_separator_model = arg
        #Addition of demucs model choice. Work seems to be needed to make sure syntax is same for models. Added error handling for unknown models
        elif opt in ("--demucs"):
            try:
                settings.demucs_model = DemucsModel(arg)
            except ValueError:
                raise UsageError(f"{ULTRASINGER_HEAD} The model {arg} is not a valid demucs model selection. Please use one of the following models: {blue_highlighted(', '.join([m.value for m in DemucsModel]))}")
        elif opt in ("--cookiefile"):
            settings.cookiefile = arg
        elif opt == "--download_rate_limit":
            settings.download_rate_limit = _option_limit(opt, arg)
        elif opt == "--max_video_resolution":
            settings.max_video_resolution = _option_limit(opt, arg)
        elif opt == "--max_video_fps":
            settings.max_video_fps = _option_limit(opt, arg)
        elif opt in ("--interactive"):
            settings.interactive_mode = True
        elif opt in ("--disable_quantization"):
            settings.quantize_to_key = False
        elif opt in ("--disable_vocal_center"):
            settings.vocal_center_correction = False
        elif opt in ("--octave_snap"):
            settings.octave_snap = True
        elif opt in ("--octave_consistency"):
            settings.octave_consistency = True
        elif opt in ("--disable_octave_consistency"):
            settings.octave_consistency = False
        elif opt in ("--disable_onset_correction"):
            settings.onset_correction = False
        elif opt in ("--disable_phoneme_word_starts"):
            settings.phoneme_word_starts = False
        elif opt in ("--disable_heard_word_starts"):
            settings.heard_word_starts = False
        elif opt in ("--disable_synced_lyrics_check"):
            settings.check_synced_lyrics = False
        elif opt in ("--syllable_split"):
            settings.syllable_split = True
        elif opt in ("--vocal_gap_fill"):
            settings.vocal_gap_fill = True
        elif opt in ("--pitch_change_split"):
            settings.pitch_change_split = True
        elif opt in ("--no_pitch_change_split"):
            settings.pitch_change_split = False
        elif opt in ("--pitcher"):
            valid_pitchers = ("swiftf0", "fcpe")
            if arg.lower() not in valid_pitchers:
                raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} Unknown pitcher '{arg}'. Use: {blue_highlighted(', '.join(valid_pitchers))}")
            settings.pitcher = arg.lower()
        elif opt in ("--pitch_notes"):
            settings.pitch_notes = True
        elif opt == "--disable_lead_vocal_pitch":
            settings.lead_vocal_pitch = False
        elif opt == "--segmentation_model":
            # A missing file is not fatal: the segmentation step warns and keeps
            # the word-based notes (e.g. a stale path in a saved GUI config).
            settings.segmentation_model = arg
        elif opt == "--segmentation_model_repo":
            settings.segmentation_model_repo = arg or None
        elif opt == "--segmentation_model_token":
            settings.segmentation_model_token = arg or None
        elif opt == "--repository_plugins":
            settings.repository_plugins = True
        elif opt == "--pitch_context":
            if arg.strip().lower() not in PITCH_CONTEXT_STRENGTHS:
                raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} Unknown pitch context strength '{arg}'. "
                      f"Use: {blue_highlighted(', '.join(PITCH_CONTEXT_STRENGTHS))}")
            settings.pitch_context = arg.strip().lower()
        elif opt == "--pitch_context_model":
            # A missing file is not fatal: the step warns and leaves the note pitches
            # as they are (e.g. a stale path in a saved GUI config).
            settings.pitch_context_model = arg or None
        elif opt == "--pitch_context_model_repo":
            settings.pitch_context_model_repo = arg or None
        elif opt in ("--disable_lyrics_lookup"):
            settings.lyrics_lookup = False
        elif opt == "--lyrics_file":
            settings.lyrics_file = arg or None
        elif opt == "--lyrics_sources_dir":
            settings.lyrics_sources_dir = arg or None
        elif opt in ("--disable_reference_lyrics"):
            settings.disable_reference_lyrics = True
        elif opt in ("--no_metadata_tags"):
            settings.write_metadata_tags = False
        elif opt == "--disable_freestyle_detection":
            settings.freestyle_detection = False
        elif opt == "--detect_freestyle":
            # Enabled by default now; the option of when it was not stays accepted
            settings.freestyle_detection = True
        elif opt == "--unpitched_as_rap":
            settings.unpitched_as_rap = True
        elif opt in RETIRED_FREESTYLE_OPTIONS:
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} {opt} is no longer used: the freestyle "
                  "detection needs no thresholds")
        elif opt in ("--ffmpeg"):
            settings.user_ffmpeg_path = arg
        elif opt in ("--denoise_nr"):
            val = _option_number(opt, arg)
            if not (0.01 <= val <= 97):
                raise UsageError(f"Error: --denoise_nr must be between 0.01 and 97, got {val}")
            settings.denoise_noise_reduction = val
        elif opt in ("--denoise_nf"):
            val = _option_number(opt, arg)
            if not (-80 <= val <= -20):
                raise UsageError(f"Error: --denoise_nf must be between -80 and -20, got {val}")
            settings.denoise_noise_floor = val
        elif opt in ("--disable_denoise_track_noise"):
            settings.denoise_track_noise = False
        elif opt in ("--keep_audio_in_video"):
            settings.keep_audio_in_video = True
        elif opt in ("--write_settings_info"):
            settings.write_settings_info = True
        elif opt in ("--llm_correct"):
            settings.llm_correct_lyrics = True
        elif opt in ("--llm_api_base_url"):
            settings.llm_api_base_url = arg
        elif opt in ("--llm_api_key"):
            settings.llm_api_key = arg
        elif opt in ("--llm_model"):
            settings.llm_model = arg
        elif opt in ("--llm_no_retry"):
            settings.llm_retry_on_rate_limit = False
        elif opt in ("--llm_retry_wait"):
            settings.llm_retry_wait = _option_number(opt, arg, int)
        elif opt in ("--llm_retry_max"):
            settings.llm_retry_max = _option_number(opt, arg, int)
        elif opt in ("--remote_stt"):
            settings.remote_stt = True
        elif opt in ("--remote_stt_api_base_url"):
            settings.remote_stt_api_base_url = arg
        elif opt in ("--remote_stt_api_key"):
            settings.remote_stt_api_key = arg
        elif opt in ("--remote_stt_model"):
            settings.remote_stt_model = arg
        elif opt in ("--remote_stt_timeout"):
            settings.remote_stt_timeout = int(_option_number(opt, arg))
        elif opt in ("--remote_stt_no_retry"):
            settings.remote_stt_retry_on_rate_limit = False
        elif opt in ("--remote_stt_retry_wait"):
            settings.remote_stt_retry_wait = _option_number(opt, arg, int)
        elif opt in ("--remote_stt_retry_max"):
            settings.remote_stt_retry_max = _option_number(opt, arg, int)
        elif opt in ("--video_url"):
            settings.video_url = arg
        elif opt in ("--youtube_url"):
            # Deprecated alias, kept for backward compatibility.
            print(
                f"{ULTRASINGER_HEAD} {red_highlighted('Warning:')} "
                "--youtube_url is deprecated, use --video_url instead"
            )
            settings.video_url = arg
        elif opt in ("--yt_po_token"):
            settings.yt_po_token = arg
        elif opt in ("--refine_from_vocal"):
            settings.refine_from_vocal = True
        elif opt in ("--disable_refine"):
            settings.refine_from_vocal = False
        elif opt in ("--disable_refine_pitch"):
            settings.refine_pitch = False
        elif opt in ("--disable_refine_timing"):
            settings.refine_timing = False
        elif opt == "--disable_refine_gap":
            settings.refine_gap = False
        elif opt in ("--refine_hit_ratio"):
            settings.refine_hit_ratio = _option_number(opt, arg)
        elif opt in ("--refine_timing_threshold"):
            settings.refine_timing_threshold = _option_number(opt, arg)
        elif opt in ("--chart_style"):
            settings.chart_style = arg.strip().lower()
        elif opt in ("--ptakf_refit"):
            settings.ptakf_refit = True
            settings.ptakf_refit_explicit = True
        elif opt in ("--ptakf_refit_min_note_ms"):
            settings.ptakf_refit_min_note_ms = _option_number(opt, arg)
        elif opt in ("--ptakf_refit_fill"):
            settings.ptakf_refit_fill = True
        elif opt in ("--ptakf_refit_fill_min_ms"):
            settings.ptakf_refit_fill_min_ms = _option_number(opt, arg)
        elif opt in ("--disable_ptakf_refit"):
            settings.ptakf_refit = False
            settings.ptakf_refit_explicit = True
        elif opt in ("--disable_ptakf_refit_fill"):
            settings.ptakf_refit_fill = False
        elif opt in ("--golden_notes"):
            settings.golden_notes = True
        elif opt in ("--vocal_runs_as_notes"):
            settings.vocal_runs_as_notes = True
        elif opt in ("--vocal_runs_threshold"):
            settings.vocal_runs_threshold = _option_number(opt, arg)
            if not 0.3 <= settings.vocal_runs_threshold <= 4.0:
                raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {opt} needs 0.3 to 4.0 semitones, "
                      f"got {blue_highlighted(arg)}")
        elif opt in ("--disable_score"):
            settings.calculate_score = False
    if not any(opt == "--yt_po_token" for opt, _ in opts):
        # Also taken from the environment, which keeps it out of the process list
        settings.yt_po_token = os.environ.get("ULTRASINGER_YT_PO_TOKEN") or None
    if transcriber_option is not None:
        settings.transcriber = transcriber_option
    if settings.unpitched_as_rap and not settings.freestyle_detection:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} --unpitched_as_rap has no effect with "
              "--disable_freestyle_detection: no notes are found to be without a pitch")
    # Resolve the chart style into the ptAKF refit switch. An explicit
    # --ptakf_refit/--disable_ptakf_refit always wins (advanced override).
    if settings.chart_style not in ("singable", "score"):
        print(
            f"{ULTRASINGER_HEAD} Unknown --chart_style "
            f"'{settings.chart_style}', using 'singable'."
        )
        settings.chart_style = "singable"
    if not settings.ptakf_refit_explicit:
        settings.ptakf_refit = settings.chart_style == "score"

    # The interactive mode asks for the input itself
    if not settings.input_file_path and not settings.interactive_mode:
        raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} no input given: use -i with an audio or "
              f"video file, an UltraStar .txt or a video link (see -h for the options)")

    if settings.output_folder_path == "":
        if is_url(settings.input_file_path):
            dirname = os.getcwd()
        else:
            dirname = os.path.dirname(settings.input_file_path)
        settings.output_folder_path = os.path.join(dirname, "output")

    return settings


#For convenience, made True/False options into noargs
def arg_options():
    short = "hi:o:amv:"
    long = [
        "ifile=",
        "ofile=",
        "bpm=",
        "octave=",
        "separator=",
        "audio_separator_model=",
        "demucs=",
        "whisper=",
        "transcriber=",
        "whisper_align_model=",
        "whisper_batch_size=",
        "whisper_compute_type=",
        "vad_onset=",
        "vad_offset=",
        "no_speech_threshold=",
        "language=",
        "plot",
        "midi",
        "disable_hyphenation",
        "disable_separation",
        "disable_karaoke",
        "disable_midi",
        "create_audio_chunks",
        "ignore_audio",
        "force_cpu",
        "force_whisper_cpu",
        "format_version=",
        "linebreak_timing=",
        "keep_cache",
        "cache_folder=",
        "musescore_path=",
        "keep_numbers",
        "disable_quantization",
        "disable_vocal_center",
        "octave_snap",
        "octave_consistency",
        "disable_octave_consistency",
        "disable_onset_correction",
        "disable_phoneme_word_starts",
        "disable_heard_word_starts",
        "disable_synced_lyrics_check",
        "syllable_split",
        "vocal_gap_fill",
        "pitch_change_split",
        "no_pitch_change_split",
        "pitcher=",
        "pitch_notes",
        "segmentation_model=",
        "segmentation_model_repo=",
        "segmentation_model_token=",
        "repository_plugins",
        "disable_lead_vocal_pitch",
        "pitch_context=",
        "pitch_context_model=",
        "pitch_context_model_repo=",
        "disable_lyrics_lookup",
        "lyrics_file=",
        "lyrics_sources_dir=",
        "disable_reference_lyrics",
        "no_metadata_tags",
        "disable_freestyle_detection",
        "detect_freestyle",
        "unpitched_as_rap",
        *(option[2:] + ("" if option in RETIRED_FREESTYLE_FLAGS else "=") for option in RETIRED_FREESTYLE_OPTIONS),
        "interactive",
        "cookiefile=",
        "download_rate_limit=",
        "max_video_resolution=",
        "max_video_fps=",
        "ffmpeg=",
        "denoise_nr=",
        "denoise_nf=",
        "disable_denoise_track_noise",
        "keep_audio_in_video",
        "write_settings_info",
        "llm_correct",
        "llm_api_base_url=",
        "llm_api_key=",
        "llm_model=",
        "llm_no_retry",
        "llm_retry_wait=",
        "llm_retry_max=",
        "remote_stt",
        "remote_stt_api_base_url=",
        "remote_stt_api_key=",
        "remote_stt_model=",
        "remote_stt_timeout=",
        "remote_stt_no_retry",
        "remote_stt_retry_wait=",
        "remote_stt_retry_max=",
        "video_url=",
        "youtube_url=",  # deprecated alias for --video_url, kept for backward compatibility
        "yt_po_token=",
        "refine_from_vocal",
        "disable_refine",
        "disable_refine_pitch",
        "disable_refine_timing",
        "disable_refine_gap",
        "refine_hit_ratio=",
        "refine_timing_threshold=",
        "chart_style=",
        "ptakf_refit",
        "ptakf_refit_min_note_ms=",
        "ptakf_refit_fill",
        "ptakf_refit_fill_min_ms=",
        "disable_ptakf_refit",
        "disable_ptakf_refit_fill",
        "golden_notes",
        "vocal_runs_as_notes",
        "vocal_runs_threshold=",
        "disable_score",
    ]
    return long, short
