"""The language badge of a finished queue item names the pipeline that made the notes."""

import os
import unittest

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from src.gui.models import QueueItem
from src.gui.widgets.queue_list import QueueItemWidget

_app = QApplication.instance() or QApplication([])


class TestPipelineInLanguageBadge(unittest.TestCase):
    def _tooltip(self, pipeline):
        item = QueueItem(input_source="https://example.com/video", input_type="url",
                         title="Song Title", status="done")
        widget = QueueItemWidget(item)
        widget.set_result_info({"language": "en", "pipeline": pipeline, "lyrics_source": "plain"})
        return widget._lang_badge.toolTip()

    def test_pipeline_names(self):
        for pipeline, name in (("reference", "Reference"), ("plain", "Plain lyrics alignment"),
                               ("remote", "Remote speech-to-text"), ("whisper", "Transcription")):
            with self.subTest(pipeline=pipeline):
                self.assertIn(f"Pipeline: {name}", self._tooltip(pipeline))


class TestFailuresLabel(unittest.TestCase):
    def _widget(self, **info):
        item = QueueItem(input_source="https://example.com/video", input_type="url",
                         title="Song Title", status="done")
        widget = QueueItemWidget(item)
        widget.set_result_info({"language": "en", "pipeline": "whisper", "lyrics_source": "transcribed", **info})
        return widget

    def test_hidden_without_failures(self):
        self.assertTrue(self._widget()._failures_label.isHidden())

    def test_count_and_lines_in_the_tooltip(self):
        label = self._widget(failures=2, failure_lines=["a: b -> c", "d: e -> f"])._failures_label
        self.assertFalse(label.isHidden())
        self.assertEqual(label.text(), "\u26A0 2")
        self.assertIn("2 steps failed", label.toolTip())
        self.assertIn("a: b -> c\nd: e -> f", label.toolTip())


class TestConvertedOnAnotherPc(unittest.TestCase):
    def test_the_tooltip_of_the_song_names_the_pc_of_the_last_conversion(self):
        item = QueueItem(input_source="https://example.com/video", input_type="url",
                         title="Song Title", status="done")
        widget = QueueItemWidget(item)
        here = widget.toolTip()
        info = {"language": "en", "pipeline": "whisper", "lyrics_source": "transcribed"}
        widget.set_result_info({**info, "converted_on": "my-pc"})
        widget.set_shown_title("Song Title")
        self.assertEqual(widget.toolTip(), f"{here}\nConverted on my-pc")
        widget.set_result_info(info)
        self.assertEqual(widget.toolTip(), here)


class TestLyricsOfAnotherVersion(unittest.TestCase):
    """Lyrics of a version much shorter than the audio (a live one) get their own label."""

    def test_label_and_tooltip_name_the_lengths(self):
        item = QueueItem(input_source="https://example.com/video", input_type="url",
                         title="Song Title", status="done")
        widget = QueueItemWidget(item)
        widget.set_result_info({"language": "en", "pipeline": "reference", "lyrics_source": "other version",
                                "lyrics_length_s": 245, "audio_length_s": 391})
        self.assertEqual(widget._lyrics_label.text(), "Lyrics of a 4:05 version")
        self.assertIn("245 s long, the audio 391 s", widget._lang_badge.toolTip())


if __name__ == "__main__":
    unittest.main()
