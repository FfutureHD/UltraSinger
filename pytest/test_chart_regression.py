"""The charts UltraSinger writes must stay the same, byte for byte, through the refactors.

``run()`` converts two synthetic clips (pytest/fixtures/chart_regression/clips.py): the slow
model stages are replaced by their stored results (the cache files of the transcription and the
pitch detection, named as ``transcribe_audio`` and ``pitch_audio`` name them, found through
``cache_override_path``; the separation; the forced alignment of the synced lyrics), the lyrics
and song databases by stored answers. What it writes is compared with the copies in
``pytest/fixtures/chart_regression/expected``. A change that is meant to change charts
rewrites the copies: ``UPDATE_CHART_FIXTURES=1 pytest --import-mode=append pytest/test_chart_regression.py``, and the
diff of the copies is the review of the change."""

import contextlib
import io
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

import src.UltraSinger as us
from modules.lrclib_client import LyricsInfo
from modules.Speech_Recognition import hyphenation
from modules.musicbrainz_client import SongInfo
from modules.Pitcher.pitched_data import PitchedData
from modules.Speech_Recognition.TranscriptionResult import TranscriptionResult
from src.Settings import Settings

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "chart_regression")
sys.path.append(FIXTURES)
import chart_clips as clips  # noqa: E402  (the fixtures folder is no package)

EXPECTED = os.path.join(FIXTURES, "expected")
UPDATE = os.environ.get("UPDATE_CHART_FIXTURES") == "1"
# Not the audio and the pictures: the converter's version decides their bytes, not UltraSinger's
COMPARED = (".txt", ".mid", ".info")
NO_LYRICS, PLAIN_LYRICS, SYNCED_LYRICS = "no lyrics", "plain lyrics", "synced lyrics"
CONTENT_KEY = "fixture"
# Fixed, so a release does not need new copies (the version in the header is for T3 to test)
APP_VERSION = "0.0.0-test"

# name: (clip, what the lyrics database has, settings that differ from the defaults). The lyrics
# decide the way to the notes: none (the transcription makes the words), plain lyrics, synced lyrics.
CASES = {
    "en_transcription": ("en", NO_LYRICS, {}),
    "en_plain_lyrics": ("en", PLAIN_LYRICS, {}),
    "en_synced_lyrics": ("en", SYNCED_LYRICS, {}),
    "de_transcription": ("de", NO_LYRICS, {}),
    "de_synced_lyrics": ("de", SYNCED_LYRICS, {}),
    "en_syllable_split": ("en", NO_LYRICS, {"syllable_split": True}),
    "en_syllable_split_without_hyphenation": ("en", NO_LYRICS, {"syllable_split": True, "hyphenation": False}),
    "en_rap_notes": ("en", NO_LYRICS, {"unpitched_as_rap": True}),
    "en_other_outputs": ("en", SYNCED_LYRICS, {"create_midi": True, "write_settings_info": True}),
}
# What the log of a run says about the way the notes were made (the stored results must be used, not models)
WAY = {NO_LYRICS: "reusing cached transcribed data", PLAIN_LYRICS: "Plain lyrics pipeline",
       SYNCED_LYRICS: "Reference-first pipeline"}


def _stored(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as file:
        return json.load(file)


def _cache_files(cache_folder, clip, us_settings):
    """The stored results as the cache files ``transcribe_audio``, ``pitch_audio`` and
    ``_stem_pitch_track`` read."""
    align_model = us_settings.whisper_align_model.replace("/", "_") if us_settings.whisper_align_model else None
    device = "cpu" if us_settings.force_whisper_cpu else us_settings.pytorch_device
    transcription = (
        f"whisper_{us_settings.whisper_model.value}_{device}_{align_model}_{us_settings.whisper_batch_size}_"
        f"{us_settings.whisper_compute_type}_{us_settings.language or 'sung'}_vad{us_settings.vad_onset}_"
        f"{us_settings.vad_offset}_nst{us_settings.no_speech_threshold}_unmuted_kn{int(us_settings.keep_numbers)}_"
        f"aligned_{CONTENT_KEY}.json")
    pitch = f"{us_settings.pitcher}_{us_settings.ignore_audio}_aligned_{CONTENT_KEY}.json"
    with open(os.path.join(cache_folder, transcription), "w", encoding="utf-8") as file:
        file.write(TranscriptionResult.from_dict(_stored(f"{clip}_transcription.json")).to_json())
    # (the pitch track of the vocal stem is the one of the clip too: the clip is its own stem)
    for name in (pitch, f"swiftf0_separated_{CONTENT_KEY}.json"):
        with open(os.path.join(cache_folder, name), "w", encoding="utf-8") as file:
            file.write(PitchedData.from_dict(_stored(f"{clip}_pitch.json")).to_json())


def _copy(source, target, *args, **kwargs):
    shutil.copyfile(source, target)


def _convert_case(case, tmp_path, monkeypatch, handed_over=False):
    """Run ``run()`` for the case; the song folder it wrote. ``handed_over``: with a Settings of its own,
    while the module's ``settings`` holds other values (and cannot be what the run reads)."""
    clip, lyrics_kind, values = CASES[case]
    info = clips.CLIPS[clip]
    songs, cache = tmp_path / "songs", tmp_path / "cache"
    songs.mkdir()
    cache.mkdir()
    stems = tmp_path / "stems"
    stems.mkdir()
    audio = tmp_path / f"{info['artist']} - {info['title']}.wav"
    clips.write_clip(clip, str(audio))
    shutil.copyfile(audio, stems / "vocals.wav")
    shutil.copyfile(audio, stems / "no_vocals.wav")

    settings = dict(
        input_file_path=str(audio), output_folder_path=str(songs), cache_override_path=str(cache),
        bpm_override=120.0, APP_VERSION=APP_VERSION, create_plot=False, create_midi=False,
        write_settings_info=False, write_metadata_tags=False, calculate_score=False,
        pytorch_device="cpu", check_synced_lyrics=False, lyrics_sources_dir=str(tmp_path / "no_lyrics_sources"),
        language=None,
    )
    settings.update(values)
    run_settings = us.settings
    if handed_over:
        run_settings = Settings()
        monkeypatch.setattr(us, "settings", Settings())
        for name, value in dict(settings, output_folder_path=str(tmp_path / "other"), cache_override_path=None,
                                use_separated_vocal=False, language="xx", calculate_score=True).items():
            monkeypatch.setattr(us.settings, name, value)
    for name, value in settings.items():
        monkeypatch.setattr(run_settings, name, value)

    lyrics = _stored(f"{clip}_lyrics.json")
    if lyrics_kind != SYNCED_LYRICS:
        lyrics["synced_lyrics"] = None
    found = LyricsInfo(**lyrics) if lyrics_kind != NO_LYRICS else None

    _cache_files(str(cache), clip, run_settings)

    def no_model(name):
        def refuse(*args, **kwargs):
            raise AssertionError(f"{name} ran: a stored result was not found under the name the pipeline looks for")
        return refuse

    for name in ("transcribe_with_whisper", "transcribe_with_qwen3", "get_pitch_with_file"):
        monkeypatch.setattr(us, name, no_model(name))
    monkeypatch.delenv("CUBLAS_WORKSPACE_CONFIG", raising=False)  # the info file names it

    # The hyphenation dictionaries of pyhyphen are downloaded into the user's folder and not
    # pinned: the table of the clip stands in for them, the splitting code runs as it does
    class Hyphenator:
        def syllables(self, word):
            return clips.syllable_table(clip).get(word, [word])

    monkeypatch.setattr(hyphenation, "language_check", lambda language="en": language)
    monkeypatch.setattr(hyphenation, "__create_hyphenator", lambda lang_region: Hyphenator())
    monkeypatch.setattr(us.conversion_cache, "content_key", lambda path: CONTENT_KEY)
    monkeypatch.setattr(us, "search_musicbrainz",
                        lambda *args, **kwargs: SongInfo(title=info["title"], artist=info["artist"], year="2024",
                                                         genres="Pop"))
    monkeypatch.setattr(us, "separate_vocal_from_audio", lambda *args, **kwargs: str(stems))
    monkeypatch.setattr(us, "denoise_vocal_audio", lambda source, target, **kwargs: shutil.copyfile(source, target))
    monkeypatch.setattr(us, "convert_audio_to_mono_wav", _copy)
    monkeypatch.setattr(us, "mute_no_singing_parts", _copy)
    monkeypatch.setattr(us, "convert_audio_format", _copy)
    monkeypatch.setattr(us, "detect_key_from_audio", lambda path: ("C", "major"))
    monkeypatch.setattr(us, "create_sheet", lambda *args: None)
    monkeypatch.setattr(us, "print_support", lambda: None)
    monkeypatch.setattr("modules.lrclib_client.search_lyrics", lambda *args, **kwargs: found)
    monkeypatch.setattr("modules.Speech_Recognition.Whisper.detect_language_with_confidence",
                        lambda *args, **kwargs: (info["language"], 0.99))
    monkeypatch.setattr("modules.Speech_Recognition.reference_lyrics_aligner.align_lyrics_to_audio",
                        lambda *args, **kwargs: clips.aligned_words(clip))

    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        us.run(run_settings)
    assert WAY[lyrics_kind] in log.getvalue(), f"the notes were not made the way of the case: {lyrics_kind}"
    folders = [p for p in songs.iterdir() if p.is_dir()]
    assert len(folders) == 1, folders
    return folders[0]


def _written(folder, work_folder):
    """The files of the song folder that are compared: name -> bytes. The info file names
    the folders of the run and the time it was written: the test's work folder is written as
    <work>, the time as <time> (the only two things the test does not compare)."""
    written = {name: (folder / name).read_bytes() for name in sorted(os.listdir(folder)) if name.endswith(COMPARED)}
    return {name: re.sub(rb"(?m)^Generated: .*$", b"Generated: <time>",
                         data.replace(str(work_folder).encode(), b"<work>")) for name, data in written.items()}


@pytest.mark.parametrize("case", CASES)
def test_chart_is_unchanged(case, tmp_path, monkeypatch):
    written = _written(_convert_case(case, tmp_path, monkeypatch), tmp_path)
    expected = os.path.join(EXPECTED, case)
    assert any(name.endswith(".txt") for name in written), sorted(written)
    if UPDATE:
        shutil.rmtree(expected, ignore_errors=True)
        os.makedirs(expected)
        for name, data in written.items():
            with open(os.path.join(expected, name), "wb") as file:
                file.write(data)
        return
    assert os.path.isdir(expected), f"no stored copies of {case}: UPDATE_CHART_FIXTURES=1 writes them"
    stored = {name: Path(expected, name).read_bytes() for name in sorted(os.listdir(expected))}
    assert sorted(written) == sorted(stored), "the files written differ from the stored copies"
    for name in stored:
        assert written[name] == stored[name], (
            f"{name} differs from its stored copy in {expected} (UPDATE_CHART_FIXTURES=1 rewrites the copies)")


@pytest.mark.parametrize("clip", clips.CLIPS)
def test_stored_results_are_those_of_the_clip(clip):
    """The JSON files next to ``chart_clips.py`` are what it makes (run it to rewrite them)."""
    for name, data in (("transcription", clips.transcription(clip)), ("pitch", clips.pitch_track(clip)),
                       ("lyrics", clips.lyrics(clip)), ("aligned_words", clips.aligned_words(clip))):
        assert _stored(f"{clip}_{name}.json") == json.loads(json.dumps(data)), f"{clip}_{name}.json is out of date"


def test_the_chart_comes_from_the_settings_handed_to_run(tmp_path, monkeypatch):
    """``run(settings)`` reads the settings it is given, not the module's ``settings``."""
    written = _written(_convert_case("en_transcription", tmp_path, monkeypatch, handed_over=True), tmp_path)
    stored = {name: Path(EXPECTED, "en_transcription", name).read_bytes()
              for name in os.listdir(os.path.join(EXPECTED, "en_transcription"))}
    assert written == stored
