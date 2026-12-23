"""A local file named by its tags (--metadata_source): artist and title from
the tags are the search terms of the song lookup when the file has both, the
file name otherwise; when the song database finds nothing, each tag the file
has names the song."""

from __future__ import annotations

import pytest

import src.UltraSinger as us
from modules.ProcessData import ProcessData
from modules.musicbrainz_client import SongInfo

TAGS = {"title": "Tag Title", "artist": "Tag Artist", "album": "Tag Album", "year": "2013-05-01", "genre": "Rock"}
FOUND = SongInfo(title="Found Title", artist="Found Artist", year="2001", genres="Pop", found=True)


@pytest.fixture(autouse=True)
def _fresh_settings():
    us.init_settings(["-i", "test.mp3"])
    yield
    us.init_settings(["-i", "test.mp3"])  # reset the shared settings


def _infos(tmp_path, monkeypatch, tags, found, *argv, name="File Artist - File Title.mp3", **infos):
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = tmp_path / name
    source.write_bytes(b"ID3")
    lookups = []

    def search(title, artist, **kwargs):
        lookups.append((title, artist))
        return found if found is not None else SongInfo(title=title, artist=artist or "Unknown Artist")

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

    def test_the_tags_when_nothing_is_found(self, tmp_path, monkeypatch):
        basename, media_info, _ = _infos(tmp_path, monkeypatch, TAGS, None)
        assert basename == "Tag Artist - Tag Title"
        assert _name(media_info) == ("Tag Artist", "Tag Title", "2013", "Rock")

    def test_one_tag_is_no_search_term_but_names_the_song(self, tmp_path, monkeypatch):
        tags = {"title": "Tag Title", "artist": None, "year": None, "genre": None}
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, tags, None)
        assert lookups == [("File Title", "File Artist")]
        assert basename == "File Artist - Tag Title"
        assert _name(media_info) == ("File Artist", "Tag Title", None, None)

    def test_a_found_song_keeps_its_name(self, tmp_path, monkeypatch):
        tags = {"title": "Tag Title", "artist": None, "year": "1990", "genre": "Rock"}
        _, media_info, _ = _infos(tmp_path, monkeypatch, tags, FOUND)
        assert _name(media_info) == ("Found Artist", "Found Title", "2001", "Pop")

    def test_without_tags_the_file_name(self, tmp_path, monkeypatch):
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, {}, None)
        assert lookups == [("File Title", "File Artist")]
        assert basename == "File Artist - File Title"
        assert media_info.year is None

    def test_blank_tags_are_none(self, tmp_path, monkeypatch):
        tags = {"title": " ", "artist": "Tag Artist", "year": "unknown", "genre": ""}
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, tags, None)
        assert lookups == [("File Title", "File Artist")]
        assert _name(media_info) == ("Tag Artist", "File Title", None, None)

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
        tags = {"title": "Why?", "artist": "AC/DC", "year": None, "genre": None}
        basename, media_info, _ = _infos(tmp_path, monkeypatch, tags, None)
        assert "?" not in basename and "/" not in basename
        assert (media_info.artist, media_info.title) == ("AC/DC", "Why?")


class TestMarks:
    """The marks of a live recording or a cover, and the suffixes of the song
    database, are checked against the file name and the title tag both."""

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
        tags = {"title": "Song (Acoustic)", "artist": None, "year": None, "genre": None}
        for argv in ((), ("--metadata_source", "tags")):
            _, media_info, _ = _infos(tmp_path / str(len(argv)), monkeypatch, tags, None, *argv,
                                      name="Artist - Song.mp3")
            assert (media_info.artist, media_info.title) == ("Artist", "Song (Acoustic)")

    def test_a_title_tag_after_a_dash_of_the_file_name_is_no_live_mark(self, tmp_path, monkeypatch):
        tags = {"title": "Live Wire", "artist": "X", "year": None, "genre": None}
        found = SongInfo(title="Live Wire", artist="X", found=True)
        _, media_info, _ = _infos(tmp_path, monkeypatch, tags, found, name="X - Track 3 - Bonus.mp3")
        assert media_info.title == "Live Wire"

    def test_a_suffix_of_neither_is_stripped(self, tmp_path, monkeypatch):
        tags = {"title": "Song", "artist": "Artist", "year": None, "genre": None}
        found = SongInfo(title="Song (Acoustic)", artist="Artist", found=True)
        _, media_info, _ = _infos(tmp_path, monkeypatch, tags, found, name="Artist - Song.mp3")
        assert media_info.title == "Song"


class TestTagValues:
    def test_control_characters_and_line_breaks_left_out(self, tmp_path, monkeypatch):
        tags = {"title": "Line\nTwo", "artist": "Art\tist", "year": None, "genre": "Rock\x00"}
        basename, media_info, lookups = _infos(tmp_path, monkeypatch, tags, None)
        assert lookups == [("Line Two", "Art ist")]
        assert basename == "Art ist - Line Two"
        assert (media_info.genre,) == ("Rock",)

    @pytest.mark.parametrize("date, year", [
        ("2013", "2013"), ("2013-05-01", "2013"), ("01.05.2013", "2013"), ("12345", None), ("05/01/13", None),
    ])
    def test_the_year_of_a_date(self, date, year):
        assert us.with_file_tags(SongInfo(title="T", artist="A"), {"year": date}).year == year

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
