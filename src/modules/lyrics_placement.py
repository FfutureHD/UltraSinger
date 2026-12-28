"""Where the notes and their words come from: found lyrics (synced, then plain, or the
text of remote speech-to-text) aligned to the singing, else the transcription.

The chain of ``UltraSinger.run()`` moved here; its helpers stay in ``UltraSinger`` and are
handed in as ``PlacementSteps`` (looked up when ``run()`` runs, so a patched helper applies)."""
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Optional

from modules.Confidence import pipeline_numbers
from modules.console_colors import (
    ULTRASINGER_HEAD,
    blue_highlighted,
    cyan_highlighted,
    gold_highlighted,
)
from modules.Speech_Recognition.remote_stt import gives_word_times
from modules.Speech_Recognition.text_language import CONFIDENT_AUDIO_LANGUAGE


class LyricsSource(Enum):
    """Which source made the notes."""
    SYNCED_LYRICS = "synced lyrics"
    PLAIN_LYRICS = "plain lyrics"
    REMOTE_STT = "remote speech-to-text"
    TRANSCRIPTION = "transcription"
    UPLOADED_NOTES = "the notes of the UltraStar txt"


@dataclass
class PlacementSteps:
    """The helpers of ``UltraSinger`` that the placement calls."""
    lookup_lyrics: Callable
    lyrics_wanted: Callable
    lyrics_language_check: Callable
    transcribe_audio: Callable
    correct_onsets: Callable
    split_syllables: Callable
    pitch_audio: Callable
    fill_vocal_gaps: Callable
    get_allowed_notes_for_key: Callable
    align_synced_lyrics: Callable
    transcribed_data_of: Callable
    transcribe_remote: Callable
    align_plain_lyrics: Callable
    align_remote_text: Callable
    notes_of_remote_text: Callable
    create_midi_segments_from_transcribed_data: Callable
    create_repitched_midi_segments_from_ultrastar_txt: Callable


@dataclass
class LyricsPlacement:
    """What the placement did; the notes themselves are ``process_data.midi_segments``."""
    source: LyricsSource
    reference_first_used: bool  # whether found lyrics (or the remote text) made the notes
    whisper_skipped: bool
    lang_source: str  # where the song's language came from
    initial_language: Optional[str] = None  # the language before the transcription corrected it
    reference_recovered: bool = False  # whether the notes were recovered after a language correction
    remote_stt_used: bool = False  # whether remote speech-to-text supplied the lyrics text
    remote_stt_words_used: bool = False  # whether its words placed the lines of the plain lyrics
    remote_stt_answer: Optional[str] = None  # when it was asked: "answered" or "failed"
    plain_lyrics_used: bool = False  # whether aligned plain lyrics made the notes
    plain_lyrics_placement: Any = None  # how their lines were placed (PlainLyricsPlacement)
    lyrics_lookup_result: Any = None
    llm_result: Any = None


def place_lyrics(process_data, settings, steps: PlacementSteps, detected_key, detected_mode) -> LyricsPlacement:
    """Makes ``process_data.midi_segments`` (and ``transcribed_data``), and tells how."""
    # Remote speech-to-text replaces the local transcription: that only runs
    # (as the fallback below) when neither found lyrics nor the remote text
    # could be aligned
    remote_first = (not process_data.ignore_audio and settings.remote_stt
                    and not settings.disable_reference_lyrics)
    # A provider without word times (the hosted multimodal model) replaces only
    # the text: the local transcription runs as without remote speech-to-text
    # (also for the language), its words place the lines of plain lyrics and of
    # the remote text, and the remote text makes the notes only when no found
    # lyrics could be aligned. From here on, remote_first means a provider that
    # replaces the local transcription (the OpenAI-compatible one).
    remote_text_only = remote_first and not gives_word_times(settings.remote_stt_provider)
    remote_first = remote_first and not remote_text_only

    # Audio transcription
    # Language: --language, else the one the transcription detects (when it
    # runs); until then, and when it is skipped, a fast detection with Whisper
    # tiny, or the video platform metadata for synced lyrics unless a remote
    # speech-to-text provider replaces the local transcription (remote_first;
    # the hosted-model provider does not, it follows the path without remote
    # speech-to-text)
    if settings.language is not None:
        process_data.media_info.language = settings.language
        print(
            f"{ULTRASINGER_HEAD} Language set: "
            f"{blue_highlighted(settings.language)} (--language)"
        )
    elif process_data.media_info.language and remote_first:
        print(
            f"{ULTRASINGER_HEAD} Video platform language metadata "
            f"{blue_highlighted(process_data.media_info.language)} is not used with remote "
            f"speech-to-text that replaces the local transcription: the language is detected "
            f"from the singing"
        )
    elif process_data.media_info.language:
        # Video platform metadata language already set by download_from_video_platform()
        print(
            f"{ULTRASINGER_HEAD} Using video platform language metadata: "
            f"{blue_highlighted(process_data.media_info.language)}"
        )
    lyrics_lookup_result = None
    llm_result = None
    whisper_skipped = False
    # Track language source for info file
    _lang_source = (
        "manual" if settings.language is not None
        else "video_platform" if process_data.media_info.language
        else "pending"  # will be set to "whisper_fast" or "transcription" later
    )
    _initial_language = None  # tracks pre-correction language
    _reference_recovered = False  # tracks recovery after language correction
    _remote_stt_used = False  # tracks whether remote STT supplied the lyrics text
    _remote_stt_words_used = False  # whether its words placed the lines of the plain lyrics
    _remote_stt_answer = None  # when it was asked: "answered" or "failed"
    _plain_lyrics_used = False  # tracks whether aligned plain lyrics made the notes
    _plain_lyrics_placement = None  # how their lines were placed (PlainLyricsPlacement)

    # Early LRCLIB lookup: if synced lyrics are available, we can skip the
    # expensive Whisper transcription entirely (~2 min saved per song).
    # Language detection uses Whisper tiny (~2-3s) when not explicitly set.
    if (not process_data.ignore_audio
            and not settings.disable_reference_lyrics
            and steps.lyrics_wanted(process_data, settings)):
        try:
            early_lyrics_info = steps.lookup_lyrics(process_data, settings)
            # (kept for the lookup of the transcription: the same search, of the same audio)
            process_data.lyrics_found = early_lyrics_info
            early_synced = early_lyrics_info.synced_lyrics if early_lyrics_info is not None else None
            if early_synced or (early_lyrics_info is not None and early_lyrics_info.plain_lyrics):
                process_data.lyrics_source = getattr(early_lyrics_info, "source", "LRCLIB")
            # Plain lyrics are kept here when they can make the notes before a
            # transcription: when the synced ones fail to align, or instead of
            # the remote text. Otherwise the transcription's own lookup takes them.
            early_plain = (early_lyrics_info.plain_lyrics
                           if early_lyrics_info is not None and (early_synced or remote_first) else None)
            if early_synced or early_plain:
                # Detect language if not explicitly set and no video platform hint.
                # Platform metadata is deliberately NOT trusted for rejecting
                # lyrics: it reflects upload settings and is often a default
                # (e.g. "en") for songs in other languages. With a remote
                # speech-to-text provider that replaces the local transcription
                # (remote_first: the OpenAI-compatible one) it is not used at all:
                # no transcription replaces it later, and plain lyrics or the
                # remote text have no line times that would show a wrong
                # alignment. The hosted-model provider follows the path without
                # remote speech-to-text here.
                language_is_confident = settings.language is not None
                if (process_data.media_info.language is None
                        or (remote_first and _lang_source == "video_platform")):
                    from modules.Speech_Recognition.Whisper import detect_language_with_confidence
                    process_data.media_info.language, probability = detect_language_with_confidence(
                        process_data.process_data_paths.whisper_audio_path,
                        device=settings.pytorch_device,
                        compute_type=settings.whisper_compute_type,
                    )
                    language_is_confident = probability >= CONFIDENT_AUDIO_LANGUAGE
                    process_data.language_is_a_guess = not language_is_confident
                    _lang_source = "whisper_fast"
            if early_synced:
                # Lyrics in another language than the (confidently known) sung
                # language are another version of the song - aligning them
                # would put wrong words onto the vocals.
                use_lyrics, lyrics_language = steps.lyrics_language_check(
                    early_lyrics_info, early_synced, process_data.media_info.language, language_is_confident,
                )
                if not use_lyrics:
                    process_data.synced_lyrics_other_language = lyrics_language
                    print(
                        f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the found synced lyrics are in "
                        f"{blue_highlighted(lyrics_language)}, not in the sung language "
                        f"({blue_highlighted(process_data.media_info.language)}) — ignoring them"
                    )
                else:
                    if lyrics_language:
                        print(
                            f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} the lyrics look like "
                            f"{blue_highlighted(lyrics_language)} while the song language was detected as "
                            f"{blue_highlighted(process_data.media_info.language)}; if the result is poor, "
                            f"set the language with --language"
                        )
                    process_data.synced_lyrics = early_synced
                    process_data.synced_lyrics_length = early_lyrics_info.duration
                    whisper_skipped = True
                    print(
                        f"{ULTRASINGER_HEAD} "
                        f"{cyan_highlighted('Synced lyrics found — skipping the transcription')}"
                        + (" (it may run to check their times)"
                           if settings.check_synced_lyrics and not remote_first else "")
                    )
                    pipeline_numbers.note(pipeline_numbers.SYNCED_LYRICS_FOUND)
            if early_plain and (whisper_skipped or remote_first):
                use_lyrics, lyrics_language = steps.lyrics_language_check(
                    early_lyrics_info, early_plain, process_data.media_info.language, language_is_confident,
                )
                if use_lyrics:
                    if lyrics_language:
                        print(
                            f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} the plain lyrics look like "
                            f"{blue_highlighted(lyrics_language)} while the song language was detected as "
                            f"{blue_highlighted(process_data.media_info.language)}; if the result is poor, "
                            f"set the language with --language"
                        )
                    process_data.plain_lyrics = early_plain
                else:
                    print(
                        f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the found plain lyrics are in "
                        f"{blue_highlighted(lyrics_language)}, not in the sung language "
                        f"({blue_highlighted(process_data.media_info.language)}) — ignoring them"
                    )
        except Exception as e:
            print(f"{ULTRASINGER_HEAD} Early lyrics lookup failed: {e}")
            process_data.record_failure("early lyrics lookup", e, "the lookup after the transcription")

    if remote_first and not whisper_skipped:
        whisper_skipped = True
        print(
            f"{ULTRASINGER_HEAD} "
            f"{cyan_highlighted('Remote speech-to-text is on — found lyrics or the remote text make the notes; the local transcription only runs when neither can be aligned')}"
        )

    if not process_data.ignore_audio and not whisper_skipped:
        lyrics_lookup_result, llm_result = steps.transcribe_audio(process_data, settings)
        # Without --language, the language the transcription detected replaces
        # the video platform metadata and the fast detection
        if settings.language is None:
            _lang_source = "transcription"

    # Onset correction — snap note starts to audio onsets for better timing
    if not process_data.ignore_audio and not whisper_skipped and settings.onset_correction:
        steps.correct_onsets(process_data)

    # Split syllables into segments (skip when Whisper was skipped — no transcribed_data yet)
    if not process_data.ignore_audio and not whisper_skipped:
        steps.split_syllables(process_data)

    # Pitch audio
    process_data.pitched_data = steps.pitch_audio(process_data, settings)

    # Fill vocal gaps (skip when Whisper was skipped — no transcribed_data yet)
    if not process_data.ignore_audio and not whisper_skipped and settings.vocal_gap_fill:
        steps.fill_vocal_gaps(process_data)

    # Allowed keys for quantization
    allowed_notes_for_key = None
    if settings.quantize_to_key and not process_data.ignore_audio and detected_key is not None:
        allowed_notes_for_key = steps.get_allowed_notes_for_key(detected_key, detected_mode)

    # Create Midi_Segments
    reference_first_used = False
    if not process_data.ignore_audio:
        # Reference-Lyrics-First pipeline: use LRCLIB synced lyrics + forced alignment
        # when available (produces dramatically better lyrics coverage and timing)
        if process_data.synced_lyrics and not settings.disable_reference_lyrics:
            try:
                ref_language = process_data.media_info.language
                if not ref_language:
                    ref_language = "en"
                    print(
                        f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} "
                        f"Language unknown — falling back to English alignment model"
                    )
                ref_segments = steps.align_synced_lyrics(process_data, settings, ref_language, allowed_notes_for_key)
                if ref_segments:
                    process_data.midi_segments = ref_segments
                    reference_first_used = True
                    # Rebuild transcribed_data to match reference-derived segments
                    process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)
            except Exception as e:
                print(f"{ULTRASINGER_HEAD} Reference-first pipeline failed: {e}")
                process_data.record_failure("reference-first pipeline", e, "the standard pipeline")
                print(f"{ULTRASINGER_HEAD} Falling back to standard pipeline")
            if process_data.guessed_language:
                # The guess gave way to the transcription that checked the lyrics
                _lang_source = "transcription"
                _initial_language = process_data.guessed_language

        # Remote speech-to-text replaces the local transcription. It is asked
        # once, when no synced lyrics made the notes: its words give plain
        # lyrics their line times, and its text makes the notes when no
        # lyrics could be aligned (below)
        remote_transcription = None
        if not reference_first_used and remote_first:
            remote_transcription, _lang_source = steps.transcribe_remote(process_data, settings, _lang_source)
            _remote_stt_answer = "answered" if remote_transcription is not None else "failed"

        # Fallback: Plain lyrics alignment when no synced lyrics available.
        # The words of the transcription, or of a remote speech-to-text
        # provider that replaces it, give their lines times; there are none when the transcription was skipped
        # for synced lyrics found before it that failed to align. The text of
        # synced lyrics of another recording waits for these words: they place
        # its lines, and (those of the local transcription) sing what it does not have
        if (not reference_first_used and process_data.plain_lyrics and not settings.disable_reference_lyrics
                and not (process_data.synced_lyrics_other_recording and not process_data.transcription_words
                         and remote_transcription is None)):
            try:
                ref_language = process_data.media_info.language
                if not ref_language:
                    ref_language = "en"
                    print(
                        f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} "
                        f"Language unknown — falling back to English alignment model"
                    )
                plain_segments, plain_placement, remote_words = steps.align_plain_lyrics(
                    process_data, settings, ref_language, allowed_notes_for_key, remote_transcription)
                if plain_segments:
                    process_data.midi_segments = plain_segments
                    reference_first_used = True
                    _plain_lyrics_used = True
                    _plain_lyrics_placement = plain_placement
                    _remote_stt_words_used = remote_words and plain_placement.line_by_line
                    process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)
            except Exception as e:
                print(f"{ULTRASINGER_HEAD} Plain lyrics alignment failed: {e}")
                process_data.record_failure("plain lyrics alignment", e, "the standard pipeline")
                print(f"{ULTRASINGER_HEAD} Falling back to standard pipeline")

        # A remote text without word times, placed by the words of the local
        # transcription (it ran: no synced lyrics were found before it)
        if not reference_first_used and remote_text_only and not whisper_skipped:
            remote_segments, _remote_stt_answer, _lang_source = steps.notes_of_remote_text(
                process_data, settings, _lang_source, allowed_notes_for_key)
            if remote_segments:
                process_data.midi_segments = remote_segments
                reference_first_used = True
                _remote_stt_used = True
                process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)

        # Remote STT fallback: an external OpenAI-compatible speech-to-text
        # API supplies the text, which is then aligned locally via the exact
        # same wav2vec2 CTC path used for LRCLIB plain lyrics: each segment it
        # heard is a line, and its words give the lines their times. Its times
        # never make the notes themselves (see docs/remote-stt-design.md §2).
        # This lets GPU-less users skip local Whisper entirely.
        if not reference_first_used and remote_first:
            try:
                if remote_transcription is not None:
                    remote_segments = steps.align_remote_text(
                        process_data, settings, process_data.media_info.language or "en", allowed_notes_for_key,
                        remote_transcription)
                    if remote_segments:
                        process_data.midi_segments = remote_segments
                        reference_first_used = True
                        _remote_stt_used = True
                        process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)
                        print(
                            f"{ULTRASINGER_HEAD} "
                            f"{cyan_highlighted('Remote STT transcription aligned locally')}"
                        )
                    else:
                        print(f"{ULTRASINGER_HEAD} Remote STT alignment produced no segments — falling back")
                else:
                    print(f"{ULTRASINGER_HEAD} Remote STT unavailable — falling back to the local transcription")
            except Exception as e:
                print(f"{ULTRASINGER_HEAD} Remote STT failed: {e}")
                process_data.record_failure("remote speech-to-text alignment", e, "the local Whisper")
                print(f"{ULTRASINGER_HEAD} Falling back to local Whisper")

        if not reference_first_used:
            # If the transcription was skipped (synced lyrics found early, or a
            # remote speech-to-text provider that replaces it) but nothing could
            # be aligned, run it now
            if whisper_skipped:
                print(f"{ULTRASINGER_HEAD} Running Whisper as fallback")
                initial_language = process_data.media_info.language
                _initial_language = process_data.guessed_language or initial_language
                instead_before = process_data.lyrics_instead
                lyrics_lookup_result, llm_result = steps.transcribe_audio(process_data, settings)
                # whether its lookup replaced found lyrics that the singing does not have
                lyrics_replaced = process_data.lyrics_instead is not instead_before
                whisper_skipped = False
                if settings.language is None:
                    _lang_source = "transcription"

                # If Whisper detected a DIFFERENT language, retry the reference
                # pipeline with the corrected language.  This recovers from
                # fast-detect misidentification (e.g. "cy" -> "en") and still
                # delivers maximum quality from synced lyrics. Synced lyrics that
                # replaced found ones the singing does not have are aligned too.
                corrected_language = process_data.media_info.language
                language_corrected = bool(corrected_language) and corrected_language != initial_language
                if (process_data.synced_lyrics
                        and not settings.disable_reference_lyrics
                        and corrected_language
                        and (language_corrected or lyrics_replaced)):
                    if language_corrected:
                        print(
                            f"{ULTRASINGER_HEAD} Language corrected: "
                            f"{blue_highlighted(initial_language)} -> {blue_highlighted(corrected_language)} "
                            f"— retrying reference pipeline"
                        )
                    else:
                        print(f"{ULTRASINGER_HEAD} Aligning the synced lyrics that replaced the found ones")
                    try:
                        # (the synced lyrics may only have been found by the transcription's lookup)
                        ref_segments = steps.align_synced_lyrics(process_data, settings, corrected_language, allowed_notes_for_key)
                        if ref_segments:
                            process_data.midi_segments = ref_segments
                            reference_first_used = True
                            process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)
                            if language_corrected:
                                _reference_recovered = True
                                print(
                                    f"{ULTRASINGER_HEAD} "
                                    f"{cyan_highlighted('Reference pipeline recovered after language correction')}"
                                )
                    except Exception as e:
                        print(f"{ULTRASINGER_HEAD} Reference retry also failed: {e}")
                        process_data.record_failure("reference pipeline retry", e, "no retry")

                # The plain lyrics, else the text of remote speech-to-text, aligned
                # again in the corrected language: the plain lyrics now with the
                # words of the transcription; the remote answer is reused, the
                # audio is not sent again. The text of synced lyrics of another
                # recording waited for these words (also without a new language), as
                # did lyrics that replaced found ones the singing does not have
                other_recording_text = bool(process_data.synced_lyrics_other_recording and process_data.plain_lyrics)
                if (not reference_first_used
                        and not settings.disable_reference_lyrics
                        and (language_corrected or other_recording_text or lyrics_replaced)
                        and (process_data.plain_lyrics or remote_transcription is not None)):
                    plain_language = corrected_language or "en"
                    if language_corrected:
                        print(
                            f"{ULTRASINGER_HEAD} Aligning the "
                            f"{'plain lyrics' if process_data.plain_lyrics else 'remote text'} in the corrected "
                            f"language ({blue_highlighted(corrected_language)})"
                        )
                    elif lyrics_replaced:
                        print(f"{ULTRASINGER_HEAD} Aligning the lyrics that replaced the found ones with the words "
                              f"of the transcription")
                    else:
                        print(f"{ULTRASINGER_HEAD} Aligning the text of the lyrics with the words of the transcription")
                    try:
                        if process_data.plain_lyrics:
                            plain_segments, plain_placement, remote_words = steps.align_plain_lyrics(
                                process_data, settings, plain_language, allowed_notes_for_key, remote_transcription)
                            if plain_segments:
                                process_data.midi_segments = plain_segments
                                reference_first_used = True
                                _plain_lyrics_used = True
                                _plain_lyrics_placement = plain_placement
                                _remote_stt_words_used = remote_words and plain_placement.line_by_line
                        if not reference_first_used and remote_transcription is not None:
                            remote_segments = steps.align_remote_text(
                                process_data, settings, plain_language, allowed_notes_for_key, remote_transcription)
                            if remote_segments:
                                process_data.midi_segments = remote_segments
                                reference_first_used = True
                                _remote_stt_used = True
                                print(
                                    f"{ULTRASINGER_HEAD} "
                                    f"{cyan_highlighted('Remote STT transcription aligned locally')}"
                                )
                        if reference_first_used:
                            process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)
                            if language_corrected:
                                _reference_recovered = True
                                print(
                                    f"{ULTRASINGER_HEAD} "
                                    f"{cyan_highlighted('Lyrics alignment recovered after language correction')}"
                                )
                    except Exception as e:
                        print(f"{ULTRASINGER_HEAD} Lyrics alignment retry also failed: {e}")
                        process_data.record_failure("lyrics alignment retry", e, "no retry")

                # A remote text without word times, now that the transcription
                # ran for the synced lyrics that failed to align
                if not reference_first_used and remote_text_only and _remote_stt_answer is None:
                    remote_segments, _remote_stt_answer, _lang_source = steps.notes_of_remote_text(
                        process_data, settings, _lang_source, allowed_notes_for_key)
                    if remote_segments:
                        process_data.midi_segments = remote_segments
                        reference_first_used = True
                        _remote_stt_used = True
                        process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)

                # Run the intermediate steps we skipped (not for the notes of a
                # recovered reference pipeline: they are final, as in its first try)
                if not reference_first_used:
                    if settings.onset_correction:
                        steps.correct_onsets(process_data)
                    steps.split_syllables(process_data)
                    if settings.vocal_gap_fill:
                        steps.fill_vocal_gaps(process_data)

        # Notes from the transcription, unless the retry above recovered the
        # reference pipeline
        if not reference_first_used:
            if settings.pitch_notes:
                from modules.Pitcher.pitch_based_note_generator import (
                    create_midi_segments_from_pitch,
                    fill_lyrics_from_reference,
                )
                process_data.midi_segments = create_midi_segments_from_pitch(
                    process_data.pitched_data,
                    process_data.transcribed_data,
                    allowed_notes_for_key,
                )
                # Fill remaining ~ placeholders with LRCLIB reference lyrics
                if process_data.plain_lyrics:
                    process_data.midi_segments = fill_lyrics_from_reference(
                        process_data.midi_segments,
                        process_data.transcribed_data,
                        process_data.plain_lyrics,
                    )
                # Rebuild transcribed_data to match pitch-derived midi_segments 1:1
                # (downstream merge_syllable_segments requires same length)
                process_data.transcribed_data = steps.transcribed_data_of(process_data.midi_segments)
            else:
                process_data.midi_segments = steps.create_midi_segments_from_transcribed_data(
                    process_data.transcribed_data,
                    process_data.pitched_data,
                    allowed_notes_for_key
                )
    else:
        process_data.midi_segments = steps.create_repitched_midi_segments_from_ultrastar_txt(process_data.pitched_data,
                                                                                       process_data.parsed_file)

    if process_data.ignore_audio:
        source = LyricsSource.UPLOADED_NOTES
    elif not reference_first_used:
        source = LyricsSource.TRANSCRIPTION
    elif _remote_stt_used:
        source = LyricsSource.REMOTE_STT
    elif _plain_lyrics_used:
        source = LyricsSource.PLAIN_LYRICS
    else:
        source = LyricsSource.SYNCED_LYRICS
    return LyricsPlacement(
        source=source,
        reference_first_used=reference_first_used,
        whisper_skipped=whisper_skipped,
        lang_source=_lang_source,
        initial_language=_initial_language,
        reference_recovered=_reference_recovered,
        remote_stt_used=_remote_stt_used,
        remote_stt_words_used=_remote_stt_words_used,
        remote_stt_answer=_remote_stt_answer,
        plain_lyrics_used=_plain_lyrics_used,
        plain_lyrics_placement=_plain_lyrics_placement,
        lyrics_lookup_result=lyrics_lookup_result,
        llm_result=llm_result,
    )
