"""The name a local file gives its song when the song database finds nothing:
a file name "Artist - Title", or the artist and title tags of the file."""

import re

import pytest

from modules.file_song_name import is_song_name, same_name, split_file_name, with_file_tags
from modules.musicbrainz_client import SongInfo

RIGHT = {"artist": "Some Artist", "title": "Some Title"}
RIPPED = {"artist": "Unknown Artist", "title": "Track 13"}  # (a CD ripper's, for a song it does not know)


def _kept(name, tags):
    """The artist and the title in a file name that the song keeps, or None: the tags name it."""
    artist, title = split_file_name(name, tags)
    return (artist, title) if is_song_name(artist, title, tags) else None


class TestFileNameOrTags:
    @pytest.mark.parametrize("name", [
        # No artist in it
        "some_file", "Some Title", "03 - Some Title", "03. Some Title", "1-03 - Some Title", "Track 03 - Some Title",
        "CD1 - 03 - Some Title", "Disc 2 - Some Title", " - Some Title", "Some Artist - ",
        # ... only an addition after the dash
        "Some Title - Live", "03 Some Title - Live at Some Place", "Some Title - Remastered 2009",
        # The artist and the title of the tags in another form
        "03. Some Artist - Some Title", "03 Some Artist - Some Title", "1-03 Some Artist - Some Title",
        "[03] Some Artist - Some Title", "03_some artist - some title", "03. Some Artist - Some Title (Live)",
        "Some Artist - Some Album - 03 Some Title", "Some Artist - 03 - Some Title",
        "Some Artist - Live at Some Place - 03. Some  Title", "Some Album - Some Artist - Some Title",
        "Some Title - Some Artist", "03 Some Title - Some Artist",
    ])
    def test_a_file_name_that_says_no_more_than_the_tags(self, name):
        assert _kept(name, RIGHT) is None

    def test_an_addition_that_both_have(self):
        assert _kept("03 Some Title - Remastered 2009", dict(RIGHT, title="Some Title - Remastered 2009")) is None

    @pytest.mark.parametrize("name, artist, title", [
        ("Some Artist - Some Title", "Some Artist", "Some Title"),
        ("03 - Some Artist - Some Title", "Some Artist", "Some Title"),
        ("CD1 - 03 - Some Artist - Some Title", "Some Artist", "Some Title"),
        ("50 Cent - Some Title", "50 Cent", "Some Title"),
        ("Some Artist - Some Title - Live", "Some Artist", "Some Title - Live"),
        # Titles that read like an addition
        ("Some Artist - 1979", "Some Artist", "1979"), ("Some Artist - Music", "Some Artist", "Music"),
        ("Some Artist - Live", "Some Artist", "Live"),
    ])
    def test_a_file_with_the_tags_of_a_ripper(self, name, artist, title):
        assert _kept(name, RIPPED) == (artist, title)

    @pytest.mark.parametrize("name", ["some_file", "03 - Some Title", "Track 03 - Some Title", "03 - Some Title - Live"])
    def test_a_file_with_the_tags_of_a_ripper_and_no_artist_in_its_name(self, name):
        assert _kept(name, RIPPED) is None

    @pytest.mark.parametrize("artist, title", [
        ("Some Artist", "Some Artist - Some Title"),  # (the artist twice)
        ("Some Channel", "Some Artist - Some Title"), ("Some Channel", "Some Title"),
        ("Some Artist", "Track 13"), ("Some Artist", "[Some-Group] Some Series OP (1280x720)"),
        ("Some Artist", "Some Tit"),  # (cut off)
        ("Some Artist", "Some Title (Live)"), ("Some Artist", "Some Title"), (None, "Some Title"), ("Some Artist", None),
    ])
    def test_other_tags(self, artist, title):
        assert _kept("Some Artist - Some Title", {"artist": artist, "title": title}) == ("Some Artist", "Some Title")

    def test_a_file_name_that_says_more_than_the_tags(self):
        assert _kept("Some Artist - Some Title - Part Two", RIGHT) == ("Some Artist", "Some Title - Part Two")

    @pytest.mark.parametrize("name, artist, title", [
        ("Some Artist - Some Title", "Some Artist", "Some Title"), ("some_file", "", "some_file"),
        ("03 - Some Artist - Some Title", "03", "Some Artist - Some Title"), ("Some Title - Live", "Some Title", "Live"),
    ])
    def test_a_file_without_tags_is_split_at_the_first_dash(self, name, artist, title):
        assert split_file_name(name, {}) == (artist, title)


@pytest.mark.parametrize("other, same", [
    (("SOME  Artist", "Some title (Official Video)"), True), (("Some Artist feat. Guest", "Some Title - Live"), True),
    (("Some Title", "Some Artist"), False), (("Some Artist", "Some Title (Part 2)"), False),
    (("Other Artist", "Some Title"), False),
])
def test_the_same_name(other, same):
    assert same_name(("Some Artist", "Some Title"), other) is same


class TestWithFileTags:
    @pytest.mark.parametrize("date, year", [
        ("2013", "2013"), ("2013-05-01", "2013"), ("01.05.2013", "2013"), ("12345", None), ("05/01/13", None),
    ])
    def test_the_year_of_a_date(self, date, year):
        assert with_file_tags(SongInfo(title="T", artist="A"), {"year": date}).year == year

    @pytest.mark.parametrize("tags, name, line", [
        (dict(RIGHT, year="2013", genre="Rock"), True, "Named by the tags of the file: Some Artist - Some Title"),
        ({"title": "Some Title"}, True, "Named by the tags of the file: File Artist - Some Title"),
        (dict(RIGHT, year="2013", genre="Rock"), False,
         "Named by the file name, with the year and genre of its tags: File Artist - File Title"),
        (dict(RIGHT, year="long ago", genre="Rock"), False,
         "Named by the file name, with the genre of its tags: File Artist - File Title"),
        (RIGHT, False, "Named by the file name: File Artist - File Title"),
        ({"year": "2013"}, True, "Named by the file name, with the year of its tags: File Artist - File Title"),
        ({}, True, "Named by the file name: File Artist - File Title"),
    ])
    def test_the_log_says_what_names_the_song(self, capsys, tags, name, line):
        with_file_tags(SongInfo(title="File Title", artist="File Artist"), tags, name=name)
        assert re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out).strip() == f"[UltraSinger] {line}"
