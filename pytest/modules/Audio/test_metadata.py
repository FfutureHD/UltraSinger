"""Tests for metadata reader and writer modules."""

import base64
import io
import os
import tempfile
import unittest

import mutagen
import pytest
from mutagen.flac import Picture
from mutagen.id3 import APIC
from mutagen.mp4 import MP4Cover
from PIL import Image
from pydub.generators import Sine

from src.modules.Audio.metadata_reader import read_media_metadata, read_media_pictures, format_display_title


class TestMetadataReader(unittest.TestCase):
    def test_nonexistent_file(self):
        result = read_media_metadata("/nonexistent/path.mp3")
        self.assertIsNone(result["title"])
        self.assertIsNone(result["artist"])

    def test_empty_path(self):
        result = read_media_metadata("")
        self.assertIsNone(result["title"])

    def test_none_path(self):
        result = read_media_metadata(None)
        self.assertIsNone(result["title"])

    def test_format_display_title_both(self):
        meta = {"artist": "TestArtist", "title": "TestSong"}
        self.assertEqual(format_display_title(meta), "TestArtist - TestSong")

    def test_format_display_title_only_title(self):
        meta = {"artist": None, "title": "TestSong"}
        self.assertEqual(format_display_title(meta), "TestSong")

    def test_format_display_title_only_artist(self):
        meta = {"artist": "TestArtist", "title": None}
        self.assertEqual(format_display_title(meta), "TestArtist")

    def test_format_display_title_fallback(self):
        meta = {"artist": None, "title": None}
        self.assertEqual(format_display_title(meta, "fallback"), "fallback")


class TestMetadataWriter(unittest.TestCase):
    def test_write_unsupported_format(self):
        from src.modules.Audio.metadata_writer import write_metadata_to_audio
        with tempfile.NamedTemporaryFile(suffix=".xyz", delete=False) as f:
            f.write(b"not audio")
            path = f.name
        try:
            result = write_metadata_to_audio(path, title="Test")
            self.assertFalse(result)
        finally:
            os.unlink(path)

    def test_write_nonexistent_file(self):
        from src.modules.Audio.metadata_writer import write_metadata_to_audio
        result = write_metadata_to_audio("/nonexistent/file.mp3", title="Test")
        self.assertFalse(result)

    def test_roundtrip_mp3(self):
        """Write and read back MP3 tags."""
        try:
            from pydub import AudioSegment
            from pydub.generators import Sine
        except ImportError:
            self.skipTest("pydub not available")

        from src.modules.Audio.metadata_writer import write_metadata_to_audio

        # Create a minimal MP3
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            path = f.name

        try:
            tone = Sine(440).to_audio_segment(duration=500)
            tone.export(path, format="mp3")

            # Write tags
            success = write_metadata_to_audio(
                path, title="TestTitle", artist="TestArtist",
                year="2024", genre="Rock",
            )
            self.assertTrue(success)

            # Read back
            meta = read_media_metadata(path)
            self.assertEqual(meta["title"], "TestTitle")
            self.assertEqual(meta["artist"], "TestArtist")
            self.assertEqual(meta["year"], "2024")
            self.assertEqual(meta["genre"], "Rock")
        finally:
            os.unlink(path)

    def test_roundtrip_ogg(self):
        """Write and read back OGG Vorbis tags."""
        try:
            from pydub import AudioSegment
            from pydub.generators import Sine
        except ImportError:
            self.skipTest("pydub not available")

        from src.modules.Audio.metadata_writer import write_metadata_to_audio

        with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as f:
            path = f.name

        try:
            tone = Sine(440).to_audio_segment(duration=500)
            tone.export(path, format="ogg")

            success = write_metadata_to_audio(
                path, title="OggTitle", artist="OggArtist",
            )
            self.assertTrue(success)

            meta = read_media_metadata(path)
            self.assertEqual(meta["title"], "OggTitle")
            self.assertEqual(meta["artist"], "OggArtist")
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()


def _image(color, fmt="JPEG"):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, fmt)
    return buffer.getvalue()


FRONT, BACK = _image("red"), _image("blue", "PNG")


def _picture(kind, data):
    picture = Picture()
    picture.type, picture.mime, picture.data = kind, "image/jpeg", data
    return picture


def _tagged_file(tmp_path, extension, pictures):
    """A short tone with ``pictures`` as (type, data)."""
    path = str(tmp_path / f"tone.{extension}")
    formats = {"m4a": {"format": "ipod"}, "ogg": {"format": "ogg", "codec": "libvorbis"},
               "opus": {"format": "opus", "codec": "libopus"}}
    Sine(440).to_audio_segment(duration=300).export(path, **formats.get(extension, {"format": extension}))
    audio = mutagen.File(path)
    if extension in ("mp3", "wav"):
        if audio.tags is None:
            audio.add_tags()
        for number, (kind, data) in enumerate(pictures):
            audio.tags.add(APIC(encoding=3, mime="image/jpeg", type=kind, desc=str(number), data=data))
    elif extension == "flac":
        for kind, data in pictures:
            audio.add_picture(_picture(kind, data))
    elif extension == "m4a":
        audio["covr"] = [MP4Cover(data) for _, data in pictures]
    else:
        audio["metadata_block_picture"] = [base64.b64encode(_picture(kind, data).write()).decode("ascii")
                                           for kind, data in pictures]
    audio.save()
    return path


@pytest.mark.parametrize("extension", ["mp3", "wav", "flac", "ogg", "opus"])
def test_the_front_cover_before_other_pictures(tmp_path, extension):
    assert read_media_pictures(_tagged_file(tmp_path, extension, [(4, BACK), (3, FRONT)])) == [FRONT, BACK]


def test_the_pictures_of_mp4_in_their_order(tmp_path):
    assert read_media_pictures(_tagged_file(tmp_path, "m4a", [(3, FRONT), (4, BACK)])) == [FRONT, BACK]


@pytest.mark.parametrize("extension", ["mp3", "flac", "ogg", "m4a"])
def test_a_file_without_pictures(tmp_path, extension):
    assert read_media_pictures(_tagged_file(tmp_path, extension, [])) == []


def test_a_broken_picture_block_of_ogg_is_left_out(tmp_path):
    path = _tagged_file(tmp_path, "ogg", [(3, FRONT)])
    audio = mutagen.File(path)
    audio["metadata_block_picture"] = ["no picture"] + audio["metadata_block_picture"]
    audio.save()
    assert read_media_pictures(path) == [FRONT]


def test_no_pictures_of_no_audio(tmp_path):
    broken = tmp_path / "broken.mp3"
    broken.write_bytes(b"ID3")
    other = tmp_path / "text.txt"
    other.write_text("text", encoding="utf-8")
    for path in (str(broken), str(other), str(tmp_path / "missing.mp3"), None):
        assert read_media_pictures(path) == []
