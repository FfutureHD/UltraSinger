"""A local file named by its tags (--metadata_source): artist and title from
the tags are the search terms of the song lookup when the file has both, then
a file name "Artist - Title"; when the song database finds nothing, the song
keeps such a name, and is named by each tag of the file otherwise."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from PIL import Image

import src.UltraSinger as us
from modules.ProcessData import ProcessData
from modules.musicbrainz_client import SongInfo

TAGS = {"title": "Tag Title", "artist": "Tag Artist", "album": "Tag Album", "year": "2013-05-01", "genre": "Rock"}
FOUND = SongInfo(title="Found Title", artist="Found Artist", year="2001", genres="Pop",
                 cover_url="https://covers/1", found=True)
SILENT = SongInfo(title="Tag Title", artist="Tag Artist", unanswered=True)  # (the song database does not answer)
BY_TAGS, BY_FILE_NAME = ("Tag Title", "Tag Artist"), ("File Title", "File Artist")  # the search terms


@pytest.fixture(autouse=True)
def _fresh_settings():
    us.init_settings(["-i", "test.mp3"])
    yield
    us.init_settings(["-i", "test.mp3"])  # reset the shared settings


def _infos(tmp_path, monkeypatch, tags, found, *argv, name="File Artist - File Title.mp3", **infos):
    """``found``: what the song database finds, for every search or by its (title, artist)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = tmp_path / name
    source.write_bytes(b"ID3")
    lookups = []

    def search(title, artist, **kwargs):
        lookups.append((title, artist))
        song = found.get((title, artist)) if isinstance(found, dict) else found
        return song if song is not None else SongInfo(title=title, artist=artist or "Unknown Artist")

    us.init_settings(["-i", str(source), "-o", str(tmp_path / "out"), *argv])
    monkeypatch.setattr(us, "read_media_metadata", lambda path: dict(tags))
    monkeypatch.setattr(us, "search_musicbrainz", search)
    monkeypatch.setattr(us, "get_duration", lambda path: 180.0)
    monkeypatch.setattr(us, "is_video_file", lambda path: False)
    monkeypatch.setattr(us, "save_image", lambda *args: None)
    basename, _, _, media_info = us.infos_from_audio_video_input_file(us.settings, **infos)
    return basename, media_info, lookups


def _name(media_info):
    return media_info.artist, media_info.title, media_info.year, media_info.genre


class TestAuto:
    def test_looked_up_by_the_tags(self, tmp_path, monkeypatch):
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, TAGS, FOUND)
        assert lookups == [("Tag Title", "Tag Artist")]
        assert basename == "Found Artist - Found Title"
        assert _name(media_info) == ("Found Artist", "Found Title", "2001", "Pop")

    def test_then_by_the_file_name(self, tmp_path, monkeypatch):
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, TAGS, {BY_FILE_NAME: FOUND})
        assert lookups == [BY_TAGS, BY_FILE_NAME]
        assert basename == "Found Artist - Found Title"
        assert _name(media_info) == ("Found Artist", "Found Title", "2001", "Pop")
        assert media_info.cover_url == "https://covers/1"

    @pytest.mark.parametrize("artist", ["Some Channel", "Various Artists"])
    def test_the_file_of_an_upload(self, tmp_path, monkeypatch, artist):
        """Its title tag is that of the video, as its file name is."""
        tags = {"title": "File Artist - File Title Lyrics", "artist": artist}
        by_file_name = ("File Title Lyrics", "File Artist")
        for found, name in ((None, "File Artist - File Title Lyrics"), ({by_file_name: FOUND}, "Found Artist - Found Title")):
            basename, _, lookups = _infos(tmp_path / name, monkeypatch, tags, found, name="File Artist - File Title Lyrics.mp3")
            assert lookups == [("File Artist - File Title Lyrics", artist), by_file_name]
            assert basename == name

    @pytest.mark.parametrize("name, basename, lookup", [
        ("File Artist - File Title.mp3", "File Artist - File Title", BY_FILE_NAME),
        ("File Title.mp3", "Unknown Artist - File Title", ("File Title", None)),
    ])
    def test_the_title_of_a_ripper_is_not_looked_up(self, tmp_path, monkeypatch, name, basename, lookup):
        """The song database lists songs of that name."""
        ripped = {("Track 13", "Unknown Artist"): SongInfo(title="Track 13", artist="Unknown Artist", found=True)}
        named, _, lookups = _infos(tmp_path, monkeypatch, {"title": "Track 13", "artist": "Unknown Artist"}, ripped, name=name)
        assert lookups == [lookup]
        assert named == basename

    def test_the_artist_twice(self, tmp_path, monkeypatch):
        tags = {"title": "Tag Artist - Tag Title", "artist": "Tag Artist"}
        basename, _, lookups = _infos(tmp_path, monkeypatch, tags, None, name="some_file.mp3")
        assert lookups == [BY_TAGS]
        assert basename == "Tag Artist - Tag Title"

    def test_both_lookups_are_those_of_the_video_and_of_the_length(self, tmp_path, monkeypatch):
        """And together they wait for a busy song database no longer than one (``again``)."""
        from modules import song_lookup
        calls = []

        def look_up(video_id, title, artist, duration, *, search, again=False):
            calls.append((video_id, title, artist, duration, again))
            return SongInfo(title=title, artist=artist)

        monkeypatch.setattr(song_lookup, "look_up", look_up)
        _infos(tmp_path, monkeypatch, TAGS, None, video_id="a video")
        assert calls == [("a video", *BY_TAGS, 180.0, False), ("a video", *BY_FILE_NAME, 180.0, True)]

    def test_the_file_name_when_nothing_is_found(self, tmp_path, monkeypatch):
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, TAGS, None)
        assert lookups == [BY_TAGS, BY_FILE_NAME]
        assert basename == "File Artist - File Title"
        assert _name(media_info) == ("File Artist", "File Title", "2013", "Rock")

    @pytest.mark.parametrize("found", [None, SILENT])
    @pytest.mark.parametrize("name", [
        "some_file.mp3", "03 - Tag Title.mp3", " - Title.mp3", "Tag Artist - .mp3", "03. Tag Artist - Tag Title.mp3",
        "Tag Artist - Tag Album - 03 Tag Title.mp3", "Tag Title - Tag Artist.mp3",
    ])
    def test_the_tags_when_the_file_name_says_no_more(self, tmp_path, monkeypatch, name, found):
        """No artist (a title alone could find any song), or the tags' names in another form."""
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, TAGS, found, name=name)
        assert lookups == [BY_TAGS]
        assert basename == "Tag Artist - Tag Title"
        assert _name(media_info) == ("Tag Artist", "Tag Title", "2013", "Rock")

    def test_the_same_name_is_looked_up_once(self, tmp_path, monkeypatch):
        basename, _, lookups = _infos(tmp_path, monkeypatch, TAGS, None, name="TAG Artist - Tag title.mp3")
        assert lookups == [BY_TAGS]
        assert basename == "TAG Artist - Tag title"

    def test_no_second_lookup_without_an_answer(self, tmp_path, monkeypatch, capsys):
        """The song database was waited for already."""
        tags = dict(TAGS, year=None, genre=None)
        _, media_info, lookups = _infos(tmp_path, monkeypatch, tags, SILENT)
        assert lookups == [BY_TAGS]
        assert _name(media_info) == ("File Artist", "File Title", None, None)
        # The search says that the song is named as given: by the tags. The last word is what names it
        assert "Named by the file name: File Artist - File Title" in re.sub(r"\x1b\[[0-9;]*m", "",
                                                                            capsys.readouterr().out)

    def test_a_second_lookup_without_an_answer(self, tmp_path, monkeypatch):
        silent = SongInfo(title="File Title", artist="File Artist", unanswered=True)
        _, media_info, lookups = _infos(tmp_path, monkeypatch, TAGS, {BY_FILE_NAME: silent})
        assert lookups == [BY_TAGS, BY_FILE_NAME]
        assert _name(media_info) == ("File Artist", "File Title", "2013", "Rock")

    @pytest.mark.parametrize("title, artist", [("Known Title", "Known Artist"), BY_TAGS])
    @pytest.mark.parametrize("name", ["some_file.mp3", "File Artist - File Title.mp3"])
    def test_a_name_remembered_for_the_video_stays(self, tmp_path, monkeypatch, name, title, artist):
        """The file names the song of a --video_url video whose title gives no song title; a name
        found for the video before stands in for the song database, also when the tags say the same."""
        from modules import song_name_memory
        song_name_memory.remember("a video", SongInfo(title=title, artist=artist, year="1999", found=True))
        _, media_info, lookups = _infos(tmp_path, monkeypatch, TAGS, SILENT, name=name, video_id="a video")
        assert lookups == [BY_TAGS]
        assert _name(media_info) == (artist, title, "1999", None)

    def test_only_the_year_and_the_genre(self, tmp_path, monkeypatch):
        tags = {"title": None, "artist": None, "year": "2013", "genre": "Rock"}
        for name, artist, title in (("some_file.mp3", "Unknown Artist", "some_file"),
                                    ("File Artist - File Title.mp3", "File Artist", "File Title")):
            _, media_info, lookups = _infos(tmp_path / name, monkeypatch, tags, None, name=name)
            assert len(lookups) == 1
            assert _name(media_info) == (artist, title, "2013", "Rock")

    def test_a_file_name_without_a_title(self, tmp_path, monkeypatch):
        """Named as before the tags were read, and as given."""
        _, media_info, _ = _infos(tmp_path / "1", monkeypatch, {}, None, name="File Artist - .mp3")
        assert (media_info.artist, media_info.title) == ("File Artist", "")
        basename, _, _ = _infos(tmp_path / "2", monkeypatch, {}, None, "--song_artist", "Some Artist",
                                "--song_title", "Some Title", name="File Artist - .mp3")
        assert basename == "Some Artist - Some Title"

    def test_one_tag_is_no_search_term(self, tmp_path, monkeypatch):
        tags = {"title": "Tag Title", "artist": None, "year": None, "genre": None}
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, tags, None)
        assert lookups == [BY_FILE_NAME]
        assert basename == "File Artist - File Title"
        assert _name(media_info) == ("File Artist", "File Title", None, None)

    def test_one_tag_names_a_file_without_a_name_of_its_own(self, tmp_path, monkeypatch):
        tags = {"title": "Tag Title", "artist": None, "year": None, "genre": None}
        basename, _, lookups = _infos(tmp_path, monkeypatch, tags, None, name="some_file.mp3")
        assert lookups == [("some_file", None)]
        assert basename == "Unknown Artist - Tag Title"

    def test_a_found_song_keeps_its_name(self, tmp_path, monkeypatch):
        tags = {"title": "Tag Title", "artist": None, "year": "1990", "genre": "Rock"}
        _, media_info, _ = _infos(tmp_path, monkeypatch, tags, FOUND)
        assert _name(media_info) == ("Found Artist", "Found Title", "2001", "Pop")

    def test_without_tags_the_file_name(self, tmp_path, monkeypatch):
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, {}, None)
        assert lookups == [BY_FILE_NAME]
        assert basename == "File Artist - File Title"
        assert media_info.year is None

    def test_blank_tags_are_none(self, tmp_path, monkeypatch):
        tags = {"title": " ", "artist": "Tag Artist", "year": "unknown", "genre": ""}
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, tags, None)
        assert lookups == [BY_FILE_NAME]
        assert _name(media_info) == ("File Artist", "File Title", None, None)

    def test_not_with_the_metadata_of_a_video(self, tmp_path, monkeypatch):
        basename, _, lookups = _infos(tmp_path, monkeypatch, TAGS, None,
                                      artist="Video Artist", title="Video Title")
        assert lookups == [("Video Title", "Video Artist")]
        assert basename == "Video Artist - Video Title"

    def test_not_with_a_name_given(self, tmp_path, monkeypatch):
        basename, _, lookups = _infos(tmp_path, monkeypatch, TAGS, None,
                                      "--song_artist", "Some Artist", "--song_title", "Some Title")
        assert lookups == []
        assert basename == "Some Artist - Some Title"

    def test_characters_of_no_path_left_out_of_the_names(self, tmp_path, monkeypatch):
        tags = {"title": "Why?", "artist": "Some/Artist", "year": None, "genre": None}
        basename, media_info, _ = _infos(tmp_path, monkeypatch, tags, None, name="some_file.mp3")
        assert "?" not in basename and "/" not in basename
        assert (media_info.artist, media_info.title) == ("Some/Artist", "Why?")


class TestMarks:
    """The marks of a live recording or a cover, and the suffixes of the song
    database, are checked against the file name and the title tag both; a song
    that keeps the file name has only the marks of that name."""

    def test_the_live_mark_of_the_file_name_stays(self, tmp_path, monkeypatch):
        tags = {"title": "Song", "artist": "Artist", "year": None, "genre": None}
        found = SongInfo(title="Song", artist="Artist", found=True)
        _, media_info, lookups = _infos(tmp_path, monkeypatch, tags, found, name="Artist - Song (Live).mp3")
        assert lookups == [("Song", "Artist")]
        assert media_info.title == "Song (Live)"

    def test_the_cover_mark_of_the_file_name_stays(self, tmp_path, monkeypatch):
        tags = {"title": "Song", "artist": "Artist", "year": None, "genre": None}
        found = SongInfo(title="Song", artist="Artist", found=True)
        _, media_info, _ = _infos(tmp_path, monkeypatch, tags, found, name="Artist - Song (Somebody Cover).mp3")
        assert media_info.title == "Song (Somebody Cover)"

    def test_the_marks_of_the_title_tag(self, tmp_path, monkeypatch):
        found = SongInfo(title="Song", artist="Artist", found=True)
        for tag, title in (("Song (Live)", "Song (Live)"), ("Song (Somebody Cover)", "Song (Somebody Cover)")):
            tags = {"title": tag, "artist": "Artist", "year": None, "genre": None}
            _, media_info, _ = _infos(tmp_path / tag, monkeypatch, tags, found, name="some_file.mp3")
            assert media_info.title == title

    def test_a_suffix_of_the_title_tag_stays_when_it_names_the_song(self, tmp_path, monkeypatch):
        tags = {"title": "Song (Acoustic)", "artist": "Artist", "year": None, "genre": None}
        for argv, name in (((), "some_file.mp3"), (("--metadata_source", "tags"), "Artist - Song.mp3")):
            _, media_info, _ = _infos(tmp_path / str(len(argv)), monkeypatch, tags, None, *argv, name=name)
            assert (media_info.artist, media_info.title) == ("Artist", "Song (Acoustic)")

    @pytest.mark.parametrize("tag", ["Song (Live)", "Song (Somebody Cover)", "Song (Acoustic)"])
    def test_a_file_that_keeps_its_name_gets_no_mark_of_the_title_tag(self, tmp_path, monkeypatch, tag):
        tags = {"title": tag, "artist": "Artist", "year": None, "genre": None}
        basename, _, _ = _infos(tmp_path, monkeypatch, tags, None, name="Artist - Song.mp3")
        assert basename == "Artist - Song"

    def test_a_song_found_by_the_file_name_gets_the_marks_of_both(self, tmp_path, monkeypatch):
        tags = {"title": "Song (Live)", "artist": "Channel", "year": None, "genre": None}
        found = {("Song", "Artist"): SongInfo(title="Song", artist="Artist", found=True)}
        _, media_info, lookups = _infos(tmp_path, monkeypatch, tags, found, name="Artist - Song.mp3")
        assert lookups == [("Song (Live)", "Channel"), ("Song", "Artist")]
        assert media_info.title == "Song (Live)"

    def test_a_title_tag_after_a_dash_of_the_file_name_is_no_live_mark(self, tmp_path, monkeypatch):
        tags = {"title": "Live Among Lanterns", "artist": "X", "year": None, "genre": None}
        found = SongInfo(title="Live Among Lanterns", artist="X", found=True)
        _, media_info, _ = _infos(tmp_path, monkeypatch, tags, found, name="X - Track 3 - Bonus.mp3")
        assert media_info.title == "Live Among Lanterns"

    @pytest.mark.parametrize("found", [None, SongInfo(title="Song", artist="Artist", found=True)])
    def test_a_live_mark_after_the_title_in_a_file_name_without_an_artist(self, tmp_path, monkeypatch, found):
        tags = {"title": "Song", "artist": "Artist", "year": None, "genre": None}
        _, media_info, lookups = _infos(tmp_path, monkeypatch, tags, found, name="Song - Live.mp3")
        assert lookups == [("Song", "Artist")]
        assert (media_info.artist, media_info.title) == ("Artist", "Song (Live)")

    def test_a_suffix_of_neither_is_stripped(self, tmp_path, monkeypatch):
        tags = {"title": "Song", "artist": "Artist", "year": None, "genre": None}
        found = SongInfo(title="Song (Acoustic)", artist="Artist", found=True)
        _, media_info, _ = _infos(tmp_path, monkeypatch, tags, found, name="Artist - Song.mp3")
        assert media_info.title == "Song"


class TestTagValues:
    def test_control_characters_and_line_breaks_left_out(self, tmp_path, monkeypatch):
        tags = {"title": "Line\nTwo", "artist": "Art\tist", "year": None, "genre": "Rock\x00"}
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, tags, None, name="some_file.mp3")
        assert lookups == [("Line Two", "Art ist")]
        assert basename == "Art ist - Line Two"
        assert (media_info.genre,) == ("Rock",)

    def test_a_tagged_file(self, tmp_path, monkeypatch):
        """Through the tag reader (mutagen), as a real file has them."""
        generators = pytest.importorskip("pydub.generators")
        from modules.Audio.metadata_writer import write_metadata_to_audio
        source = tmp_path / "some_file.mp3"
        generators.Sine(440).to_audio_segment(duration=300).export(str(source), format="mp3")
        assert write_metadata_to_audio(str(source), title="Tag Title", artist="Tag Artist",
                                       year="2013-05-01", genre="Rock")
        us.init_settings(["-i", str(source), "-o", str(tmp_path / "out")])
        monkeypatch.setattr(us, "search_musicbrainz", lambda title, artist, **kwargs: SongInfo(
            title=title, artist=artist))
        basename, _, _, media_info = us.infos_from_audio_video_input_file(us.settings)
        assert basename == "Tag Artist - Tag Title"
        assert _name(media_info) == ("Tag Artist", "Tag Title", "2013", "Rock")


class TestTags:
    def test_named_without_a_lookup(self, tmp_path, monkeypatch):
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, TAGS, FOUND, "--metadata_source", "tags")
        assert lookups == []
        assert basename == "Tag Artist - Tag Title"
        assert _name(media_info) == ("Tag Artist", "Tag Title", "2013", "Rock")
        assert media_info.cover_url is None

    def test_the_file_name_for_what_the_tags_lack(self, tmp_path, monkeypatch):
        tags = {"title": "Tag Title", "artist": None, "year": "2013", "genre": None}
        basename, media_info, _ = _infos(tmp_path, monkeypatch, tags, FOUND, "--metadata_source", "tags")
        assert basename == "File Artist - Tag Title"
        assert _name(media_info) == ("File Artist", "Tag Title", "2013", None)

    def test_the_metadata_of_a_video_is_looked_up(self, tmp_path, monkeypatch):
        basename, _, lookups = _infos(tmp_path, monkeypatch, TAGS, FOUND, "--metadata_source", "tags",
                                      artist="Video Artist", title="Video Title")
        assert lookups == [("Video Title", "Video Artist")]
        assert basename == "Found Artist - Found Title"

    def test_without_tags_or_artist(self, tmp_path, monkeypatch):
        basename, _, lookups = _infos(tmp_path, monkeypatch, {}, FOUND, "--metadata_source", "tags",
                                      name="Just A Title.mp3")
        assert lookups == []
        assert basename == "Unknown Artist - Just A Title"


class TestMusicbrainz:
    def test_the_tags_are_ignored(self, tmp_path, monkeypatch):
        monkeypatch.setattr(us, "read_media_metadata", lambda path: pytest.fail("tags read"))
        source = tmp_path / "File Artist - File Title.mp3"
        source.write_bytes(b"ID3")
        us.init_settings(["-i", str(source), "-o", str(tmp_path / "out"), "--metadata_source", "musicbrainz"])
        lookups = []
        monkeypatch.setattr(us, "search_musicbrainz", lambda title, artist, **kwargs: lookups.append(
            (title, artist)) or SongInfo(title=title, artist=artist))
        monkeypatch.setattr(us, "get_duration", lambda path: 180.0)
        monkeypatch.setattr(us, "is_video_file", lambda path: False)
        basename, _, _, media_info = us.infos_from_audio_video_input_file(us.settings)
        assert lookups == [("File Title", "File Artist")]
        assert basename == "File Artist - File Title"
        assert media_info.year is None


class TestInfoFile:
    def test_a_source_other_than_the_default(self, tmp_path):
        us.init_settings(["-i", "test.mp3", "--metadata_source", "tags"])
        us._write_settings_info_file(ProcessData(output_folder_path=str(tmp_path)), us.settings, None, None)
        text = (tmp_path / "ultrasinger_parameter.info").read_text(encoding="utf-8")
        assert "Metadata source:          tags" in text

    def test_no_line_for_the_default(self, tmp_path):
        us._write_settings_info_file(ProcessData(output_folder_path=str(tmp_path)), us.settings, None, None)
        assert "Metadata source" not in (tmp_path / "ultrasinger_parameter.info").read_text(encoding="utf-8")


def _image(color):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buffer, "PNG")
    return buffer.getvalue()


class TestCover:
    """The picture in the file is the cover when there is no other."""

    RED, BLUE = _image("red"), _image("blue")

    def _cover(self, tmp_path, monkeypatch, found, *argv, pictures=None, thumbnail=None, **infos):
        """The colour of the saved cover (None without one) and the media info."""
        tmp_path.mkdir(parents=True, exist_ok=True)
        source = tmp_path / "File Artist - File Title.mp3"
        source.write_bytes(b"ID3")
        us.init_settings(["-i", str(source), "-o", str(tmp_path / "out"), *argv])
        monkeypatch.setattr(us, "read_media_metadata", lambda path: {})
        monkeypatch.setattr(us, "read_media_pictures",
                            lambda path: [self.RED] if pictures is None else list(pictures))
        monkeypatch.setattr(us, "search_musicbrainz",
                            lambda title, artist, **kwargs: found or SongInfo(title=title, artist=artist))
        monkeypatch.setattr(us, "get_duration", lambda path: 180.0)
        monkeypatch.setattr(us, "is_video_file", lambda path: False)
        if thumbnail is not None:
            monkeypatch.setattr("modules.Audio.video_platform.download_thumbnail", thumbnail)
        basename, folder, _, media_info = us.infos_from_audio_video_input_file(us.settings, **infos)
        cover = Path(folder, basename + " [CO].jpg")
        if not cover.exists():
            return None, media_info
        with Image.open(cover) as image:
            red, _, blue = image.convert("RGB").getpixel((0, 0))
        return "red" if red > blue else "blue", media_info

    @pytest.mark.parametrize("argv", [(), ("--metadata_source", "tags"),
                                      ("--song_artist", "Some Artist", "--song_title", "Some Title")])
    def test_the_picture_when_there_is_no_other(self, tmp_path, monkeypatch, argv):
        colour, media_info = self._cover(tmp_path, monkeypatch, None, *argv)
        assert colour == "red"
        assert media_info.cover_url is None

    def test_the_song_database_first(self, tmp_path, monkeypatch):
        found = SongInfo(title="File Title", artist="File Artist", found=True,
                         cover_url="https://covers/1", cover_image_data=self.BLUE)
        assert self._cover(tmp_path, monkeypatch, found)[0] == "blue"

    @pytest.mark.parametrize("argv", [(), ("--song_artist", "Some Artist", "--song_title", "Some Title")])
    def test_not_with_the_file_name_only(self, tmp_path, monkeypatch, argv):
        monkeypatch.setattr(us, "read_media_pictures", None)
        assert self._cover(tmp_path, monkeypatch, None, "--metadata_source", "musicbrainz", *argv)[0] is None

    def test_the_thumbnail_of_a_live_recording_first(self, tmp_path, monkeypatch):
        def thumbnail(url, basename, folder, *args, **kwargs):
            us.save_image(self.BLUE, basename, folder)
            return "https://thumbnail"

        for name, download, expected in (("had", thumbnail, "blue"), ("not had", lambda *a, **k: "", "red")):
            colour, _ = self._cover(tmp_path / name, monkeypatch, None, "--video_url", "https://video",
                                    thumbnail=download, artist="Video Artist", title="Video Title",
                                    video_title="Video Artist - Video Title (Live)")
            assert colour == expected

    def test_a_picture_that_cannot_be_read(self, tmp_path, monkeypatch):
        assert self._cover(tmp_path / "1", monkeypatch, None, pictures=[b"no image"])[0] is None
        assert self._cover(tmp_path / "2", monkeypatch, None, pictures=[b"no image", self.RED])[0] == "red"

    def test_a_cover_half_written_is_removed(self, tmp_path, monkeypatch):
        def save(data, basename, folder):
            Path(folder, basename + " [CO].jpg").write_bytes(b"half")
            raise OSError("disk full")

        monkeypatch.setattr(us, "save_image", save)
        assert self._cover(tmp_path, monkeypatch, None)[0] is None

    @pytest.mark.parametrize("argv, pictures, expected", [
        ((), None, "red"),
        ((), [], "blue"),
        ((), [b"no image"], "blue"),
        (("--metadata_source", "musicbrainz"), None, "blue"),
    ])
    def test_the_picture_before_the_thumbnail_of_a_video(self, tmp_path, monkeypatch, argv, pictures, expected):
        asked = []

        def thumbnail(url, basename, folder, *args, **kwargs):
            asked.append(kwargs["thumbnail_url"])
            us.save_image(self.BLUE, basename, folder)
            return "https://thumbnail"

        colour, media_info = self._cover(tmp_path, monkeypatch, None, "--video_url", "https://video", *argv,
                                         pictures=pictures, thumbnail=thumbnail, artist="Video Artist",
                                         title="Video Title", thumbnail_url="https://thumbnail")
        assert colour == expected
        from_video = expected == "blue"
        assert asked == (["https://thumbnail"] if from_video else [])
        assert (media_info.cover_from_video, media_info.video_thumbnail_tried) == (from_video, from_video)
        assert media_info.cover_url == ("https://thumbnail" if from_video else None)

    @pytest.mark.parametrize("video_title", ["Video Artist - Video Title", "Video Artist - Video Title (Live)"])
    def test_a_thumbnail_is_asked_for_once(self, tmp_path, monkeypatch, video_title):
        asked = []
        colour, media_info = self._cover(tmp_path, monkeypatch, None, "--video_url", "https://video",
                                         pictures=[], thumbnail=lambda *a, **k: asked.append(1) or "",
                                         artist="Video Artist", title="Video Title", video_title=video_title)
        assert colour is None and len(asked) == 1
        assert media_info.video_thumbnail_tried and not media_info.cover_from_video

    def test_no_thumbnail_when_the_song_database_has_a_cover(self, tmp_path, monkeypatch):
        found = SongInfo(title="Video Title", artist="Video Artist", found=True,
                         cover_url="https://covers/1", cover_image_data=self.BLUE)
        colour, media_info = self._cover(tmp_path, monkeypatch, found, "--video_url", "https://video",
                                         thumbnail=lambda *a, **k: pytest.fail("asked"),
                                         artist="Video Artist", title="Video Title")
        assert (colour, media_info.cover_url) == ("blue", "https://covers/1")

    @pytest.mark.parametrize("pictures, video, expected", [
        (None, False, "red"),
        ([], False, None),
        ([], True, "blue"),
    ])
    def test_a_cover_of_the_song_database_that_cannot_be_read(self, tmp_path, monkeypatch, pictures, video,
                                                              expected):
        def thumbnail(url, basename, folder, *args, **kwargs):
            us.save_image(self.BLUE, basename, folder)
            return "https://thumbnail"

        found = SongInfo(title="Video Title", artist="Video Artist", found=True,
                         cover_url="https://covers/1", cover_image_data=b"no image")
        argv, infos = ((), {}) if not video else (("--video_url", "https://video"),
                                                  {"artist": "Video Artist", "title": "Video Title"})
        colour, media_info = self._cover(tmp_path, monkeypatch, found, *argv, pictures=pictures,
                                         thumbnail=thumbnail, **infos)
        assert colour == expected
        assert media_info.cover_url == ("https://thumbnail" if video else None)
