"""UltraSinger uses AI to automatically create UltraStar song files"""

import contextlib
import copy
import dataclasses
import importlib.util
import logging
import os
import sys
import warnings
from functools import partial

# Suppress noisy third-party warnings that fire at import time.
# Must run before any transitive imports of requests, torchaudio, pyannote, etc.
warnings.filterwarnings("ignore", module="requests")
warnings.filterwarnings("ignore", module="pyannote")
warnings.filterwarnings("ignore", module="pydub")
warnings.filterwarnings("ignore", message="In 2\\.9.*torchaudio\\.save_with_torchcodec")

# Reconfigure console streams to UTF-8 on Windows to prevent UnicodeEncodeError
# when printing non-ASCII characters (e.g. ♪ from Whisper transcriptions)
if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

import librosa
import soundfile as sf

from packaging import version

from modules import os_helper
# pylint: disable=unused-import
# (names imported here that nothing in this file uses stay importable from it,
# as upstream's code and the tests have them)
from modules.init_interactive_mode import init_settings_interactive
from modules.Audio.denoise import denoise_vocal_audio
from modules.Audio.metadata_reader import read_media_metadata, read_media_pictures
from modules.Audio.separation import (
    AudioSeparatorModel,
    DemucsModel,
    SeparatorBackend,
    separate_vocal_from_audio,
)
from modules.Audio.vocal_chunks import (
    create_audio_chunks_from_transcribed_data,
    create_audio_chunks_from_ultrastar_data,
)
from modules.Audio.key_detector import detect_key_from_audio, get_allowed_notes_for_key
from modules.Audio.silence_processing import remove_silence_from_transcription_data, mute_no_singing_parts
from modules.Audio.convert_audio import convert_audio_to_mono_wav, convert_audio_format
from modules.Audio.video_platform import (
    DownloadLimits,
    download_from_video_platform,
    strip_unmatched_suffixes,
)
from modules.Audio.streaming_platform import (
    download_from_streaming_link, is_streaming_link, other_length, song_of_track, track_of_link,
)
from modules.Audio.bpm import get_bpm_from_file
from modules.file_song_name import is_song_name, same_name, song_tags, split_file_name, with_file_tags
from modules.given_name import GivenName
from modules.name_matching import is_special_version, with_cover_mark, with_live_mark

from modules.console_colors import (
    ULTRASINGER_HEAD,
    blue_highlighted,
    gold_highlighted,
    red_highlighted,
    green_highlighted,
    cyan_highlighted,
    bright_green_highlighted,
)
# the octave helpers below are used by modules/post_processing.py now; kept importable from here
from modules.Midi.midi_creator import (
    create_midi_segments_from_transcribed_data,
    create_repitched_midi_segments_from_ultrastar_txt,
    apply_octave_shift,
    correct_global_octave,
    correct_octave_outliers,
    enforce_octave_consistency,
    snap_isolated_octave_spikes,
    correct_vocal_center,
    join_held_repeats,
    create_midi_file,
)
from modules.Confidence import pipeline_numbers
from modules.Midi.MidiSegment import MidiSegment
from modules.lyrics_placement import PlacementSteps, place_lyrics
from modules.post_processing import PostProcessing, PostProcessingSteps, post_process
from modules.Midi.note_length_calculator import get_thirtytwo_note_second, get_sixteenth_note_second
from modules.Pitcher.Pitcher import (
    SWIFTF0_CACHE_NAME,
    get_pitch_with_file,
)
from modules.Pitcher.pitched_data import PitchedData
from modules.Pitcher.pitch_change_splitter import split_notes_and_words_at_pitch_changes
from modules.Pitcher.pitch_context import (
    STRENGTH_CHOICES as PITCH_CONTEXT_STRENGTHS,
    STRENGTH_OFF as PITCH_CONTEXT_OFF,
)
from modules.Speech_Recognition.TranscriptionResult import TranscriptionResult
from modules.Speech_Recognition.hyphenation import (
    hyphenate_each_word,
)
from modules.Speech_Recognition.Whisper import transcribe_with_whisper
from modules.Speech_Recognition.qwen3_asr import (
    PIECE_SECONDS as QWEN3_PIECE_SECONDS,
    QWEN3_MODEL,
    QWEN3_SIZE,
    TRANSCRIBERS,
    QwenFailed,
    QwenUnavailable,
    TranscriberChoice,
    choose_transcriber,
    transcribe_with_qwen3,
)
from modules.Speech_Recognition.text_language import CONFIDENT_AUDIO_LANGUAGE, check_lyrics_language
from modules.Speech_Recognition.remote_stt import (
    GEMINI_API_BASE_URL,
    PROVIDER_GEMINI,
    PROVIDER_OPENAI_COMPATIBLE,
    gives_word_times,
)
from modules.Ultrastar import (
    ultrastar_writer,
)
from modules.Speech_Recognition.TranscribedData import TranscribedData
from modules.Speech_Recognition.sung_text import sung_words
from modules.Speech_Recognition.Whisper import WhisperModel
from modules.Ultrastar.ultrastar_score_calculator import Score, calculate_score_points
from modules.Ultrastar.ultrastar_txt import FILE_ENCODING, FormatVersion
from modules.Ultrastar.coverter.ultrastar_txt_converter import from_ultrastar_txt, \
    create_ultrastar_txt_from_midi_segments, create_ultrastar_txt_from_automation
from modules.Ultrastar.ultrastar_parser import parse_ultrastar_txt
from modules.romanization import write_romanized_chart
from modules.common_print import print_support, print_help, print_version
from modules.errors import (
    EarlyExit, InputError, MissingToolError, NoNotesError, UltraSingerError, UsageError,
)
from modules import conversion_cache
from modules.options import (  # the old names of the option helpers stay importable from here
    RETIRED_FREESTYLE_FLAGS, RETIRED_FREESTYLE_OPTIONS, getopt_options, parse_options,
    _limit as _option_limit, _number as _option_number,
)
from modules.os_helper import check_file_exists, get_unused_song_output_dir
from modules.plot import create_plots
from modules.musicbrainz_client import SongInfo, search_musicbrainz
from modules.sheet import create_sheet
from modules.ProcessData import ProcessData, ProcessDataPaths, MediaInfo, failure_lines
from modules.DeviceDetection.device_detection import (
    auto_whisper_batch_size,
    check_gpu_support,
    release_gpu_memory,
)
from modules.Image.image_helper import save_image
from modules.ffmpeg_helper import (
    is_ffmpeg_available,
    get_duration,
    get_ffmpeg_and_ffprobe_paths,
    is_video_file,
    separate_audio_video,
    convert_to_ultrastar_format,
)

from Settings import Settings
# pylint: enable=unused-import

settings = Settings()


def add_hyphen_to_data(
        transcribed_data: list[TranscribedData], hyphen_words: list[list[str]]
):
    """Add hyphen to transcribed data return new data list"""
    new_data = []

    for i, data in enumerate(transcribed_data):
        if not hyphen_words[i]:
            new_data.append(data)
        else:
            chunk_duration = data.end - data.start
            chunk_duration = chunk_duration / (len(hyphen_words[i]))

            next_start = data.start
            for j in enumerate(hyphen_words[i]):
                hyphenated_word_index = j[0]
                dup = copy.copy(data)
                dup.start = next_start
                next_start = data.end - chunk_duration * (
                        len(hyphen_words[i]) - 1 - hyphenated_word_index
                )
                dup.end = next_start
                dup.word = hyphen_words[i][hyphenated_word_index]
                dup.is_hyphen = True
                if hyphenated_word_index == len(hyphen_words[i]) - 1:
                    dup.is_word_end = True
                else:
                    dup.is_word_end = False
                new_data.append(dup)

    return new_data



def remove_unecessary_punctuations(transcribed_data: list[TranscribedData]) -> None:
    """Remove unecessary punctuations from transcribed data"""
    punctuation = ".,"
    for i, data in enumerate(transcribed_data):
        data.word = data.word.translate({ord(i): None for i in punctuation})


def audio_length(path: str) -> float | None:
    """Length of an audio file in seconds, or None when it cannot be read."""
    try:
        return float(sf.info(path).duration)
    except Exception:  # noqa: BLE001 - the length only picks among found lyrics
        return None


def run(settings: Settings) -> tuple[str, Score, Score]:
    """The processing function of this program"""
    #List selected options (can add more later)
    if settings.keep_numbers:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Numbers will be transcribed as numerics (i.e. 1, 2, 3, etc.)')}")
    if settings.create_plot:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Plot will be created')}")
    if settings.keep_cache:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Cache folder will be kept in the song folder')}")
    if settings.cache_folder:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Cache folders are made in {settings.cache_folder}')}")
    if settings.create_audio_chunks:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Audio chunks will be created')}")
    if not settings.create_karaoke:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Karaoke txt will not be created')}")
    if not settings.use_separated_vocal:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Vocals will not be separated')}")
    if not settings.hyphenation:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Hyphenation will not be applied')}")
    if settings.quantize_to_key:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Notes will be quantized to the detected musical key')}")
    if settings.bpm_override is not None:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'BPM override: {settings.bpm_override}')}")
    if settings.octave_shift is not None:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Octave shift: {settings.octave_shift:+d}')}")
    if not settings.lyrics_lookup:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Lyrics lookup disabled')}")
    if settings.lyrics_file:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Lyrics from the file {settings.lyrics_file}')}")
    if settings.llm_correct_lyrics:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'LLM lyric correction enabled (model: {settings.llm_model})')}")
    if settings.remote_stt:
        _print_remote_stt_option(settings)
    if settings.syllable_split:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Syllable-level note splitting enabled')}")
    if settings.vocal_gap_fill:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Vocal gap fill enabled')}")
    if settings.pitch_change_split:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Pitch-change split enabled')}")
    if settings.linebreak_timing != ultrastar_writer.DEFAULT_LINEBREAK_TIMING:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Line break timing: {settings.linebreak_timing}')}")
    if not settings.split_lines:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Line splitting disabled')}")
    if not settings.notes_without_lyrics:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} "
              f"{cyan_highlighted('Every model note gets lyrics (no notes without lyrics)')}")
    if not settings.join_held_repeats:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} "
              f"{cyan_highlighted('Hold notes on the pitch of the note before are not joined')}")
    if settings.disable_reference_lyrics:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Reference-lyrics-first pipeline disabled')}")
    if settings.pitch_notes:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Pitch-based note generation enabled (notes from pitch contour)')}")
    if settings.segmentation_model:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Model-based note segmentation: {os.path.basename(settings.segmentation_model)}')}")
    elif settings.segmentation_model_repo:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Model-based note segmentation: model from repository {settings.segmentation_model_repo}')}")
    if settings.pitch_context != PITCH_CONTEXT_OFF:
        pitch_context_model = _pitch_context_model_name(settings) or "no model file set"
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Note pitches from their musical context ({settings.pitch_context}): {pitch_context_model}')}")
    if settings.repository_plugins:
        if _model_repository(settings):
            print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Plugins from repository {_model_repository_pinned(settings)}')}")
        else:
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} --repository_plugins has no effect without a "
                  f"repository (--segmentation_model_repo)")
    if settings.golden_notes:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Golden note generation enabled')}")
    if settings.vocal_runs_as_notes:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Vocal runs, riffs and acrobatics as notes (harder)')}")
    if settings.write_settings_info:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted('Settings info file will be written')}")

    if settings.chart_confidence and settings.chart_confidence_model:
        print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Chart confidence: {os.path.basename(settings.chart_confidence_model)}')}")

    # (the numbers the steps note about their work are those of this conversion)
    pipeline_numbers.reset()

    # (before anything is downloaded or made)
    lyrics_of_option = _check_lyrics_options(settings)

    process_data = InitProcessData(settings)
    process_data.lyrics_file, process_data.own_lyrics = _own_lyrics(process_data, settings, lyrics_of_option)

    process_data.process_data_paths.cache_folder_path = setup_cache_folder(process_data, settings)

    # Create process audio — two separate paths:
    # whisper_audio_path: un-muted mono for Whisper, BPM
    # processing_audio_path: muted for pitch detection (SwiftF0), key detection
    whisper_audio_path, pitch_audio_path = CreateProcessAudio(process_data, settings)
    process_data.process_data_paths.whisper_audio_path = whisper_audio_path
    process_data.process_data_paths.processing_audio_path = pitch_audio_path

    # Get BPM — manual override takes precedence over auto-detection and .txt BPM
    if settings.bpm_override is not None:
        process_data.media_info.bpm = settings.bpm_override
        print(f"{ULTRASINGER_HEAD} Using manual BPM: {blue_highlighted(str(settings.bpm_override))}")
    elif not process_data.input_file_is_ultrastar_txt:
        # Auto-detect from wav file (use un-muted audio — muting can distort librosa.tempo)
        process_data.media_info.bpm = get_bpm_from_file(process_data.process_data_paths.whisper_audio_path)

    # Detect key (use muted audio: its silent frames are left out, the bleed of the
    # un-muted audio where nobody sings would count as much as the singing)
    detected_key, detected_mode = detect_key_from_audio(process_data.process_data_paths.processing_audio_path)
    if detected_key is None:
        # The muted audio is silent throughout: no key, and no notes quantized to one
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} no key found, the vocal is silent: no notes are quantized to a key")
    elif process_data.media_info.music_key is None:
        process_data.media_info.music_key = f"{detected_key} {detected_mode}"

    placement = place_lyrics(process_data, settings, _placement_steps(), detected_key, detected_mode)
    reference_first_used = placement.reference_first_used

    # An instrumental, or a transcription that found no words: nothing to write
    if not process_data.midi_segments:
        reason = ("the UltraStar txt has no notes" if process_data.ignore_audio
                  else "no sung words were found in the audio")
        finish_cache_folder(process_data, settings)
        raise NoNotesError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} no notes to write - {reason}")

    # Word starts from the sounds of the words: a word sung on a vowel held
    # from the word before starts where its sounds begin, not at the end of
    # the held note (see phoneme_word_starts). Before the note segmentation,
    # so the model's notes get the words at their new starts.
    phoneme_word_starts_result = None
    if (
        settings.phoneme_word_starts
        and reference_first_used
        and not process_data.ignore_audio
        and settings.use_separated_vocal
        and process_data.process_data_paths.vocals_audio_file_path
        and process_data.midi_segments
    ):
        from modules.Speech_Recognition.phoneme_word_starts import correct_word_starts

        corrected, phoneme_word_starts_result = correct_word_starts(
            process_data.midi_segments,
            process_data.process_data_paths.vocals_audio_file_path,
            process_data.media_info.language,
            device=settings.pytorch_device,
        )
        if corrected is not process_data.midi_segments:
            process_data.midi_segments = corrected
            process_data.transcribed_data = _transcribed_data_of(process_data.midi_segments)
    elif settings.phoneme_word_starts:
        if process_data.ignore_audio:
            phoneme_word_starts_result = "not run, the audio was not analysed"
        elif not reference_first_used:
            phoneme_word_starts_result = "not run, the words were not placed from reference lyrics"
        else:
            phoneme_word_starts_result = "not run, it needs the separated vocal"

    # Word starts where the transcription heard the words: with the notes of a
    # segmentation model (see heard_starts), as a part of the lyrics placement.
    # Only for words placed from reference lyrics: the words of a transcription
    # already are where it heard them.
    heard_word_starts_result = None
    if settings.heard_word_starts:
        heard_word_starts_result = ("not run, the model segmentation was not used"
                                    if settings.segmentation_model or settings.segmentation_model_repo
                                    else "not run, it needs a segmentation model")

    # Create audio chunks after transcribed_data is finalized
    if settings.create_audio_chunks:
        create_audio_chunks(process_data, settings)

    # Model-based note segmentation: a trained model predicts the notes on the
    # separated vocal; the word segments above only provide lyrics and timing.
    # Fails open: on any problem the word-based segments are kept.
    model_segmentation_used = False
    segmentation_frames = None  # what the model saw on the vocal stem (for the chart confidence)
    # Audio the note pitches come from. The steps below that compare the notes
    # with the singing (refinement, ptAKF refit, game score) use the same audio,
    # so they do not pull lead-vocal pitches back to a louder backing voice.
    note_pitch_audio = (
        process_data.process_data_paths.vocals_audio_file_path
        or process_data.process_data_paths.whisper_audio_path
    )
    if (
        (settings.segmentation_model or settings.segmentation_model_repo)
        and not process_data.ignore_audio
        and settings.use_separated_vocal
        and process_data.midi_segments
    ):
        from modules.Segmentation.segmenter import segment_with_model

        # A local model file wins; otherwise fetch (or reuse the cached copy of)
        # the model from the configured repository.
        model_path = settings.segmentation_model
        if not model_path:
            from modules.Segmentation.model_source import fetch_model
            model_path = fetch_model(settings.segmentation_model_repo, settings.segmentation_model_token)
        heard_words = None
        if settings.heard_word_starts and reference_first_used:
            heard_words = process_data.transcription_words
        model_result = segment_with_model(
            process_data.midi_segments,
            vocals_path=process_data.process_data_paths.vocals_audio_file_path,
            model_path=model_path,
            language=process_data.media_info.language,
            device=settings.pytorch_device,
            # (a duet's second singer is backing to the karaoke separation)
            lead_vocal_pitch=settings.lead_vocal_pitch and not settings.duet,
            cache_folder=process_data.process_data_paths.cache_folder_path,
            force_cpu=settings.force_cpu,
            split_words=settings.hyphenation,
            heard_words=heard_words,
            without_lyrics=settings.notes_without_lyrics,
        ) if model_path else None
        if model_result:
            process_data.midi_segments = model_result.segments
            note_pitch_audio = model_result.pitch_audio_path
            model_segmentation_used = True
            segmentation_frames = getattr(model_result, "frames", None)
            heard_starts = getattr(model_result, "heard_starts", None)
            if heard_starts is not None:
                heard_word_starts_result = f"{heard_starts} words start where they were heard"
            elif not settings.heard_word_starts:
                pass
            elif not reference_first_used:
                heard_word_starts_result = "not run, the words were not placed from reference lyrics"
            elif not heard_words:
                heard_word_starts_result = "not run, there are no transcribed words"
            else:
                heard_word_starts_result = "not run, the comparison with the transcription failed"

    # Pre-compute ptAKF pitch frames once, up front, for reuse across every
    # scoring/refinement pass below. Without this, the reverse-scoring
    # refinement (~34 score_song calls for the GAP sweep alone), the ptAKF
    # refit, and the final game-score report each re-run load_audio +
    # ptAKF pitch detection on the exact same vocal audio from scratch.
    # Same vocal-path fallback and use_separated_vocal gate as the passes
    # below — only meaningful against isolated vocals.
    # Fails open: on any error (including an older ultrastar-score without
    # this API) pitch_frames stays None and every call site below falls
    # back to its own per-call audio analysis.
    pitch_frames = None
    if (
        not process_data.ignore_audio
        and settings.use_separated_vocal
        and (
            settings.refine_from_vocal
            or settings.ptakf_refit
            or settings.calculate_score
        )
    ):
        try:
            from ultrastar_score import detect_pitch_frames

            pitch_frames = detect_pitch_frames(note_pitch_audio)
        except (ImportError, OSError, ValueError, RuntimeError,
                AttributeError, KeyError, TypeError) as e:
            print(
                f"{ULTRASINGER_HEAD} Warning: could not pre-compute ptAKF "
                f"pitch frames ({e}); falling back to per-call analysis."
            )
            pitch_frames = None

    # With lead-vocal pitches, the game's pitch detection finds nothing in the
    # separated lead stem where that dropped the singing (it loses frames,
    # and takes harmonies and choirs for backing). There the notes are
    # compared with the full vocal stem instead: by the refinement for notes
    # without a tone in the lead stem, by the game score for its frames
    # without one.
    vocals_path = (
        process_data.process_data_paths.vocals_audio_file_path
        or process_data.process_data_paths.whisper_audio_path
    )
    fallback_audio = vocals_path if note_pitch_audio != vocals_path else None
    fallback_frames = None
    if (
        fallback_audio
        and not process_data.ignore_audio
        and settings.use_separated_vocal
        and ((settings.refine_from_vocal and settings.refine_pitch) or game_score_wanted(settings, process_data))
    ):
        try:
            from ultrastar_score import detect_pitch_frames

            fallback_frames = detect_pitch_frames(fallback_audio)
        except (ImportError, OSError, ValueError, RuntimeError,
                AttributeError, KeyError, TypeError):
            fallback_frames = None

    # The passes over the notes, in their order (modules/post_processing.py)
    post_processing = post_process(PostProcessing(
        process_data=process_data,
        settings=settings,
        steps=_post_processing_steps(),
        reference_first_used=reference_first_used,
        model_segmentation_used=model_segmentation_used,
        note_pitch_audio=note_pitch_audio,
        pitch_frames=pitch_frames,
        fallback_audio=fallback_audio,
        fallback_frames=fallback_frames,
    ))
    pitch_context_result = post_processing.pitch_context_result

    # The singers of a duet, told apart: the notes of the second singer become part 2
    duet_result = None
    if settings.duet and not process_data.ignore_audio:
        from modules.duet import find_duet_parts

        duet_result = find_duet_parts(
            process_data.midi_segments,
            process_data.process_data_paths.vocals_audio_file_path
            or process_data.process_data_paths.whisper_audio_path,
            process_data.process_data_paths.cache_folder_path,
            token=settings.hf_token, device=settings.pytorch_device,
        )

    # Create plot
    if settings.create_plot:
        create_plots(process_data, process_data.output_folder_path)

    # The lyrics are settled: a special version gets the video's thumbnail as
    # its cover before the cover goes into the tags and the chart
    _cover_of_special_version(process_data, settings)

    # Create Ultrastar txt
    accurate_score, simple_score, ultrastar_file_output = CreateUltraStarTxt(process_data, settings)

    # Real game score (ptAKF via ultrastar-score) — the metric the games
    # actually use. The internal simple/accurate score (fallback only, see
    # CreateUltraStarTxt) measures against SwiftF0 data and can rank charts
    # differently.
    uscore_result = None
    if game_score_wanted(settings, process_data):
        from modules.uscore_report import (
            calculate_uscore_report,
            format_uscore_report,
            with_fallback_frames,
        )

        # With lead-vocal pitches: where the lead stem has no tone (it dropped
        # harmonies or a choir as backing), the singing of the full vocal stem
        # counts - else a chorus sung by several voices scores as all missed
        uscore_result = calculate_uscore_report(
            ultrastar_file_output, note_pitch_audio,
            pitch_frames=with_fallback_frames(pitch_frames, fallback_frames),
        )
        if uscore_result:
            print(
                f"{ULTRASINGER_HEAD} Game score (ptAKF): "
                f"{blue_highlighted(format_uscore_report(uscore_result))}"
            )
            if (settings.chart_style == "singable" and not settings.ptakf_refit
                    and not process_data.input_file_is_ultrastar_txt):
                # The scorer rewards charts that trace the vocal exactly, so a
                # singable chart lands near the level a professional chart
                # reaches (~77% Medium on isolated vocals) - not a defect.
                print(
                    f"{ULTRASINGER_HEAD} (Singable chart style - this is the "
                    "level professional charts reach here; 'score' style "
                    "reports higher but is harder to sing.)"
                )
            # The game score can only be computed after the TXT is written,
            # so the header suffix is appended here instead of inside
            # CreateUltraStarTxt (which only knows the internal fallback score).
            ultrastar_writer.add_game_score_to_ultrastar_txt(
                ultrastar_file_output, uscore_result["medium"]["total_pct"]
            )

    # Chart confidence — how close the finished chart is expected to be to a
    # hand-made one, and which of its lines are doubtful. Only told (log, a
    # JSON file next to the chart, the info file): the chart stays as it is.
    chart_confidence_result = _chart_confidence(
        process_data, settings, ultrastar_file_output, segmentation_frames, model_segmentation_used,
        post_processing.notes_refit, uscore_result)

    # The chart is final: its romanized twin
    romanize_vowels_result = None
    if settings.romanize:
        romanize_vowels_result = _write_romanized_chart(process_data, settings, ultrastar_file_output)
    elif settings.romanize_vowels:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} --romanize_vowels does nothing without --romanize")

    # Create Midi
    if settings.create_midi:
        create_midi_file(process_data.media_info.bpm, process_data.output_folder_path, process_data.midi_segments,
                         process_data.basename)

    # Sheet music
    create_sheet(process_data.midi_segments, process_data.output_folder_path,
                 process_data.process_data_paths.cache_folder_path, settings.musescore_path, process_data.basename,
                 process_data.media_info)

    # Write settings info file
    if settings.write_settings_info:
        _write_settings_info_file(
            process_data, settings, simple_score, accurate_score,
            uscore_result=uscore_result,
            detected_language=process_data.media_info.language,
            lyrics_lookup_result=placement.lyrics_lookup_result,
            llm_result=placement.llm_result,
            reference_first_used=reference_first_used,
            whisper_skipped=placement.whisper_skipped,
            has_synced_lyrics=process_data.synced_lyrics is not None,
            lang_source=placement.lang_source,
            initial_language=placement.initial_language,
            reference_recovered=placement.reference_recovered,
            remote_stt_used=placement.remote_stt_used,
            remote_stt_words_used=placement.remote_stt_words_used,
            remote_stt_answer=placement.remote_stt_answer,
            plain_lyrics_used=placement.plain_lyrics_used,
            plain_lyrics_placement=placement.plain_lyrics_placement,
            rejected_synced_language=process_data.synced_lyrics_other_language,
            synced_of_other_recording=process_data.synced_lyrics_other_recording,
            synced_lyrics_check=process_data.synced_lyrics_check,
            plain_from_synced=process_data.plain_lyrics_from_synced,
            model_segmentation_used=model_segmentation_used,
            pitch_context_result=pitch_context_result,
            chart_confidence_result=chart_confidence_result,
            phoneme_word_starts_result=phoneme_word_starts_result,
            heard_word_starts_result=heard_word_starts_result,
            duet_result=duet_result,
            romanize_vowels_result=romanize_vowels_result,
            lyrics_source=process_data.lyrics_source,
            lyrics_heard=process_data.lyrics_heard,
            lyrics_file=process_data.lyrics_file,
        )

    # Cleanup
    finish_cache_folder(process_data, settings)

    _print_failures(process_data)

    # Print Support
    print_support()
    return ultrastar_file_output, simple_score, accurate_score


def _print_failures(process_data: ProcessData) -> None:
    """The steps that failed and the conversion went on, as the last lines of the run (the GUI counts them);
    before them again that the audio is not as long as the Deezer track that names the song."""
    if process_data.other_length:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} {process_data.other_length}")
    failures = process_data.failures
    if not failures:
        return
    print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} {len(failures)} "
          f"step{'s' if len(failures) != 1 else ''} failed, the chart was made without "
          f"{'them' if len(failures) != 1 else 'it'}:")
    for line in failure_lines(failures):
        print(f"{ULTRASINGER_HEAD}   {line}")


def _post_processing_steps() -> PostProcessingSteps:
    """The helpers the post-processing calls, looked up now: a patched one applies."""
    return PostProcessingSteps(
        stem_pitch_track=_stem_pitch_track,
        note_pitches_from_context=_note_pitches_from_context,
        merge_syllable_segments=merge_syllable_segments,
        octave_consistency_wanted=octave_consistency_wanted,
        timing_pass_wanted=timing_pass_wanted,
        held_note_joining_wanted=held_note_joining_wanted,
    )


def _placement_steps() -> PlacementSteps:
    """The helpers the lyrics placement calls, looked up now: a patched one applies."""
    return PlacementSteps(
        lookup_lyrics=_lookup_lyrics,
        lyrics_wanted=_lyrics_wanted,
        lyrics_language_check=_lyrics_language_check,
        transcribe_audio=TranscribeAudio,
        correct_onsets=_correct_onsets,
        split_syllables=_split_syllables,
        pitch_audio=pitch_audio,
        fill_vocal_gaps=_fill_vocal_gaps,
        get_allowed_notes_for_key=get_allowed_notes_for_key,
        align_synced_lyrics=_align_synced_lyrics,
        transcribed_data_of=_transcribed_data_of,
        transcribe_remote=_transcribe_remote,
        align_plain_lyrics=_align_plain_lyrics,
        align_remote_text=_align_remote_text,
        notes_of_remote_text=_notes_of_remote_text,
        create_midi_segments_from_transcribed_data=create_midi_segments_from_transcribed_data,
        create_repitched_midi_segments_from_ultrastar_txt=create_repitched_midi_segments_from_ultrastar_txt,
    )


def _stem_pitch_track(process_data: ProcessData, settings: Settings, stem_path: str) -> PitchedData | None:
    """Pitch track of a stem as it was separated: of the vocal stem, or of the
    lead vocal the note pitches come from.

    Not the pitch data of the denoised vocal the notes were made from: its
    noise reduction smears quick changes (a whole tone sung for 100 ms
    measures as half a tone or less there). Pitched once per conversion and
    cached next to the other pitch data. None when the stem cannot be
    pitched: the passes that need the track then leave the notes as they are.
    """
    if stem_path in process_data.stem_pitch_tracks:
        return process_data.stem_pitch_tracks[stem_path]
    cache_folder = process_data.process_data_paths.cache_folder_path
    try:
        # Not "swiftf0_stem_...": tracks cached under that name were made of
        # stereo stems that reached the pitch detection far too loud (nor
        # "swiftf0_separated_...": those have confidences outside the vocal range)
        cache_path = os.path.join(
            cache_folder, f"{SWIFTF0_CACHE_NAME}_separated_{conversion_cache.content_key(stem_path)}.json")
        if not settings.skip_cache_pitch_detection and check_file_exists(cache_path):
            with open(cache_path, encoding=FILE_ENCODING) as file:
                pitched_data = PitchedData.from_json(file.read())
        else:
            pitched_data = get_pitch_with_file(stem_path)
            with open(cache_path, "w", encoding=FILE_ENCODING) as file:
                file.write(pitched_data.to_json())
    except (OSError, ValueError, RuntimeError) as e:
        print(f"{ULTRASINGER_HEAD} Warning: no pitch track of {stem_path} ({e}); "
              "the notes are not compared with it")
        process_data.record_failure("pitch track of a stem", e, "the notes are not compared with it")
        pitched_data = None
    process_data.stem_pitch_tracks[stem_path] = pitched_data
    return pitched_data


def _model_repository(settings: Settings) -> str | None:
    """The model repository (``owner/repo``): the one of
    ``--segmentation_model_repo``. The plugins only ever come from it, never
    from the repository of ``--pitch_context_model_repo`` (that one names a
    model file, which may lie in a repository of someone else). None when no
    repository is set."""
    from modules.repository import repository_of

    return repository_of(settings.segmentation_model_repo)


def _model_repository_pinned(settings: Settings) -> str | None:
    """``_model_repository`` with the ``@ref`` (commit, tag or branch) the
    reference names, when it names one."""
    from modules.repository import pinned_repository_of

    return pinned_repository_of(settings.segmentation_model_repo)


def _pitch_context_repo_spec(settings: Settings) -> str | None:
    """The repository reference of the pitch context model, None when a local
    model file is set (it wins) or no repository is."""
    from modules.Pitcher.pitch_context_source import repo_spec

    if settings.pitch_context_model:
        return None
    return repo_spec(settings.pitch_context_model_repo, settings.segmentation_model_repo)


def _pitch_context_model_name(settings: Settings) -> str | None:
    """What names the pitch context model in the messages: the name of the
    local file, else the file of the repository. None when neither is set."""
    from modules.Pitcher.pitch_context_source import describe

    if settings.pitch_context_model:
        return os.path.basename(settings.pitch_context_model)
    spec = _pitch_context_repo_spec(settings)
    return f"repository {describe(spec)}" if spec else None


def _repository_plugins_dir(settings: Settings):
    """The local copy of the plugins folder of the repository (see
    ``modules.repository_plugins``). None unless the user asked for the
    plugins of the repository (``--repository_plugins``) and set one."""
    if not settings.repository_plugins or not _model_repository(settings):
        return None
    from modules.repository_plugins import repository_plugins_folder

    return repository_plugins_folder(_model_repository_pinned(settings), settings.segmentation_model_token)


def _note_pitches_from_context(process_data: ProcessData, settings: Settings, note_pitch_audio: str,
                               model_segmentation_used: bool, notes_refit: bool = False) -> "PitchContextResult":
    """Run the pitch context step (``--pitch_context``) where it applies; the
    notes that move are changed in place.

    Only for the notes of the segmentation model: the step is trained and
    measured on their pitches, the upper middle of the pitch frames inside a
    note. Not for notes the ptAKF refit made (``notes_refit``; the score chart
    style switches the refit on unless ``--disable_ptakf_refit`` is given):
    their pitches are meant to be the ones the games' pitch detection hears.
    A refit that was asked for but kept the notes as they were (it fails
    open) is no reason to skip the step. The notes are compared with the
    pitch track of the stem their pitches come from.
    """
    from modules.Pitcher.pitch_context import PitchContextResult, correct_note_pitches

    reason = None
    if not model_segmentation_used:
        reason = "the notes are not from a segmentation model"
    elif notes_refit:
        reason = "the notes are refit to the games' pitch detection (ptAKF refit)"
    if reason:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} pitch context not applied: {reason}")
        return PitchContextResult(False, reason=reason)
    # A local model file wins; otherwise fetch (or reuse the cached copy of)
    # the model from the repository, if one is set.
    model_path = settings.pitch_context_model
    repo_spec = _pitch_context_repo_spec(settings)
    if repo_spec:
        from modules.Pitcher.pitch_context_source import fetch_pitch_context_model

        try:
            model_path = fetch_pitch_context_model(repo_spec, settings.segmentation_model_token)
        except Exception as e:  # noqa: BLE001 - the step is an improvement, never a requirement
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the pitch context model could not be "
                  f"fetched ({e!r})")
            process_data.record_failure("pitch context model", e, "no pitch context")
            model_path = None
        if not model_path:
            reason = f"no model could be had from the {_pitch_context_model_name(settings)}"
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} pitch context not applied: {reason} "
                  f"- the note pitches stay as they are")
            return PitchContextResult(False, reason=reason)
    # The stem is only pitched for a model file that is there (without one the step says so)
    track = None
    if model_path and os.path.isfile(model_path):
        try:
            track = _stem_pitch_track(process_data, settings, note_pitch_audio)
        except Exception as e:  # noqa: BLE001 - the step is an improvement, never a requirement
            reason = f"no pitch track of the vocal ({e!r})"
            process_data.record_failure("pitch context", e, "the note pitches stay as they are")
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} pitch context not applied: {reason} "
                  f"- the note pitches stay as they are")
            return PitchContextResult(False, reason=reason)
    return correct_note_pitches(
        process_data.midi_segments, track, model_path, settings.pitch_context)


def _chart_confidence_model_name(settings: Settings) -> str | None:
    """What names the chart confidence model in the messages: the name of the
    local file, else the file of the model repository. None when neither is set."""
    from modules.Confidence.model import DEFAULT_MODEL_FILE

    if settings.chart_confidence_model:
        return os.path.basename(settings.chart_confidence_model)
    repo = _model_repository_pinned(settings)
    return f"repository {repo}/{DEFAULT_MODEL_FILE}" if repo else None


# The reasons of ``modules.Confidence.chart_confidence.estimate`` that the
# settings or the song give, no failure of the step: a pitch track not of
# SwiftF0 (--pitcher), a chart with nothing to rate. Every other one is.
_CHART_CONFIDENCE_NOT_FAILED = (
    "the pitch track of the vocal has other frames",
    "the chart has no note",
)


def _chart_confidence(process_data: ProcessData, settings: Settings, ultrastar_file_output: str,
                      segmentation_frames, model_segmentation_used: bool, notes_refit: bool,
                      uscore_result: "dict[str, dict] | None") -> "ChartConfidence | str | None":
    """Rate the finished chart (see ``modules.Confidence``): the result, the
    reason why there is none, or None when the step is off or no model is set
    at all (nothing is told then). Never raises and never changes the chart.

    Only for the notes of the segmentation model as the conversion makes them
    by default: the estimator is trained on such charts and needs what the
    model saw. A local model file wins; otherwise the model is the file
    ``chart_confidence.npz`` of the model repository, if one is set.

    Recorded as a failure (``process_data.record_failure``) when something went
    wrong: what the model saw was lost where the chart would be rated, the
    download of the model or its check failed, the model file is missing or
    no model, the estimate failed, its file could not be written. Not when the
    settings or the song rule the rating out, nor for a repository that has no
    model or could not be reached.
    """
    if not settings.chart_confidence:
        return None
    repo = _model_repository_pinned(settings)
    if not settings.chart_confidence_model and not (settings.segmentation_model or repo):
        return None
    not_rated = "the chart is not rated"
    try:
        from modules.Confidence.chart_confidence import estimate, write_sidecar

        reason = None
        failed = False
        if process_data.ignore_audio or not model_segmentation_used:
            reason = "the notes are not from a segmentation model"
        elif segmentation_frames is None:
            reason = "what the segmentation model saw could not be kept"
            failed = not notes_refit and bool(settings.chart_confidence_model or repo)
        elif notes_refit:
            reason = "the notes are refit to the games' pitch detection (ptAKF refit)"
        elif not settings.chart_confidence_model and not repo:
            reason = "no model is set (--chart_confidence_model, or chart_confidence.npz in a model repository)"
        if reason:
            print(f"{ULTRASINGER_HEAD} Chart confidence: not estimated - {reason}")
            if failed:
                process_data.record_failure("chart confidence", reason, not_rated)
            return f"not estimated - {reason}"
        model_path = settings.chart_confidence_model
        if not model_path:
            from modules.Confidence.model import fetch_chart_confidence_model

            why: list[str] = []
            model_path = fetch_chart_confidence_model(repo, settings.segmentation_model_token, reasons=why)
            if not model_path:
                reason = f"no model could be had from the {_chart_confidence_model_name(settings)}"
                if why:
                    reason += f": {why[0]}"
                print(f"{ULTRASINGER_HEAD} Chart confidence: not estimated - {reason}")
                # (a reason is one of the repository: it has no such file, as most
                # have none, or it could not be reached; else the download or its
                # check failed)
                if not why:
                    process_data.record_failure("chart confidence model", reason, not_rated)
                return f"not estimated - {reason}"
        if uscore_result:
            pipeline_numbers.note(pipeline_numbers.GAME_SCORE,
                                  *(uscore_result[level]["total_pct"] for level in ("easy", "medium", "hard")))
        result = estimate(ultrastar_file_output, model_path, process_data.pitched_data, segmentation_frames,
                          pipeline_numbers.snapshot(), sidecar=False)
        if isinstance(result, str):
            reason = result.removeprefix("not estimated - ")
            if not reason.startswith(_CHART_CONFIDENCE_NOT_FAILED):
                process_data.record_failure("chart confidence", reason, not_rated)
            return result
        try:
            write_sidecar(ultrastar_file_output, result)
        except OSError as e:
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the chart confidence file could not be "
                  f"written ({e!r})")
            process_data.record_failure("chart confidence file", e, "the rating only in the log and the info file")
        return result
    except Exception as e:  # noqa: BLE001 - a rating of the chart must never cost the conversion
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the chart confidence could not be estimated "
              f"({e!r})")
        process_data.record_failure("chart confidence", e, not_rated)
        return f"not estimated - failed ({e!r})"


def _cover_of_special_version(process_data: ProcessData, settings: Settings) -> None:
    """The video's thumbnail as the cover when the used synced lyrics are of
    a version whose length does not fit the audio (see ``other_recording``):
    the audio is a special version of the song (a live one, an extended
    one), which the cover from the song database does not show. Also when
    their text was used without their times (taken for another recording's).

    Only with a video (its URL), and once per run: not when the thumbnail
    was taken or tried already, nor when a Deezer track gave the cover. The
    cover the song has (of the song database, or the picture in the file)
    stays when the thumbnail cannot be had. With the thumbnail's URL from the
    video's info, only the image is requested.
    """
    from modules.lrclib_client import other_recording
    media = process_data.media_info
    lyrics_used = process_data.synced_lyrics or (process_data.synced_lyrics_other_recording
                                                 and process_data.plain_lyrics)
    if (process_data.input_file_is_ultrastar_txt or media is None or not media.video_url or media.cover_from_video
            or media.video_thumbnail_tried or media.cover_stays or not lyrics_used or not process_data.basename):
        return
    audio_s = audio_length(process_data.process_data_paths.whisper_audio_path)
    if not other_recording(process_data.synced_lyrics_length, audio_s):
        return
    from modules.Audio.video_platform import download_thumbnail
    media.video_thumbnail_tried = True
    thumbnail_url = download_thumbnail(
        media.video_url, process_data.basename, process_data.output_folder_path, settings.cookiefile,
        settings.yt_po_token, without="the cover the song has stays",
        thumbnail_url=media.video_thumbnail_url,
    )
    if not thumbnail_url:
        return
    media.cover_url, media.cover_from_video = thumbnail_url, True
    print(
        f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} the synced lyrics are "
        f"{process_data.synced_lyrics_length:.0f} s long, the audio {audio_s:.0f} s: a special version, "
        f"the video's thumbnail is its cover"
    )


def _write_metadata_tags(process_data: ProcessData, settings: Settings) -> None:
    """Write metadata tags (ID3/Vorbis) to all output audio files."""
    from modules.Audio.metadata_writer import write_metadata_to_audio

    media = process_data.media_info
    if not media:
        return

    # Find cover image
    cover_path = None
    if process_data.basename:
        cover_candidate = os.path.join(
            process_data.output_folder_path,
            process_data.basename + " [CO].jpg",
        )
        if os.path.exists(cover_candidate):
            cover_path = cover_candidate
    # The cover of an UltraStar txt input keeps the name its chart refers to
    chart = getattr(process_data, "parsed_file", None)
    if cover_path is None and chart is not None and getattr(chart, "cover", None):
        # (only a file inside the song folder: the name comes from the chart, which
        # may point anywhere, e.g. with "..", and the file is embedded in the audio)
        song_folder = os.path.realpath(process_data.output_folder_path)
        chart_cover = os.path.realpath(os.path.join(song_folder, chart.cover))
        try:
            inside = os.path.commonpath([song_folder, chart_cover]) == song_folder
        except ValueError:  # another drive
            inside = False
        if inside and chart_cover != song_folder and os.path.isfile(chart_cover):
            cover_path = chart_cover

    # Collect all output audio files
    audio_ext = media.audio_extension or "ogg"
    output_files = []

    # Main audio: the file in the song folder (for an UltraStar txt input it keeps
    # the name its chart refers to, not the song folder's name)
    main_audio = os.path.join(
        process_data.output_folder_path,
        process_data.basename + "." + audio_ext,
    )
    copied_audio = process_data.process_data_paths.audio_output_file_path
    if copied_audio and os.path.isfile(copied_audio) and os.path.normcase(
            os.path.dirname(os.path.abspath(copied_audio))) == os.path.normcase(
            os.path.abspath(process_data.output_folder_path)):
        main_audio = copied_audio
    if os.path.exists(main_audio):
        output_files.append(main_audio)

    # Instrumental
    instrumental = os.path.join(
        process_data.output_folder_path,
        process_data.basename + " [Instrumental]." + audio_ext,
    )
    if os.path.exists(instrumental):
        output_files.append(instrumental)

    # Vocals
    vocals = os.path.join(
        process_data.output_folder_path,
        process_data.basename + " [Vocals]." + audio_ext,
    )
    if os.path.exists(vocals):
        output_files.append(vocals)

    tagged_count = 0
    for audio_path in output_files:
        success = write_metadata_to_audio(
            audio_path,
            title=media.title,
            artist=media.artist,
            year=media.year,
            genre=media.genre,
            cover_image_path=cover_path,
        )
        if success:
            tagged_count += 1

    if tagged_count > 0:
        print(
            f"{ULTRASINGER_HEAD} Wrote metadata tags to "
            f"{tagged_count} audio file{'s' if tagged_count != 1 else ''}"
        )


def timing_pass_wanted(enabled: bool, model_segmentation_used: bool) -> bool:
    """Whether to run a refinement pass that moves notes in time.

    That is the timing refinement (note starts snapped to audio onsets) and
    the GAP sweep (all notes shifted together to the offset with the best game
    score). Notes from the segmentation model already start more precisely
    than either pass would place them, so both are skipped for them.
    """
    return enabled and not model_segmentation_used


def game_score_wanted(run_settings: Settings, process_data: ProcessData) -> bool:
    """Whether to score the written chart as the games do (ultrastar-score).

    Only meaningful against isolated vocals: without separation the processing
    audio is the full mix, so the report is skipped then. A re-pitched chart
    (UltraStar txt input) is scored as well.
    """
    return bool(
        run_settings.calculate_score
        and (not process_data.ignore_audio or process_data.input_file_is_ultrastar_txt)
        and run_settings.use_separated_vocal
    )


def octave_consistency_wanted(setting: bool | None, model_segmentation_used: bool) -> bool:
    """Whether to run the octave consistency pass (``enforce_octave_consistency``).

    ``--octave_consistency`` (True) runs it for all notes and
    ``--disable_octave_consistency`` (False) for none. By default (None) it
    runs for the notes of the segmentation model only, whose phrase-aware
    octave outlier pass leaves the scattered wrong-octave notes to it.
    """
    return model_segmentation_used if setting is None else setting


def held_note_joining_wanted(setting: bool, ignore_audio: bool) -> bool:
    """Whether to join the "~" notes on the pitch of the note before
    (``join_held_repeats``). Not when an UltraStar txt is re-pitched
    (``ignore_audio``): its writer keeps every note line of the original and
    needs one pitch for each, so the notes must not be fewer."""
    return setting and not ignore_audio


def _limit_text(value: int, unit: str) -> str:
    """A download limit as the settings info file shows it, e.g. "1080p"; 0 is none."""
    return f"{value}{unit}" if value else "no limit"


def _write_romanized_chart(process_data, settings, chart_path: str) -> str | None:
    """Writes the romanized twin of the chart. With --romanize_vowels, returns what was
    done about the vowels of Arabic and Hebrew, for the info file."""
    language = process_data.media_info.language
    if not settings.romanize_vowels:
        write_romanized_chart(chart_path, language)
        return None
    vocals = process_data.process_data_paths.vocals_audio_file_path
    if process_data.ignore_audio or not settings.use_separated_vocal or not vocals:
        why = ("not run, a chart as input is not listened to" if process_data.ignore_audio
               else "not run, it needs the separated vocal")
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} --romanize_vowels: {why}")
        write_romanized_chart(chart_path, language)
        return why
    result = "no Arabic or Hebrew letters"
    device = settings.pytorch_device

    def vowels(lines: list[str], texts: list[str], romanized: list[str]) -> list[str]:
        nonlocal result
        try:
            from modules.romanization_vowels import add_vowels

            out, changed = add_vowels(lines, texts, romanized, vocals, language, device)
        except Exception as e:  # noqa: BLE001 - an optional refinement must never stop the conversion
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} vowels of the romanized chart skipped: {e!r}")
            process_data.record_failure("vowels of the romanized chart", e, "the consonants only")
            result = f"skipped after an error: {e!r}"
            return romanized
        if changed is not None:
            result = f"put into {changed} notes"
            print(f"{ULTRASINGER_HEAD} Romanized chart: heard vowels {result}")
        return out

    write_romanized_chart(chart_path, language, vowels)
    return result


def _write_settings_info_file(
        process_data: ProcessData,
        settings: Settings,
        simple_score: "Score | None",
        accurate_score: "Score | None",
        *,
        uscore_result: "dict[str, dict] | None" = None,
        detected_language: str | None = None,
        lyrics_lookup_result=None,
        llm_result: "LLMResult | None" = None,
        reference_first_used: bool = False,
        whisper_skipped: bool = False,
        has_synced_lyrics: bool = False,
        lang_source: str = "pending",
        initial_language: str | None = None,
        reference_recovered: bool = False,
        remote_stt_used: bool = False,
        remote_stt_words_used: bool = False,
        remote_stt_answer: str | None = None,
        plain_lyrics_used: bool = False,
        plain_lyrics_placement: "PlainLyricsPlacement | None" = None,
        rejected_synced_language: str | None = None,
        synced_of_other_recording: str | None = None,
        synced_lyrics_check: "SyncedLyricsCheck | str | None" = None,
        plain_from_synced: bool = False,
        model_segmentation_used: bool = False,
        pitch_context_result: "PitchContextResult | None" = None,
        chart_confidence_result: "ChartConfidence | str | None" = None,
        phoneme_word_starts_result: str | None = None,
        heard_word_starts_result: str | None = None,
        duet_result=None,
        romanize_vowels_result: str | None = None,
        lyrics_source: str | None = None,
        lyrics_heard: str | None = None,
        lyrics_file: str | None = None,
) -> None:
    """Write ultrasinger_parameter.info with all conversion settings and score results.

    ``lyrics_source`` names where the found lyrics come from (LRCLIB when not given),
    ``lyrics_heard`` how many of the transcribed words they had (see ``_lyrics_the_singing_has``),
    ``lyrics_file`` the user's lyrics file of the song, when there is one.
    """
    from datetime import datetime, timezone

    info_path = os.path.join(process_data.output_folder_path, "ultrasinger_parameter.info")
    try:
        with open(info_path, "w", encoding="utf-8") as f:
            f.write(f"UltraSinger v{settings.APP_VERSION} — Conversion Settings\n")
            f.write(f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}\n")
            f.write("=" * 60 + "\n\n")

            # Input / Output
            f.write("[Input / Output]\n")
            f.write(f"  Input:                    {settings.input_file_path}\n")
            f.write(f"  Output folder:            {process_data.output_folder_path}\n")
            if settings.streaming_url:
                f.write(f"  Streaming link:           {settings.streaming_url}\n")
            if process_data.other_length:
                f.write(f"  Length warning:           {process_data.other_length}\n")
            if settings.song_artist:
                f.write(f"  Artist as given:          {settings.song_artist}\n")
            if settings.song_title:
                f.write(f"  Title as given:           {settings.song_title}\n")
            if settings.title_note:
                f.write(f"  Title note:               {settings.title_note}\n")
            if settings.metadata_source != "auto":
                # (the default writes no line: the info files of earlier versions stay as they were)
                f.write(f"  Metadata source:          {settings.metadata_source}\n")
            f.write(f"  Format version:           {settings.format_version.value}\n")
            f.write(f"  Line break timing:        {settings.linebreak_timing}\n")
            f.write(f"  Line splitting:           {settings.split_lines}\n")
            f.write(f"  PO token used:            {bool(settings.yt_po_token)}\n")
            f.write(f"  Download rate limit:      {_limit_text(settings.download_rate_limit, ' KiB/s')}\n")
            f.write(f"  Max video resolution:     {_limit_text(settings.max_video_resolution, 'p')}\n")
            f.write(f"  Max video fps:            {_limit_text(settings.max_video_fps, ' fps')}\n")
            f.write("\n")

            # Transcription
            f.write("[Transcription]\n")
            f.write(f"  Transcriber:              {settings.transcriber}"
                    f"{f' -> {process_data.transcriber_used}' if process_data.transcriber_used else ''}\n")
            f.write(f"  Whisper model:            {settings.whisper_model.value if hasattr(settings.whisper_model, 'value') else settings.whisper_model}\n")
            f.write(f"  Whisper batch size:       {settings.whisper_batch_size}\n")
            f.write(f"  Whisper compute type:     {settings.whisper_compute_type or 'auto'}\n")
            f.write(f"  Whisper align model:      {settings.whisper_align_model or '(default)'}\n")
            f.write(f"  Separator backend:        {settings.separator_backend.value}\n")
            if settings.separator_backend == SeparatorBackend.AUDIO_SEPARATOR:
                model_name = settings.audio_separator_model.value if hasattr(settings.audio_separator_model, 'value') else settings.audio_separator_model
            else:
                model_name = settings.demucs_model.value if hasattr(settings.demucs_model, 'value') else settings.demucs_model
            f.write(f"  Separator model:          {model_name}\n")
            lang_display = settings.language or "auto-detect"
            if not settings.language and detected_language:
                lang_display = f"auto-detect → {detected_language}"
            f.write(f"  Language:                 {lang_display}\n")
            f.write(f"  Keep numbers:             {settings.keep_numbers}\n")
            f.write(f"  VAD onset:                {settings.vad_onset}\n")
            f.write(f"  VAD offset:               {settings.vad_offset}\n")
            f.write(f"  No-speech threshold:      {settings.no_speech_threshold}\n")
            f.write("\n")

            # Pipeline: what made the notes. The transcription is skipped while
            # synced lyrics found before it, or a remote speech-to-text provider
            # that replaces it (the OpenAI-compatible one), can make them
            # (whisper_skipped); it only runs when they fail. A re-pitch of
            # an UltraStar txt never transcribes.
            transcription_ran = not whisper_skipped and not process_data.ignore_audio
            f.write("[Pipeline]\n")
            # "  LRCLIB synced lyrics:     " (or the lyrics' source), the values in one column
            synced_label = f"  {(lyrics_source or 'LRCLIB') + ' synced lyrics:':<25} "
            plain_label = f"  {(lyrics_source or 'LRCLIB') + ' plain lyrics:':<25} "
            if has_synced_lyrics:
                synced_line = f"{synced_label}found (but alignment failed)\n"
            elif rejected_synced_language:
                synced_line = (f"{synced_label}found but rejected (in {rejected_synced_language}, "
                               "another language than the singing)\n")
            elif synced_of_other_recording:
                synced_line = (f"{synced_label}found, of another recording ({synced_of_other_recording}): "
                               "their times were not used\n")
            else:
                synced_line = f"{synced_label}not found\n"
            if process_data.ignore_audio:
                f.write("  Pipeline:                 Re-pitch (notes and lyrics of the UltraStar txt)\n")
                f.write("  Transcription:            skipped\n")
            elif settings.disable_reference_lyrics:
                f.write("  Pipeline:                 Standard transcription (reference lyrics disabled)\n")
                f.write(f"{synced_label}found (not aligned: reference lyrics disabled)\n"
                        if has_synced_lyrics else synced_line)
                f.write("  Transcription:            full\n")
                f.write("  Alignment:                WhisperX wav2vec2\n")
            elif reference_first_used and reference_recovered and not (remote_stt_used or plain_lyrics_used):
                f.write("  Pipeline:                 Reference-Lyrics-First (recovered after language correction)\n")
                f.write(f"{synced_label}found\n")
                if synced_lyrics_check is not None:
                    f.write(f"  Synced lyrics checked:    {synced_lyrics_check}\n")
                f.write("  Transcription:            full (for language correction)\n")
                f.write("  Alignment:                wav2vec2 CTC forced alignment\n")
            elif reference_first_used and remote_stt_used:
                f.write("  Pipeline:                 Remote STT (text) + local alignment\n")
                f.write(synced_line)
                if whisper_skipped:
                    f.write("  Transcription:            skipped\n")
                elif not gives_word_times(settings.remote_stt_provider):
                    f.write("  Transcription:            full (its words placed the lines of the remote text)\n")
                else:
                    f.write("  Transcription:            full (for language correction)\n")
                f.write("  Alignment:                wav2vec2 CTC forced alignment\n")
            elif reference_first_used and plain_lyrics_used:
                f.write("  Pipeline:                 Reference-Lyrics-First (plain)\n")
                f.write(synced_line)
                f.write(f"{plain_label}the text of the synced lyrics\n" if plain_from_synced
                        else f"{plain_label}found\n")
                if plain_lyrics_placement is not None:
                    f.write(f"  Plain lyrics placed:      {plain_lyrics_placement}\n")
                if not whisper_skipped:
                    f.write("  Transcription:            full (its text replaced by the plain lyrics)\n")
                elif (plain_lyrics_placement is not None and plain_lyrics_placement.with_words
                      and plain_lyrics_placement.words_from == "transcription"):
                    # it ran to check the synced lyrics, which then failed to align
                    f.write("  Transcription:            for the check of the synced lyrics only\n")
                else:
                    f.write("  Transcription:            skipped\n")
                f.write("  Alignment:                wav2vec2 CTC forced alignment\n")
            elif reference_first_used and has_synced_lyrics:
                f.write("  Pipeline:                 Reference-Lyrics-First (synced)\n")
                f.write(f"{synced_label}found\n")
                if synced_lyrics_check is not None:
                    f.write(f"  Synced lyrics checked:    {synced_lyrics_check}\n")
                    if whisper_skipped and not isinstance(synced_lyrics_check, str):
                        f.write("  Transcription:            for the check only (its words check the line times)\n")
            elif has_synced_lyrics:
                f.write("  Pipeline:                 Transcription (reference-first failed, fell back)\n")
                f.write(synced_line)
                f.write("  Transcription:            full\n")
            else:
                f.write("  Pipeline:                 Standard transcription\n")
                f.write(synced_line)
                f.write("  Transcription:            full\n")
                f.write("  Alignment:                WhisperX wav2vec2\n")
            if lyrics_heard:
                f.write(f"  Lyrics heard:             {lyrics_heard}\n")
            # Language detection method
            _LANG_SOURCE_LABELS = {
                "manual": f"manual (--language {settings.language})",
                "video_platform": f"video platform metadata -> {detected_language}",
                "whisper_fast": f"Whisper tiny (fast) -> {detected_language}",
                "transcription": f"full transcription -> {detected_language}",
                "pending": "unknown",
            }
            lang_method = _LANG_SOURCE_LABELS.get(lang_source, lang_source)
            f.write(f"  Language detection:        {lang_method}\n")
            f.write(f"  Language used:             {detected_language or '(none)'}\n")

            # Language hint: did the transcriber receive an explicit language?
            # Only --language is passed to it; it detects the language itself otherwise.
            whisper_had_hint = settings.language is not None
            if transcription_ran:
                if whisper_had_hint:
                    hint_lang = settings.language or detected_language or "?"
                    f.write(f"  Transcriber language hint: yes (--language {hint_lang})\n")
                else:
                    f.write("  Transcriber language hint: no (auto-detect)\n")

            # Language correction (if initial fast-detect was wrong)
            if initial_language and initial_language != detected_language:
                f.write(f"  Language correction:       {initial_language} -> {detected_language}\n")
                if reference_recovered:
                    f.write("  Reference recovery:        yes (retried with corrected language)\n")
                else:
                    f.write("  Reference recovery:        no (stayed on Whisper pipeline)\n")
            f.write("\n")

            # Post-processing
            f.write("[Post-Processing]\n")
            f.write(f"  Hyphenation:              {settings.hyphenation}\n")
            f.write(f"  Vocal separation:         {settings.use_separated_vocal}\n")
            f.write(f"  Quantize to key:          {settings.quantize_to_key}\n")
            f.write(f"  Vocal center correction:  {settings.vocal_center_correction}\n")
            f.write(f"  Onset correction:         {settings.onset_correction}\n")
            phoneme_note = f" ({phoneme_word_starts_result})" if phoneme_word_starts_result else ""
            f.write(f"  Phoneme word starts:      {settings.phoneme_word_starts}{phoneme_note}\n")
            heard_note = f" ({heard_word_starts_result})" if heard_word_starts_result else ""
            f.write(f"  Heard word starts:        {settings.heard_word_starts}{heard_note}\n")
            f.write(f"  Syllable split:           {settings.syllable_split}\n")
            f.write(f"  Vocal gap fill:           {settings.vocal_gap_fill}\n")
            f.write(f"  Pitch-change split:       {settings.pitch_change_split}\n")
            f.write(f"  Join same-pitch holds:    {settings.join_held_repeats}\n")
            f.write(f"  Reference lyrics:         {not settings.disable_reference_lyrics}\n")
            f.write(f"  Pitcher backend:          {settings.pitcher}\n")
            f.write(f"  Pitch-based notes:        {settings.pitch_notes}\n")
            f.write(f"  Octave spike snap:        {settings.octave_snap}\n")
            consistency = octave_consistency_wanted(settings.octave_consistency, model_segmentation_used)
            consistency_note = (" (default for the segmentation-model notes)"
                                if model_segmentation_used and settings.octave_consistency is None else "")
            f.write(f"  Octave consistency:       {consistency}{consistency_note}\n")
            if settings.segmentation_model or settings.segmentation_model_repo:
                status = "applied" if model_segmentation_used else "not applied (word-based notes kept)"
                source = (os.path.basename(settings.segmentation_model) if settings.segmentation_model
                          else f"repository {settings.segmentation_model_repo}")
                f.write(f"  Segmentation model:       {source} ({status})\n")
                lead_vocal_used = settings.lead_vocal_pitch and not settings.duet
                f.write(f"  Lead-vocal pitch:         {lead_vocal_used}{' (off: --duet)' if settings.lead_vocal_pitch and settings.duet else ''}\n")
                f.write(f"  Notes without lyrics:     {settings.notes_without_lyrics}\n")
            else:
                f.write(f"  Segmentation model:       (none, word-based notes)\n")
            if settings.romanize and settings.romanize_vowels:
                f.write(f"  Romanized vowels:         {romanize_vowels_result or 'not run'}\n")
            if settings.duet:
                if duet_result is None:
                    f.write("  Duet:                     not run\n")
                elif duet_result.parts == 2:
                    shares = ", ".join(f"part {p} {s:.0%}" for p, s in duet_result.shares.items())
                    f.write(f"  Duet:                     {duet_result.method}: {shares}\n")
                else:
                    f.write(f"  Duet:                     one part ({duet_result.note})\n")
            if settings.pitch_context == PITCH_CONTEXT_OFF:
                f.write("  Pitch context:            off\n")
            else:
                pitch_context_model = _pitch_context_model_name(settings) or "no model file"
                f.write(f"  Pitch context:            {settings.pitch_context} ({pitch_context_model}): "
                        f"{pitch_context_result or 'not applied'}\n")
            if not settings.chart_confidence:
                f.write("  Chart confidence:         off\n")
            elif chart_confidence_result is None:
                f.write("  Chart confidence:         not estimated (no model)\n")
            else:
                told = (chart_confidence_result if isinstance(chart_confidence_result, str)
                        else chart_confidence_result.summary())
                model_name = _chart_confidence_model_name(settings)
                f.write(f"  Chart confidence:         {told}{f' ({model_name})' if model_name else ''}\n")
            rap_info = (" (notes without a pitch as rap notes)"
                        if settings.freestyle_detection and settings.unpitched_as_rap else "")
            f.write(f"  Freestyle detection:      {settings.freestyle_detection}{rap_info}\n")
            f.write(f"  Noise reduction:          {settings.denoise_noise_reduction} dB\n")
            f.write(f"  Noise floor:              {settings.denoise_noise_floor} dB\n")
            f.write(f"  Noise floor tracking:     {settings.denoise_track_noise}\n")
            f.write("\n")

            # Overrides
            f.write("[Overrides]\n")
            f.write(f"  BPM override:             {settings.bpm_override or '(none)'}\n")
            f.write(f"  Octave shift:             {settings.octave_shift if settings.octave_shift is not None else '(none)'}\n")
            f.write("\n")

            # Output options
            f.write("[Output Options]\n")
            f.write(f"  Create MIDI:              {settings.create_midi}\n")
            f.write(f"  Create plots:             {settings.create_plot}\n")
            f.write(f"  Create audio chunks:      {settings.create_audio_chunks}\n")
            f.write(f"  Create karaoke:           {settings.create_karaoke}\n")
            f.write(f"  Write metadata tags:      {settings.write_metadata_tags}\n")
            f.write(f"  Keep audio in video:      {settings.keep_audio_in_video}\n")
            f.write(f"  Keep cache:               {settings.keep_cache}\n")
            f.write(f"  Cache folder:             {settings.cache_folder or 'default'}\n")
            f.write("\n")

            # Device
            f.write("[Device]\n")
            f.write(f"  PyTorch device:           {settings.pytorch_device}\n")
            f.write(f"  Force CPU:                {settings.force_cpu}\n")
            f.write(f"  Force Whisper CPU:        {settings.force_whisper_cpu}\n")
            import torch
            f.write(f"  cuDNN deterministic:      {torch.backends.cudnn.deterministic}\n")
            f.write(f"  cuDNN benchmark:          {torch.backends.cudnn.benchmark}\n")
            f.write(f"  Deterministic algorithms: {torch.are_deterministic_algorithms_enabled()}\n")
            f.write(f"  CUBLAS_WORKSPACE_CONFIG:  {os.environ.get('CUBLAS_WORKSPACE_CONFIG', '(not set)')}\n")
            from modules.DeviceDetection.device_detection import nondeterministic_warnings
            if nondeterministic_warnings:
                f.write(f"  Non-deterministic ops:    {len(nondeterministic_warnings)} detected (would crash in strict mode)\n")
                for w in nondeterministic_warnings:
                    f.write(f"    - {w}\n")
            else:
                f.write("  Non-deterministic ops:    none detected\n")
            f.write("\n")

            # Refinement
            f.write("[Refinement]\n")
            f.write(f"  Enabled:                  {settings.refine_from_vocal}\n")
            if settings.refine_from_vocal:
                pitch_note = (" (well-tracked segmentation-model notes keep their pitch)"
                              if model_segmentation_used and settings.refine_pitch else "")
                f.write(f"  Pitch refinement:         {settings.refine_pitch}{pitch_note}\n")
                model_note = " (skipped for segmentation-model notes)" if model_segmentation_used else ""
                timing_note = model_note if settings.refine_timing else ""
                gap_note = model_note if settings.refine_gap else ""
                f.write(f"  Timing refinement:        {settings.refine_timing}{timing_note}\n")
                f.write(f"  GAP refinement:           {settings.refine_gap}{gap_note}\n")
                f.write(f"  Hit ratio threshold:      {settings.refine_hit_ratio}\n")
                f.write(f"  Timing threshold:         {settings.refine_timing_threshold} ms\n")
            f.write(f"  Chart style:              {settings.chart_style}\n")
            f.write(f"  ptAKF refit:              {settings.ptakf_refit}\n")
            if settings.ptakf_refit:
                f.write(f"  Refit min note length:    {settings.ptakf_refit_min_note_ms} ms\n")
                f.write(f"  Refit fill:               {settings.ptakf_refit_fill}\n")
                if settings.ptakf_refit_fill:
                    f.write(f"  Refit fill min run:       {settings.ptakf_refit_fill_min_ms} ms\n")
            f.write(f"  Golden notes:             {settings.golden_notes}\n")
            f.write(f"  Vocal runs as notes:      {settings.vocal_runs_as_notes}\n")
            if settings.vocal_runs_as_notes:
                f.write(f"  Vocal runs threshold:     {settings.vocal_runs_threshold} semitones\n")
            f.write("\n")

            # Lyrics Lookup
            f.write("[Lyrics Lookup]\n")
            f.write(f"  Enabled:                  {settings.lyrics_lookup}\n")
            f.write(f"  Lyrics file:              {lyrics_file or 'none'}\n")
            f.write(f"  Lyrics sources folder:    {settings.lyrics_sources_dir or 'default'}\n")
            if settings.repository_plugins:
                f.write(f"  Repository plugins:       {_model_repository_pinned(settings) or 'no repository set'}\n")
                if _model_repository(settings):
                    from modules.repository_plugins import plugins_commit

                    f.write(f"  Plugins commit:           "
                            f"{plugins_commit(_model_repository_pinned(settings)) or 'not looked up'}\n")
            else:
                f.write("  Repository plugins:       off\n")
            if lyrics_lookup_result is not None:
                f.write(f"  Words corrected:          {lyrics_lookup_result.words_corrected}\n")
                f.write(f"  Words kept:               {lyrics_lookup_result.words_kept}\n")
                f.write(f"  Words total:              {lyrics_lookup_result.words_total}\n")
                f.write(f"  Reference words:          {lyrics_lookup_result.reference_words}\n")
            f.write("\n")

            # LLM
            f.write("[LLM Lyric Correction]\n")
            f.write(f"  Enabled:                  {settings.llm_correct_lyrics}\n")
            if settings.llm_correct_lyrics:
                f.write(f"  API base URL:             {settings.llm_api_base_url}\n")
                f.write(f"  Model:                    {settings.llm_model}\n")
                retry_str = f"yes ({settings.llm_retry_max}x, {settings.llm_retry_wait}s wait)" if settings.llm_retry_on_rate_limit else "no"
                f.write(f"  Retry on rate limit:      {retry_str}\n")
                if llm_result is not None:
                    retry_info = f", {llm_result.retries} retries" if llm_result.retries > 0 else ""
                    if llm_result.errors == 0:
                        f.write(f"  Status:                   OK ({llm_result.chunks_ok}/{llm_result.chunks_total} chunks, {llm_result.corrections} corrections{retry_info})\n")
                    elif llm_result.chunks_ok > 0:
                        f.write(f"  Status:                   PARTIAL ({llm_result.chunks_ok}/{llm_result.chunks_total} chunks OK, {llm_result.errors} errors, {llm_result.corrections} corrections{retry_info})\n")
                    else:
                        f.write(f"  Status:                   FAILED (all {llm_result.chunks_total} chunks failed{retry_info})\n")
                    if llm_result.last_error:
                        f.write(f"  Last error:               {llm_result.last_error}\n")
                elif not transcription_ran:
                    # It corrects the words of the local transcription
                    f.write("  Status:                   not run (no local transcription to correct)\n")
            f.write("\n")

            # Remote STT
            f.write("[Remote Speech-to-Text]\n")
            f.write(f"  Enabled:                  {settings.remote_stt}\n")
            if settings.remote_stt:
                remote_url, remote_model = _remote_stt_endpoint(settings)
                f.write(f"  Provider:                 {settings.remote_stt_provider}"
                        + ("" if gives_word_times(settings.remote_stt_provider)
                           else " (text only; its lines placed by the words of the local transcription)") + "\n")
                f.write(f"  API base URL:             {remote_url}\n")
                f.write(f"  Model:                    {remote_model}\n")
                f.write(f"  Timeout:                  {settings.remote_stt_timeout}s\n")
                remote_retry_str = (
                    f"yes ({settings.remote_stt_retry_max}x, {settings.remote_stt_retry_wait}s wait)"
                    if settings.remote_stt_retry_on_rate_limit else "no"
                )
                f.write(f"  Retry on rate limit:      {remote_retry_str}\n")
                if remote_stt_used:
                    remote_use = "yes (its text made the notes)"
                elif remote_stt_words_used:
                    remote_use = "yes (its words placed the lines of the plain lyrics)"
                elif remote_stt_answer == "answered":
                    remote_use = "asked, its answer not used"
                elif remote_stt_answer == "failed":
                    remote_use = "asked, no usable answer (see the console)"
                else:
                    remote_use = "no"
                f.write(f"  Used this run:            {remote_use}\n")
            f.write("\n")

            # Score results
            if uscore_result:
                f.write("=" * 60 + "\n")
                f.write("[Score Results]\n")
                f.write("  Game score (ptAKF vs vocals):\n")
                for name in ("easy", "medium", "hard"):
                    diff_result = uscore_result.get(name)
                    if diff_result is None:
                        continue
                    f.write(f"  {name.capitalize()}:\n")
                    f.write(f"    Total:                  {diff_result['total_pct']:.1f}%\n")
                    f.write(f"    Notes points:           {diff_result['notes_points']}\n")
                    f.write(f"    Line bonus:             {diff_result['line_bonus']}\n")
                    f.write(f"    Golden points:          {diff_result['golden_points']}\n")
                    f.write(f"    Beats hit/total:        {diff_result['beats_hit']}/{diff_result['beats_total']}\n")
            elif simple_score is not None or accurate_score is not None:
                # Fallback: no ultrastar-score package available, only the
                # internal simple/accurate estimate (measured against
                # SwiftF0 data, not the actual game scoring algorithm).
                f.write("=" * 60 + "\n")
                f.write("[Score Results]\n")
                if simple_score is not None:
                    pct = round(simple_score.score / 100, 2)
                    f.write("  Simple (octave-ignoring):\n")
                    f.write(f"    Total:                  {simple_score.score} ({pct}%)\n")
                    f.write(f"    Notes:                  {simple_score.notes}\n")
                    f.write(f"    Golden notes:           {simple_score.golden}\n")
                    f.write(f"    Line bonus:             {simple_score.line_bonus}\n")
                    f.write(f"    Max possible:           {simple_score.max_score}\n")
                if accurate_score is not None:
                    pct = round(accurate_score.score / 100, 2)
                    f.write("  Accurate (octave-matched):\n")
                    f.write(f"    Total:                  {accurate_score.score} ({pct}%)\n")
                    f.write(f"    Notes:                  {accurate_score.notes}\n")
                    f.write(f"    Golden notes:           {accurate_score.golden}\n")
                    f.write(f"    Line bonus:             {accurate_score.line_bonus}\n")
                    f.write(f"    Max possible:           {accurate_score.max_score}\n")

            if process_data.failures:
                f.write("=" * 60 + "\n")
                f.write("[Failures]\n")
                f.write("  Steps that failed while the conversion went on (step: error -> used instead):\n")
                for line in failure_lines(process_data.failures):
                    f.write(f"  {line}\n")

        print(f"{ULTRASINGER_HEAD} Settings info written to {blue_highlighted(info_path)}")
    except OSError as e:
        print(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} Could not write settings info: {e}")


def split_syllables_into_segments(
        transcribed_data: list[TranscribedData],
        real_bpm: float) -> list[TranscribedData]:
    """Split every syllable into sub-segments

    This splits long syllables (including hyphenated ones) into smaller segments
    to allow detect for pitch changes within a syllable (e.g., singing a scale).
    """
    syllable_segment_size = get_sixteenth_note_second(real_bpm)
    thirtytwo_note = get_thirtytwo_note_second(real_bpm)

    segment_size_decimal_points = len(str(syllable_segment_size).split(".")[1])
    new_data = []

    for i, data in enumerate(transcribed_data):
        duration = data.end - data.start

        # If duration is less than or equal to a 16th note, don't split
        if duration <= syllable_segment_size:
            new_data.append(data)
            continue

        has_space = str(data.word).endswith(" ")
        first_segment = copy.deepcopy(data)
        filler_words_start = data.start + syllable_segment_size
        remainder = data.end - filler_words_start
        first_segment.end = filler_words_start
        if has_space:
            first_segment.word = first_segment.word[:-1]

        first_segment.is_word_end = False
        new_data.append(first_segment)

        full_segments, partial_segment = divmod(remainder, syllable_segment_size)

        if full_segments >= 1:
            first_segment.is_hyphen = True
            for i in range(int(full_segments)):
                segment = TranscribedData()
                segment.word = "~"
                segment.start = filler_words_start + round(
                    i * syllable_segment_size, segment_size_decimal_points
                )
                segment.end = segment.start + syllable_segment_size
                segment.is_hyphen = True
                segment.is_word_end = False
                new_data.append(segment)

        # Only add a partial_segment if it's at least as long as a 32nd note
        # Otherwise add it to the last note
        if partial_segment >= thirtytwo_note:
            first_segment.is_hyphen = True
            segment = TranscribedData()
            segment.word = "~"
            segment.start = filler_words_start + round(
                full_segments * syllable_segment_size, segment_size_decimal_points
            )
            segment.end = segment.start + partial_segment
            segment.is_hyphen = True
            segment.is_word_end = False
            new_data.append(segment)
        elif full_segments >= 1 or len(new_data) > 0:
            # Add remaining time to the last note
            new_data[-1].end += partial_segment

        if has_space:
            new_data[-1].word += " "
            new_data[-1].is_word_end = True
    return new_data


def merge_syllable_segments(midi_segments: list[MidiSegment],
                            transcribed_data: list[TranscribedData],
                            real_bpm: float,
                            preserve_syllables: bool = False) -> tuple[list[MidiSegment], list[TranscribedData]]:
    """Merge sub-segments of a syllable where the pitch is the same

    This function handles three cases:
    1. Merge consecutive ~ segments with the SAME pitch (same note held)
    2. Detect and merge SLIDES: short ~ segments with ±1-2 semitone jumps between syllables
    3. Merge ANY consecutive segments (including regular syllables) with the SAME pitch into one word

    When *preserve_syllables* is ``True``, case 3 is skipped so that
    hyphenated syllables stay as separate notes even when they share
    the same pitch.  After the main merge loop, any surviving ``~``
    markers are absorbed into adjacent real syllables.

    Raises ``ValueError`` when the lists differ in length: they are paired
    by index, so the words would shift against the notes and the last notes
    would be lost.
    """
    if len(midi_segments) != len(transcribed_data):
        raise ValueError(
            f"{len(midi_segments)} notes but {len(transcribed_data)} transcribed "
            "syllables - they must pair up one to one"
        )

    sixteenth_note = get_sixteenth_note_second(real_bpm)
    # Slides are typically very short (1-2 16th notes)
    max_slide_duration = sixteenth_note * 2

    new_data = []
    new_midi_notes = []

    previous_data = None

    for i, data in enumerate(transcribed_data):
        # Check if previous element exists
        is_same_note = i > 0 and midi_segments[i].note == midi_segments[i - 1].note
        has_breath_pause = False

        if previous_data is not None:
            has_breath_pause = (data.start - previous_data.end) > sixteenth_note

        # Check if current word is a ~ segment (continuation marker)
        current_word_stripped = str(data.word).strip()
        is_tilde_segment = current_word_stripped == "~"

        # Slide detection: Detect short ~ segments with small pitch jumps
        is_potential_slide = False
        if i > 0 and is_tilde_segment:
            duration = data.end - data.start

            # Calculate pitch jump in semitones
            try:
                prev_midi = librosa.note_to_midi(midi_segments[i - 1].note)
                curr_midi = librosa.note_to_midi(midi_segments[i].note)
                semitone_diff = abs(curr_midi - prev_midi)

                # Slide: Short duration AND small pitch jump (1-2 semitones)
                is_potential_slide = (duration <= max_slide_duration and
                                     semitone_diff <= 2 and
                                     semitone_diff > 0)
            except:
                # Ignore slide detection on error
                pass

        # Check if current segment should be merged with previous due to same pitch
        should_merge_same_pitch = False
        # A merge sets the end of the note before: only a segment that ends
        # after that note starts may be merged, or the note would run backwards
        can_extend_previous = bool(new_midi_notes) and data.end > new_midi_notes[-1].start
        if (i > 0 and
            previous_data is not None and
            not is_tilde_segment and  # Not a ~ segment
            is_same_note and
            not has_breath_pause and
            not previous_data.is_word_end and  # Don't merge across word boundaries
            not preserve_syllables and  # Skip when preserving syllables
            can_extend_previous):
            should_merge_same_pitch = True

        should_merge_tilde = (is_tilde_segment and
                             previous_data is not None and
                             (is_same_note or is_potential_slide) and
                             not has_breath_pause and
                             can_extend_previous)

        if should_merge_tilde:
            # The later of the two ends: a merge never shortens the note before
            merged_end = max(new_data[-1].end, data.end)
            new_data[-1].end = merged_end
            new_midi_notes[-1].end = merged_end

            # For slides: Keep the original note (not the transition note)
            if is_potential_slide and not is_same_note:
                new_midi_notes[-1].note = midi_segments[i - 1].note

            # Propagate LRCLIB metadata from merged segment
            if data.line_break_after:
                new_data[-1].line_break_after = True
                new_midi_notes[-1].line_break_after = True
            if data.is_freestyle:
                new_data[-1].is_freestyle = True
                new_midi_notes[-1].note_type = "F"

            # Take over space and word_end flag from current segment
            # "~ " means end of word - add space to previous segment
            if str(data.word).endswith(" "):
                if not new_data[-1].word.endswith(" "):
                    new_data[-1].word += " "
                if not new_midi_notes[-1].word.endswith(" "):
                    new_midi_notes[-1].word += " "
                new_data[-1].is_word_end = True

        elif should_merge_same_pitch:
            # Merge regular syllable with previous syllable (same pitch)
            merged_end = max(new_data[-1].end, data.end)
            new_data[-1].end = merged_end
            new_midi_notes[-1].end = merged_end

            # Propagate LRCLIB metadata from merged segment
            if data.line_break_after:
                new_data[-1].line_break_after = True
                new_midi_notes[-1].line_break_after = True
            if data.is_freestyle:
                new_data[-1].is_freestyle = True
                new_midi_notes[-1].note_type = "F"

            # Check if current word has space at end before stripping
            has_space = str(data.word).endswith(" ")

            # Concatenate the words (remove trailing space from previous, add current word)
            prev_word = new_data[-1].word.rstrip()
            curr_word = data.word.rstrip()

            # Remove ~ from BOTH previous and current word if present
            if prev_word == "~":
                prev_word = ""
            if curr_word.startswith("~"):
                curr_word = curr_word[1:]

            # Concatenate
            new_data[-1].word = prev_word + curr_word
            new_midi_notes[-1].word = prev_word + curr_word

            # Preserve space at end if current segment had it
            if has_space:
                new_data[-1].word += " "
                new_midi_notes[-1].word += " "

            if data.is_word_end:
                new_data[-1].is_word_end = True
                new_data[-1].is_hyphen = False
            else:
                # Keep hyphen status if either segment was hyphenated
                new_data[-1].is_hyphen = new_data[-1].is_hyphen or data.is_hyphen

        else:
            # Add as new segment
            new_data.append(data)
            new_midi_notes.append(midi_segments[i])

        previous_data = data

    # When preserving syllables, absorb any surviving ~ markers into
    # adjacent real segments so no tilde text appears in the output.
    if preserve_syllables:
        new_midi_notes, new_data = _absorb_tilde_segments(new_midi_notes, new_data)

    return new_midi_notes, new_data


def _absorb_tilde_segments(
    midi_segments: list[MidiSegment],
    transcribed_data: list[TranscribedData],
) -> tuple[list[MidiSegment], list[TranscribedData]]:
    """Absorb surviving ``~`` segments into the nearest real syllable.

    After the main merge loop with ``preserve_syllables=True``, some
    ``~`` markers may survive when they have a large pitch jump from
    the previous segment.  This function merges each ``~`` into the
    previous segment.

    The previous segment keeps the later of the two ends.  A ``~`` that
    ends before the previous segment starts is dropped, its line break,
    freestyle mark and word end still carried over.
    """
    if not transcribed_data:
        return midi_segments, transcribed_data

    result_data: list[TranscribedData] = []
    result_midi: list[MidiSegment] = []

    for i, data in enumerate(transcribed_data):
        is_tilde = str(data.word).strip() == "~"
        if not is_tilde:
            result_data.append(data)
            result_midi.append(midi_segments[i])
            continue

        # Try to absorb into previous segment
        if result_data:
            if data.end > result_midi[-1].start:
                merged_end = max(result_data[-1].end, data.end)
                result_data[-1].end = merged_end
                result_midi[-1].end = merged_end
            # Propagate LRCLIB metadata from absorbed segment
            if data.line_break_after:
                result_data[-1].line_break_after = True
                result_midi[-1].line_break_after = True
            if data.is_freestyle:
                result_data[-1].is_freestyle = True
                result_midi[-1].note_type = "F"
            # Carry over word_end and trailing space
            if str(data.word).endswith(" "):
                if not result_data[-1].word.endswith(" "):
                    result_data[-1].word += " "
                if not result_midi[-1].word.endswith(" "):
                    result_midi[-1].word += " "
                result_data[-1].is_word_end = True
        else:
            # No previous segment — keep as-is (shouldn't normally happen)
            result_data.append(data)
            result_midi.append(midi_segments[i])

    return result_midi, result_data


def create_audio_chunks(process_data, settings: Settings):
    if not process_data.ignore_audio:
        create_audio_chunks_from_transcribed_data(
            process_data.process_data_paths,
            process_data.transcribed_data)
    else:
        create_audio_chunks_from_ultrastar_data(
            process_data.process_data_paths,
            process_data.parsed_file
        )


def is_url(path: str) -> bool:
    """Whether the input (-i) is a link to a video, not a local file."""
    return path.lower().startswith(("http://", "https://"))


def _check_lyrics_options(settings: Settings):
    """The lyrics (LyricsInfo) of the file of ``--lyrics_file``, None without
    the option. The file has to hold lyrics: no other lyrics are looked up in
    its place, so a file that cannot be used ends the conversion. The lyrics
    are read here once and kept: the file is not needed again. A folder of
    ``--lyrics_sources_dir`` that is not there is told (it may be a typing
    error), and the conversion goes on without it."""
    from modules.lyrics_sources import read_lyrics_file

    lyrics = None
    if settings.lyrics_file:
        try:
            lyrics = read_lyrics_file(settings.lyrics_file)
        except (OSError, ValueError) as error:
            raise InputError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} the lyrics file "
                  f"{blue_highlighted(settings.lyrics_file)} cannot be used ({error})")
    if settings.lyrics_sources_dir and not os.path.isdir(settings.lyrics_sources_dir):
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the folder of lyrics sources "
              f"{blue_highlighted(settings.lyrics_sources_dir)} does not exist: no lyrics source is asked")
    return lyrics


def _own_lyrics(process_data: ProcessData, settings: Settings, lyrics_of_option=None) -> tuple:
    """The user's lyrics file of the song and its lyrics (LyricsInfo): the one
    given with ``--lyrics_file`` (``lyrics_of_option``, see
    ``_check_lyrics_options``), else the one that lies next to a local input
    file under its name. ``(None, None)`` when there is none, and for the
    re-pitch of an UltraStar txt, which keeps the lyrics of its chart."""
    from modules.lyrics_sources import sidecar_lyrics

    if process_data.ignore_audio:
        return None, None
    if settings.lyrics_file and lyrics_of_option is not None:
        return settings.lyrics_file, lyrics_of_option
    if settings.input_file_path and not is_url(settings.input_file_path) and os.path.isfile(settings.input_file_path):
        return sidecar_lyrics(settings.input_file_path) or (None, None)
    return None, None


def _lyrics_language_check(lyrics_info, text: str, language, language_is_confident: bool):
    """``check_lyrics_language`` for found lyrics. Lyrics the user gave for the
    song are used whatever language the audio was taken for (see
    ``LyricsInfo.trusted``); the language they look like is still told."""
    use_lyrics, lyrics_language = check_lyrics_language(text, language, language_is_confident)
    return use_lyrics or getattr(lyrics_info, "trusted", False) is True, lyrics_language


def _lyrics_wanted(process_data: ProcessData, settings: Settings) -> bool:
    """Whether the song gets lyrics from outside: from the user's file, or
    looked up by its artist and title."""
    return bool(getattr(process_data, "own_lyrics", None) is not None
                or (settings.lyrics_lookup and process_data.media_info.artist and process_data.media_info.title))


def _lookup_lyrics(process_data: ProcessData, settings: Settings):
    """The lyrics of the song (LyricsInfo or None): of the user's file, else
    of the lyrics databases and the user's lyrics sources (the local ones
    and, with ``--repository_plugins``, those of the repository)."""
    from modules.lyrics_sources import default_sources_dir, find_song_lyrics

    # The plugins are only brought up to date for a lookup that asks them: not for the
    # user's own lyrics, nor for a song without artist or title (it is not looked up)
    plugins = {}
    if (settings.lyrics_lookup and getattr(process_data, "own_lyrics", None) is None
            and (process_data.media_info.artist or "").strip() and (process_data.media_info.title or "").strip()):
        try:
            plugins_dir = _repository_plugins_dir(settings)
        except Exception as e:  # noqa: BLE001 - the lyrics are looked up without the plugins then
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the plugins of the repository are not "
                  f"used ({e!r})")
            process_data.record_failure("repository plugins", e, "the lyrics lookup without the plugins")
            plugins_dir = None
        if plugins_dir is not None:
            plugins["repository_plugins_dir"] = plugins_dir
    return find_song_lyrics(
        process_data.media_info.artist, process_data.media_info.title,
        duration=audio_length(process_data.process_data_paths.whisper_audio_path),
        own_lyrics=getattr(process_data, "own_lyrics", None),
        own_lyrics_file=getattr(process_data, "lyrics_file", None),
        sources_dir=settings.lyrics_sources_dir or default_sources_dir(),
        lookup=settings.lyrics_lookup,
        **plugins,
    )


def InitProcessData(settings: Settings):
    if not is_url(settings.input_file_path) and not os.path.isfile(settings.input_file_path):
        raise InputError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} the input file "
              f"{blue_highlighted(settings.input_file_path)} does not exist")
    _check_streaming_url(settings)  # (the interactive mode asks for the input after the options were checked)
    # The Deezer track that names the song of the input, and that song
    track, track_song = None, None
    if settings.streaming_url:
        track = track_of_link(settings.streaming_url, own_audio=True)
        # (as without the track: --metadata_source tags is no lookup of a local file, but of a link and --video_url)
        track_song = song_of_track(track, _given_name(settings), look_up=(
            settings.metadata_source != "tags" or bool(settings.video_url) or is_url(settings.input_file_path)))
    input_is_ultrastar_txt = settings.input_file_path.lower().endswith(".txt")
    if input_is_ultrastar_txt:
        # Parse Ultrastar txt
        (
            basename,
            output_folder_path,
            audio_file_path,
            ultrastar_class,
            audio_extension,
        ) = parse_ultrastar_txt(settings.input_file_path, settings.output_folder_path,
                                title_note=settings.title_note)
        process_data = from_ultrastar_txt(ultrastar_class)
        process_data.basename = basename
        process_data.output_folder_path = output_folder_path
        process_data.input_file_is_ultrastar_txt = True
        process_data.process_data_paths.audio_output_file_path = audio_file_path
        process_data.media_info.audio_extension = audio_extension
        # todo: ignore transcribe
        process_data.ignore_audio = True

    elif settings.ignore_audio:
        # Re-pitching keeps the notes of an UltraStar txt: other inputs have none
        raise InputError(
            f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} --ignore_audio needs an UltraStar .txt as "
            f"input (-i): it keeps the lyrics and timing of that file and only recomputes the pitch"
        )

    elif is_url(settings.input_file_path):
        # Video URL input, or the link of a Deezer track (its audio is the matching video's)
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Full Automatic Mode')}")
        process_data = ProcessData(ignore_audio=settings.ignore_audio)
        download = (download_from_streaming_link if is_streaming_link(settings.input_file_path)
                    else download_from_video_platform)
        if track_song is not None:
            download = partial(download_from_video_platform, song_info=track_song)
        (
            process_data.basename,
            process_data.output_folder_path,
            process_data.process_data_paths.audio_output_file_path,
            process_data.media_info
        ) = download(
            settings.input_file_path, settings.output_folder_path, settings.cookiefile,
            keep_audio_in_video=settings.keep_audio_in_video,
            po_token=settings.yt_po_token,
            limits=DownloadLimits(settings.download_rate_limit, settings.max_video_resolution,
                                  settings.max_video_fps),
            title_note=settings.title_note,
            given=_given_name(settings),
        )
    else:
        # Audio/Video File
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Full Automatic Mode')}")
        process_data = ProcessData(ignore_audio=settings.ignore_audio)

        # If a video URL was provided (e.g. from browser interceptor),
        # fetch metadata BEFORE deriving the local song identity so that
        # the song is looked up, and the output folder and all its files are
        # named, by the video's artist/title instead of the temporary
        # intercepted filename. (The song of a Deezer track has its name: only the
        # language and the thumbnail are the video's then.)
        yt_artist, yt_title, yt_video_title, yt_language, yt_duration = None, None, None, None, None
        video_description, video_thumbnail_url, video_id = "", None, ""
        if settings.video_url:
            try:
                from modules.Audio.video_platform import get_video_info, video_title_from_info
                # The title and the length of the video, from one extraction
                info = get_video_info(settings.video_url, settings.cookiefile, settings.yt_po_token)
                yt_artist, yt_title, yt_video_title, yt_language = video_title_from_info(
                    info, given=_given_name(settings))
                yt_duration = info.get("duration") or None
                video_description = info.get("description") or ""
                video_thumbnail_url = info.get("thumbnail") or None
                from modules.song_name_memory import video_key
                video_id = video_key(info)
                if track_song is None:
                    print(
                        f"{ULTRASINGER_HEAD} Video platform metadata: "
                        f"{yt_artist} - {yt_title}"
                    )
            except Exception as e:
                print(
                    f"{ULTRASINGER_HEAD} Warning: video platform metadata lookup "
                    f"failed: {e}"
                )
                process_data.record_failure("video platform metadata", e, "the title and artist of the input"
                                            if track_song is None else "the song's name from Deezer alone")

        (
            process_data.basename,
            process_data.output_folder_path,
            process_data.process_data_paths.audio_output_file_path,
            process_data.media_info,
        ) = infos_from_audio_video_input_file(settings, yt_artist, yt_title, yt_video_title, yt_duration,
                                              video_description, video_thumbnail_url, video_id=video_id,
                                              track_song=track_song)

        if yt_language and not process_data.media_info.language:
            process_data.media_info.language = yt_language
        if settings.video_url:
            process_data.media_info.video_url = settings.video_url

    if track is not None:
        process_data.other_length = other_length(
            track, get_duration(process_data.process_data_paths.audio_output_file_path))
        if process_data.other_length:
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} {process_data.other_length}")
    return process_data


def _align_synced_lyrics(process_data, settings: Settings, language: str, allowed_notes) -> list:
    """The notes of the synced lyrics aligned in ``language`` (none when they
    could not be aligned).

    Synced lyrics of a recording much longer or shorter than the audio may be
    of another recording (see ``other_recording``): when their lines then
    mostly miss their LRC times, these times are not used. The synced lyrics
    are dropped, and their text becomes the plain lyrics (unless LRCLIB had
    plain lyrics): the words of the transcription place its lines and sing
    the passages it does not have.

    Synced lyrics of LRCLIB that the singing does not have are replaced by
    the lyrics of the second lyrics database when these fit it clearly
    better (see ``_lyrics_the_singing_has``); without synced lyrics there,
    none are aligned here, and its plain ones are aligned as such.
    """
    from modules.lrclib_client import lrc_text, other_recording
    from modules.Speech_Recognition.reference_lyrics_aligner import (
        LyricsOfOtherRecording,
        create_midi_segments_from_checked_synced_lyrics,
        create_midi_segments_from_reference_lyrics,
    )
    audio_s = audio_length(process_data.process_data_paths.whisper_audio_path)
    of_other_recording = other_recording(process_data.synced_lyrics_length, audio_s)
    # Synced lyrics of this recording are checked by the words of the
    # transcription (lyrics of another recording go their own way: below)
    heard_words = None if of_other_recording else _words_to_check_synced_lyrics(process_data, settings)
    if heard_words:
        _lyrics_the_singing_has(process_data, heard_words, synced=True)
        if not process_data.synced_lyrics:
            return []
        if other_recording(process_data.synced_lyrics_length, audio_s):
            # The lyrics that replaced them are of another recording
            heard_words, of_other_recording = None, True
    if heard_words:
        segments, check = create_midi_segments_from_checked_synced_lyrics(
            synced_lyrics=process_data.synced_lyrics,
            audio_path=process_data.process_data_paths.whisper_audio_path,
            language=language,
            pitched_data=process_data.pitched_data,
            transcription_words=heard_words,
            device=settings.pytorch_device,
            allowed_notes=allowed_notes,
            melisma_split=settings.pitch_change_split,
            align_model_name=settings.whisper_align_model,
        )
        process_data.synced_lyrics_check = check
        return segments
    try:
        return create_midi_segments_from_reference_lyrics(
            synced_lyrics=process_data.synced_lyrics,
            audio_path=process_data.process_data_paths.whisper_audio_path,
            language=language,
            pitched_data=process_data.pitched_data,
            device=settings.pytorch_device,
            allowed_notes=allowed_notes,
            melisma_split=settings.pitch_change_split,
            align_model_name=settings.whisper_align_model,
            other_recording=of_other_recording,
        )
    except LyricsOfOtherRecording as e:
        lengths = f"{process_data.synced_lyrics_length:.0f} s long, the audio {audio_s:.0f} s"
        process_data.synced_lyrics_other_recording = f"{lengths}, {e}"
        print(
            f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} the found synced lyrics are of another recording "
            f"({lengths}, {e}): their times are not used, transcribed words place their lines"
        )
        if not process_data.plain_lyrics:
            process_data.plain_lyrics = lrc_text(process_data.synced_lyrics)
            process_data.plain_lyrics_from_synced = True
        process_data.synced_lyrics = None
        return []


def _words_to_check_synced_lyrics(process_data, settings: Settings) -> list:
    """The transcribed words that check the times of synced lyrics: those of
    the transcription when it ran, else of one made now (from the cache when
    there is one; the transcription itself stays skipped). None when the
    check is off, with a remote speech-to-text provider that replaces the
    transcription (the OpenAI-compatible one) when it did not run (it is not
    run for the check then), or when the transcription fails: the lyrics keep
    their times."""
    if not settings.check_synced_lyrics:
        process_data.synced_lyrics_check = "no (--disable_synced_lyrics_check)"
        return None
    if process_data.transcription_words:
        return process_data.transcription_words
    if settings.remote_stt and gives_word_times(settings.remote_stt_provider):
        process_data.synced_lyrics_check = "no (not with --remote_stt)"
        return None
    print(f"{ULTRASINGER_HEAD} Transcribing the song to check the times of the synced lyrics")
    try:
        result = transcribe_audio(process_data, settings)
    except Exception as e:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the transcription failed ({e}): "
              f"the synced lyrics keep their times")
        process_data.record_failure("transcription to check the synced lyrics", e, "the synced lyrics keep their times")
        process_data.synced_lyrics_check = "no (the transcription failed)"
        release_gpu_memory()
        return None
    process_data.check_transcription = result
    process_data.transcription_words = [(w.word, w.start, w.end) for w in sung_words(result.transcribed_data)]
    return process_data.transcription_words


def _lyrics_the_singing_has(process_data, heard_words: list, synced: bool) -> None:
    """Replace lyrics of LRCLIB that the singing does not have (another song,
    a few lines of it only) by the lyrics of the second lyrics database, when
    these clearly have more of the transcribed words (``heard_words``: text,
    start s, end s, in order).

    Of a transcription of at least ``MIN_HEARD_WORDS`` words, fewer than
    ``POOR_HEARD_SHARE`` in the found lyrics (``heard_share``; the synced
    ones when ``synced``, else the plain ones) let the second database be
    asked; its lyrics replace them with at least ``HEARD_SHARE_GAIN`` more.
    A transcription that misheard the song has few words of any lyrics: the
    found ones are kept then. The lyrics are compared once, not in languages
    written without spaces (their words are not split).

    Synced lyrics replace synced ones. In place of plain lyrics (also of the
    text of synced lyrics of another recording), the text of the others is
    taken, and the transcription's words place its lines.
    """
    from modules.lrclib_client import SECOND_DB_NAME, find_on_second_db, lrc_text, report_found_lyrics
    from modules.Speech_Recognition.lyrics_alignment import (
        HEARD_SHARE_GAIN,
        LANGUAGES_WITHOUT_SPACES,
        MIN_HEARD_WORDS,
        POOR_HEARD_SHARE,
        heard_share,
    )
    if (process_data.lyrics_heard is not None or (process_data.lyrics_source or "LRCLIB") != "LRCLIB"
            or process_data.media_info.language in LANGUAGES_WITHOUT_SPACES):
        return
    text = lrc_text(process_data.synced_lyrics) if synced else process_data.plain_lyrics
    share, heard = heard_share((text or "").split(), heard_words)
    if heard < MIN_HEARD_WORDS:
        return
    process_data.lyrics_heard = f"LRCLIB {share:.0%} of the {heard} transcribed words"
    if share >= POOR_HEARD_SHARE:
        return
    print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} the lyrics of LRCLIB have only {share:.0%} of the "
          f"{heard} transcribed words: searching {SECOND_DB_NAME} for lyrics")
    audio_s = audio_length(process_data.process_data_paths.whisper_audio_path)
    try:
        other = find_on_second_db(process_data.media_info.artist, process_data.media_info.title, audio_s)
    except Exception as e:
        print(f"{ULTRASINGER_HEAD} The search on {SECOND_DB_NAME} failed ({e}): keeping the lyrics of LRCLIB")
        process_data.record_failure(f"search on {SECOND_DB_NAME}", e, "the lyrics of LRCLIB")
        return
    # Synced lyrics replace synced ones; else the plain ones, or the text of the synced ones
    other_text = None
    if other is not None:
        other_text = (lrc_text(other.synced_lyrics) if synced and other.synced_lyrics
                      else other.plain_lyrics or lrc_text(other.synced_lyrics or ""))
    if not (other_text or "").strip():
        process_data.lyrics_heard += f"; none found on {SECOND_DB_NAME}"
        print(f"{ULTRASINGER_HEAD} {SECOND_DB_NAME} has no lyrics of the song: keeping the ones of LRCLIB")
        return
    other_share, _ = heard_share(other_text.split(), heard_words)
    process_data.lyrics_heard += f"; {SECOND_DB_NAME} {other_share:.0%}"
    if other_share < share + HEARD_SHARE_GAIN:
        process_data.lyrics_heard += ": kept the ones of LRCLIB"
        print(f"{ULTRASINGER_HEAD} The lyrics on {SECOND_DB_NAME} have {other_share:.0%} of the transcribed words: "
              f"keeping the ones of LRCLIB")
        return
    process_data.lyrics_heard += ": taken"
    print(f"{ULTRASINGER_HEAD} The lyrics on {SECOND_DB_NAME} have {other_share:.0%} of the transcribed words: "
          f"taking them")
    report_found_lyrics(other, audio_s)
    process_data.lyrics_source = other.source
    process_data.lyrics_instead = other
    process_data.synced_lyrics_other_recording = None
    process_data.synced_lyrics_length = other.duration
    if synced and other.synced_lyrics:
        process_data.synced_lyrics = other.synced_lyrics
        process_data.plain_lyrics = other.plain_lyrics
        process_data.plain_lyrics_from_synced = False
    else:
        # Their text placed by the words of the transcription
        process_data.synced_lyrics = None
        process_data.plain_lyrics = other_text
        process_data.plain_lyrics_from_synced = not other.plain_lyrics


def _align_plain_lyrics(process_data, settings: Settings, language: str, allowed_notes, remote_transcription):
    """The notes of the plain lyrics aligned in ``language``, how their lines
    were placed, and whether the words of remote speech-to-text placed them:
    the words of the transcription, else those of the remote answer, give
    the lines their times. Plain lyrics of LRCLIB that the singing does not
    have are replaced by the lyrics of the second lyrics database when these
    fit it clearly better (see ``_lyrics_the_singing_has``)."""
    from modules.Speech_Recognition.reference_lyrics_aligner import create_midi_segments_from_plain_lyrics
    heard_words, remote_words = process_data.transcription_words, False
    if not heard_words and remote_transcription is not None:
        heard_words, remote_words = remote_transcription.words, True
    if heard_words:
        _lyrics_the_singing_has(process_data, heard_words, synced=False)
    segments, placement = create_midi_segments_from_plain_lyrics(
        plain_lyrics=process_data.plain_lyrics,
        audio_path=process_data.process_data_paths.whisper_audio_path,
        language=language,
        pitched_data=process_data.pitched_data,
        device=settings.pytorch_device,
        allowed_notes=allowed_notes,
        melisma_split=settings.pitch_change_split,
        align_model_name=settings.whisper_align_model,
        transcription_words=heard_words,
        words_from="remote transcription" if remote_words else "transcription",
        word_times=not remote_words,
    )
    return segments, placement, remote_words


def _align_remote_text(process_data, settings: Settings, language: str, allowed_notes, remote_transcription) -> list:
    """The notes of the text of remote speech-to-text aligned in ``language``:
    each segment it heard is a line, its words give the lines their times; an
    answer without words gets those of the local transcription, when it ran."""
    from modules.Speech_Recognition.reference_lyrics_aligner import create_midi_segments_from_plain_lyrics
    heard_words, words_from = remote_transcription.words, "remote transcription"
    if not heard_words and process_data.transcription_words:
        heard_words, words_from = process_data.transcription_words, "transcription"
    segments, _ = create_midi_segments_from_plain_lyrics(
        plain_lyrics=remote_transcription.lines(),
        audio_path=process_data.process_data_paths.whisper_audio_path,
        language=language,
        pitched_data=process_data.pitched_data,
        device=settings.pytorch_device,
        allowed_notes=allowed_notes,
        melisma_split=settings.pitch_change_split,
        align_model_name=settings.whisper_align_model,
        transcription_words=heard_words,
        words_from=words_from,
        passages_from_words=False,
    )
    return segments


def _correct_onsets(process_data) -> None:
    """Snaps the starts of the transcribed words to the onsets of the vocals; a failure is printed, the words stay."""
    try:
        from modules.Audio.onset_correction import detect_vocal_onsets, snap_to_onsets
        onset_times = detect_vocal_onsets(
            process_data.process_data_paths.whisper_audio_path
        )
        process_data.transcribed_data = snap_to_onsets(
            process_data.transcribed_data, onset_times
        )
    except Exception as e:
        print(f"{ULTRASINGER_HEAD} Onset correction skipped: {e}")
        process_data.record_failure("onset correction", e, "the words keep their times")


def _split_syllables(process_data) -> None:
    """Splits the transcribed words into one segment per syllable."""
    process_data.transcribed_data = split_syllables_into_segments(
        process_data.transcribed_data, process_data.media_info.bpm
    )


def _fill_vocal_gaps(process_data) -> None:
    """Fills sung stretches the transcription missed, from the pitch; a failure is printed, the words stay."""
    try:
        from modules.Audio.vocal_gap_fill import fill_vocal_gaps
        process_data.transcribed_data = fill_vocal_gaps(
            process_data.transcribed_data, process_data.pitched_data
        )
    except Exception as e:
        print(f"{ULTRASINGER_HEAD} Vocal gap fill skipped: {e}")
        process_data.record_failure("vocal gap fill", e, "the words stay as they are")


def _transcribed_data_of(midi_segments) -> list:
    """The words of aligned notes, one per note, as the transcription's data."""
    return [
        TranscribedData(
            word=seg.word,
            start=seg.start,
            end=seg.end,
            confidence=1.0,
            is_word_end=not seg.word.strip().startswith("~"),
        )
        for seg in midi_segments
    ]


def _remote_stt_endpoint(settings: Settings) -> tuple[str, str]:
    """The API base URL and the model remote speech-to-text asks (those of the
    chosen provider)."""
    if settings.remote_stt_provider == PROVIDER_GEMINI:
        return GEMINI_API_BASE_URL, settings.remote_stt_gemini_model
    return settings.remote_stt_api_base_url, settings.remote_stt_model


def _notes_of_remote_text(process_data, settings: Settings, lang_source: str, allowed_notes) -> tuple[list, str, str]:
    """Remote speech-to-text of a provider without word times, asked after the
    local transcription ran: the notes of its text (none when it failed or
    could not be aligned), placed by the transcription's words; whether it
    "answered" or "failed"; and where the song's language came from."""
    remote_transcription, lang_source = _transcribe_remote(process_data, settings, lang_source)
    if remote_transcription is None:
        print(f"{ULTRASINGER_HEAD} Remote STT unavailable — keeping the local transcription")
        return [], "failed", lang_source
    try:
        segments = _align_remote_text(process_data, settings, process_data.media_info.language or "en", allowed_notes,
                                      remote_transcription)
    except Exception as e:
        print(f"{ULTRASINGER_HEAD} Remote STT alignment failed: {e} — keeping the local transcription")
        process_data.record_failure("remote speech-to-text alignment", e, "the local transcription")
        return [], "answered", lang_source
    if segments:
        print(f"{ULTRASINGER_HEAD} {cyan_highlighted('Remote STT text aligned locally, its lines placed by the words of the local transcription')}")
    else:
        print(f"{ULTRASINGER_HEAD} Remote STT alignment produced no segments — keeping the local transcription")
    return segments, "answered", lang_source


def _transcribe_remote(process_data, settings: Settings, lang_source: str) -> tuple["RemoteTranscription | None", str]:
    """The song as remote speech-to-text heard it (None when that failed), and
    where the song's language came from: it is detected first when only the
    video platform metadata, or nothing, set it."""
    try:
        # Each provider has its own key: one is never sent to the other's host
        if settings.remote_stt_provider == PROVIDER_GEMINI:
            remote_api_key = settings.remote_stt_gemini_api_key or os.environ.get(
                "ULTRASINGER_REMOTE_STT_GEMINI_API_KEY", ""
            )
        else:
            remote_api_key = settings.remote_stt_api_key or os.environ.get(
                "ULTRASINGER_REMOTE_STT_API_KEY", ""
            )

        # Local CTC alignment needs a language code; remote STT
        # responses aren't guaranteed to include a reliable one,
        # so fast-detect locally first (mirrors the early-LRCLIB
        # synced-lyrics path; video platform metadata is not
        # trusted for it either)
        if process_data.media_info.language is None or lang_source == "video_platform":
            from modules.Speech_Recognition.Whisper import detect_language_from_audio
            process_data.media_info.language = detect_language_from_audio(
                process_data.process_data_paths.whisper_audio_path,
                device=settings.pytorch_device,
                compute_type=settings.whisper_compute_type,
            )
            lang_source = "whisper_fast"

        from modules.Speech_Recognition.remote_stt import transcribe_remote
        api_base_url, model = _remote_stt_endpoint(settings)
        return transcribe_remote(
            audio_path=process_data.process_data_paths.whisper_audio_path,
            api_base_url=api_base_url,
            api_key=remote_api_key,
            model=model,
            language=process_data.media_info.language,
            timeout=settings.remote_stt_timeout,
            retry_on_rate_limit=settings.remote_stt_retry_on_rate_limit,
            retry_wait=settings.remote_stt_retry_wait,
            retry_max=settings.remote_stt_retry_max,
            provider=settings.remote_stt_provider,
        ), lang_source
    except Exception as e:
        print(f"{ULTRASINGER_HEAD} Remote STT failed: {e}")
        process_data.record_failure("remote speech-to-text", e, "the local transcription")
        return None, lang_source


def TranscribeAudio(process_data, settings: Settings):
    # Use un-muted audio for Whisper — muted audio causes WhisperX's wav2vec2
    # forced alignment to lose sync at zero→audio transitions
    # (the transcription made to check synced lyrics, when there is one: it is not made twice)
    transcription_result = process_data.check_transcription or transcribe_audio(process_data, settings)

    # The full transcription settles the language (Whisper large-v2's detection,
    # or the language Qwen3-ASR transcribed in): it replaces Whisper tiny
    # fast-detect and video platform metadata unless the user explicitly set
    # --language.
    if transcription_result.detected_language:
        if settings.language is not None:
            # User specified --language: keep it (Whisper warns when its detection disagrees)
            pass
        else:
            process_data.media_info.language = transcription_result.detected_language

    # Words with nothing to sing, like the music note Whisper writes for an
    # instrumental part, are no notes; a transcription that an earlier version
    # cached may still hold them
    process_data.transcribed_data = sung_words(transcription_result.transcribed_data)
    # The words where the transcriber placed them, before the corrections below
    # change transcribed_data (the lyrics correction rewrites its words in
    # place): their times anchor the lines of plain lyrics
    process_data.transcription_words = [(w.word, w.start, w.end) for w in process_data.transcribed_data]

    # Lyrics lookup correction (before LLM — uses verified reference lyrics)
    lyrics_lookup_result = None
    if _lyrics_wanted(process_data, settings):
        try:
            from modules.Speech_Recognition.lyrics_corrector import correct_transcription_from_lyrics
            # (not the found lyrics that the singing did not have: the ones that replaced them).
            # What the lookup before the transcription found is not searched again; when it
            # found nothing (or failed), the lyrics databases are asked once more.
            lyrics_info = (process_data.lyrics_instead or process_data.lyrics_found
                           or _lookup_lyrics(process_data, settings))
            synced_lyrics = lyrics_info.synced_lyrics if lyrics_info is not None else None
            plain_lyrics = lyrics_info.plain_lyrics if lyrics_info is not None else None
            if synced_lyrics or plain_lyrics:
                process_data.lyrics_source = getattr(lyrics_info, "source", "LRCLIB")
            # The language here normally comes from the full transcription (or
            # the user), so lyrics in another language are another version of
            # the song and must not be used for correction or alignment. Without
            # a detected language it may still be the platform metadata, which
            # is not trusted for that. Synced and plain lyrics are checked on
            # their own: one matching field must not let the other one through.
            language_is_confident = (
                settings.language is not None or bool(transcription_result.detected_language)
            )
            for kind, text in (("synced", synced_lyrics), ("plain", plain_lyrics)):
                if not text:
                    continue
                use_lyrics, lyrics_language = _lyrics_language_check(
                    lyrics_info, text, process_data.media_info.language, language_is_confident,
                )
                if not use_lyrics:
                    print(
                        f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the found {kind} lyrics are in "
                        f"{blue_highlighted(lyrics_language)}, not in the sung language "
                        f"({blue_highlighted(process_data.media_info.language)}) — ignoring them"
                    )
                    # Also the ones the early lookup kept for the language it
                    # knew then: a retry must not align them
                    if kind == "synced":
                        synced_lyrics = None
                        process_data.synced_lyrics = None
                        process_data.synced_lyrics_other_language = lyrics_language
                        # nor their text, kept as plain lyrics when they were taken for another recording's
                        if process_data.plain_lyrics_from_synced:
                            process_data.plain_lyrics = None
                            process_data.plain_lyrics_from_synced = False
                    else:
                        plain_lyrics = None
                        process_data.plain_lyrics = None
            # Save synced lyrics for reference-first pipeline (independent of plain
            # lyrics); not the ones found again that were taken for another recording's
            if synced_lyrics and not process_data.synced_lyrics_other_recording:
                process_data.synced_lyrics = synced_lyrics
                process_data.synced_lyrics_length = lyrics_info.duration
            if plain_lyrics:
                process_data.plain_lyrics = plain_lyrics
                process_data.plain_lyrics_from_synced = False
            # Found lyrics that the singing does not have are replaced before they correct the words
            if process_data.transcription_words and (process_data.synced_lyrics or process_data.plain_lyrics):
                _lyrics_the_singing_has(process_data, process_data.transcription_words,
                                        synced=bool(process_data.synced_lyrics))
                if process_data.lyrics_instead is not None:
                    plain_lyrics = process_data.plain_lyrics
            if plain_lyrics:
                process_data.transcribed_data, lyrics_lookup_result = correct_transcription_from_lyrics(
                    process_data.transcribed_data, plain_lyrics
                )
        except Exception as e:
            print(f"{ULTRASINGER_HEAD} Lyrics lookup correction skipped: {e}")
            process_data.record_failure("lyrics lookup correction", e, "the transcribed words")

    # LLM lyric correction (optional, before punctuation removal for context)
    llm_result = None
    if settings.llm_correct_lyrics:
        try:
            from modules.Speech_Recognition.llm_corrector import correct_lyrics_with_llm, LLMConfig
            llm_config = LLMConfig(
                api_base_url=settings.llm_api_base_url,
                api_key=settings.llm_api_key or os.environ.get("LLM_API_KEY", ""),
                model=settings.llm_model,
                language=process_data.media_info.language,
                artist=process_data.media_info.artist,
                title=process_data.media_info.title,
                retry_on_rate_limit=settings.llm_retry_on_rate_limit,
                retry_wait=settings.llm_retry_wait,
                retry_max=settings.llm_retry_max,
            )
            process_data.transcribed_data, llm_result = correct_lyrics_with_llm(
                process_data.transcribed_data, llm_config
            )
        except Exception as e:
            print(f"{ULTRASINGER_HEAD} LLM lyric correction skipped: {e}")
            process_data.record_failure("LLM lyric correction", e, "the words as they are")

    # Hyphen
    # Todo: Is it really unnecessary?
    remove_unecessary_punctuations(process_data.transcribed_data)
    if settings.hyphenation:
        hyphen_words = hyphenate_each_word(process_data.media_info.language, process_data.transcribed_data)

        if hyphen_words is not None:
            process_data.transcribed_data = add_hyphen_to_data(process_data.transcribed_data, hyphen_words)

    # Use un-muted audio for silence detection — running on muted audio
    # detects more silence than actually exists in the original
    process_data.transcribed_data = remove_silence_from_transcription_data(
        process_data.process_data_paths.whisper_audio_path, process_data.transcribed_data
    )

    return lyrics_lookup_result, llm_result


def CreateUltraStarTxt(process_data: ProcessData, settings: Settings):
    # Move instrumental and vocals
    if settings.create_karaoke and version.parse(settings.format_version.value) < version.parse(
            FormatVersion.V1_1_0.value):
        karaoke_output_path = os.path.join(process_data.output_folder_path, process_data.basename + " [Karaoke]." + process_data.media_info.audio_extension)
        convert_audio_format(process_data.process_data_paths.instrumental_audio_file_path, karaoke_output_path)

    # The stems exist only when the separation ran: it is skipped with
    # --disable_separation and --disable_karaoke together (the TXT then names none)
    stems_separated = settings.use_separated_vocal or settings.create_karaoke
    if stems_separated and version.parse(settings.format_version.value) >= version.parse(FormatVersion.V1_1_0.value):
        instrumental_output_path = os.path.join(process_data.output_folder_path,
                                                process_data.basename + " [Instrumental]." + process_data.media_info.audio_extension)
        convert_audio_format(process_data.process_data_paths.instrumental_audio_file_path, instrumental_output_path)
        vocals_output_path = os.path.join(process_data.output_folder_path, process_data.basename + " [Vocals]." + process_data.media_info.audio_extension)
        convert_audio_format(process_data.process_data_paths.vocals_audio_file_path, vocals_output_path)

    # Write metadata tags to output audio files
    if settings.write_metadata_tags:
        _write_metadata_tags(process_data, settings)

    # Create Ultrastar txt
    if not process_data.ignore_audio:
        ultrastar_file_output = create_ultrastar_txt_from_automation(
            process_data.basename,
            process_data.output_folder_path,
            process_data.midi_segments,
            process_data.media_info,
            settings.format_version,
            settings.create_karaoke,
            settings.APP_VERSION,
            linebreak_timing=settings.linebreak_timing,
            split_lines=settings.split_lines,
            title_note=settings.title_note,
        )
    else:
        # The cover in the song folder: the original's, or one found online when it was missing
        chart = process_data.parsed_file
        ultrastar_file_output = create_ultrastar_txt_from_midi_segments(
            process_data.output_folder_path, settings.input_file_path, process_data.basename,
            process_data.midi_segments,
            cover=chart.cover if chart else None,
            cover_url=chart.coverUrl if chart else None,
            # (the chart's own title, with the title note)
            title=(os_helper.noted_title(chart.title, settings.title_note)
                   if chart and os_helper.clean_title_note(settings.title_note) else None),
        )

    # Calc Points
    # The internal simple/accurate estimator only runs as a fallback when the
    # optional ultrastar-score package (real game/ptAKF scoring, see
    # modules/uscore_report.py) is not installed — otherwise the game-score
    # report computed later in run() is the authoritative result.
    simple_score = None
    accurate_score = None
    if settings.calculate_score and importlib.util.find_spec("ultrastar_score") is None:
        simple_score, accurate_score = calculate_score_points(process_data, ultrastar_file_output)

    # Add calculated score to Ultrastar txt header (fallback only; when
    # ultrastar-score is available, add_game_score_to_ultrastar_txt is used
    # instead, after the game score has been computed in run())
    #Todo: Missing Karaoke
    if simple_score is not None:
        ultrastar_writer.add_score_to_ultrastar_txt(ultrastar_file_output, simple_score)
    return accurate_score, simple_score, ultrastar_file_output


def CreateProcessAudio(process_data, settings: Settings) -> tuple[str, str]:
    """Create processed audio files.

    Returns two paths:
    - whisper_audio_path: denoised mono audio (no muting) for Whisper transcription,
      BPM detection, and silence-based transcription cleanup.
    - pitch_audio_path: muted audio for pitch detection (SwiftF0) and key detection.

    Muting zeroes silent sections which helps pitch detection focus on singing,
    but destroys onset information that WhisperX's forced alignment needs.
    """
    os.makedirs(process_data.process_data_paths.cache_folder_path, exist_ok=True)

    # Separate vocal from audio
    # Choose model based on backend
    if settings.separator_backend == SeparatorBackend.AUDIO_SEPARATOR:
        sep_model = settings.audio_separator_model
    else:
        sep_model = settings.demucs_model
    audio_separation_folder_path = separate_vocal_from_audio(
        process_data.process_data_paths.cache_folder_path,
        process_data.process_data_paths.audio_output_file_path,
        settings.use_separated_vocal,
        settings.create_karaoke,
        settings.pytorch_device,
        sep_model,
        settings.skip_cache_vocal_separation,
        settings.separator_backend,
        force_cpu=settings.force_cpu,
    )
    process_data.process_data_paths.vocals_audio_file_path = os.path.join(audio_separation_folder_path, "vocals.wav")
    process_data.process_data_paths.instrumental_audio_file_path = os.path.join(audio_separation_folder_path,
                                                                                "no_vocals.wav")

    if settings.use_separated_vocal:
        input_path = process_data.process_data_paths.vocals_audio_file_path
    else:
        input_path = process_data.process_data_paths.audio_output_file_path

    # Denoise vocal audio
    # Include denoise parameters in cache filename so changed settings invalidate the cache
    # ("aligned": files cached before the noise filter's delay was removed are not reused),
    # and the key of the input: the vocals of another separation, or the unseparated audio
    denoise_config = f"nr{float(settings.denoise_noise_reduction):.1f}_nf{float(settings.denoise_noise_floor):.1f}_tn{int(settings.denoise_track_noise)}_aligned"
    denoised_output_path = os.path.join(
        process_data.process_data_paths.cache_folder_path,
        process_data.basename + f"_denoised_{denoise_config}_{conversion_cache.content_key(input_path)}.wav"
    )
    denoise_vocal_audio(input_path, denoised_output_path,
                        skip_cache=settings.skip_cache_denoise_vocal_audio,
                        noise_reduction=settings.denoise_noise_reduction,
                        noise_floor=settings.denoise_noise_floor,
                        track_noise=settings.denoise_track_noise)

    # Convert to mono audio — this is the Whisper path (no muting)
    mono_output_path = os.path.join(
        process_data.process_data_paths.cache_folder_path, process_data.basename + "_mono.wav"
    )
    convert_audio_to_mono_wav(denoised_output_path, mono_output_path)
    whisper_audio_path = mono_output_path

    # Mute silence sections — this is the pitch detection path
    mute_output_path = os.path.join(
        process_data.process_data_paths.cache_folder_path, process_data.basename + "_mute.wav"
    )
    mute_no_singing_parts(mono_output_path, mute_output_path)
    pitch_audio_path = mute_output_path

    return whisper_audio_path, pitch_audio_path


def transcribe_audio(process_data: ProcessData, settings: Settings) -> TranscriptionResult:
    """Transcribe audio with AI: Qwen3-ASR or Whisper (see --transcriber)"""
    cache_folder_path = process_data.process_data_paths.cache_folder_path
    audio_path = process_data.process_data_paths.whisper_audio_path
    transcription_result = None
    whisper_align_model_string = None
    if settings.whisper_align_model is not None:
        whisper_align_model_string = settings.whisper_align_model.replace("/", "_")
    whisper_device = "cpu" if settings.force_whisper_cpu else settings.pytorch_device
    # The key of the audio: a transcription of another song, separation or denoising is not reused
    audio_key = conversion_cache.content_key(audio_path)
    if settings.transcriber != "whisper":
        # A cached Qwen3-ASR transcription needs no GPU: reused whatever memory is free now
        # "kn": numbers are written as words unless --keep_numbers, before the result is cached
        # "tl": the language was found from the transcribed words (earlier results took the
        # model's language tags, which can name the wrong language, and are not reused)
        # "rg": sung parts left without words were transcribed once more
        qwen3_path = os.path.join(cache_folder_path, f"qwen3_{QWEN3_SIZE}_{whisper_align_model_string}_"
                                                     f"{settings.language}_p{QWEN3_PIECE_SECONDS}_tl_rg_"
                                                     f"kn{int(settings.keep_numbers)}_aligned_{audio_key}.json")
        if not settings.skip_cache_transcription and check_file_exists(qwen3_path):
            process_data.transcriber_used = f"qwen3 ({QWEN3_MODEL})"
            print(f"{ULTRASINGER_HEAD} {green_highlighted('cache')} reusing cached transcribed data")
            with open(qwen3_path, encoding=FILE_ENCODING) as file:
                return TranscriptionResult.from_json(file.read())
        if settings.force_whisper_cpu:
            choice = TranscriberChoice("whisper", reason="--force_whisper_cpu keeps the transcription on the CPU")
        else:
            choice = choose_transcriber(settings.transcriber, whisper_device, settings.language)
        failed = False
        if choice.name == "qwen3":
            try:
                transcription_result = transcribe_with_qwen3(
                    audio_path, choice, whisper_device, settings.language, settings.whisper_align_model,
                    settings.keep_numbers,
                )
            except QwenUnavailable as e:
                # Another language, or Qwen3-ASR failed (QwenFailed: out of GPU memory, no download, ...)
                failed = isinstance(e, QwenFailed)
                if failed:
                    process_data.record_failure("transcription with Qwen3-ASR", e, "Whisper")
                choice = TranscriberChoice("whisper", reason=str(e))
            if transcription_result is not None:
                process_data.transcriber_used = f"qwen3 ({QWEN3_MODEL})"
                with open(qwen3_path, "w", encoding=FILE_ENCODING) as file:
                    file.write(transcription_result.to_json())
                return transcription_result
            # What the attempt left on the GPU; the error, and with it its frames, is gone by now
            release_gpu_memory()
        if settings.transcriber == "qwen3" or failed:
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} transcribing with Whisper: {choice.reason}")
        else:
            print(f"{ULTRASINGER_HEAD} Transcribing with Whisper: {choice.reason}")
    process_data.transcriber_used = f"whisper ({settings.whisper_model.value})"
    # "aligned": transcriptions of the delayed denoised vocal (before the filter delay was removed) are not reused;
    # "kn" and the key of the audio: as for Qwen3-ASR above; "sung" in place of a given language: the language
    # was found as sung_language finds it (transcriptions in a rare language found in a silent intro are not reused)
    transcription_config = f"whisper_{settings.whisper_model.value}_{whisper_device}_{whisper_align_model_string}_{settings.whisper_batch_size}_{settings.whisper_compute_type}_{settings.language or 'sung'}_vad{settings.vad_onset}_{settings.vad_offset}_nst{settings.no_speech_threshold}_unmuted_kn{int(settings.keep_numbers)}_aligned_{audio_key}"
    transcription_path = os.path.join(cache_folder_path, f"{transcription_config}.json")
    cached_transcription_available = check_file_exists(transcription_path)
    if settings.skip_cache_transcription or not cached_transcription_available:
        transcription_result = transcribe_with_whisper(
            audio_path,
            settings.whisper_model,
            whisper_device,
            settings.whisper_align_model,
            settings.whisper_batch_size,
            settings.whisper_compute_type,
            settings.language,
            settings.keep_numbers,
            vad_onset=settings.vad_onset,
            vad_offset=settings.vad_offset,
            no_speech_threshold=settings.no_speech_threshold,
        )
        with open(transcription_path, "w", encoding=FILE_ENCODING) as file:
            file.write(transcription_result.to_json())
    else:
        print(f"{ULTRASINGER_HEAD} {green_highlighted('cache')} reusing cached transcribed data")
        with open(transcription_path) as file:
            json = file.read()
            transcription_result = TranscriptionResult.from_json(json)
    return transcription_result


def _save_cover(picture: bytes, basename: str, song_folder: str, source: str) -> bool:
    """``picture`` (of ``source``, for the warning) as the cover of the song
    ``basename`` in ``song_folder``; False when it cannot be saved."""
    try:
        save_image(picture, basename, song_folder)
        return True
    except Exception as e:  # noqa: BLE001 - a cover must never cost the song
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} {source} could not be saved ({e!r})")
        # Not left half written: the chart would name it
        with contextlib.suppress(OSError):
            os.remove(os.path.join(song_folder, basename + " [CO].jpg"))
        return False


def _save_file_picture(file_path: str, basename: str, song_folder: str) -> bool:
    """The picture in the file as the cover of the song ``basename`` in
    ``song_folder``: the first that can be saved, the front cover before others.
    False without one."""
    for picture in read_media_pictures(file_path):
        if _save_cover(picture, basename, song_folder, "a picture in the file"):
            print(f"{ULTRASINGER_HEAD} Cover taken from the picture in the file")
            return True
    return False


def _given_name(settings: Settings) -> GivenName:
    """The name that the user gives the song (--song_artist and the others)."""
    return GivenName(settings.song_artist, settings.song_title, settings.song_year, settings.song_genre)


def _song_of_input_file(
        settings: Settings,
        artist: str | None,
        title: str | None,
        video_title: str | None,
        duration: float | None,
        description: str,
        video_id: str,
) -> tuple[SongInfo, bool]:
    """The song of a local audio/video file, named by the file or its video,
    and whether it is a live recording or a cover (see
    ``infos_from_audio_video_input_file``, whose parameters these are).

    The song is looked up by ``artist`` and ``title`` when a title is given
    (the metadata of the --video_url video, whose raw title is
    ``video_title`` and whose description is ``description``), else by the
    artist and title tags of the file, or by its name when it does not have
    both (--metadata_source). When the song database finds nothing by the
    tags, it is asked for a file name "Artist - Title" too; when it finds
    nothing at all, the song keeps such a name, with the year and genre of
    its tags, and is named by each tag of the file otherwise (see
    ``file_song_name``). An artist or a title that is given (--song_artist,
    --song_title) stands in the place of the file's in all of this (in that of
    the video's already, see ``video_title_from_info``), and in the end of
    that found (see ``given_name``).
    The lookup gets the length of the audio: ``duration``,
    the length of the --video_url video, or else the length of the file.
    The lookup is that of ``song_lookup.look_up`` for the --video_url
    video (its key ``video_id``, see ``song_name_memory.video_key``): not
    made again within a day, and a name found for the video before is taken
    when the song database does not answer (which is then waited for a
    minute only). With a name given it is no lookup of the video.
    """
    given = _given_name(settings)
    if given:
        video_id = ""  # (what is found by it is not the name of the video)
    basename_without_ext = os.path.splitext(os.path.basename(settings.input_file_path))[0]
    # The tags of the file (--metadata_source): without the video's metadata
    named_by_file = not title
    tags = {}
    if named_by_file and settings.metadata_source != "musicbrainz":
        tags = song_tags(read_media_metadata(settings.input_file_path))
    tagged_title = tags.get("title")
    if given and tags:
        # (again: the title tag "Artist - Title" of an upload goes without the artist given)
        tag_artist, tag_title = given.instead_of(tags.get("artist"), tagged_title)
        tags = song_tags({**tags, "artist": tag_artist, "title": tag_title})
    # The artist and the title in the file name ("Artist - Title.ext")
    file_artist, file_title = (given.split(basename_without_ext) if given and not tags
                               else split_file_name(basename_without_ext, tags))
    # Whether the file has a name "Artist - Title": it is looked up when nothing is found by the tags, and
    # kept when nothing is found at all. Tags that the song database does not know often name the channel
    # that uploaded the song, or the file that it was taken from. A name without an artist is not looked up
    # after the tags: a title alone could find any song
    named_by_file_name = bool(tags) and is_song_name(file_artist, file_title, tags)
    file_titles = [file_title]
    file_artist, file_title = given.instead_of(file_artist, file_title)
    file_titles.append(file_title)
    # The titles the file gives the song: the marks of a live recording or a cover and the suffixes of the
    # song database are checked against each, or only against the file name when the song keeps it (below).
    # (With a name given: also as the file has them, "Title - Artist (Live)" has its mark at the artist)
    own_titles = list(dict.fromkeys(own for own in (*file_titles, tags.get("title"), tagged_title) if own))
    # Only both tags replace the file name as the search terms
    looked_up_by_tags = bool(tags.get("artist") and tags.get("title"))
    if not title:
        artist, title = (tags["artist"], tags["title"]) if looked_up_by_tags else (file_artist, file_title)

    if settings.metadata_source == "tags" and named_by_file:
        # No lookup, and no cover from it
        song_info = with_file_tags(SongInfo(title=title, artist=artist or "Unknown Artist"), tags, report=not given)
    else:
        from modules.song_lookup import look_up
        length = duration or get_duration(settings.input_file_path)
        # Not looked up again for the video within a day, nor while another UltraSinger
        # looks it up; a name found for it before stands in when there is no answer
        song_info = look_up(video_id, title, artist or None, length, search=search_musicbrainz)
        song_info = given.asked_for(song_info, artist, title)
        if (looked_up_by_tags and named_by_file_name and not song_info.found and not song_info.unanswered
                and not same_name((file_artist, file_title), (artist, title))):
            artist, title = file_artist, file_title
            print(f"{ULTRASINGER_HEAD} Nothing found by the tags of the file - searching by its name: "
                  f"{blue_highlighted(artist)} - {blue_highlighted(title)}")
            song_info = look_up(video_id, title, artist, length, search=search_musicbrainz, again=True)
            song_info = given.asked_for(song_info, artist, title)
        if tags and not song_info.found and not song_info.remembered:
            if named_by_file_name:
                artist, title, own_titles = file_artist, file_title, list(dict.fromkeys(file_titles))
                song_info = dataclasses.replace(song_info, artist=artist, title=title)
            song_info = with_file_tags(song_info, tags, name=not named_by_file_name, report=not given)
    # As for a video URL input (-i, see find_song): the song lookup may
    # re-introduce suffixes that the video title (without a video: the file
    # name) does not have; a cover keeps the cover mark of the video title, of
    # the title it was looked up with or of the file name; a live recording is
    # marked as such (by the video, or without one by the file name)
    # (a suffix that one of the titles has stays; reported for one title only)
    checked_titles = [video_title] if video_title else own_titles
    song_info.title = max((strip_unmatched_suffixes(song_info.title, own,
                                                    verbose=len(checked_titles) == 1 and not given.title)
                           for own in checked_titles), key=len, default=song_info.title)
    song_info.title = with_cover_mark(song_info.title, video_title, title, *own_titles)
    for own in checked_titles:
        song_info.title = with_live_mark(song_info.title, own, description)
    # (these marks tell which cover the song gets: a title that is given has none)
    special_version = any(is_special_version(own, song_info.title, description) for own in checked_titles)
    return given.named(song_info), special_version


def infos_from_audio_video_input_file(
        settings: Settings,
        artist: str | None = None,
        title: str | None = None,
        video_title: str | None = None,
        duration: float | None = None,
        description: str = "",
        thumbnail_url: str | None = None,
        video_id: str = "",
        track_song: SongInfo | None = None,
) -> tuple[str, str, str, MediaInfo]:
    """Infos from audio/video input file

    The song is that of a Deezer track (``track_song``, see --streaming_url),
    which is taken as it is, or it is looked up and named by the file or by the
    video of --video_url (see ``_song_of_input_file``). The song folder and its
    files are named after it.
    The cover of a live recording is the video's thumbnail (at
    ``thumbnail_url``, from the video's info), as for a video URL input; that
    of a Deezer track stays. When there is neither a thumbnail nor a cover of
    the song database, the picture in the file is the cover (not with
    --metadata_source musicbrainz), and without one the thumbnail of the
    --video_url video.
    """
    if track_song is not None:
        song_info, special_version = track_song, False
    else:
        song_info, special_version = _song_of_input_file(settings, artist, title, video_title, duration,
                                                         description, video_id)
    basename = os.path.basename(settings.input_file_path)
    # Metadata titles may contain characters that are invalid in paths (e.g. "?" or "/");
    # the title note only goes into the names (song_info keeps the title for lookups)
    basename_without_ext = os_helper.song_basename(song_info.artist, song_info.title, settings.title_note)

    song_folder_output_path = os.path.join(settings.output_folder_path, basename_without_ext)
    song_folder_output_path = get_unused_song_output_dir(song_folder_output_path)
    os_helper.create_folder(song_folder_output_path)

    extension = os.path.splitext(basename)[1]
    if is_video_file(settings.input_file_path):
        print(f"{ULTRASINGER_HEAD} Video file detected - separating audio and video")

        video_with_audio_basename = f"{basename_without_ext}{extension}"
        video_with_audio_path = os.path.join(song_folder_output_path, video_with_audio_basename)
        os_helper.copy(settings.input_file_path, video_with_audio_path)

        # Separate audio and video
        ultrastar_audio_input_path, final_video_path, audio_ext, video_ext = separate_audio_video(
            video_with_audio_path, basename_without_ext, song_folder_output_path,
            keep_audio_in_video=settings.keep_audio_in_video,
        )
    else:
        # Audio file
        basename_with_ext = f"{basename_without_ext}{extension}"
        audio_ext = extension.lstrip('.')
        video_ext = None
        # Copied under its new name at once: in the song folder, the input file's
        # own name could make the path too long
        ultrastar_audio_input_path = os.path.join(song_folder_output_path, basename_with_ext)
        os_helper.copy(settings.input_file_path, ultrastar_audio_input_path)

        # Convert to UltraStar-compatible format if needed
        ultrastar_audio_input_path, audio_ext = convert_to_ultrastar_format(
            ultrastar_audio_input_path, basename_without_ext, song_folder_output_path, audio_ext
        )

    # "File name only" ignores the picture in the file with its tags
    use_file_picture = settings.metadata_source != "musicbrainz"
    # As for a video URL input: the cover of a live recording or of a cover
    # is the video's thumbnail, the song database's only when there is no
    # thumbnail (without the video's metadata, the file name tells)
    cover_url, cover_from_video, thumbnail_tried = song_info.cover_url, False, False
    if settings.video_url and special_version:
        from modules.Audio.video_platform import download_thumbnail
        thumbnail_tried = True
        downloaded_url = download_thumbnail(
            settings.video_url, basename_without_ext, song_folder_output_path, settings.cookiefile,
            settings.yt_po_token,
            without="the cover from the song database is taken instead" if song_info.cover_image_data is not None
            else "the picture in the file is taken instead, if it has one" if use_file_picture
            else "the song gets no cover",
            thumbnail_url=thumbnail_url,
        )
        if downloaded_url:
            cover_url, cover_from_video = downloaded_url, True
    database_cover_saved = False
    if song_info.cover_image_data is not None and not cover_from_video:
        database_cover_saved = _save_cover(song_info.cover_image_data, basename_without_ext,
                                           song_folder_output_path, "the cover from the song database"
                                           if track_song is None else "the cover of Deezer")
        if not database_cover_saved:
            cover_url = None
    if not database_cover_saved and not cover_from_video:
        if use_file_picture and _save_file_picture(settings.input_file_path, basename_without_ext,
                                                   song_folder_output_path):
            cover_url = None
        elif settings.video_url and not thumbnail_tried:
            # As for a video URL input: without another cover, the video's thumbnail
            from modules.Audio.video_platform import download_thumbnail
            thumbnail_tried = True
            downloaded_url = download_thumbnail(
                settings.video_url, basename_without_ext, song_folder_output_path, settings.cookiefile,
                settings.yt_po_token, thumbnail_url=thumbnail_url,
            )
            if downloaded_url:
                cover_url, cover_from_video = downloaded_url, True

    return (
        basename_without_ext,
        song_folder_output_path,
        ultrastar_audio_input_path,
        MediaInfo(
            artist=song_info.artist,
            title=song_info.title,
            year=song_info.year,
            genre=song_info.genres,
            cover_url=cover_url,
            cover_from_video=cover_from_video,
            cover_stays=track_song is not None and database_cover_saved,
            video_thumbnail_tried=thumbnail_tried,
            video_thumbnail_url=thumbnail_url,
            audio_extension=audio_ext,
            video_extension=video_ext
        ),
    )


def pitch_audio(process_data: ProcessData, settings: Settings) -> PitchedData:
    """Pitch audio"""
    process_data_paths = process_data.process_data_paths

    # "aligned": pitch of the delayed denoised vocal (before the filter delay was removed) is not reused;
    # the key of the audio: pitch of another song, separation or denoising is not reused
    audio_key = conversion_cache.content_key(process_data_paths.processing_audio_path)
    # SwiftF0's tracks have the vocal range in their name (see SWIFTF0_CACHE_NAME)
    pitcher_name = SWIFTF0_CACHE_NAME if settings.pitcher == "swiftf0" else settings.pitcher
    pitching_config = f"{pitcher_name}_{process_data.ignore_audio}_aligned_{audio_key}"
    pitched_data_path = os.path.join(process_data_paths.cache_folder_path, f"{pitching_config}.json")
    cache_available = check_file_exists(pitched_data_path)

    if settings.skip_cache_pitch_detection or not cache_available:
        if settings.pitcher == "fcpe":
            from modules.Pitcher.Pitcher import get_pitch_with_file_fcpe
            pitched_data = get_pitch_with_file_fcpe(
                process_data_paths.processing_audio_path
            )
        else:
            pitched_data = get_pitch_with_file(
                process_data_paths.processing_audio_path
            )

        pitched_data_json = pitched_data.to_json()
        with open(pitched_data_path, "w", encoding=FILE_ENCODING) as file:
            file.write(pitched_data_json)
    else:
        print(f"{ULTRASINGER_HEAD} {green_highlighted('cache')} reusing cached pitch data")
        with open(pitched_data_path) as file:
            json = file.read()
            pitched_data = PitchedData.from_json(json)

    return pitched_data


def main(argv: list[str]) -> None:
    """Main function"""
    # Corporate-proxy friendliness (loopback bypass + OS certificate store).
    # Must run before the first HTTPS connection (MusicBrainz, downloads, ...).
    from modules.proxy_setup import setup_proxy_environment
    setup_proxy_environment()
    print_version(settings.APP_VERSION)
    try:
        init_settings(argv)
        if settings.remote_host:
            # Before anything is checked or loaded that only the PC needs
            from modules.remote_conversion import convert_on_pc
            convert_on_pc(argv, settings, input_is_link=is_url(settings.input_file_path))
            sys.exit()
        if settings.interactive_mode:
            init_settings_interactive(settings)
            _check_song_name(settings)  # against the input it asked for
        # After the interactive mode: its answers (Force CPU, FFmpeg path, batch
        # size) decide what is checked and set up here
        check_requirements(settings)
        run(settings)
    except UltraSingerError as error:
        if error.message:
            print(error.message)
        sys.exit(error.exit_code)
    sys.exit()


def check_requirements(settings: Settings) -> None:
    if not settings.force_cpu:
        settings.pytorch_device = check_gpu_support()

    # Resolve the automatic Whisper batch size now that the device (and
    # its VRAM) is known. An explicit --whisper_batch_size wins.
    if settings.whisper_batch_size is None:
        whisper_device = (
            "cpu" if settings.force_whisper_cpu else settings.pytorch_device
        )
        settings.whisper_batch_size = auto_whisper_batch_size(whisper_device)
        print(
            f"{ULTRASINGER_HEAD} Whisper batch size: "
            f"{blue_highlighted(str(settings.whisper_batch_size))} "
            f"(auto, scaled to GPU memory)"
        )
    print(f"{ULTRASINGER_HEAD} ----------------------")

    if not is_ffmpeg_available(settings.user_ffmpeg_path):
        raise MissingToolError(
            f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {blue_highlighted('FFmpeg')} {red_highlighted('is not available. Provide --ffmpeg ‘path’ or install FFmpeg with PATH')}")
    else:
        ffmpeg_path, ffprobe_path = get_ffmpeg_and_ffprobe_paths()
        print(f"{ULTRASINGER_HEAD} {blue_highlighted('FFmpeg')} - using {red_highlighted(ffmpeg_path)}")
        print(f"{ULTRASINGER_HEAD} {blue_highlighted('FFprobe')} - using {red_highlighted(ffprobe_path)}")

    print(f"{ULTRASINGER_HEAD} ----------------------")

def remove_cache_folder(cache_folder_path: str) -> None:
    """Remove cache folder"""
    os_helper.remove_folder(cache_folder_path)


def setup_cache_folder(process_data: ProcessData, settings: Settings) -> str:
    """Cache folder for the intermediate files of this conversion: a new one
    outside the song folder (see modules.conversion_cache), unless a fixed one
    is set with ``cache_override_path``."""
    if settings.cache_override_path is not None:
        return settings.cache_override_path
    song_name = os.path.basename(os.path.normpath(process_data.output_folder_path))
    try:
        folder = conversion_cache.create(song_name, settings.cache_folder)
    except OSError as e:
        # Never fail a conversion over the cache: fall back to a new folder in the song folder
        folder = conversion_cache.create_in_song_folder(process_data.output_folder_path)
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} could not make a cache folder ({e!r}) "
              f"- using {blue_highlighted(folder)}")
        return folder
    print(f"{ULTRASINGER_HEAD} Cache folder: {blue_highlighted(folder)}")
    return folder


def finish_cache_folder(process_data: ProcessData, settings: Settings) -> None:
    """Delete the cache folder, or with --keep_cache move it into the song folder."""
    cache_folder_path = process_data.process_data_paths.cache_folder_path
    if settings.cache_override_path is not None:
        if not settings.keep_cache:
            remove_cache_folder(cache_folder_path)
        return
    kept = conversion_cache.finish(cache_folder_path, process_data.output_folder_path, settings.keep_cache)
    if kept:
        print(f"{ULTRASINGER_HEAD} Kept the cache folder: {blue_highlighted(kept)}")


def init_settings(argv: list[str]) -> Settings:
    """Init settings"""
    # settings is a reused module singleton: every run starts from the class
    # defaults, so no option of an earlier run in this process carries over
    vars(settings).clear()
    run = parse_options(argv, settings, print_help)
    if not run.given:
        print_help()
        raise EarlyExit()
    if "--yt_po_token" not in run.given:
        # Also taken from the environment, which keeps it out of the process list
        settings.yt_po_token = os.environ.get("ULTRASINGER_YT_PO_TOKEN") or None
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
    settings.remote_stt_provider_given = "--remote_stt_provider" in run.given
    _keep_the_endpoint_of_its_key(settings)

    # The interactive mode asks for the input itself
    if not settings.input_file_path and not settings.interactive_mode:
        raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} no input given: use -i with an audio or "
              f"video file, an UltraStar .txt or a video link (see -h for the options)")
    _check_song_name(settings)
    _check_streaming_url(settings)

    if settings.output_folder_path == "":
        if is_url(settings.input_file_path):
            dirname = os.getcwd()
        else:
            dirname = os.path.dirname(settings.input_file_path)
        settings.output_folder_path = os.path.join(dirname, "output")

    return settings


def _check_song_name(settings: Settings) -> None:
    """A UsageError when the song's name is given (--song_artist and the
    others) where it cannot be used: a year or genres without artist and
    title, or with an UltraStar .txt, which keeps the name of its chart."""
    given = [flag for flag, value in (("--song_artist", settings.song_artist), ("--song_title", settings.song_title),
                                      ("--song_year", settings.song_year), ("--song_genre", settings.song_genre))
             if value]
    if not given:
        return
    if not (settings.song_artist or settings.song_title):
        problem = "needs --song_artist or --song_title"
    elif settings.input_file_path and settings.input_file_path.lower().endswith(".txt"):
        problem = "cannot be used with an UltraStar .txt, which keeps the name of its chart"
    else:
        return
    raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} the song's name ({', '.join(given)}) "
                     f"{problem} (see -h for the options)")


def _check_streaming_url(settings: Settings) -> None:
    """An InputError when the link that names the song (--streaming_url) is not
    one of Deezer, or the input has its name already: an UltraStar .txt, which
    keeps that of its chart, and a Deezer link."""
    if not settings.streaming_url:
        return
    source = settings.input_file_path or ""
    if not is_streaming_link(settings.streaming_url):
        problem = f"needs the link of a Deezer track (https://www.deezer.com/track/<id>), got " \
                  f"{blue_highlighted(settings.streaming_url)}"
    elif source.lower().endswith(".txt"):
        problem = "cannot be used with an UltraStar .txt, which keeps the name of its chart"
    elif is_streaming_link(source):
        problem = "cannot be used with a Deezer link as the input (-i), which names the song itself"
    else:
        return
    raise InputError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} --streaming_url {problem}")


def _print_remote_stt_option(settings: Settings) -> None:
    """The option line of remote speech-to-text, with a note when it kept the
    OpenAI-compatible endpoint for its key (see ``_keep_the_endpoint_of_its_key``)."""
    remote_url, remote_model = _remote_stt_endpoint(settings)
    print(f"{ULTRASINGER_HEAD} {bright_green_highlighted('Option:')} {cyan_highlighted(f'Remote speech-to-text enabled ({settings.remote_stt_provider}, model: {remote_model}) — audio will be sent to {remote_url}')}")
    if settings.remote_stt_provider_kept_for_key:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} no --remote_stt_provider is given and only a "
              f"key of the OpenAI-compatible endpoint is set, so that endpoint is used (the default "
              f"provider is the hosted multimodal model, gemini, with its own key). Choose explicitly with "
              f"{blue_highlighted('--remote_stt_provider openai-compatible')} or "
              f"{blue_highlighted('--remote_stt_provider gemini')} (key: --remote_stt_gemini_api_key)")


def _keep_the_endpoint_of_its_key(settings: Settings) -> None:
    """Remote STT without --remote_stt_provider, without a key of the hosted model
    (the default provider) but with one of the OpenAI-compatible endpoint (the default
    before): keep that endpoint, so such a command line goes on as it did (the
    option line at the start says so)."""
    settings.remote_stt_provider_kept_for_key = False
    if not settings.remote_stt or settings.remote_stt_provider_given:
        return
    if settings.remote_stt_provider != PROVIDER_GEMINI:
        return
    gemini_key = settings.remote_stt_gemini_api_key or os.environ.get("ULTRASINGER_REMOTE_STT_GEMINI_API_KEY")
    endpoint_key = settings.remote_stt_api_key or os.environ.get("ULTRASINGER_REMOTE_STT_API_KEY")
    if not gemini_key and endpoint_key:
        settings.remote_stt_provider = PROVIDER_OPENAI_COMPATIBLE
        settings.remote_stt_provider_kept_for_key = True


# The options in the form getopt takes them; kept for what imports it
def arg_options():
    return getopt_options()


def mark_log_levels() -> None:
    """Print what UltraSinger's modules log with its level ("WARNING: ...").

    Without a handler, Python prints only the message of a warning or an
    error; the console of the GUI finds them by such a marker.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    modules_logger = logging.getLogger("modules")
    modules_logger.addHandler(handler)
    # Printed once, also when a library gives the root logger a handler
    modules_logger.propagate = False


if __name__ == "__main__":
    mark_log_levels()
    main(sys.argv[1:])
