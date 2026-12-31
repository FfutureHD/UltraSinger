"""A Deezer link that names the song of a local file or a video link
(--streaming_url): artist, title and cover are the track's, the audio is that
of the input. The songs are made up, no test goes online."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image

import src.UltraSinger as us
from modules.Audio import streaming_platform, video_platform
from modules.errors import InputError
from modules.musicbrainz_client import SongInfo

DEEZER = "https://www.deezer.com/track/9"
VIDEO = "https://www.youtube.com/watch?v=abc"
TAGS = {"title": "Tag Title", "artist": "Some Channel", "album": None, "year": "2013-05-01", "genre": "Rock"}
VIDEO_INFO = {"title": "Lantern (Live at Some Place)", "channel": "Some Channel", "id": "abc", "extractor_key": "Site",
              "duration": 200, "language": "en", "thumbnail": "https://thumbnail"}


@pytest.fixture(autouse=True)
def _fresh_settings():
    us.init_settings(["-i", "test.mp3"])
    yield
    us.init_settings(["-i", "test.mp3"])  # reset the shared settings


def _image(colour):
    data = io.BytesIO()
    Image.new("RGB", (8, 8), colour).save(data, "PNG")
    return data.getvalue()


class TestOption:
    def test_off_by_default(self):
        assert us.init_settings(["-i", "test.mp3"]).streaming_url is None
        assert us.init_settings(["-i", "song.txt", "--streaming_url", ""]).streaming_url is None

    @pytest.mark.parametrize("source", ["test.mp3", "test.mp4", VIDEO])
    def test_where_it_can_be_used(self, source):
        assert us.init_settings(["-i", source, "--streaming_url", DEEZER]).streaming_url == DEEZER

    @pytest.mark.parametrize("source, link, problem", [
        ("song.txt", DEEZER, "keeps the name of its chart"),
        ("Song.TXT", DEEZER, "keeps the name of its chart"),
        ("https://www.deezer.com/track/8", DEEZER, "names the song itself"),
        ("test.mp3", VIDEO, "needs the link of a Deezer track"),
        ("test.mp3", "Some Artist - Some Title", "needs the link of a Deezer track"),
    ])
    def test_where_it_cannot_be_used(self, source, link, problem):
        with pytest.raises(InputError) as error:
            us.init_settings(["-i", source, "--streaming_url", link])
        assert "--streaming_url" in str(error.value) and problem in str(error.value)

    def test_also_for_the_input_of_the_interactive_mode(self, tmp_path, monkeypatch):
        """That is asked for after the options were read."""
        monkeypatch.setattr(us, "track_of_link", lambda link, own_audio: pytest.fail("asked Deezer for a chart"))
        us.init_settings(["--interactive", "--streaming_url", DEEZER])
        (chart := tmp_path / "song.txt").write_text("")
        us.settings.input_file_path = str(chart)
        with pytest.raises(InputError, match="keeps the name of its chart"):
            us.InitProcessData(us.settings)

    def test_in_the_help(self, capsys):
        from modules.common_print import print_help
        print_help()
        assert "--streaming_url" in capsys.readouterr().out


class _Song:
    """The input as the conversion starts with it, named by the track "Mira Quill - Lantern" (180 s)."""

    @pytest.fixture(autouse=True)
    def _world(self, tmp_path, monkeypatch):
        self.folder, self.monkeypatch = tmp_path, monkeypatch
        self.track = streaming_platform.DeezerTrack(
            id=9, artist="Mira Quill", title="Lantern (2011 Remaster)", title_short="Lantern", duration=180.0,
            isrc="XX1234567890", release_date="2011-01-01", cover_url="https://covers/9", artists=["Mira Quill"])
        self.audio_s, self.deezer_cover = 180.0, _image("blue")
        self.asked, self.thumbnails = [], []
        monkeypatch.setattr(streaming_platform, "get_deezer_track", lambda track_id: self.track)
        monkeypatch.setattr(streaming_platform, "_download_cover", lambda url: self.deezer_cover)
        monkeypatch.setattr(streaming_platform, "song_info_by_isrc", lambda isrc, length: self.asked.append(isrc) or SongInfo(
            title="Found Title", artist="Found Artist", year="1999", genres="Pop", found=True))
        for module in (us, video_platform):
            monkeypatch.setattr(module, "search_musicbrainz", lambda *args, **kwargs: pytest.fail("looked up by a name"))
        monkeypatch.setattr(us, "read_media_metadata", lambda path: dict(TAGS))
        monkeypatch.setattr(us, "read_media_pictures", lambda path: [_image("red")])
        monkeypatch.setattr(us, "get_duration", lambda path: self.audio_s)
        monkeypatch.setattr(us, "is_video_file", lambda path: False)
        monkeypatch.setattr(video_platform, "get_video_info", lambda *args: dict(VIDEO_INFO))

        def thumbnail(url, basename, folder, *args, **kwargs):
            self.thumbnails.append(url)
            Path(folder, f"{basename} [CO].jpg").write_bytes(_image("green"))
            return "https://thumbnail"

        def download(url, basename, folder, *args):
            (path := Path(folder, f"{basename}.mp4")).write_bytes(b"")
            return str(path)
        monkeypatch.setattr(video_platform, "download_thumbnail", thumbnail)
        monkeypatch.setattr(video_platform, "__download_thumbnail", thumbnail)
        monkeypatch.setattr(video_platform, "__download_video_with_audio", download)
        monkeypatch.setattr(video_platform, "separate_audio_video", lambda path, *args, **kwargs: (path, path, "mp3", "mp4"))

    def _start(self, *argv, source=None):
        if source is None:
            source = str(self.folder / "Some Channel - 03 Lantern (Live).mp3")
            Path(source).write_bytes(b"ID3")
        us.init_settings(["-i", source, "-o", str(self.folder / "out"), "--streaming_url", DEEZER, *argv])
        return us.InitProcessData(us.settings)

    @staticmethod
    def _name(process_data):
        media = process_data.media_info
        return process_data.basename, media.artist, media.title, media.year, media.genre

    @staticmethod
    def _cover(process_data):
        """The colour of the cover in the song folder, None without one."""
        path = Path(process_data.output_folder_path, f"{process_data.basename} [CO].jpg")
        if not path.exists():
            return None
        with Image.open(path) as image:
            pixel = image.convert("RGB").getpixel((4, 4))
        return ("red", "green", "blue")[pixel.index(max(pixel))]


class TestLocalFile(_Song):
    def test_named_by_the_track(self):
        """Not by the tags and the file name, whose "(Live)" is no mark of the song either."""
        process_data = self._start()
        assert self._name(process_data) == ("Mira Quill - Lantern", "Mira Quill", "Lantern", "1999", "Pop")
        assert self.asked == ["XX1234567890"]
        assert self._cover(process_data) == "blue" and process_data.media_info.cover_url == "https://covers/9"
        assert Path(process_data.process_data_paths.audio_output_file_path).read_bytes() == b"ID3"

    def test_a_name_given_comes_first_and_the_cover_stays(self):
        process_data = self._start("--song_title", "Lantern (Demo)", "--song_year", "1990")
        assert self._name(process_data) == ("Mira Quill - Lantern (Demo)", "Mira Quill", "Lantern (Demo)", "1990", "Pop")
        assert self._cover(process_data) == "blue"

    def test_with_a_title_note(self):
        process_data = self._start("--title_note", "[x]")
        assert (process_data.basename, process_data.media_info.title) == ("Mira Quill - Lantern [x]", "Lantern")

    def test_without_the_cover_of_deezer(self):
        """The picture in the file, but not with "File name only"."""
        self.deezer_cover = None
        process_data = self._start()
        assert self._cover(process_data) == "red" and process_data.media_info.cover_url is None
        assert self._cover(self._start("--metadata_source", "musicbrainz")) is None

    def test_no_lookup_with_tags_only(self):
        """The year is that of Deezer; the tags do not count, as without that setting."""
        process_data = self._start("--metadata_source", "tags")
        assert self._name(process_data)[1:] == ("Mira Quill", "Lantern", "2011", None)
        assert self.asked == [] and self._cover(process_data) == "blue"

    def test_a_link_that_cannot_be_used_ends_the_run(self):
        """The song is not named by its tags without a word, and no folder is made."""
        def refuse(track_id):
            raise InputError("Deezer does not answer")
        self.monkeypatch.setattr(streaming_platform, "get_deezer_track", refuse)
        with pytest.raises(InputError, match="does not answer"):
            self._start()
        assert not (self.folder / "out").exists()

    def test_without_the_option_nothing_is_asked_of_deezer(self, monkeypatch):
        monkeypatch.setattr(us, "track_of_link", lambda link, own_audio: pytest.fail("asked Deezer"))
        monkeypatch.setattr(us, "search_musicbrainz", lambda title, artist, **kwargs: SongInfo(title=title, artist=artist))
        (source := self.folder / "Some Artist - Song.mp3").write_bytes(b"ID3")
        us.init_settings(["-i", str(source), "-o", str(self.folder / "out")])
        process_data = us.InitProcessData(us.settings)
        assert process_data.basename == "Some Artist - Song"
        assert (process_data.other_length, process_data.media_info.cover_stays) == (None, False)


class TestFileOfAVideo(_Song):
    """--video_url too: the file that the GUI's browser downloaded."""

    def test_the_metadata_is_deezers(self, capsys):
        process_data = self._start("--video_url", VIDEO)
        assert self._name(process_data) == ("Mira Quill - Lantern", "Mira Quill", "Lantern", "1999", "Pop")
        media = process_data.media_info
        assert (media.language, media.video_url) == ("en", VIDEO)
        # The video is a live one: the cover is the track's all the same
        assert self._cover(process_data) == "blue" and media.cover_stays and self.thumbnails == []
        assert "Some Channel" not in capsys.readouterr().out

    def test_looked_up_with_tags_only(self):
        """That setting says where the name of a file comes from: the video link gets the same year as with -i."""
        assert self._name(self._start("--video_url", VIDEO, "--metadata_source", "tags"))[3:] == ("1999", "Pop")
        assert self._name(self._start("--metadata_source", "tags", source=VIDEO))[3:] == ("1999", "Pop")

    def test_without_the_cover_of_deezer(self):
        self.deezer_cover = None
        self.monkeypatch.setattr(us, "read_media_pictures", lambda path: [])
        process_data = self._start("--video_url", VIDEO)
        assert self._cover(process_data) == "green"
        assert process_data.media_info.cover_from_video and not process_data.media_info.cover_stays

    def test_a_video_that_cannot_be_read(self):
        def fail(*args):
            raise OSError("no answer")
        self.monkeypatch.setattr(video_platform, "get_video_info", fail)
        process_data = self._start("--video_url", VIDEO)
        assert process_data.basename == "Mira Quill - Lantern"
        [failure] = process_data.failures
        assert "Deezer" in failure.used_instead


class TestVideoLink(_Song):
    def test_the_metadata_is_deezers(self):
        """Of a live video too, whose title has marks that the song does not get."""
        process_data = self._start(source=VIDEO)
        assert self._name(process_data) == ("Mira Quill - Lantern", "Mira Quill", "Lantern", "1999", "Pop")
        media = process_data.media_info
        assert (media.language, media.video_url, media.cover_url) == ("en", VIDEO, "https://covers/9")
        assert self._cover(process_data) == "blue" and media.cover_stays and self.thumbnails == []

    def test_a_name_given_comes_first(self):
        assert self._start("--song_artist", "M. Quill", source=VIDEO).basename == "M. Quill - Lantern"

    def test_without_the_cover_of_deezer(self):
        self.deezer_cover = None
        process_data = self._start(source=VIDEO)
        assert self._cover(process_data) == "green" and not process_data.media_info.cover_stays


class TestLength(_Song):
    @pytest.mark.parametrize("audio_s, told", [
        (170.1, None), (189.9, None), (None, None),
        (190.0, "the audio is 10 s longer than the Deezer track (190 s, the track 180 s)"),
        (120.0, "the audio is 60 s shorter than the Deezer track (120 s, the track 180 s)"),
    ])
    @pytest.mark.parametrize("source", [None, VIDEO])
    def test_told_from_ten_seconds_on(self, audio_s, told, source, capsys):
        self.audio_s = audio_s
        process_data = self._start(source=source)
        out = capsys.readouterr().out
        assert process_data.basename == "Mira Quill - Lantern"
        if told is None:
            assert process_data.other_length is None and "than the Deezer track" not in out
        else:
            assert process_data.other_length.startswith(told) and told in out

    def test_told_again_at_the_end(self, capsys):
        self.audio_s = 240.0
        process_data = self._start()
        capsys.readouterr()
        us._print_failures(process_data)
        assert process_data.other_length in capsys.readouterr().out
        self.audio_s = 180.0
        us._print_failures(self._start())
        assert "than the Deezer track" not in capsys.readouterr().out

    def test_a_track_without_a_length(self):
        self.track.duration = 0.0
        assert self._start().other_length is None

    def test_in_the_settings_info_file(self):
        self.audio_s = 240.0
        process_data = self._start()
        us._write_settings_info_file(process_data, us.settings, None, None)
        info = Path(process_data.output_folder_path, "ultrasinger_parameter.info").read_text(encoding="utf-8")
        assert f"  Streaming link:           {DEEZER}\n" in info
        assert "  Length warning:           the audio is 60 s longer than the Deezer track" in info


def test_the_gui_reads_the_warning(capsys):
    """The line of the console, as the queue takes it for the row of the song."""
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    from src.gui.models import QueueItem
    from src.gui.queue_manager import QueueManager
    track = MagicMock(duration=180.0)
    text = streaming_platform.other_length(track, 215.2)
    print(f"{us.ULTRASINGER_HEAD} {us.gold_highlighted('Warning:')} {text}")
    manager = QueueManager()
    manager._current_item = item = QueueItem("/music/a.mp3", "file", "Song")
    manager._parse_output_line(capsys.readouterr().out.rstrip("\n"))
    assert item.result_info == {"other_length": text}
