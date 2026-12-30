"""The option table (modules/options.py): the command lines that the parser of
UltraSinger.py read before the table (kept in fixtures/legacy_cli_parser.py)
still give the same settings and errors, the help text holds every option, and
the arguments the GUI hands over."""

import contextlib
import importlib.util
import io
import os
from pathlib import Path
from unittest.mock import patch

import pytest

import modules.options as options
from modules.common_print import print_help
from modules.errors import EarlyExit, UsageError
from src.Settings import Settings
from src.UltraSinger import init_settings
from src.UltraSinger import settings as cli_settings

_spec = importlib.util.spec_from_file_location(
    "legacy_cli_parser", Path(__file__).resolve().parents[1] / "fixtures" / "legacy_cli_parser.py")
legacy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(legacy)

# Values that some option takes and others refuse: both parsers have to agree on each
VALUES = ["1", "0.5", "-3", "abc", "", "auto", "tiny", "swiftf0", "FCPE", "yass", "1.2.0", "demucs", "balanced",
          "score", "BS_ROFORMER", "htdemucs", "qwen3", "some/path", "inf", "60", "0", "-dash"]
SETTING_NAMES = [name for name in dir(Settings) if not name.startswith("_") and not callable(getattr(Settings, name))]


def _outcome(parse, argv: list[str]):
    """What a parser does with the command line: the settings it ends with
    (or its error) and what it printed."""
    out = io.StringIO()
    with patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "0"}), contextlib.redirect_stdout(out):
        try:
            parse(argv)
            result = {name: getattr(cli_settings, name) for name in SETTING_NAMES}
            result["CUDA_VISIBLE_DEVICES"] = os.environ["CUDA_VISIBLE_DEVICES"]
        except (UsageError, EarlyExit) as error:
            result = (type(error).__name__, error.message)
    return result, out.getvalue()


def _same(argv: list[str]) -> None:
    old = _outcome(legacy.init_settings, argv)
    new = _outcome(init_settings, argv)
    assert new == old, argv


# Options made after the legacy parser was frozen: it does not know them (they have tests of their own)
NEWER_FLAGS = {"--romanize", "--romanize_vowels", "--duet", "--hf_token", "--disable_chart_confidence",
               "--chart_confidence_model",
               "--remote_stt_provider", "--remote_stt_gemini_model", "--remote_stt_gemini_api_key",
               "--disable_line_splitting", "--title_note", "--disable_notes_without_lyrics",
               "--disable_held_note_joining", "--song_artist", "--song_title", "--song_year", "--song_genre",
               "--remote_host", "--remote_folder", "--remote_ignore_gpu_use", "--metadata_source", "--streaming_url"}
# the short ones are -a (does nothing now), -m, -v and the two of the input
FLAGS = [flag for option in options.OPTIONS for flag in option.flags if flag != "-a" and flag not in NEWER_FLAGS]


@pytest.mark.parametrize("flag", FLAGS)
def test_every_option_as_before(flag):
    option = options.OPTION_BY_FLAG[flag]
    if option.takes_value:
        for value in VALUES:
            _same(["-i", "a.mp3", flag, value])
        _same(["-i", "a.mp3", f"{flag}=1"] if flag.startswith("--") else ["-i", "a.mp3", flag + "1"])
    else:
        _same(["-i", "a.mp3", flag])


def _unique_prefixes():
    longs = [flag for flag in options.OPTION_BY_FLAG if flag.startswith("--")]
    for flag in (flag for flag in longs if flag not in NEWER_FLAGS):
        for length in range(3, len(flag) + 1):
            prefix = flag[:length]
            if sum(other.startswith(prefix) for other in longs) == 1:
                yield prefix
                break


def test_duet_is_a_flag_that_is_off_by_default_and_the_token_a_value():
    assert not Settings.duet and Settings.hf_token is None
    _outcome(init_settings, ["-i", "a.mp3", "--duet", "--hf_token", "hf_x"])
    assert cli_settings.duet is True and cli_settings.hf_token == "hf_x"
    _outcome(init_settings, ["-i", "a.mp3"])  # the settings are the defaults again
    assert cli_settings.duet is False and cli_settings.hf_token is None


def test_romanize_is_a_flag_that_is_off_by_default():
    assert not Settings.romanize
    _outcome(init_settings, ["-i", "a.mp3"])
    assert cli_settings.romanize is False
    _outcome(init_settings, ["-i", "a.mp3", "--romanize"])
    assert cli_settings.romanize is True
    _outcome(init_settings, ["-i", "a.mp3"])  # the settings are the defaults again


def test_chart_confidence_is_on_by_default_and_takes_a_model_file():
    assert Settings.chart_confidence is True and Settings.chart_confidence_model is None
    _outcome(init_settings, ["-i", "a.mp3"])
    assert cli_settings.chart_confidence is True
    assert cli_settings.chart_confidence_model is None
    _outcome(init_settings, ["-i", "a.mp3", "--disable_chart_confidence", "--chart_confidence_model", "cc.npz"])
    assert cli_settings.chart_confidence is False
    assert cli_settings.chart_confidence_model == "cc.npz"
    # (a missing file is no error of the options: the step says so)
    _outcome(init_settings, ["-i", "a.mp3", "--chart_confidence_model", ""])
    assert cli_settings.chart_confidence_model is None
    _outcome(init_settings, ["-i", "a.mp3"])  # the settings are the defaults again


def test_metadata_source():
    _outcome(init_settings, ["-i", "a.mp3"])
    assert cli_settings.metadata_source == "auto"
    for given, value in ((" Tags ", "tags"), ("musicbrainz", "musicbrainz"), ("auto", "auto")):
        _outcome(init_settings, ["-i", "a.mp3", "--metadata_source", given])
        assert cli_settings.metadata_source == value
    with pytest.raises(UsageError):
        init_settings(["-i", "a.mp3", "--metadata_source", "id3"])
    _outcome(init_settings, ["-i", "a.mp3"])  # the settings are the defaults again


def test_remote_stt_provider_and_its_model():
    _outcome(init_settings, ["-i", "a.mp3"])
    assert (cli_settings.remote_stt_provider, cli_settings.remote_stt_gemini_model) == (
        "gemini", "gemini-flash-latest")
    assert not cli_settings.remote_stt_provider_given
    _outcome(init_settings, ["-i", "a.mp3", "--remote_stt_provider", " Gemini ",
                             "--remote_stt_gemini_model", "models/gemini-2.5-flash"])
    assert (cli_settings.remote_stt_provider, cli_settings.remote_stt_gemini_model) == ("gemini", "gemini-2.5-flash")
    assert cli_settings.remote_stt_provider_given
    # (an empty model id is the default one)
    _outcome(init_settings, ["-i", "a.mp3", "--remote_stt_gemini_model", ""])
    assert cli_settings.remote_stt_gemini_model == "gemini-flash-latest"
    for argv in (["--remote_stt_provider", "other"], ["--remote_stt_gemini_model", "../files"]):
        with pytest.raises(UsageError):
            init_settings(["-i", "a.mp3", *argv])
    _outcome(init_settings, ["-i", "a.mp3"])  # the settings are the defaults again


def test_notes_without_lyrics_and_joined_holds_are_on_by_default():
    _outcome(init_settings, ["-i", "a.mp3"])
    assert (cli_settings.notes_without_lyrics, cli_settings.join_held_repeats) == (True, True)
    _outcome(init_settings, ["-i", "a.mp3", "--disable_notes_without_lyrics", "--disable_held_note_joining"])
    assert (cli_settings.notes_without_lyrics, cli_settings.join_held_repeats) == (False, False)
    _outcome(init_settings, ["-i", "a.mp3"])  # the settings are the defaults again


def test_a_given_name_is_on_one_line_and_an_empty_year_stays():
    """The spaces in a name stay: it is as given. A year or genres of "" say that the song has none."""
    _outcome(init_settings, ["-i", "a.mp3", "--song_artist", " A  B\nC ", "--song_title", " \0 ",
                             "--song_year", "", "--song_genre", " Pop, Rock "])
    assert (cli_settings.song_artist, cli_settings.song_title) == ("A  B C", None)
    assert (cli_settings.song_year, cli_settings.song_genre) == ("", "Pop, Rock")


def test_the_title_note_is_cleaned_and_empty_is_none():
    _outcome(init_settings, ["-i", "a.mp3", "--title_note", "  [live\n 1999]  "])
    assert cli_settings.title_note == "[live 1999]"
    _outcome(init_settings, ["-i", "a.mp3", "--title_note", "  "])
    assert cli_settings.title_note is None


@pytest.mark.parametrize("prefix", sorted(_unique_prefixes()))
def test_abbreviations_as_before(prefix):
    option = options.OPTION_BY_FLAG[next(f for f in options.OPTION_BY_FLAG if f.startswith(prefix))]
    _same(["-i", "a.mp3", prefix] + (["1"] if option.takes_value else []))


@pytest.mark.parametrize("argv", [
    [],
    ["stray"],
    ["-h"],
    ["-i", "a.mp3", "-h"],
    ["-i", "a.mp3", "--bpm", "x", "-h"],
    ["-i", "a.mp3", "--bpm", "100", "--bpm", "120"],
    ["-i", "a.mp3", "--whisper", "tiny", "--transcriber", "qwen3"],
    ["-i", "a.mp3", "--transcriber", "qwen3", "--whisper", "tiny"],
    ["-i", "a.mp3", "--whisper", "tiny"],
    ["-i", "a.mp3", "--ptakf_refit", "--chart_style", "singable"],
    ["-i", "a.mp3", "--chart_style", "score", "--disable_ptakf_refit"],
    ["-i", "a.mp3", "--chart_style", "nonsense"],
    ["-i", "a.mp3", "--disable_freestyle_detection", "--unpitched_as_rap"],
    ["-i", "a.mp3", "--octave", "-1", "--denoise_nf", "-40"],
    ["-i", "a.mp3", "--llm_api_key", "-secret"],
    ["-i", "a.mp3", "-o", "-out"],
    ["-iA.mp3", "-oout"],
    ["-i", "a.mp3", "--force_cpu", "--midi", "--disable_midi"],
    ["-i", "a.mp3", "--freestyle_energy", "3", "--no_freestyle_spectral"],
    ["-i", "http://example.com/v"],
    ["-i", "a.mp3", "--youtube_url", "http://example.com/v"],
    ["--interactive"],
    ["-i", "a.mp3", "-m"],
    ["-i", "a.mp3", "-v", "0.5"],
    ["--ifile", "a.mp3", "--ofile", "out"],
    ["--bpm", "100"],
])
def test_command_lines_as_before(argv):
    _same(argv)


def test_yt_po_token_from_the_environment_unless_given():
    with patch.dict(os.environ, {"ULTRASINGER_YT_PO_TOKEN": "from-env"}):
        assert init_settings(["-i", "a.mp3"]).yt_po_token == "from-env"
        assert init_settings(["-i", "a.mp3", "--yt_po_token", "given"]).yt_po_token == "given"


def test_unknown_option_and_missing_value_say_so():
    with pytest.raises(UsageError, match="option --no_such_option not recognized"):
        init_settings(["-i", "a.mp3", "--no_such_option"])
    with pytest.raises(UsageError, match="option --bpm requires argument"):
        init_settings(["-i", "a.mp3", "--bpm"])
    with pytest.raises(UsageError, match="option -x not recognized"):
        init_settings(["-i", "a.mp3", "-x"])


def test_ambiguous_abbreviation_is_an_error():
    with pytest.raises(UsageError, match="ambiguous"):
        init_settings(["-i", "a.mp3", "--disable_"])


@pytest.mark.parametrize("argv", [
    ["-i", "a.mp3", "--ofi", "-out"],
    ["-i", "a.mp3", "--llm_api_k", "-secret"],
    ["-i", "a.mp3", "--ofile=out", "--plot", "--", "--bpm", "x"],
])
def test_abbreviations_with_dash_values_and_the_end_of_options_as_before(argv):
    _same(argv)


def test_a_flag_given_a_value_says_so():
    with pytest.raises(UsageError, match="option --plot must not have an argument"):
        init_settings(["-i", "a.mp3", "--plot=1"])


@pytest.mark.parametrize("argv", [
    ["-i", "a.mp3", "stray", "--plot"],
    ["-i", "a.mp3", "stray", "--bogus"],
    ["stray", "-i", "a.mp3"],
    ["-i", "a.mp3", "--ofile", "x", "stray", "-o", "y"],
])
def test_options_end_at_the_first_argument_that_is_no_option(argv):
    _same(argv)


def test_getopt_options_list_the_long_options():
    long, short = options.getopt_options()
    assert {"bpm=", "plot", "youtube_url=", "no_freestyle_spectral"} <= set(long)
    assert "freestyle_energy=" in long
    assert short == "hi:o:amv:"


# --- the table itself

def test_flags_are_given_once():
    flags = [flag for option in options.OPTIONS for flag in option.flags]
    assert len(flags) == len(set(flags))


def test_a_row_sets_a_setting_that_exists():
    for option in options.OPTIONS:
        if option.dest:
            assert hasattr(Settings, option.dest), option.flag


def test_help_holds_every_option_but_the_hidden_ones():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        print_help()
    text = out.getvalue()
    for option in options.OPTIONS:
        if option.section and not option.state:
            assert f"    {option.flag} " in text, option.flag


# Options with a free text that names no path: any other needs its on_pc
NO_PATH = {"--video_url", "--youtube_url", "--streaming_url", "--yt_po_token", "--language", "--whisper_compute_type", "--segmentation_model_repo",
           "--segmentation_model_token", "--pitch_context_model_repo", "--hf_token", "--llm_api_base_url",
           "--llm_api_key", "--llm_model", "--remote_stt_gemini_api_key", "--remote_stt_api_base_url",
           "--remote_stt_api_key", "--remote_stt_model", *options.RETIRED_FREESTYLE_OPTIONS}


def test_an_option_that_names_a_path_says_what_becomes_of_it_on_another_pc():
    """With --remote_host a path of this computer means nothing on the PC. A new option with a text
    either names a path (on_pc in its row) or goes into NO_PATH."""
    texts = {option.flag for option in options.OPTIONS if option.convert in (options._text, options._or_none)}
    marked = {option.flag for option in options.OPTIONS if option.on_pc}
    assert texts - marked == NO_PATH - {"--no_freestyle_spectral"}
    assert marked - texts == {"--remote_ignore_gpu_use"}


def test_given_options_are_noted_in_their_order_and_do_nothing(monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    given = options.given_options(["-i", "-a.mp3", "--force_cpu", "--octave=-1", "--keep_c", "-o", "out", "rest"])
    assert [(option.flag, value) for option, value in given] == [
        ("--ifile", "-a.mp3"), ("--force_cpu", None), ("--octave", "-1"), ("--keep_cache", None), ("--ofile", "out")]
    assert os.environ["CUDA_VISIBLE_DEVICES"] == "0"


def test_retired_and_deprecated_options_stay_out_of_the_help():
    states = {option.flag: option.state for option in options.OPTIONS if option.state}
    assert states["--youtube_url"] == "deprecated"
    assert all(states[flag] == "retired" for flag in options.RETIRED_FREESTYLE_OPTIONS)


# --- the GUI

@pytest.mark.parametrize("config,flag,expected", [
    ({"vad_onset": 0.35}, "--vad_onset", []),
    ({"vad_onset": 0.5}, "--vad_onset", ["--vad_onset", "0.5"]),
    ({}, "--vad_onset", []),
    ({"keep_cache": True}, "--keep_cache", ["--keep_cache"]),
    ({"keep_cache": False}, "--keep_cache", []),
    ({}, "--disable_hyphenation", []),
    ({"hyphenation": False}, "--disable_hyphenation", ["--disable_hyphenation"]),
    ({"whisper_compute_type": "int8"}, "--whisper_compute_type", ["--whisper_compute_type", "int8"]),
    ({"whisper_compute_type": ""}, "--whisper_compute_type", []),
    ({"ffmpeg_path": "/bin/ffmpeg"}, "--ffmpeg", ["--ffmpeg", "/bin/ffmpeg"]),
    ({"duet": True}, "--duet", ["--duet"]),
    ({"duet": False}, "--duet", []),
    ({"romanize": True}, "--romanize", ["--romanize"]),
    ({"romanize": False}, "--romanize", []),
    ({}, "--romanize", []),
    ({"romanize_vowels": True}, "--romanize_vowels", ["--romanize_vowels"]),
    ({"romanize_vowels": False}, "--romanize_vowels", []),
    ({"disable_chart_confidence": True}, "--disable_chart_confidence", ["--disable_chart_confidence"]),
    ({"disable_chart_confidence": False}, "--disable_chart_confidence", []),
    ({"remote_stt_provider": "gemini"}, "--remote_stt_provider", ["--remote_stt_provider", "gemini"]),
    ({"remote_stt_provider": "openai-compatible"}, "--remote_stt_provider",
     ["--remote_stt_provider", "openai-compatible"]),
    ({}, "--remote_stt_provider", []),
    ({"remote_stt_gemini_model": "gemini-2.5-flash"}, "--remote_stt_gemini_model",
     ["--remote_stt_gemini_model", "gemini-2.5-flash"]),
    ({}, "--remote_stt_gemini_model", []),
    ({"disable_line_splitting": True}, "--disable_line_splitting", ["--disable_line_splitting"]),
    ({"disable_line_splitting": False}, "--disable_line_splitting", []),
    ({}, "--disable_line_splitting", []),
    ({"metadata_source": "tags"}, "--metadata_source", ["--metadata_source", "tags"]),
    ({"metadata_source": "auto"}, "--metadata_source", []),
    ({}, "--metadata_source", []),
    ({"title_note": "[confidence on]"}, "--title_note", ["--title_note", "[confidence on]"]),
    ({"title_note": ""}, "--title_note", []),
    ({"song_artist": "Some Artist"}, "--song_artist", ["--song_artist", "Some Artist"]),
    ({"song_title": ""}, "--song_title", []),
    ({"streaming_url": "https://www.deezer.com/track/9"}, "--streaming_url",
     ["--streaming_url", "https://www.deezer.com/track/9"]),
    ({"streaming_url": ""}, "--streaming_url", []),
    ({}, "--title_note", []),
    ({"disable_notes_without_lyrics": True}, "--disable_notes_without_lyrics", ["--disable_notes_without_lyrics"]),
    ({"disable_notes_without_lyrics": False}, "--disable_notes_without_lyrics", []),
    ({}, "--disable_notes_without_lyrics", []),
    ({"disable_held_note_joining": True}, "--disable_held_note_joining", ["--disable_held_note_joining"]),
    ({"disable_held_note_joining": False}, "--disable_held_note_joining", []),
    ({}, "--disable_held_note_joining", []),
])
def test_gui_args(config, flag, expected):
    assert options.gui_args(config, flag) == expected


def test_every_gui_mapping_has_a_known_mode():
    for option in options.OPTIONS:
        if option.gui:
            assert option.gui.when in ("set", "differs", "off"), option.flag
