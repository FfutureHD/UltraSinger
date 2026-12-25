"""What is done to the notes once they are made: octave corrections, merge, freestyle,
refinement, refit, vocal runs, pitch context, joined holds, golden notes.

The passes of ``UltraSinger.run()`` moved here, as one list in today's order, each a
condition and a function. The helpers that stay in ``UltraSinger`` are handed in as
``PostProcessingSteps`` (looked up when ``run()`` runs, so a patched helper applies)."""
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from modules.Midi.midi_creator import (
    apply_octave_shift,
    correct_global_octave,
    correct_octave_outliers,
    correct_vocal_center,
    enforce_octave_consistency,
    segment_midis,
    join_held_repeats,
    snap_isolated_octave_spikes,
)
from modules.Pitcher.pitch_change_splitter import split_notes_and_words_at_pitch_changes
from modules.Pitcher.pitch_context import STRENGTH_OFF as PITCH_CONTEXT_OFF


@dataclass
class PostProcessingSteps:
    """The helpers of ``UltraSinger`` that the passes call."""
    stem_pitch_track: Callable
    note_pitches_from_context: Callable
    merge_syllable_segments: Callable
    octave_consistency_wanted: Callable
    timing_pass_wanted: Callable
    held_note_joining_wanted: Callable


@dataclass
class PostProcessing:
    """What the passes work on, and what they found out; the notes themselves are
    ``process_data.midi_segments``."""
    process_data: Any
    settings: Any
    steps: PostProcessingSteps
    reference_first_used: bool
    model_segmentation_used: bool
    note_pitch_audio: Optional[str]  # the audio the note pitches come from
    pitch_frames: Any = None  # the ptAKF pitch frames of that audio, when computed
    fallback_audio: Optional[str] = None  # the full vocal stem, when the notes' audio is the lead stem
    fallback_frames: Any = None
    measured_midis: Any = None  # where the notes were measured, for the notes of a held tone
    notes_refit: bool = False  # whether the refit made the notes that are there now
    pitch_context_result: Any = None
    ran: list = field(default_factory=list)  # the names of the passes that ran, in order
    skipped: dict = field(default_factory=dict)  # name -> why a pass did not run

    @property
    def vocal_stem(self) -> Optional[str]:
        return self.process_data.process_data_paths.vocals_audio_file_path

    @property
    def on_vocals(self) -> bool:
        """Whether the notes can be compared with isolated vocals."""
        return not self.process_data.ignore_audio and self.settings.use_separated_vocal

    @property
    def word_notes_on_vocals(self) -> bool:
        """Notes made from words, to be compared with isolated vocals: not the notes of
        the segmentation model (they have their pitch from the vocal stem already), nor
        the score-first chart of the ptAKF refit (its pitches are meant to be the ones the
        games' pitch detection hears), nor notes made from the pitch contour."""
        return (self.on_vocals and not self.model_segmentation_used
                and not self.settings.ptakf_refit and not self.settings.pitch_notes)

    @property
    def segmented_by_words(self) -> bool:
        """Whether notes still are one per word or syllable: not made from reference
        lyrics, the pitch contour or the segmentation model, which segment by pitch."""
        return (not self.process_data.ignore_audio and not self.reference_first_used
                and not self.settings.pitch_notes and not self.model_segmentation_used)


@dataclass
class PostProcessingPass:
    """One pass: it runs when ``applies`` says so, else ``skip_reason`` is why not."""
    name: str
    applies: Callable[[PostProcessing], bool]
    run: Callable[[PostProcessing], None]
    skip_reason: str


def _split_at_pitch_changes(job: PostProcessing) -> None:
    data = job.process_data
    # The transcribed syllables are split along: the merge below pairs them with the
    # notes by index.
    data.midi_segments, data.transcribed_data = split_notes_and_words_at_pitch_changes(
        data.midi_segments, data.transcribed_data, data.pitched_data
    )


def _correct_global_octave(job: PostProcessing) -> None:
    """Correct global octave shift (e.g. sub-harmonic detection)."""
    job.process_data.midi_segments = correct_global_octave(job.process_data.midi_segments)
    # (for the octave consistency pass, see enforce_octave_consistency)
    job.measured_midis = segment_midis(job.process_data.midi_segments)


def _correct_octave_outliers(job: PostProcessing) -> None:
    """Correct local octave outliers (whole phrases, so a run into the low or high end
    of a wide-range song is not folded toward its middle; model notes are compared only
    with the notes up to the next rest)."""
    job.process_data.midi_segments = correct_octave_outliers(
        job.process_data.midi_segments, phrase_aware=job.model_segmentation_used
    )


def _snap_octave_spikes(job: PostProcessing) -> None:
    """Fold isolated single-note octave spikes onto the melody."""
    job.process_data.midi_segments = snap_isolated_octave_spikes(job.process_data.midi_segments)


def _octave_consistency(job: PostProcessing) -> None:
    """Per-note Viterbi octave assignment for a consistent melody line."""
    job.process_data.midi_segments = enforce_octave_consistency(
        job.process_data.midi_segments, measured=job.measured_midis)


def _correct_vocal_center(job: PostProcessing) -> None:
    """Safety-net: shift notes toward vocal centre if still concentrated outside the
    expected range (catches 100%-consistent wrong-octave)."""
    job.process_data.midi_segments = correct_vocal_center(job.process_data.midi_segments)


def _octave_shift(job: PostProcessing) -> None:
    """Apply manual octave shift (after automatic correction, so user gets final say)."""
    job.process_data.midi_segments = apply_octave_shift(
        job.process_data.midi_segments, job.settings.octave_shift)


def _merge_syllables(job: PostProcessing) -> None:
    data = job.process_data
    data.midi_segments, data.transcribed_data = job.steps.merge_syllable_segments(
        data.midi_segments,
        data.transcribed_data,
        data.media_info.bpm,
        preserve_syllables=job.settings.syllable_split,
    )


def _mark_freestyle(job: PostProcessing) -> None:
    from modules.Pitcher.unpitched_notes import mark_unpitched_notes

    data = job.process_data
    data.midi_segments = mark_unpitched_notes(
        data.midi_segments, job.steps.stem_pitch_track(data, job.settings, job.vocal_stem), job.vocal_stem,
        as_rap=job.settings.unpitched_as_rap,
    )


def _refine_from_vocal(job: PostProcessing) -> None:
    from modules.Refinement.refine_from_vocal import refine_notes

    settings, data, model = job.settings, job.process_data, job.model_segmentation_used
    # NOTE: skipping this phase's pitch correction when ptakf_refit is
    # enabled (since refit overwrites all pitches anyway) was measured
    # and rejected — see refine_gap_enabled docstring in
    # refine_from_vocal.refine_notes for why the two phases are kept
    # independently controllable regardless.
    data.midi_segments = refine_notes(
        midi_segments=data.midi_segments,
        pitched_data=data.pitched_data,
        vocal_audio_path=job.note_pitch_audio,
        bpm=data.media_info.bpm,
        refine_pitch_enabled=settings.refine_pitch,
        refine_timing_enabled=job.steps.timing_pass_wanted(settings.refine_timing, model),
        refine_gap_enabled=job.steps.timing_pass_wanted(settings.refine_gap, model),
        timing_threshold_ms=settings.refine_timing_threshold,
        hit_ratio_threshold=settings.refine_hit_ratio,
        pitch_frames=job.pitch_frames,
        fallback_audio_path=job.fallback_audio,
        fallback_pitch_frames=job.fallback_frames,
        # note boundaries come from the full vocal stem, so do their onsets
        onset_audio_path=job.vocal_stem or data.process_data_paths.whisper_audio_path,
    )


def _refit_to_ptakf(job: PostProcessing) -> None:
    from modules.Refinement.ptakf_refit import refit_notes_ptakf

    settings, data = job.settings, job.process_data
    refit_segments = refit_notes_ptakf(
        data.midi_segments,
        vocal_audio_path=job.note_pitch_audio,
        bpm=data.media_info.bpm,
        min_note_ms=settings.ptakf_refit_min_note_ms,
        fill=settings.ptakf_refit_fill,
        fill_min_ms=settings.ptakf_refit_fill_min_ms,
        language=data.media_info.language,
        pitch_frames=job.pitch_frames,
    )
    # The refit fails open: when it cannot run (its package is missing, the
    # notes do not match the chart it parses, any error) it hands back the
    # very list it was given; new notes come in a new list
    job.notes_refit = refit_segments is not data.midi_segments
    data.midi_segments = refit_segments


def _follow_steady_pitch(job: PostProcessing) -> None:
    from modules.Pitcher.steady_pitch import follow_steady_sung_pitch

    data = job.process_data
    data.midi_segments = follow_steady_sung_pitch(
        data.midi_segments, job.steps.stem_pitch_track(data, job.settings, job.note_pitch_audio)
    )


def _split_at_vocal_runs(job: PostProcessing) -> None:
    from modules.Pitcher.vocal_runs import split_notes_at_vocal_runs

    settings, data = job.settings, job.process_data
    data.midi_segments = split_notes_at_vocal_runs(
        data.midi_segments,
        job.steps.stem_pitch_track(data, job.settings, job.note_pitch_audio),
        bpm=data.media_info.bpm,
        # like the other notes, flips only go to the key when notes are quantized to it
        music_key=data.media_info.music_key if settings.quantize_to_key else None,
        threshold=settings.vocal_runs_threshold,
    )


def _split_at_clear_steps(job: PostProcessing) -> None:
    from modules.Pitcher.vocal_runs import split_notes_at_clear_steps

    data = job.process_data
    data.midi_segments = split_notes_at_clear_steps(
        data.midi_segments,
        job.steps.stem_pitch_track(data, job.settings, job.note_pitch_audio),
        bpm=data.media_info.bpm,
    )


def _pitches_from_context(job: PostProcessing) -> None:
    job.pitch_context_result = job.steps.note_pitches_from_context(
        job.process_data, job.settings, job.note_pitch_audio, job.model_segmentation_used, job.notes_refit)


def _join_held_repeats(job: PostProcessing) -> None:
    data = job.process_data
    data.midi_segments, _ = join_held_repeats(data.midi_segments)


def _mark_golden_notes(job: PostProcessing) -> None:
    from modules.Ultrastar.golden_notes import mark_golden_notes

    data = job.process_data
    data.midi_segments = mark_golden_notes(
        data.midi_segments,
        bpm=data.media_info.bpm,
        pitched_data=data.pitched_data,
    )


def _vocal_runs_wanted(job: PostProcessing) -> bool:
    return bool(job.settings.vocal_runs_as_notes and job.on_vocals)


POST_PROCESSING_PASSES = [
    # Notes of words are split at pitch changes (melismas, runs); reference lyrics,
    # pitch notes and the segmentation model already handle pitch segmentation
    PostProcessingPass(
        "pitch_change_split",
        lambda job: bool(job.settings.pitch_change_split and job.segmented_by_words),
        _split_at_pitch_changes,
        "off, or the notes are not made one per word"),
    PostProcessingPass("global_octave", lambda job: True, _correct_global_octave, ""),
    PostProcessingPass("octave_outliers", lambda job: True, _correct_octave_outliers, ""),
    PostProcessingPass(
        "octave_snap", lambda job: bool(job.settings.octave_snap), _snap_octave_spikes,
        "not asked for (--octave_snap)"),
    PostProcessingPass(
        "octave_consistency",
        lambda job: bool(job.steps.octave_consistency_wanted(
            job.settings.octave_consistency, job.model_segmentation_used)),
        _octave_consistency,
        "off, or on by default only for the notes of the segmentation model"),
    PostProcessingPass(
        "vocal_center", lambda job: bool(job.settings.vocal_center_correction),
        _correct_vocal_center, "off"),
    PostProcessingPass(
        "octave_shift", lambda job: job.settings.octave_shift is not None, _octave_shift,
        "not asked for (--octave_shift)"),
    # Notes that are one per word or syllable are merged; the others are segmented right
    PostProcessingPass(
        "merge_syllables", lambda job: job.segmented_by_words, _merge_syllables,
        "the notes are not made one per word"),
    # Notes sung without a pitch (harsh vocals, shouting, whispering) become freestyle
    # notes (rap notes with --unpitched_as_rap, which the passes below leave as they
    # leave freestyle notes). Before the passes below that compare the notes with the
    # singing: a note without a pitch has nothing to be compared with. In the full
    # vocal stem, also when the note pitches come from the lead vocal: several voices
    # at once are told from a scream by their partials, and the lead stem drops singing
    # it takes for backing. Only on isolated vocals (in the full mix the instruments
    # have the pitch).
    PostProcessingPass(
        "freestyle",
        lambda job: bool(job.settings.freestyle_detection and job.on_vocals and job.vocal_stem),
        _mark_freestyle,
        "off, or no separated vocals"),
    # Only meaningful against isolated vocals: without separation the processing audio
    # is the full mix, and correcting notes toward what ptAKF hears in the full mix
    # would damage the chart.
    PostProcessingPass(
        "refine_from_vocal",
        lambda job: bool(job.settings.refine_from_vocal and job.on_vocals),
        _refine_from_vocal,
        "off, or no separated vocals"),
    # Rebuilds note boundaries and pitches from the scorer's own detector (score-first
    # chart); same vocal-only rule
    PostProcessingPass(
        "ptakf_refit",
        lambda job: bool(job.settings.ptakf_refit and job.on_vocals),
        _refit_to_ptakf,
        "off, or no separated vocals"),
    # A note made from a word that is charted beside the pitch the singing clearly
    # stays on takes that pitch. After the refinement, which can move a note to a tone
    # the games' pitch detection mishears.
    PostProcessingPass(
        "steady_pitch",
        lambda job: bool(job.word_notes_on_vocals and job.settings.refine_from_vocal
                         and job.settings.refine_pitch),
        _follow_steady_pitch,
        "the refinement of the pitch is off, or the pitches are not those of words on vocals"),
    # Vocal runs, riffs and acrobatics as notes: a note is split where the singing
    # settles on another pitch or briefly flips to one and back, on the final note
    # boundaries and pitches; before the golden notes, which pick from the notes that
    # are left held. Only on isolated vocals (in the full mix an instrument line would
    # pass for a run), and in the pitch track of the stem the note pitches come from
    # (a backing voice is no run).
    PostProcessingPass(
        "vocal_runs", _vocal_runs_wanted, _split_at_vocal_runs,
        "not asked for (--vocal_runs_as_notes), or no separated vocals"),
    # Without the option, only the clearest steps, and only in notes made from words
    # (as the steady sung pitch above): the pitch-change split of these notes works in
    # the pitch of the denoised vocal and misses steps that professional charts have as
    # notes of their own. The notes of the segmentation model have them already.
    PostProcessingPass(
        "clear_steps",
        lambda job: bool(not _vocal_runs_wanted(job) and job.word_notes_on_vocals
                         and job.settings.pitch_change_split),
        _split_at_clear_steps,
        "the vocal runs were made, or the pitch-change split is off, or the notes are not words on vocals"),
    # A trained model moves single notes of the segmentation model by up to two
    # semitones, from the pitch that was sung to the pitch a hand-made chart would
    # write. The last step that changes pitches: after the octave steps, the refinement
    # and the split at vocal runs, before the golden notes, the chart and the game score.
    PostProcessingPass(
        "pitch_context",
        lambda job: job.settings.pitch_context != PITCH_CONTEXT_OFF,
        _pitches_from_context,
        "off"),
    # A "~" that repeats the pitch of the note before it without a rest only cuts one
    # sung tone in two: joined to that note, on the final pitches
    PostProcessingPass(
        "held_note_joining",
        lambda job: bool(job.steps.held_note_joining_wanted(
            job.settings.join_held_repeats, job.process_data.ignore_audio)),
        _join_held_repeats,
        "off, or an UltraStar txt is re-pitched (its notes must stay as many)"),
    # Long held notes the singing stays on, spread over the song, as golden ("*") bonus
    # notes. Last, on the final note boundaries and pitches, so no later pass overwrites it.
    PostProcessingPass(
        "golden_notes", lambda job: bool(job.settings.golden_notes), _mark_golden_notes,
        "not asked for (--golden_notes)"),
]


def post_process(job: PostProcessing, passes=None) -> PostProcessing:
    """Runs the passes in order on ``job.process_data.midi_segments``; ``job.ran`` and
    ``job.skipped`` tell what was done."""
    for one in POST_PROCESSING_PASSES if passes is None else passes:
        if one.applies(job):
            one.run(job)
            job.ran.append(one.name)
        else:
            job.skipped[one.name] = one.skip_reason
    return job
