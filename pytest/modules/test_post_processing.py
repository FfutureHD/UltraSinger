import dataclasses
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from modules import post_processing
from modules.Midi.MidiSegment import MidiSegment
from modules.post_processing import (
    POST_PROCESSING_PASSES,
    PostProcessing,
    PostProcessingPass,
    PostProcessingSteps,
    post_process,
)
from Settings import Settings

PASS_ORDER = [
    "pitch_change_split", "global_octave", "octave_outliers", "octave_snap", "octave_consistency",
    "vocal_center", "octave_shift", "merge_syllables", "freestyle", "refine_from_vocal", "ptakf_refit",
    "steady_pitch", "vocal_runs", "clear_steps", "pitch_context", "held_note_joining",
    "golden_notes",
]


def _steps(**overrides) -> PostProcessingSteps:
    steps = PostProcessingSteps(**{f.name: MagicMock(name=f.name) for f in dataclasses.fields(PostProcessingSteps)})
    steps.octave_consistency_wanted.return_value = False
    steps.held_note_joining_wanted.side_effect = lambda setting, ignore_audio: setting and not ignore_audio
    steps.merge_syllable_segments.side_effect = lambda notes, words, bpm, preserve_syllables: (notes, words)
    for name, value in overrides.items():
        setattr(steps, name, value)
    return steps


def _settings(**values) -> Settings:
    settings = Settings()
    defaults = dict(use_separated_vocal=True, pitch_change_split=False, pitch_notes=False,
                    octave_snap=False, vocal_center_correction=False, octave_shift=None, freestyle_detection=False,
                    refine_from_vocal=False, ptakf_refit=False, vocal_runs_as_notes=False, pitch_context="off",
                    join_held_repeats=False, golden_notes=False)
    for name, value in {**defaults, **values}.items():
        setattr(settings, name, value)
    return settings


def _job(settings=None, steps=None, ignore_audio=False, **values) -> PostProcessing:
    data = SimpleNamespace(
        ignore_audio=ignore_audio, midi_segments=["note"], transcribed_data=["word"], pitched_data="pitched",
        media_info=SimpleNamespace(bpm=120.0, language="en"),
        process_data_paths=SimpleNamespace(vocals_audio_file_path="vocals.wav", whisper_audio_path="whisper.wav"),
    )
    return PostProcessing(**{
        **dict(process_data=data, settings=settings or _settings(), steps=steps or _steps(),
               reference_first_used=False, model_segmentation_used=False, note_pitch_audio="vocals.wav"),
        **values,
    })


class TestOrder(unittest.TestCase):
    def test_the_passes_in_their_order(self):
        self.assertEqual(PASS_ORDER, [one.name for one in POST_PROCESSING_PASSES])

    def test_every_skippable_pass_says_why(self):
        always = {"global_octave", "octave_outliers"}
        for one in POST_PROCESSING_PASSES:
            if one.name not in always:
                self.assertTrue(one.skip_reason, one.name)

    def test_the_passes_that_ran_in_the_order_they_ran(self):
        order = []
        passes = [PostProcessingPass(name, lambda job: True, lambda job, name=name: order.append(name), "")
                  for name in ("b", "a", "c")]
        job = post_process(_job(), passes)
        self.assertEqual(["b", "a", "c"], order)
        self.assertEqual(["b", "a", "c"], job.ran)

    def test_a_pass_that_does_not_apply_tells_why(self):
        passes = [PostProcessingPass("a", lambda job: False, MagicMock(), "off")]
        job = post_process(_job(), passes)
        self.assertEqual([], job.ran)
        self.assertEqual({"a": "off"}, job.skipped)
        passes[0].run.assert_not_called()


class TestConditions(unittest.TestCase):
    def _ran(self, **kwargs):
        steps = kwargs.pop("steps", None) or _steps()
        settings = _settings(**kwargs.pop("settings", {}))
        # (the notes are stand-ins, without a pitch to measure)
        # the passes call into the model modules: only their conditions are of interest here
        with patch.multiple(post_processing, **{
            name: MagicMock(side_effect=lambda notes, *a, **k: notes) for name in (
                "correct_global_octave", "correct_octave_outliers", "snap_isolated_octave_spikes",
                "enforce_octave_consistency", "correct_vocal_center", "apply_octave_shift")
        }, segment_midis=MagicMock(return_value=[60])), patch.object(post_processing, "split_notes_and_words_at_pitch_changes",
                         side_effect=lambda notes, words, pitched: (notes, words)):
            return post_process(_job(settings, steps, **kwargs), self._cheap(POST_PROCESSING_PASSES)).ran

    @staticmethod
    def _cheap(passes):
        """The same conditions, with the work of the model passes left out."""
        light = {"freestyle", "refine_from_vocal", "ptakf_refit", "steady_pitch", "vocal_runs", "clear_steps",
                 "pitch_context", "held_note_joining", "golden_notes"}
        return [dataclasses.replace(one, run=lambda job: None) if one.name in light else one for one in passes]

    def test_by_default_only_the_octave_passes_and_the_merge(self):
        self.assertEqual(["global_octave", "octave_outliers", "merge_syllables"], self._ran())

    def test_notes_that_are_not_one_per_word_are_not_merged_or_split(self):
        for name, values in (("reference lyrics", dict(reference_first_used=True)),
                             ("the segmentation model", dict(model_segmentation_used=True)),
                             ("pitch notes", dict(settings=dict(pitch_notes=True))),
                             ("no audio", dict(ignore_audio=True))):
            with self.subTest(name):
                ran = self._ran(**dict(values, settings={**values.get("settings", {}), "pitch_change_split": True}))
                self.assertNotIn("merge_syllables", ran)
                self.assertNotIn("pitch_change_split", ran)

    def test_the_pitch_change_split_comes_first(self):
        ran = self._ran(settings=dict(pitch_change_split=True))
        self.assertEqual(["pitch_change_split", "global_octave"], ran[:2])

    def test_the_octave_shift_runs_when_it_is_zero(self):
        self.assertIn("octave_shift", self._ran(settings=dict(octave_shift=0)))

    def test_the_octave_consistency_asks_the_helper(self):
        steps = _steps()
        steps.octave_consistency_wanted.return_value = True
        self.assertIn("octave_consistency", self._ran(steps=steps))
        steps.octave_consistency_wanted.assert_called_with(None, False)

    def test_the_octave_consistency_knows_where_the_notes_were_measured(self):
        """Before the outlier pass moved single notes, so that a held tone keeps one octave."""
        def note(name, start):
            return MidiSegment(note=name, start=start, end=start + 0.5, word="la")
        steps = _steps()
        steps.octave_consistency_wanted.return_value = True
        job = _job(steps=steps, model_segmentation_used=True)
        measured = [note("E5", 0.0), note("E5", 0.5), note("C6", 1.0), note("A#5", 1.5), note("A5", 2.0),
                    note("G5", 2.5), note("G5", 3.0)]
        moved = [dataclasses.replace(one) for one in measured]
        moved[2].note = "C5"  # the long note an octave below the tone it holds
        job.process_data.midi_segments = measured
        wanted = {"global_octave", "octave_outliers", "octave_consistency"}
        with patch.object(post_processing, "correct_global_octave", side_effect=lambda notes: notes), \
                patch.object(post_processing, "correct_octave_outliers", return_value=moved):
            post_process(job, [one for one in POST_PROCESSING_PASSES if one.name in wanted])
        self.assertEqual([84, 82, 81], job.measured_midis[2:5])
        self.assertEqual("C6", job.process_data.midi_segments[2].note)

    def test_passes_that_compare_with_the_singing_need_separated_vocals(self):
        wanted = dict(freestyle_detection=True, refine_from_vocal=True, ptakf_refit=True,
                      vocal_runs_as_notes=True)
        on_vocals = self._ran(settings=wanted)
        for name in ("freestyle", "refine_from_vocal", "ptakf_refit", "vocal_runs"):
            self.assertIn(name, on_vocals)
        for settings, values in ((dict(use_separated_vocal=False), {}), ({}, dict(ignore_audio=True))):
            ran = self._ran(settings={**wanted, **settings}, **values)
            for name in ("freestyle", "refine_from_vocal", "ptakf_refit", "vocal_runs"):
                self.assertNotIn(name, ran)

    def test_freestyle_needs_a_vocal_stem(self):
        job = _job(_settings(freestyle_detection=True))
        job.process_data.process_data_paths.vocals_audio_file_path = None
        freestyle = next(one for one in POST_PROCESSING_PASSES if one.name == "freestyle")
        self.assertFalse(freestyle.applies(job))

    def test_steady_pitch_and_clear_steps_are_for_words_on_vocals(self):
        settings = dict(refine_from_vocal=True, refine_pitch=True, pitch_change_split=True)
        ran = self._ran(settings=settings)
        self.assertIn("steady_pitch", ran)
        self.assertIn("clear_steps", ran)
        for values in (dict(model_segmentation_used=True), dict(settings={**settings, "ptakf_refit": True}),
                       dict(settings={**settings, "pitch_notes": True})):
            ran = self._ran(**{"settings": settings, **values})
            self.assertNotIn("steady_pitch", ran)
            self.assertNotIn("clear_steps", ran)

    def test_the_clear_steps_are_for_notes_that_the_vocal_runs_did_not_split(self):
        ran = self._ran(settings=dict(pitch_change_split=True, vocal_runs_as_notes=True))
        self.assertIn("vocal_runs", ran)
        self.assertNotIn("clear_steps", ran)

    def test_the_pitch_context_the_joined_holds_and_the_golden_notes_come_last(self):
        ran = self._ran(settings=dict(pitch_context="strong", golden_notes=True, refine_from_vocal=True,
                                      ptakf_refit=True, vocal_runs_as_notes=True, join_held_repeats=True))
        self.assertEqual(["pitch_context", "held_note_joining", "golden_notes"], ran[-3:])

    def test_held_notes_are_joined_when_asked_for_and_not_in_a_re_pitch(self):
        self.assertIn("held_note_joining", self._ran(settings=dict(join_held_repeats=True)))
        self.assertNotIn("held_note_joining", self._ran(settings=dict(join_held_repeats=False)))
        self.assertNotIn("held_note_joining", self._ran(settings=dict(join_held_repeats=True), ignore_audio=True))


class TestWork(unittest.TestCase):
    def test_the_pitch_context_gets_the_state_of_the_run(self):
        steps = _steps()
        steps.note_pitches_from_context.return_value = "result"
        job = _job(_settings(pitch_context="strong"), steps, model_segmentation_used=True, notes_refit=True)
        post_process(job, [next(one for one in POST_PROCESSING_PASSES if one.name == "pitch_context")])
        steps.note_pitches_from_context.assert_called_once_with(job.process_data, job.settings, "vocals.wav", True, True)
        self.assertEqual("result", job.pitch_context_result)

    def test_the_refit_tells_whether_it_made_the_notes(self):
        refit = next(one for one in POST_PROCESSING_PASSES if one.name == "ptakf_refit")
        for result_is_new in (True, False):
            with self.subTest(new=result_is_new), patch(
                    "modules.Refinement.ptakf_refit.refit_notes_ptakf",
                    side_effect=lambda notes, **k: ["new"] if result_is_new else notes):
                job = _job(_settings(ptakf_refit=True))
                refit.run(job)
                self.assertEqual(result_is_new, job.notes_refit)

    def test_the_merge_replaces_the_notes_and_the_words(self):
        steps = _steps()
        steps.merge_syllable_segments.side_effect = lambda notes, words, bpm, preserve_syllables: (["m"], ["w"])
        job = _job(steps=steps)
        merge = next(one for one in POST_PROCESSING_PASSES if one.name == "merge_syllables")
        merge.run(job)
        self.assertEqual((["m"], ["w"]), (job.process_data.midi_segments, job.process_data.transcribed_data))

    def test_the_refinement_takes_its_onsets_from_the_whisper_audio_without_a_vocal_stem(self):
        job = _job(_settings(refine_from_vocal=True))
        job.process_data.process_data_paths.vocals_audio_file_path = None
        refine = next(one for one in POST_PROCESSING_PASSES if one.name == "refine_from_vocal")
        with patch("modules.Refinement.refine_from_vocal.refine_notes", return_value=["r"]) as refine_notes:
            refine.run(job)
        self.assertEqual("whisper.wav", refine_notes.call_args.kwargs["onset_audio_path"])
        self.assertEqual(["r"], job.process_data.midi_segments)


if __name__ == "__main__":
    unittest.main()
