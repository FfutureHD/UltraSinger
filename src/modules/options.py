"""The options of the command line: one table that the parser of UltraSinger.py
(``init_settings``), the help text (``common_print.print_help``) and the
arguments the GUI hands over (``gui_args``) all read.

A row is an option: its flag, the setting it sets, how its value is read (a
UsageError with the message of the option when it cannot be), its help text
and, when the GUI has the option, how the GUI's configuration maps to it. The
order of the rows is the order of the help text. The parser is argparse's; an
option works as it did with getopt, abbreviations of the long options included.
"""

from __future__ import annotations

import argparse
import math
import os
import re
from dataclasses import dataclass, replace
from typing import Any, Callable

from modules.console_colors import (
    ULTRASINGER_HEAD, blue_highlighted, gold_highlighted, red_highlighted,
)
from modules.errors import EarlyExit, UsageError
from modules.os_helper import clean_title_note, one_line

# Options of the earlier freestyle detection, which had thresholds to set. They
# are still accepted, so a saved command line keeps working, and do nothing.
RETIRED_FREESTYLE_FLAGS = ("--no_freestyle_spectral",)
RETIRED_FREESTYLE_OPTIONS = (
    "--freestyle_harmonicity", "--freestyle_energy", "--freestyle_confidence",
    "--freestyle_pitch_stdev", "--freestyle_spectral_flatness", *RETIRED_FREESTYLE_FLAGS,
)


def _error(text: str) -> UsageError:
    return UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {text}")


# --- reading a value: (option, text) -> the value; a UsageError when it cannot be used

def _text(opt: str, arg: str) -> str:
    return arg


def _or_none(opt: str, arg: str) -> str | None:
    return arg or None


def _lowered(opt: str, arg: str) -> str:
    return arg.strip().lower()


def _number(opt: str, arg: str, kind: type = float):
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
    raise _error(f"{opt} needs {what}, got {blue_highlighted(arg)}")


def _whole(opt: str, arg: str) -> int:
    return _number(opt, arg, int)


def _whole_seconds(opt: str, arg: str) -> int:
    return int(_number(opt, arg))


def _limit(opt: str, arg: str) -> int:
    """The limit given to an option, a whole number with 0 for no limit; a
    UsageError for a negative one."""
    value = _number(opt, arg, int)
    if value < 0:
        raise _error(f"{opt} needs 0 (no limit) or more, got {blue_highlighted(arg)}")
    return value


def _bpm(opt: str, arg: str) -> float:
    try:
        val = float(arg)
    except ValueError:
        raise _error(f"--bpm must be a positive number, got {arg}")
    if not math.isfinite(val) or val <= 0:
        raise _error(f"--bpm must be a positive number, got {val}")
    return val


def _octave(opt: str, arg: str) -> int:
    try:
        return int(arg)
    except ValueError:
        raise _error(f"--octave must be an integer, got {arg}")


def _unit_interval(opt: str, arg: str) -> float:
    val = _number(opt, arg)
    if not 0.0 <= val <= 1.0:
        raise UsageError(f"{ULTRASINGER_HEAD} Error: {OPTION_BY_FLAG[opt].flag} must be between 0.0 and 1.0, got {val}")
    return val


def _denoise_reduction(opt: str, arg: str) -> float:
    val = _number(opt, arg)
    if not (0.01 <= val <= 97):
        raise UsageError(f"Error: --denoise_nr must be between 0.01 and 97, got {val}")
    return val


def _denoise_floor(opt: str, arg: str) -> float:
    val = _number(opt, arg)
    if not (-80 <= val <= -20):
        raise UsageError(f"Error: --denoise_nf must be between -80 and -20, got {val}")
    return val


def _vocal_runs_threshold(opt: str, arg: str) -> float:
    val = _number(opt, arg)
    if not 0.3 <= val <= 4.0:
        raise _error(f"{opt} needs 0.3 to 4.0 semitones, got {blue_highlighted(arg)}")
    return val


def _batch_size(opt: str, arg: str) -> int | None:
    """None for 'auto': the batch size is chosen once the device is known."""
    if arg.strip().lower() == "auto":
        return None
    val = _number(opt, arg, int)
    if val < 1:
        raise UsageError(
            f"{ULTRASINGER_HEAD} Error: --whisper_batch_size must "
            f"be a positive integer or 'auto', got {val}")
    return val


def _transcriber(opt: str, arg: str) -> str:
    from modules.Speech_Recognition.qwen3_asr import TRANSCRIBERS
    if arg not in TRANSCRIBERS:
        raise UsageError(
            f"{ULTRASINGER_HEAD} {red_highlighted('Error: Transcriber')} {blue_highlighted(arg)} "
            f"{red_highlighted('is not supported, use one of: ' + ', '.join(TRANSCRIBERS))}"
        )
    return arg


def _whisper_model(opt: str, arg: str):
    from modules.Speech_Recognition.Whisper import WhisperModel
    try:
        return WhisperModel(arg)
    except ValueError:
        raise UsageError(f"{ULTRASINGER_HEAD} The model {arg} is not a valid whisper model selection. Please use one of the following models: {blue_highlighted(', '.join([m.value for m in WhisperModel]))}")


def _separator(opt: str, arg: str):
    from modules.Audio.separation import SeparatorBackend
    try:
        return SeparatorBackend(arg)
    except ValueError:
        raise _error(f"Unknown separator backend '{arg}'. Use: {blue_highlighted(', '.join([b.value for b in SeparatorBackend]))}")


def _audio_separator_model(opt: str, arg: str):
    from modules.Audio.separation import AudioSeparatorModel
    try:
        return AudioSeparatorModel(arg)
    except ValueError:
        # Allow raw model filename for custom models
        return arg


def _demucs_model(opt: str, arg: str):
    from modules.Audio.separation import DemucsModel
    try:
        return DemucsModel(arg)
    except ValueError:
        raise UsageError(f"{ULTRASINGER_HEAD} The model {arg} is not a valid demucs model selection. Please use one of the following models: {blue_highlighted(', '.join([m.value for m in DemucsModel]))}")


def _format_version(opt: str, arg: str):
    from modules.Ultrastar.ultrastar_txt import FormatVersion
    try:
        return FormatVersion(arg)
    except ValueError:
        raise UsageError(
            f"{ULTRASINGER_HEAD} {red_highlighted('Error: Format version')} {blue_highlighted(arg)} {red_highlighted('is not supported.')}"
        )


def _linebreak_timing(opt: str, arg: str) -> str:
    from modules.Ultrastar import ultrastar_writer
    if arg not in ultrastar_writer.LINEBREAK_TIMINGS:
        raise UsageError(
            f"{ULTRASINGER_HEAD} {red_highlighted('Error: Line break timing')} {blue_highlighted(arg)} "
            f"{red_highlighted('is not supported, use one of: ' + ', '.join(ultrastar_writer.LINEBREAK_TIMINGS))}"
        )
    return arg


def _pitcher(opt: str, arg: str) -> str:
    valid_pitchers = ("swiftf0", "fcpe")
    if arg.lower() not in valid_pitchers:
        raise _error(f"Unknown pitcher '{arg}'. Use: {blue_highlighted(', '.join(valid_pitchers))}")
    return arg.lower()


METADATA_SOURCES = ("auto", "tags", "musicbrainz")


def _metadata_source(opt: str, arg: str) -> str:
    if arg.strip().lower() not in METADATA_SOURCES:
        raise _error(f"Unknown metadata source '{arg}'. Use: {blue_highlighted(', '.join(METADATA_SOURCES))}")
    return arg.strip().lower()


def _remote_stt_provider(opt: str, arg: str) -> str:
    from modules.Speech_Recognition.remote_stt import PROVIDERS
    if arg.strip().lower() not in PROVIDERS:
        raise _error(f"Unknown remote STT provider '{arg}'. Use: {blue_highlighted(', '.join(PROVIDERS))}")
    return arg.strip().lower()


def _remote_stt_gemini_model(opt: str, arg: str) -> str:
    from modules.Speech_Recognition.remote_stt import gemini_model_id
    model_id = gemini_model_id(arg)
    if model_id is None:
        raise _error(f"'{arg}' is no model id for --remote_stt_gemini_model (letters, digits, '.', '_' and '-', "
                     f"e.g. {blue_highlighted('gemini-flash-latest')})")
    return model_id


def _title_note(opt: str, arg: str) -> str | None:
    return clean_title_note(arg) or None


def _song_name(opt: str, arg: str) -> str | None:
    return one_line(arg) or None


def _song_detail(opt: str, arg: str) -> str:
    # (empty stays: the song has none, whatever is found for it)
    return one_line(arg)


def _pitch_context(opt: str, arg: str) -> str:
    from modules.Pitcher.pitch_context import STRENGTH_CHOICES
    if arg.strip().lower() not in STRENGTH_CHOICES:
        raise _error(f"Unknown pitch context strength '{arg}'. "
                     f"Use: {blue_highlighted(', '.join(STRENGTH_CHOICES))}")
    return arg.strip().lower()


# --- options that do more than set their setting

class _Run:
    """What a command line has set so far: the settings, and what some
    options have to hand to the end of the parse."""

    def __init__(self, settings, print_help):
        self.settings = settings
        self.print_help = print_help  # what -h prints
        self.transcriber = None  # of --transcriber: it wins over the one --whisper alone selects
        self.given = set()  # the flags given
        self.late = []  # (option, value) set at the end
        self.recorded: list | None = None  # a list: the options are only noted in it (see given_options)


def _use_whisper(run: _Run, option: "Option", value) -> None:
    # Choosing a Whisper model chooses Whisper, unless --transcriber says otherwise
    run.settings.transcriber = "whisper"
    run.settings.whisper_model = value


def _force_cpu(run: _Run, option: "Option", value) -> None:
    run.settings.force_cpu = True
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"


def _set_refit_explicit(run: _Run, option: "Option", value) -> None:
    run.settings.ptakf_refit = value
    run.settings.ptakf_refit_explicit = True


def _use_video_url(run: _Run, option: "Option", value) -> None:
    print(
        f"{ULTRASINGER_HEAD} {red_highlighted('Warning:')} "
        "--youtube_url is deprecated, use --video_url instead"
    )
    run.settings.video_url = value


def _note_retired(run: _Run, option: "Option", value) -> None:
    print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} {option.flag} is no longer used: the freestyle "
          "detection needs no thresholds")


# --- the table

# What becomes of an option on the PC that converts for this computer (Option.on_pc)
ON_PC_UPLOADED = "uploaded"  # the file or folder it names goes there
ON_PC_REPLACED = "replaced"  # the conversion there gets another value, or none
ON_PC_ITS_OWN = "its own"  # left out: a program or folder of the PC is used


@dataclass(frozen=True)
class GuiMapping:
    """How the GUI's configuration sends an option. ``when``: "set" sends it
    when the configuration has a value for ``key`` (for a flag: a true one),
    "differs" when the value is not the default (so the default is the CLI's
    own), "off" sends a flag when the value, true by default, is false."""

    key: str
    when: str = "set"
    default: Any = None


@dataclass(frozen=True)
class Option:
    """One option. ``convert`` makes a value option out of it (it reads the
    value); without it the option is a flag that sets ``dest`` to ``const``.
    ``apply`` replaces the setting of ``dest`` by the option's own work."""

    flag: str
    dest: str | None = None
    convert: Callable[[str, str], Any] | None = None
    const: Any = True
    apply: Callable[[_Run, "Option", Any], None] | None = None
    aliases: tuple[str, ...] = ()
    late: bool = False  # set after all the other options, whatever its place on the command line
    section: str | None = None  # of the help text; none: not in it
    help: str = ""
    state: str | None = None  # "deprecated" or "retired": still accepted, not in the help text
    gui: GuiMapping | None = None
    # With --remote_host (modules/remote_conversion.py), for an option whose value is
    # of this computer: ON_PC_UPLOADED, ON_PC_REPLACED or ON_PC_ITS_OWN. Every option
    # that names a path has one (pytest/modules/test_options.py)
    on_pc: str | None = None

    @property
    def takes_value(self) -> bool:
        return self.convert is not None

    @property
    def flags(self) -> tuple[str, ...]:
        return (self.flag, *self.aliases)


def _section(name: str | None, *options: Option) -> tuple[Option, ...]:
    return tuple(replace(option, section=name) for option in options)


def _ignored(run: _Run, option: Option, value) -> None:
    """An option that is accepted and does nothing."""


OPTIONS: tuple[Option, ...] = (
    *_section("metadata",
        Option("--video_url", "video_url", _text, gui=GuiMapping("video_url"),
               help=(
            "Video URL for metadata lookup (artist, title) when the input (-i)\n"
            "is a local audio/video file instead of a URL. This is used by the\n"
            "GUI's browser-based download: the audio is pre-downloaded via the\n"
            "embedded browser (bypassing bot detection), so the input is a local\n"
            "file, but the video URL is still needed for artist/title (the song is\n"
            "looked up and named by them). The cover comes from that lookup, else from the\n"
            "picture in the file (see --metadata_source), else from the video's thumbnail;\n"
            "for a live recording or a cover the thumbnail comes first.\n"
            "Not needed when -i is already a video URL.\n"
            "(--youtube_url is accepted as a deprecated alias.)"
        )),
        Option("--streaming_url", "streaming_url", _or_none, gui=GuiMapping("streaming_url"),
               help=(
            "Link of a Deezer track that names the song of the input (-i), a local audio/video\n"
            "file or a video link: for a track without a matching video, or a video of your\n"
            "own choice. Artist, title and cover are the track's, not those of the tags, the\n"
            "file name or the video (also with --video_url); the year and the genres come from\n"
            "MusicBrainz (not for a local file with --metadata_source tags: only the year, from\n"
            "Deezer). --song_artist and --song_title come before its name. The audio is that of\n"
            "the input: no audio comes from Deezer. When its length differs from the track's by\n"
            "10 seconds or more, a warning says so. Not for an UltraStar .txt, which keeps the\n"
            "name of its chart, nor with a Deezer link as the input, which names the song itself"
        )),
        Option("--song_artist", "song_artist", _song_name, gui=GuiMapping("song_artist"),
               help=(
            "The song's artist, when the tags, the file name or the video have it wrong: it\n"
            "stays exactly as given. The song is looked up in the song database (MusicBrainz)\n"
            "by it, for the year, the genres and the cover. Without --song_title, the title is\n"
            "found as usual. For a local file and a link (also with --video_url), not for an\n"
            "UltraStar .txt, which keeps the name of its chart. A local file is not\n"
            "looked up at all with --metadata_source tags"
        )),
        Option("--song_title", "song_title", _song_name, gui=GuiMapping("song_title"),
               help=(
            "The song's title, as --song_artist: exactly as given, without the mark of a live\n"
            "recording or a cover. Without --song_artist, the artist is found as usual"
        )),
        Option("--song_year", "song_year", _song_detail,
               help=(
            "The song's year (written as #YEAR), with --song_artist or --song_title: it is\n"
            "taken instead of the one found; \"\" for none"
        )),
        Option("--song_genre", "song_genre", _song_detail,
               help=(
            "The song's genres, comma-separated (written as #GENRE), with --song_artist or\n"
            "--song_title: they are taken instead of those found; \"\" for none"
        )),
        Option("--metadata_source", "metadata_source", _metadata_source,
               gui=GuiMapping("metadata_source", "differs", "auto"),
               help=(
            "auto|tags|musicbrainz - where the name of a local audio or video file\n"
            "comes from (artist, title, year, genre) >> ((default) is auto)\n"
            "auto: the song is looked up in the song database (MusicBrainz) by the\n"
            "artist and title tags of the file (ID3 and the tags of other formats).\n"
            "Its file name is looked up when it does not have both tags, or when\n"
            "nothing is found by them and the name is \"Artist - Title\". When nothing\n"
            "is found at all, the song keeps such a name, with the year and genre of\n"
            "the tags; any other file is named by each tag it has.\n"
            "tags: the tags name the song (the file name what they lack), no lookup\n"
            "and no cover from it.\n"
            "musicbrainz: the file name is looked up and the tags are ignored, for\n"
            "badly tagged files.\n"
            "A song without a cover from the song database takes the picture in the file\n"
            "(the front cover before others), except with musicbrainz; with --video_url\n"
            "and no readable picture, the video's thumbnail (which comes first for a\n"
            "live recording or a cover).\n"
            "With --video_url the video names the song (the file, when the video's\n"
            "details cannot be read). --song_artist and --song_title come before all of\n"
            "these, then --streaming_url. A link and --video_url are looked up with tags as well"
        )),
        Option("--yt_po_token", "yt_po_token", _text,
               help=(
            "GVS Proof-of-Origin token for yt-dlp (web.gvs). Without it the video\n"
            "platform limits downloads to a reduced format set or blocks them (HTTP 403).\n"
            "The GUI captures this token automatically from its embedded browser\n"
            "and passes it through; for CLI use see yt-dlp's PO token guide.\n"
            "Can also be given as ULTRASINGER_YT_PO_TOKEN environment variable, which keeps\n"
            "it out of the process list."
        )),
    ),
    *_section("separation",
        Option("--separator", "separator_backend", _separator,
               help=(
            "Vocal separation backend: demucs|audio_separator >> ((default) is audio_separator)\n"
            "audio_separator runs deterministic Roformer-based models (same result every\n"
            "run), Mel-Band-Roformer by default.\n"
            "demucs uses Facebook's Hybrid Transformer Demucs (non-deterministic)."
        )),
        Option("--audio_separator_model", "audio_separator_model", _audio_separator_model,
               help=(
            "Model for audio-separator backend. Presets: BS_ROFORMER|MEL_BAND_ROFORMER\n"
            "or a raw model filename for custom models >> ((default) is MEL_BAND_ROFORMER)"
        )),
        Option("--demucs", "demucs_model", _demucs_model,
               help=(
            "Model name htdemucs|htdemucs_ft|htdemucs_6s|hdemucs_mmi|mdx|mdx_extra|mdx_q|mdx_extra_q >> ((default) is htdemucs)"
        )),
    ),
    *_section("transcription",
        Option("--transcriber", "transcriber", _transcriber, late=True,
               help=(
            "auto|qwen3|whisper >> ((default) is auto)\n"
            "auto: Qwen3-ASR 1.7B on a GPU with at least 5 GB free, for the 30 languages\n"
            "it knows, else Whisper; qwen3: the same, with a note when Whisper has to\n"
            "take over; whisper: always Whisper. Qwen3-ASR recognizes sung lyrics better\n"
            "and is downloaded once (about 4.4 GB)."
        )),
        Option("--whisper", "whisper_model", _whisper_model, apply=_use_whisper,
               help=(
            "Multilingual model > tiny|base|small|medium|large-v1|large-v2|large-v3  >> ((default) is large-v2)\n"
            "English-only model > tiny.en|base.en|small.en|medium.en\n"
            "Choosing a Whisper model chooses Whisper, unless --transcriber is given too."
        )),
        Option("--whisper_align_model", "whisper_align_model", _text, gui=GuiMapping("whisper_align_model"), on_pc=ON_PC_UPLOADED,
               help=(
            "Custom wav2vec2 forced-alignment model from HuggingFace.\n"
            "Useful for languages where the default model performs poorly.\n"
            "Example: --whisper_align_model gigant/romanian-wav2vec2"
        )),
        Option("--language", "language", _text,
               help=(
            "Language of the singing (e.g. en, de) for the transcription, the alignment\n"
            "and the hyphenation. Without it the language is detected: by the\n"
            "transcription when it runs (this replaces any earlier guess), else quickly\n"
            "via Whisper tiny (~2-3s). Only when found synced lyrics let the\n"
            "transcription be skipped (without remote speech-to-text of the\n"
            "OpenAI-compatible provider, which replaces the local transcription), the\n"
            "language metadata of a video URL is used instead.\n"
            "WARNING: setting this for non-matching songs will degrade\n"
            "alignment quality (e.g. --language en for German songs)."
        )),
        Option("--whisper_batch_size", "whisper_batch_size", _batch_size, gui=GuiMapping("whisper_batch_size"),
               help=(
            "Segments processed in parallel. 'auto' (default) scales to GPU VRAM: 16 (~8GB and larger) / 8 (5-7GB) / 4 (smaller). Lower manually if still low on GPU mem: slower, but transcription is UNCHANGED (the safe lever)"
        )),
        Option("--whisper_compute_type", "whisper_compute_type", _text, gui=GuiMapping("whisper_compute_type"),
               help=(
            "Change to \"int8\" to save more GPU mem at a small accuracy cost; use only if lowering the batch size is not enough >> ((default) is \"float16\" for cuda devices, \"int8\" for cpu)"
        )),
        Option("--keep_numbers", "keep_numbers", gui=GuiMapping("keep_numbers"),
               help=(
            "Numbers will be transcribed as numerics instead of as words >> True|False >> ((default) is False)"
        )),
        Option("--vad_onset", "vad_onset", _unit_interval, aliases=("-v",), gui=GuiMapping("vad_onset", "differs", 0.35),
               help=(
            "VAD (Voice Activity Detection) speech activation threshold (0.0-1.0). Lower\n"
            "values capture more vocal segments including soft/breathy singing.\n"
            ">> ((default) is 0.35, WhisperX default: 0.5)"
        )),
        Option("--vad_offset", "vad_offset", _unit_interval, gui=GuiMapping("vad_offset", "differs", 0.2),
               help=(
            "VAD speech deactivation threshold (0.0-1.0). Lower values keep segments active\n"
            "longer during vocal dips. >> ((default) is 0.20, WhisperX default: 0.363)"
        )),
        Option("--no_speech_threshold", "no_speech_threshold", _unit_interval, gui=GuiMapping("no_speech_threshold", "differs", 0.4),
               help=(
            "No-speech probability threshold (0.0-1.0). Lower values prevent Whisper from\n"
            "classifying singing as silence. >> ((default) is 0.4, WhisperX default: 0.6)"
        )),
        Option("--ignore_audio", "ignore_audio",
               help=(
            "Re-pitch mode: keep the lyrics and timing of an ultrastar.txt input (-i) and\n"
            "only recompute the pitch. Set automatically for a .txt input; with an audio\n"
            "or video input it stops with an error."
        )),
    ),
    *_section("pitch detection",
        Option("--pitcher", "pitcher", _pitcher,
               help=(
            "Pitch detection backend: swiftf0|fcpe >> ((default) is swiftf0)\n"
            "swiftf0: ONNX-based, CPU-only, fast and lightweight.\n"
            "fcpe: GPU-accelerated (torchfcpe), more stable pitch contours with fewer\n"
            "outlier jumps. Better for difficult vocals (metal, screamo). Best\n"
            "performance on CUDA, falls back to CPU if unavailable."
        )),
    ),
    *_section("post-processing",
        Option("--bpm", "bpm_override", _bpm,
               help=(
            "Override auto-detected BPM with a manual value (e.g., --bpm 340)"
        )),
        Option("--octave", "octave_shift", _octave,
               help=(
            "Shift all notes by N octaves after pitch detection (e.g., --octave 1 for up, --octave -1 for down)"
        )),
        Option("--disable_hyphenation", "hyphenation", const=False, gui=GuiMapping("hyphenation", "off"),
               help=(
            "Disable word hyphenation: words are not split into syllables (also not on the\n"
            "notes of a segmentation model). Hyphenation is enabled by default."
        )),
        Option("--disable_separation", "use_separated_vocal", const=False, gui=GuiMapping("disable_separation"),
               help=(
            "Disable track separation. Track separation is enabled by default."
        )),
        Option("--disable_karaoke", "create_karaoke", const=False, gui=GuiMapping("create_karaoke", "off"),
               help=(
            "Disable creation of karaoke style txt file. Karaoke is enabled by default."
        )),
        Option("--disable_onset_correction", "onset_correction", const=False, gui=GuiMapping("disable_onset_correction"),
               help=(
            "Disable onset-based timing correction. Enabled by default."
        )),
        Option("--disable_phoneme_word_starts", "phoneme_word_starts", const=False, gui=GuiMapping("disable_phoneme_word_starts"),
               help=(
            "Do not move word starts by their sounds. Enabled by default: a word sung\n"
            "on the held vowel of the word before (\"your\" for a moment, then \"eyes\" held)\n"
            "starts where a phoneme recognizer hears its sounds begin, not at the end of\n"
            "the held note. Needs the separated vocal and found lyrics; downloads a\n"
            "phoneme model (about 1.3 GB) on first use."
        )),
        Option("--disable_heard_word_starts", "heard_word_starts", const=False, gui=GuiMapping("disable_heard_word_starts"),
               help=(
            "Do not start words where the transcription heard them. Enabled by default:\n"
            "with a segmentation model and found lyrics, a word that the alignment of the\n"
            "lyrics starts where no note of the model begins starts where the\n"
            "transcription heard it, when a note begins there."
        )),
        Option("--disable_quantization", "quantize_to_key", const=False, gui=GuiMapping("disable_quantization"),
               help=(
            "Disable key quantization. Key quantization is enabled by default and removes slides and out-of-key notes."
        )),
        Option("--disable_vocal_center", "vocal_center_correction", const=False, gui=GuiMapping("disable_vocal_center"),
               help=(
            "Disable vocal-centre octave correction. Enabled by default."
        )),
        Option("--octave_snap", "octave_snap", gui=GuiMapping("octave_snap"),
               help=(
            "Fold isolated single-note octave spikes back onto the melody line\n"
            "(removes jarring single-note octave jumps left by pitch-tracking errors).\n"
            "Conservative and octave-only, so it never changes the game score; it does\n"
            "NOT fix whole-section octave shifts. Disabled by default."
        )),
        Option("--octave_consistency", "octave_consistency",
               help=(
            "Pick each note's octave so the melody line is consistent to sing: keeps\n"
            "every note's pitch class and removes scattered wrong-octave notes and\n"
            "short runs (measured 507 -> 61 jarring >=10-semitone jumps on 8 reference\n"
            "songs, matching professional chart level). Genuine octave passages and\n"
            "wide-range songs are preserved; the game score is unaffected\n"
            "(octave-folded scoring). By default applied to the notes of a\n"
            "segmentation model only; this applies it to all notes."
        )),
        Option("--disable_octave_consistency", "octave_consistency", const=False,
               help=(
            "Do not apply it, not even to the notes of a segmentation model\n"
            "(it can flatten a sung leap of a note or two)."
        )),
        Option("--syllable_split", "syllable_split", gui=GuiMapping("syllable_split"),
               help=(
            "Preserve syllable-level note splits at pitch changes (experimental). Disabled by default."
        )),
        Option("--vocal_gap_fill", "vocal_gap_fill", gui=GuiMapping("vocal_gap_fill"),
               help=(
            "Fill un-transcribed vocal gaps with placeholder notes (experimental). Disabled by default."
        )),
        Option("--pitch_change_split", "pitch_change_split",
               help=(
            "Split notes at pitch change boundaries within a syllable. Enabled by default.\n"
            "Uses vibrato-aware detection (region median comparison) to avoid false splits.\n"
            "A word-based note is also split where the singing clearly settles on another\n"
            "pitch in the separated vocal (the clearest steps of --vocal_runs_as_notes)."
        )),
        Option("--no_pitch_change_split", "pitch_change_split", const=False,
               help=(
            "Disable pitch-change splitting (revert to one note per word)."
        )),
        Option("--pitch_notes", "pitch_notes", gui=GuiMapping("pitch_notes"),
               help=(
            "Generate notes from pitch contour instead of word timing (experimental). Disabled by\n"
            "default. Best for melismatic songs with runs, slides and ornaments where word-level\n"
            "timing produces flat, unusable notes. Notes are segmented by pitch stability, then\n"
            "split at word boundaries. When lyrics lookup is active, reference lyrics fill remaining\n"
            "placeholder notes. Whisper lyrics are overlaid by time alignment."
        )),
        Option("--segmentation_model", "segmentation_model", _text, gui=GuiMapping("segmentation_model"), on_pc=ON_PC_UPLOADED,
               help=(
            "Path to a trained note segmentation model (.pt). The model predicts note starts,\n"
            "note lengths and which passages are charted at all directly from the separated vocal;\n"
            "the lyrics are then placed onto these notes. Train your own model on your UltraStar\n"
            "library with tools/train_segmentation.py (see docs/segmentation-model.md). No model is\n"
            "shipped. Not set by default (notes follow the word timing). Requires vocal separation."
        )),
        Option("--segmentation_model_repo", "segmentation_model_repo", _or_none,
               help=(
            "GitHub repository to download the segmentation model from, as owner/repo or\n"
            "owner/repo/path/to/model.pt (default file: segmentation.pt), e.g. my-account/my-models\n"
            "or my-account/my-models/models/v2.pt. A github.com address of the repository or the file\n"
            "works as well (the branch in it is ignored, the file always comes from the default\n"
            "branch); a raw download link does not. A commit or tag is named after the repository:\n"
            "my-account/my-models@v1.2 or my-account/my-models@<commit>/models/v2.pt (no slash in\n"
            "it); the files, the plugins too, are then those of that commit. Without one they are\n"
            "those at the head of the default branch. The file is cached locally and only downloaded\n"
            "again when it changed; without network access the cached copy is used.\n"
            "A local --segmentation_model file is used in its place. The same repository\n"
            "serves the pitch context model (pitch_context.npz in its root, see\n"
            "--pitch_context_model_repo) and the plugins (see --repository_plugins)."
        )),
        Option("--segmentation_model_token", "segmentation_model_token", _or_none,
               help=(
            "Access token for a private model repository (read access to its contents).\n"
            "Can also be given as ULTRASINGER_MODEL_TOKEN environment variable, which keeps\n"
            "it out of the process list. Used for all downloads from the repository."
        )),
        Option("--repository_plugins", "repository_plugins",
               help=(
            "Download the folder plugins of the repository (--segmentation_model_repo) and\n"
            "load the plugins in it. The kind of a plugin is the ending of its file name:\n"
            "plugins/name.lyrics.py is a lyrics source (see --lyrics_sources_dir); a file\n"
            "whose ending no kind claims is not used. The subfolders are downloaded too, for\n"
            "the files a plugin ships for itself. The folder is cached locally and only\n"
            "changed files are downloaded again; without network access the cached copy is\n"
            "used. WARNING: plugins are programs that run on this computer with your rights,\n"
            "and everyone who can write to the repository can change them. Only use this\n"
            "with a repository that you control, and name a commit (--segmentation_model_repo\n"
            "owner/repo@<commit>): the plugins are then those you looked at, and without one\n"
            "the head of the default branch is run, with a warning. The commit used is\n"
            "shown and written to the info file (--write_settings_info). Off by default; no\n"
            "effect without a repository."
        )),
        Option("--disable_lead_vocal_pitch", "lead_vocal_pitch", const=False, gui=GuiMapping("lead_vocal_pitch", "off"),
               help=(
            "With a segmentation model, note pitches are taken from a lead-vocal stem (an extra\n"
            "karaoke separation of the vocal stem) whenever that stem kept at least 80 % of the\n"
            "singing; this avoids charting harmonies or backing vocals. Use this flag to take the\n"
            "pitches from the full vocal stem instead (saves the extra separation, e.g. on a CPU).\n"
            "The separation is skipped when the GPU has less than about 2.5 GB free."
        )),
        Option("--pitch_context", "pitch_context", _pitch_context,
               help=(
            "off|balanced|strong, default off. With a segmentation model and a pitch context model\n"
            "(--pitch_context_model): move single notes by up to two semitones, from the pitch that\n"
            "was sung to the pitch a hand-made chart would write, judged from the note's pitch\n"
            "frames, its neighbour notes and the song's key. balanced moves about one note in eighteen:\n"
            "more notes exactly on the charted pitch, as many within one semitone of it. strong\n"
            "moves about one note in nine: the most exact pitches, a few less within one semitone.\n"
            "The octave of a note stays; freestyle notes and the notes the pitch refinement moved\n"
            "are never touched. Without a usable model file the conversion says so and goes on\n"
            "without it."
        )),
        Option("--pitch_context_model", "pitch_context_model", _or_none, on_pc=ON_PC_UPLOADED,
               help=(
            "Path to a trained pitch context model (.npz). Train your own on your UltraStar library\n"
            "with tools/train_pitch_context.py (see docs/pitch-context-model.md). No model is shipped.\n"
            "Only used together with --pitch_context balanced or strong. Without it, the\n"
            "model of the repository is used when one is set (--segmentation_model_repo)."
        )),
        Option("--pitch_context_model_repo", "pitch_context_model_repo", _or_none,
               help=(
            "Repository to download the pitch context model from, as owner/repo or\n"
            "owner/repo/path/to/model.npz (default file: pitch_context.npz). Only needed when\n"
            "the model is not the file pitch_context.npz in the root of the repository of\n"
            "--segmentation_model_repo. Cached and checked like the segmentation model, with\n"
            "the same access token. A local --pitch_context_model file is used in its place."
        )),
        Option("--disable_chart_confidence", "chart_confidence", const=False,
               gui=GuiMapping("disable_chart_confidence"), help=(
            "Do not rate the finished chart. Enabled by default: with a segmentation model and a\n"
            "chart confidence model, the conversion tells how much agreement with a hand-made\n"
            "chart it expects (in percent, with a traffic light: red for the charts it expects\n"
            "among the worst fifth) and which chart lines are doubtful, by line number and first\n"
            "words. The same is written next to the chart as \"<song> [Confidence].json\". The\n"
            "chart itself is never changed. Without a model the conversion says so in one line."
        )),
        # A missing file is not fatal: the step says so and the chart is not rated
        # (e.g. a stale path in a saved GUI config)
        Option("--chart_confidence_model", "chart_confidence_model", _or_none, on_pc=ON_PC_UPLOADED,
               help=(
            "Path to a trained chart confidence model (.npz), made with\n"
            "tools/train_chart_confidence.py (see docs/chart-confidence.md). No model is shipped.\n"
            "Without it, the file chart_confidence.npz of the repository is used when one is\n"
            "set (--segmentation_model_repo)."
        )),
        Option("--disable_lyrics_lookup", "lyrics_lookup", const=False, gui=GuiMapping("disable_lyrics_lookup"),
               help=(
            "Disable LRCLIB lyrics lookup and correction. Lyrics lookup is enabled by default\n"
            "and fetches verified reference lyrics to correct Whisper transcription errors.\n"
            "When LRCLIB has no lyrics of the song, far too few, only plain ones, or ones\n"
            "with few of the transcribed words, the lyrics database of music.163.com is asked\n"
            "too. A lyrics file of your own (--lyrics_file) is used all the same."
        )),
        Option("--lyrics_file", "lyrics_file", _or_none, on_pc=ON_PC_UPLOADED,
               help=(
            "Your own lyrics of the song: a text file with plain lines, or LRC lines with\n"
            "times (\"[01:23.45] line\"). They are used instead of a lookup - for a song no\n"
            "lyrics database knows, or one whose found lyrics are wrong. Default: the file\n"
            "that lies next to the input file under its name (Song.mp3: Song.lrc, then\n"
            "Song.txt when it looks like lyrics: at least four lines, none longer than 300\n"
            "characters, no UltraStar chart), if there is one."
        )),
        Option("--lyrics_sources_dir", "lyrics_sources_dir", _or_none, on_pc=ON_PC_UPLOADED,
               help=(
            "Folder of lyrics sources of your own: Python files with a function\n"
            "find_lyrics(artist, title, duration) that returns the lyrics as text (plain or\n"
            "LRC) or None. They are asked for lyrics the lyrics databases do not have, or\n"
            "before them with BEFORE_DATABASES = True in the file. A source is a program\n"
            "that runs with your rights: only put files there that you trust. Default: the\n"
            "folder lyrics_sources in the settings folder (~/.ultrasinger); not asked with\n"
            "--disable_lyrics_lookup. With --repository_plugins the lyrics sources of the\n"
            "repository (plugins/name.lyrics.py) are asked as well; a local file of the same\n"
            "name (name.py or name.lyrics.py) is used in the place of the one of the\n"
            "repository, and a name that starts with _ switches a source off."
        )),
        Option("--disable_reference_lyrics", "disable_reference_lyrics", gui=GuiMapping("disable_reference_lyrics"),
               help=(
            "Disable the reference-lyrics-first pipeline. When LRCLIB provides synced\n"
            "(timestamped) lyrics, they are used with wav2vec2 forced alignment to obtain precise\n"
            "word-level timing — dramatically improving lyrics coverage and timing accuracy.\n"
            "Without synced lyrics (or when their alignment fails), plain lyrics are aligned\n"
            "the same way, with line times from the transcription's words, then a --remote_stt\n"
            "text. When disabled, or when none of them can be aligned, the notes come from the\n"
            "transcription."
        )),
        Option("--disable_synced_lyrics_check", "check_synced_lyrics", const=False, gui=GuiMapping("disable_synced_lyrics_check"),
               help=(
            "Use the times of synced lyrics as they are. Enabled by default: the\n"
            "song is transcribed too (also when synced lyrics were found), and its words\n"
            "check the lines: a line sung far from its time moves there, and a sung part\n"
            "the lyrics lack (incomplete lyrics) gets the transcribed words, and a\n"
            "line squeezed in where none of its words is heard is left out. Not with\n"
            "--remote_stt --remote_stt_provider openai-compatible (it runs with the\n"
            "default provider gemini, which keeps the local transcription); turning it\n"
            "off saves the time of the transcription."
        )),
    ),
    *_section("freestyle detection",
        Option("--disable_freestyle_detection", "freestyle_detection", const=False,
               help=(
            "Chart every note with a pitch. Enabled by default: notes that are sung\n"
            "without a pitch - screams, growls and other harsh vocals, shouted or\n"
            "whispered lines - become freestyle notes (displayed but not scored), on\n"
            "one pitch instead of the arbitrary ones the pitch detection gives them.\n"
            "A note has a pitch when the pitch detection is sure of one in the\n"
            "separated vocal, or when partials stand out of its spectrum (several\n"
            "voices at once); harsh vocals sung on a pitch keep their notes. Needs\n"
            "the separated vocal."
        )),
        Option("--unpitched_as_rap", "unpitched_as_rap",
               help=(
            "The notes the freestyle detection finds to be sung without a pitch\n"
            "become rap notes instead of freestyle notes: the games score them by\n"
            "rhythm only (any sound at the right time counts, the pitch is ignored).\n"
            "Notes that are freestyle already (backing vocals) stay freestyle notes.\n"
            "Off by default; only with the freestyle detection."
        )),
    ),
    *_section("refinement",
        Option("--disable_refine", "refine_from_vocal", const=False,
               help=(
            "Disable the reverse-scoring refinement pass. Refinement is enabled by default\n"
            "and uses the game's C++ ptAKF (the pitch-detection algorithm the karaoke\n"
            "games themselves use to score singing) to find and fix poorly-scoring notes."
        )),
        Option("--refine_from_vocal", "refine_from_vocal",
               help=(
            "(legacy) Explicitly enable refinement (now the default)"
        )),
        Option("--disable_refine_pitch", "refine_pitch", const=False, gui=GuiMapping("refine_pitch", "off"),
               help=(
            "Disable pitch refinement (enabled by default when refine is on; a note keeps\n"
            "its octave, only its pitch class is corrected; notes from a segmentation\n"
            "model keep a well-tracked pitch unless a second pitch track confirms the\n"
            "correction). Part of it: a word-based note charted beside the pitch the\n"
            "singing clearly stays on (steady and sure in the separated vocal) takes\n"
            "the sung pitch"
        )),
        Option("--disable_refine_timing", "refine_timing", const=False, gui=GuiMapping("refine_timing", "off"),
               help=(
            "Disable timing refinement (enabled by default when refine is on; always skipped\n"
            "for notes from a segmentation model)"
        )),
        Option("--disable_refine_gap", "refine_gap", const=False, gui=GuiMapping("refine_gap", "off"),
               help=(
            "Disable the GAP sweep, which shifts all notes together by up to 70 ms to where\n"
            "the game scores them best (enabled by default when refine is on; always\n"
            "skipped for notes from a segmentation model)"
        )),
        Option("--refine_hit_ratio", "refine_hit_ratio", _number, gui=GuiMapping("refine_hit_ratio", "differs", 0.4),
               help=(
            "Notes below this hit ratio are pitch-corrected (0.0-1.0) >> ((default) is 0.4)"
        )),
        Option("--refine_timing_threshold", "refine_timing_threshold", _number, gui=GuiMapping("refine_timing_threshold", "differs", 30.0),
               help=(
            "Milliseconds threshold before correcting timing >> ((default) is 30)"
        )),
        Option("--chart_style", "chart_style", _lowered,
               help=(
            "singable|score >> ((default) is singable)\n"
            "singable: natural, held notes like a professional chart - best to sing.\n"
            "score: rebuild every note onto the game's exact per-beat tones for a\n"
            "higher in-game score number, at the cost of many short notes tracing\n"
            "vibrato/ornaments (harder to sing). Sets the ptAKF refit accordingly;\n"
            "the --ptakf_refit/--disable_ptakf_refit flags below still override it."
        )),
        Option("--ptakf_refit", "ptakf_refit", apply=_set_refit_explicit,
               help=(
            "(advanced) Force the ptAKF chart refit on (overrides --chart_style)"
        )),
        Option("--disable_ptakf_refit", "ptakf_refit", const=False, apply=_set_refit_explicit,
               help=(
            "(advanced) Force the ptAKF chart refit off (overrides --chart_style)"
        )),
        Option("--ptakf_refit_min_note_ms", "ptakf_refit_min_note_ms", _number, gui=GuiMapping("ptakf_refit_min_note_ms", "differs", 100.0),
               help=(
            "Merge refit notes shorter than this into a neighbour when no beat is lost on\n"
            "Medium (a tone that flutters between two semitones); one that is left is\n"
            "left out, but for the first note of a syllable (0: keep all)\n"
            ">> ((default) is 100)"
        )),
        Option("--ptakf_refit_fill", "ptakf_refit_fill",
               help=(
            "(legacy) Explicitly enable refit fill (now the default)"
        )),
        Option("--disable_ptakf_refit_fill", "ptakf_refit_fill", const=False, gui=GuiMapping("ptakf_refit_fill", "off"),
               help=(
            "Disable charting sung regions outside all notes (ad-libs, vocalises,\n"
            "melisma tails, as freestyle \"~\" lines; enabled by default when the refit is on)"
        )),
        Option("--ptakf_refit_fill_min_ms", "ptakf_refit_fill_min_ms", _number, gui=GuiMapping("ptakf_refit_fill_min_ms", "differs", 300.0),
               help=(
            "Minimum uncharted voiced run length before it is filled >> ((default) is 300)"
        )),
        Option("--disable_score", "calculate_score", const=False, gui=GuiMapping("calculate_score", "off"),
               help=(
            "Skip the score calculation (internal + game score) at the end of the\n"
            "conversion. Scoring is enabled by default"
        )),
    ),
    *_section("golden notes",
        Option("--golden_notes", "golden_notes", gui=GuiMapping("golden_notes"),
               help=(
            "Mark 10 held notes per song as golden \"*\" bonus notes, worth double score\n"
            "in-game, like hand-made charts do (experimental). Disabled by default,\n"
            "since it changes the score distribution. Long notes the singing stays on\n"
            "pitch with are preferred (a golden note nobody can hit is worse than none),\n"
            "with a bonus for the highest note of a phrase. Only normal notes held for\n"
            "at least 200ms are eligible; freestyle and rap notes are never marked. At\n"
            "most 15% of all scorable notes become golden (short songs), and at most 3\n"
            "in each tenth of the song, so they do not pile up in one section."
        )),
    ),
    *_section("duet",
        Option("--duet", "duet", gui=GuiMapping("duet"),
               help=(
            "Tell the singers of a duet apart: the notes of the second singer are written\n"
            "as part P2 of the chart, the main singer as P1. The speaker diarization of pyannote\n"
            "finds the singers (its model needs a free Hugging Face token, see --hf_token);\n"
            "without a token the timbre of the notes is clustered, which tells two voices\n"
            "apart less reliably. More than two voices are grouped into the two parts; choirs\n"
            "and voices singing at once stay a weak spot. A song with a single singer stays\n"
            "a chart of one part. Notes get the full vocal stem's pitch (no lead-vocal\n"
            "pitch), so that the second singer is not lost as backing. Disabled by default."
        )),
        Option("--hf_token", "hf_token", _or_none,
               help=(
            "Hugging Face token (read access) for the diarization model of --duet. Accept the\n"
            "terms of huggingface.co/pyannote/speaker-diarization-community-1 once, then\n"
            "create the token at huggingface.co/settings/tokens. Can also be given as HF_TOKEN\n"
            "environment variable, which keeps it out of the process list."
        )),
    ),
    *_section("romanized chart",
        Option("--romanize", "romanize", gui=GuiMapping("romanize"),
               help=(
            "Write a second chart, \"<name> [romanized].txt\", next to the first: the same\n"
            "notes and timing, the lyrics in Latin letters, so that a song in a script\n"
            "UltraStar Deluxe does not show well can be sung by anyone. Cyrillic (Russian,\n"
            "Ukrainian, Belarusian, Bulgarian, Serbian, Macedonian) and Greek in the\n"
            "spelling of community charts (zh, kh, ch, sh, ts, yu, ya), Chinese as pinyin\n"
            "with tone marks, Japanese in Hepburn and Korean in Revised Romanization; every\n"
            "other script (Thai, Arabic, Hebrew, Indic ...) in a generic spelling, Arabic and\n"
            "Hebrew without vowels. Lyrics in Latin letters get no second chart. Disabled by default."
        )),
        Option("--romanize_vowels", "romanize_vowels", gui=GuiMapping("romanize_vowels"),
               help=(
            "Experimental, with --romanize: put the vowels of Arabic and Hebrew, heard in the\n"
            "vocal, into the romanized chart. A rough draft: in a measurement about a fifth to\n"
            "over a quarter of the letters were still wrong. Needs the separated vocal and a\n"
            "phoneme model (over 1 GB, downloaded once). Disabled by default."
        )),
    ),
    *_section("vocal runs",
        Option("--vocal_runs_as_notes", "vocal_runs_as_notes",
               help=(
            "Vocal runs, riffs and acrobatics as notes (harder): split a note where the\n"
            "singing goes to another pitch within the syllable - a step that is held,\n"
            "a run over several pitches, or a quick flip to another pitch and back\n"
            "(mordents, turns, grace notes, neighbour notes, trills) - and chart each\n"
            "sung pitch as a note of its own. Makes the song noticeably harder to sing,\n"
            "and professional charts rarely notate singing this finely - they mostly\n"
            "keep the one held note. Unlike --chart_style score, every other note stays\n"
            "as it is. Needs the separated vocal. Disabled by default."
        )),
        Option("--vocal_runs_threshold", "vocal_runs_threshold", _vocal_runs_threshold,
               help=(
            "Semitones the singing has to leave a held note by to count as a flip, and\n"
            "with it how clearly it has to settle on another pitch to count as a step\n"
            "(0.3 to 4.0; lower finds more, also smaller ones) >> ((default) is 1.0)"
        )),
    ),
    *_section("llm lyric correction",
        Option("--llm_correct", "llm_correct_lyrics",
               help=(
            "Enable LLM-based lyric correction (requires API key). It corrects the words of\n"
            "the local transcription, so it does not run when that is skipped (synced\n"
            "lyrics found before it, --remote_stt of the OpenAI-compatible provider)."
        )),
        Option("--llm_api_base_url", "llm_api_base_url", _text,
               help=(
            "OpenAI-compatible API base URL >> ((default) is https://api.openai.com/v1)"
        )),
        Option("--llm_api_key", "llm_api_key", _text,
               help=(
            "API key for LLM service (or set LLM_API_KEY env var)"
        )),
        Option("--llm_model", "llm_model", _text,
               help=(
            "LLM model name >> ((default) is gpt-4o-mini)"
        )),
        Option("--llm_no_retry", "llm_retry_on_rate_limit", const=False, gui=GuiMapping("llm_retry_on_rate_limit", "off"),
               help=(
            "Disable automatic retry on rate limit (HTTP 429). Retry is enabled by default."
        )),
        Option("--llm_retry_wait", "llm_retry_wait", _whole, gui=GuiMapping("llm_retry_wait", "differs", 60),
               help=(
            "Seconds to wait between retries >> ((default) is 60)"
        )),
        Option("--llm_retry_max", "llm_retry_max", _whole, gui=GuiMapping("llm_retry_max", "differs", 3),
               help=(
            "Maximum retries per text chunk >> ((default) is 3)"
        )),
    ),
    *_section("remote speech-to-text",
        Option("--remote_stt", "remote_stt",
               help=(
            "Enable remote (cloud) speech-to-text (disabled by default): a service\n"
            "writes down the sung lyrics; not asked when synced lyrics align at\n"
            "the first attempt (when it is asked, see --remote_stt_provider)\n"
            "(requires an API key of the provider, see --remote_stt_provider).\n"
            "The notes are always timed locally via wav2vec2 forced alignment.\n"
            "Falls open to the local transcription on any failure.\n"
            "Privacy note: the song's audio is uploaded to a third-party\n"
            "service — only enable this if you accept that."
        )),
        Option("--remote_stt_provider", "remote_stt_provider", _remote_stt_provider,
               gui=GuiMapping("remote_stt_provider"),
               help=(
            "gemini|openai-compatible >> ((default) is gemini)\n"
            "gemini: a hosted multimodal model (generativelanguage.googleapis.com)\n"
            "transcribes the sung lyrics, one sung line per line (best word\n"
            "error rate in our tests; little change to charts where lyrics are\n"
            "found). It gives no times, so the local transcription runs\n"
            "as without --remote_stt (its words place the lines, also those of\n"
            "plain lyrics); the remote text only replaces its text when no found\n"
            "lyrics could be aligned (no audio is sent when they could at the\n"
            "first attempt). Key:\n"
            "--remote_stt_gemini_api_key.\n"
            "openai-compatible: the \"/audio/transcriptions\" endpoint at\n"
            "--remote_stt_api_base_url (key: --remote_stt_api_key). It replaces\n"
            "the local transcription (useful without a capable GPU) and gives\n"
            "rough word times that only place the lines (of its text, and of\n"
            "LRCLIB plain lyrics). Tried after LRCLIB lyrics.\n"
            "Without this option, no key of the hosted model but a key of the\n"
            "OpenAI-compatible endpoint, that endpoint is kept (with a note).\n"
            "Privacy note: the song's audio (vocals) is uploaded to the provider."
        )),
        Option("--remote_stt_gemini_model", "remote_stt_gemini_model", _remote_stt_gemini_model,
               gui=GuiMapping("remote_stt_gemini_model"),
               help=(
            "Model id for --remote_stt_provider gemini >> ((default) is gemini-flash-latest)"
        )),
        Option("--remote_stt_gemini_api_key", "remote_stt_gemini_api_key", _text,
               help=(
            "API key for --remote_stt_provider gemini, its own key (or set the\n"
            "ULTRASINGER_REMOTE_STT_GEMINI_API_KEY env var)"
        )),
        Option("--remote_stt_api_base_url", "remote_stt_api_base_url", _text, gui=GuiMapping("remote_stt_api_base_url"),
               help=(
            "OpenAI-compatible API base URL >> ((default) is\n"
            "https://api.groq.com/openai/v1)"
        )),
        Option("--remote_stt_api_key", "remote_stt_api_key", _text,
               help=(
            "API key for the remote STT service (or set the\n"
            "ULTRASINGER_REMOTE_STT_API_KEY env var)"
        )),
        Option("--remote_stt_model", "remote_stt_model", _text, gui=GuiMapping("remote_stt_model"),
               help=(
            "Remote STT model name >> ((default) is whisper-large-v3)"
        )),
        Option("--remote_stt_timeout", "remote_stt_timeout", _whole_seconds, gui=GuiMapping("remote_stt_timeout", "differs", 120),
               help=(
            "Seconds to wait for the remote STT response before falling back to\n"
            "local Whisper >> ((default) is 120)"
        )),
        Option("--remote_stt_no_retry", "remote_stt_retry_on_rate_limit", const=False, gui=GuiMapping("remote_stt_retry_on_rate_limit", "off"),
               help=(
            "Disable automatic retry on rate limit (HTTP 429; with --remote_stt_provider\n"
            "gemini also on 503 \"overloaded\"). Retry is enabled by default."
        )),
        Option("--remote_stt_retry_wait", "remote_stt_retry_wait", _whole, gui=GuiMapping("remote_stt_retry_wait", "differs", 60),
               help=(
            "Seconds to wait between retries >> ((default) is 60)"
        )),
        Option("--remote_stt_retry_max", "remote_stt_retry_max", _whole, gui=GuiMapping("remote_stt_retry_max", "differs", 3),
               help=(
            "Maximum retries >> ((default) is 3)"
        )),
    ),
    *_section("output",
        Option("--title_note", "title_note", _title_note, gui=GuiMapping("title_note"),
               help=(
            "Text added after the song title, e.g. \"[confidence on]\" or \"(live, 1999 tour)\":\n"
            "only in the song folder name, its file names and the chart's #TITLE, so that\n"
            "conversions of one song with other settings can be told apart. Every lookup\n"
            "(song database, cover, lyrics, second lyrics database, LLM correction) and the\n"
            "audio tags keep the title without it. Line breaks are removed. In the folder\n"
            "and file names the note takes at most 30 characters (#TITLE keeps all of\n"
            "it). For an UltraStar txt input the chart's title is kept as it is; when\n"
            "converting an earlier output again, clear or change the note. Off by default"
        )),
        Option("--format_version", "format_version", _format_version, gui=GuiMapping("format_version"),
               help=(
            "0.3.0|1.0.0|1.1.0|1.2.0 >> ((default) is 1.2.0)"
        )),
        Option("--linebreak_timing", "linebreak_timing", _linebreak_timing, gui=GuiMapping("linebreak_timing"),
               help=(
            "yass|usdx|after_last_note: when the view changes to the next line >> ((default) is yass)\n"
            "yass: in a pause of 2 s or more the sung line stays 1-2 s after its last note,\n"
            "in shorter pauses the next line comes 2-4 beats before it starts (10 beats after\n"
            "the line in pauses of more than 16 beats);\n"
            "usdx: 2 beats after the line (1 beat in a pause of 2 beats, at the next line's\n"
            "start in shorter pauses); after_last_note: right after the line's last note"
        )),
        Option("--disable_line_splitting", "split_lines", const=False, gui=GuiMapping("disable_line_splitting"),
               help=(
            "Keep the lines as the lyrics (or the pauses found) give them. Enabled by\n"
            "default: lines are split at pauses of the singing (0.25 s or more) and lines\n"
            "longer than 3 s at their best pause, and repeated lines are split alike"
        )),
        Option("--disable_notes_without_lyrics", "notes_without_lyrics", const=False,
               gui=GuiMapping("disable_notes_without_lyrics"),
               help=(
            "With a segmentation model: give every note lyrics, as before. Enabled by\n"
            "default: notes in a gap of the lyrics (an intro vocalise, an ad-lib, a backing\n"
            "hook) stay without lyrics, as freestyle \"~\" notes in lines of their own,\n"
            "instead of pulling the next word onto them seconds early"
        )),
        Option("--disable_held_note_joining", "join_held_repeats", const=False,
               gui=GuiMapping("disable_held_note_joining"),
               help=(
            "Keep a \"~\" note that repeats the pitch of the note before it without a rest.\n"
            "Enabled by default: such a note is joined to the note before"
        )),
        Option("--create_audio_chunks", "create_audio_chunks", gui=GuiMapping("create_audio_chunks"),
               help=(
            "Enable creation of audio chunks. Audio chunks are disabled by default."
        )),
        Option("--disable_midi", "create_midi", const=False, gui=GuiMapping("create_midi", "off"),
               help=(
            "Disable MIDI file creation. MIDI is created by default."
        )),
        Option("--no_metadata_tags", "write_metadata_tags", const=False, gui=GuiMapping("write_metadata_tags", "off"),
               help=(
            "Skip writing ID3/Vorbis tags (title/artist/year/genre/cover) to output\n"
            "audio. Tags are written by default."
        )),
        Option("--keep_cache", "keep_cache", gui=GuiMapping("keep_cache"),
               help=(
            "Keep the cache folder (intermediate files) in the song folder. Removed by default."
        )),
        Option("--cache_folder", "cache_folder", _or_none, on_pc=ON_PC_REPLACED,
               help=(
            "Folder for the cache folders of the conversions, never the song folder\n"
            ">> ((default) is %LOCALAPPDATA%\\UltraSinger\\cache, on Linux/macOS ~/.cache/ultrasinger/cache)"
        )),
        Option("--keep_audio_in_video", "keep_audio_in_video", gui=GuiMapping("keep_audio_in_video"),
               help=(
            "Keep full audio (vocals+instrumental) in the output video. Disabled by default."
        )),
        Option("--write_settings_info", "write_settings_info", gui=GuiMapping("write_settings_info"),
               help=(
            "Write ultrasinger_parameter.info with all settings and scores to output dir. Disabled by default."
        )),
        Option("--plot", "create_plot", gui=GuiMapping("create_plot"),
               help=(
            "Enable creation of plots. Plots are disabled by default."
        )),
    ),
    *_section("denoise",
        Option("--denoise_nr", "denoise_noise_reduction", _denoise_reduction,
               help=(
            "Noise reduction in dB (0.01-97). Lower preserves more vocal detail. >> ((default) is 20)"
        )),
        Option("--denoise_nf", "denoise_noise_floor", _denoise_floor,
               help=(
            "Noise floor in dB (-80 to -20) >> ((default) is -80)"
        )),
        Option("--disable_denoise_track_noise", "denoise_track_noise", const=False, gui=GuiMapping("disable_denoise_track_noise"),
               help=(
            "Disable adaptive noise floor tracking >> ((default) tracking is enabled)"
        )),
    ),
    *_section("yt-dlp",
        Option("--cookiefile", "cookiefile", _text, on_pc=ON_PC_UPLOADED,
               help=(
            "File name where cookies should be read from and dumped to."
        )),
        Option("--download_rate_limit", "download_rate_limit", _limit,
               help=(
            "Highest download speed of a video link in KiB/s, 0 for no limit\n"
            ">> ((default) is 2000, about 16 Mbit/s). The video platform can slow down\n"
            "or block a connection that downloads a lot (also for watching videos on\n"
            "the other devices of the network)."
        )),
        Option("--max_video_resolution", "max_video_resolution", _limit,
               help=(
            "Highest resolution of the video, e.g. 1080 for 1080p: up to 1920x1080, or\n"
            "1080x1920 for a portrait video. 0 for no limit >> ((default) is 1080).\n"
            "4K videos are large. A soft limit: the best format at or below it is\n"
            "taken, else the smallest one above, so that no video fails for it."
        )),
        Option("--max_video_fps", "max_video_fps", _limit,
               help=(
            "Highest frame rate of the video, 0 for no limit >> ((default) is 60).\n"
            "A soft limit like the resolution, among the formats of the resolution."
        )),
    ),
    *_section("paths",
        Option("--musescore_path", "musescore_path", _text, gui=GuiMapping("musescore_path"), on_pc=ON_PC_ITS_OWN,
               help=(
            "Path to MuseScore executable"
        )),
        Option("--ffmpeg", "user_ffmpeg_path", _text, gui=GuiMapping("ffmpeg_path"), on_pc=ON_PC_ITS_OWN,
               help=(
            "Path to ffmpeg and ffprobe executable"
        )),
    ),
    *_section("device",
        Option("--force_cpu", "force_cpu", apply=_force_cpu, gui=GuiMapping("force_cpu"),
               help=(
            "Force all steps to be processed on CPU."
        )),
        Option("--force_whisper_cpu", "force_whisper_cpu", gui=GuiMapping("force_whisper_cpu"),
               help=(
            "Force the transcription to be processed on CPU (so Whisper transcribes:\n"
            "Qwen3-ASR needs the GPU)."
        )),
    ),
    *_section("another PC",
        Option("--remote_host", "remote_host", _or_none, gui=GuiMapping("remote_host"), on_pc=ON_PC_REPLACED,
               help=(
            "Convert on another PC, reached over SSH (user@host, or a name of the SSH\n"
            "configuration), and bring only the finished song folder back: for a computer\n"
            "without a capable GPU. UltraSinger of the same version has to be installed\n"
            "there, on Linux, and the login has to work without a password (a key).\n"
            "Local files are uploaded, a link is downloaded by the PC. Not with --interactive\n"
            "(see docs/remote-conversion.md)"
        )),
        Option("--remote_folder", "remote_folder", _text, gui=GuiMapping("remote_folder"), on_pc=ON_PC_REPLACED,
               help=(
            "The folder of UltraSinger on that PC, in quotes when it starts with ~\n"
            ">> ((default) is ~/UltraSinger)"
        )),
        Option("--remote_ignore_gpu_use", "remote_ignore_gpu_use", gui=GuiMapping("remote_ignore_gpu_use"),
               on_pc=ON_PC_REPLACED,
               help=(
            "Convert there also while most of the memory of its GPU is in use"
        )),
    ),
    # Not in the help text: the options of the modes and the input (explained
    # in its head), the ones of earlier versions, and the short ones that
    # getopt accepted (-a does nothing, -m is --midi, -v is --vad_onset)
    *_section(None,
        Option("--ifile", "input_file_path", _text, aliases=("-i",), on_pc=ON_PC_REPLACED),
        Option("--ofile", "output_folder_path", _text, aliases=("-o",), on_pc=ON_PC_REPLACED),
        Option("--interactive", "interactive_mode"),
        Option("--midi", "create_midi", aliases=("-m",)),
        Option("--detect_freestyle", "freestyle_detection"),  # on by default now; the option of when it was not stays accepted
        Option("-a", apply=_ignored),
        Option("--youtube_url", "video_url", _text, apply=_use_video_url, state="deprecated"),
        *(Option(flag, None, None if flag in RETIRED_FREESTYLE_FLAGS else _text, apply=_note_retired, state="retired")
          for flag in RETIRED_FREESTYLE_OPTIONS),
    ),
)


OPTION_BY_FLAG: dict[str, Option] = {flag: option for option in OPTIONS for flag in option.flags}


def getopt_options() -> tuple[list[str], str]:
    """The options in the form getopt takes them: the list of long ones and the
    string of short ones."""
    long = [flag[2:] + ("=" if option.takes_value else "")
            for option in OPTIONS for flag in option.flags if flag.startswith("--")]
    return long, "hi:o:amv:"


# --- the parser

class _Action(argparse.Action):
    """Applies its option when the parser meets it, so the options act in the
    order of the command line: the last of two that set the same setting wins."""

    def __init__(self, option_strings, dest, option: Option, **kwargs):
        super().__init__(option_strings, dest, nargs=None if option.takes_value else 0, **kwargs)
        self.option = option

    def __call__(self, parser, run: _Run, values, option_string=None):
        option = self.option
        if run.recorded is not None:
            run.recorded.append((option, values if option.takes_value else None))
            return
        run.given.add(option.flag)
        value = option.convert(option_string, values) if option.takes_value else option.const
        if option.late:
            run.late.append((option, value))
        else:
            _apply(run, option, value)


def _apply(run: _Run, option: Option, value) -> None:
    if option.apply:
        option.apply(run, option, value)
    elif option.dest:
        setattr(run.settings, option.dest, value)


class _Help(argparse.Action):
    def __init__(self, option_strings, dest, **kwargs):
        super().__init__(option_strings, dest, nargs=0, **kwargs)

    def __call__(self, parser, run, values, option_string=None):
        run.print_help()
        raise EarlyExit()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # In the words of getopt, whose messages the GUI and the users know
        message = re.sub(r"^argument (\S+?)(?:/\S+)*: expected one argument$", r"option \1 requires argument", message)
        message = re.sub(r"^argument (\S+?)(?:/\S+)*: ignored explicit argument .*$", r"option \1 must not have an argument", message)
        raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {message} (see -h for the options)")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="UltraSinger.py", add_help=False, allow_abbrev=True)
    parser.add_argument("-h", action=_Help, default=argparse.SUPPRESS)
    for option in OPTIONS:
        parser.add_argument(*option.flags, action=_Action, option=option, dest=option.flag, default=argparse.SUPPRESS)
    return parser


def _abbreviated(argument: str) -> Option | None:
    """The option that a long flag abbreviates, none when it is not the start of
    exactly one."""
    if not argument.startswith("--") or "=" in argument:
        return None
    found = {OPTION_BY_FLAG[flag] for flag in OPTION_BY_FLAG if flag.startswith(argument)}
    return found.pop() if len(found) == 1 else None


def _joined(argv: list[str]) -> list[str]:
    """The command line up to its first argument that is no option, with every
    value joined to its option (``--opt=value``).
    getopt takes the next argument as the value, whatever it looks like; argparse
    would take one that starts with a dash for an option."""
    joined = []
    arguments = iter(argv)
    for argument in arguments:
        if argument == "--" or not argument.startswith("-") or argument == "-":
            break  # the end of the options, as with getopt: what follows is no option
        option = OPTION_BY_FLAG.get(argument) or _abbreviated(argument)
        if option and option.takes_value:
            value = next(arguments, None)
            if value is None:
                joined.append(argument)  # the parser says that it needs one
            else:
                joined.append(f"{option.flag if argument.startswith('--') else argument}={value}")
        else:
            joined.append(argument)
    return joined


def parse_options(argv: list[str], settings, print_help) -> _Run:
    """Set the settings by the options of the command line; it ends at the first
    argument that is no option (the input is -i)."""
    run = _Run(settings, print_help)
    _, rest = _parser().parse_known_args(_joined(argv), run)
    for argument in rest:
        if argument.startswith("-") and argument != "-":
            raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} option {argument} not recognized "
                             f"(see -h for the options)")
    for option, value in run.late:
        _apply(run, option, value)
    return run


def given_options(argv: list[str]) -> list[tuple[Option, str | None]]:
    """The options of a command line that ``parse_options`` has accepted, in
    their order, each with the text of its value (None for a flag)."""
    run = _Run(None, None)
    run.recorded = []
    _parser().parse_known_args(_joined(argv), run)
    return run.recorded


# --- the GUI

def gui_args(config: dict, flag: str) -> list[str]:
    """The arguments that hand the GUI's configuration over as the option
    ``flag``: none when the configuration does not ask for it."""
    option = OPTION_BY_FLAG[flag]
    mapping = option.gui
    value = config.get(mapping.key, True if mapping.when == "off" else mapping.default)
    if mapping.when == "set":
        send = bool(value)
    elif mapping.when == "differs":
        send = value != mapping.default
    else:
        send = not value
    if not send:
        return []
    return [flag, str(value)] if option.takes_value else [flag]
