"""The name a local file gives its song when the song database finds nothing:
a file name "Artist - Title", or the artist and title tags of the file."""

import re

import pytest

from modules.file_song_name import is_song_name, same_name, song_tags, split_file_name, with_file_tags
from modules.musicbrainz_client import SongInfo

RIGHT = {"artist": "Some Artist", "title": "Some Title"}
RIPPED = {"artist": "Unknown Artist", "title": "Track 13"}  # (a CD ripper's, for a song it does not know)


def _kept(name, tags):
    """The artist and the title in a file name that the song keeps, or None: the tags name it."""
    tags = song_tags(tags)
    artist, title = split_file_name(name, tags)
    return (artist, title) if is_song_name(artist, title, tags) else None


class TestFileNameOrTags:
    @pytest.mark.parametrize("name", [
        # No artist in it
        "some_file", "Some Title", "03 - Some Title", "03. Some Title", "1-03 - Some Title", "Track 03 - Some Title",
        "CD1 - 03 - Some Title", "Disc 2 - Some Title", "#03 - Some Title", "[03] - Some Title", " - Some Title",
        "Some Artist - ",
        # ... only an addition after the dash
        "Some Title - Live", "03 Some Title - Live at Some Place", "Some Title - 2009 Remaster",
        # The artist and the title of the tags in another form
        "03. Some Artist - Some Title", "03 Some Artist - Some Title", "1-03 Some Artist - Some Title",
        "[03] Some Artist - Some Title", "03_some artist - some title", "03. Some Artist – Some Title",
        "03. Some Artist - Some Title (Live)", "03. Some Artist - Some Title Official Video",
        "03. Some Artist feat. Guest - Some Title",
        "Some Artist - Some Album - 03 Some Title", "Some Artist - 03 - Some Title",
        "Some Artist - Live at Some Place - 03. Some  Title", "Some Album - Some Artist - Some Title",
        "Some Title - Some Artist", "03 Some Title - Some Artist", "03 - Some Title (Live) – Some Artist",
        "Some Title - Some Artist (Official Video)",
        # ... of a title song, or of one of an album that is named like it
        "Some Artist - Some Title - 03 Some Title", "Some Artist - Some Title - 03 - Some Title",
        "Some Artist - Some Titles - 03 Some Title",
    ])
    def test_a_file_name_that_says_no_more_than_the_tags(self, name):
        assert _kept(name, RIGHT) is None

    @pytest.mark.parametrize("name, artist, title", [
        # An addition, or a part, that both have
        ("03 Some Title - Remastered 2009", "Some Artist", "Some Title - Remastered 2009"),
        ("Some Title - Part 2", "Some Artist", "Some Title - Part 2"),
        ("03 - Some Title - Part 2", "Some Artist", "Some Title - Part 2"),
        # Characters that a file name cannot hold
        ("03. Some Artist - What's Some Title_", "Some Artist", "What's Some Title?"),
        ("03. Some-Artist - Some Title", "Some/Artist", "Some Title"),
        ("03. Some Artist - Some Title - Some Subtitle", "Some Artist", "Some Title: Some Subtitle"),
        # More in the tag than in the file name
        ("03. Some Artist - Some Title", "Some Artist | Some Label", "Some Title - Live"),
    ])
    def test_a_file_name_that_says_the_same_as_other_tags(self, name, artist, title):
        assert _kept(name, {"artist": artist, "title": title}) is None

    @pytest.mark.parametrize("name, artist, title", [
        ("Some Artist - Some Title", "Some Artist", "Some Title"),
        ("03 - Some Artist - Some Title", "Some Artist", "Some Title"),
        ("CD1 - 03 - Some Artist - Some Title", "Some Artist", "Some Title"),
        ("50 Artists - Some Title", "50 Artists", "Some Title"),
        ("Some Artist - Some Title - Live", "Some Artist", "Some Title - Live"),
        ("Some Artist – Some Title", "Some Artist", "Some Title"),  # (the dash of a video title)
        # Titles that read like an addition
        ("Some Artist - 1979", "Some Artist", "1979"), ("Some Artist - Music", "Some Artist", "Music"),
        ("Some Artist - Live", "Some Artist", "Live"),
        ("03 - Some Artist - Some Title Lyrics", "Some Artist", "Some Title Lyrics"),
    ])
    @pytest.mark.parametrize("tags", [RIPPED, {"artist": "Some Channel", "title": "Some Video"}])
    def test_a_file_with_tags_of_another_name(self, name, artist, title, tags):
        assert _kept(name, tags) == (artist, title)

    @pytest.mark.parametrize("name", ["some_file", "03 - Some Title", "Track 03 - Some Title", "03 - Some Title - Live"])
    def test_a_file_with_tags_of_another_name_and_no_artist_in_its_own(self, name):
        assert _kept(name, RIPPED) is None

    @pytest.mark.parametrize("title", ["Some Title", "Some Title (Official Video)", "Some Title - Live", "1979",
                                       "1979 Official Video", "1000 Nights",
                                       # What ends as an addition does is part of the title after an artist
                                       "Some Title Lyrics", "Some Title Official Video", "Some Title HD", "Some Title Remix",
                                       # ... also of one that begins as one does
                                       "Radio Some Title Official Video", "Live Some Title Lyrics", "1979 Lyrics",
                                       "Original Some Title Official Music Video HD", "Radio Some Title Audio",
                                       "Radio Some Title Lyric Video", "Live Some Title Visualizer", "Live Some Title Visualiser",
                                       "Radio Some Title HQ", "Radio Some Title 4K", "Radio Some Title Music"])
    @pytest.mark.parametrize("artist", ["Some Channel", "Some Artist", "Various Artists", None])
    @pytest.mark.parametrize("dash", ["-", "–"])
    def test_an_upload(self, title, artist, dash):
        """Its title tag is that of the video, its artist tag often the channel."""
        name = f"Some Artist {dash} {title}"
        assert _kept(name, {"artist": artist, "title": name}) == ("Some Artist", title)

    @pytest.mark.parametrize("artist, title", [
        ("Some Artist", "Some Artist - Some Title"),  # (the artist twice)
        ("Some Channel", "Some Artist - Some Title"), ("Some Channel", "Some Title"),
        ("Some Artist", "Track 13"), ("Some Artist", "[Some-Group] Some Series OP (1280x720)"),
        ("Some Artist", "Some Tit"),  # (cut off)
        ("Some Artist", "Some Title (Live)"), ("Some Artist", "Some Title"), (None, "Some Title"), ("Some Artist", None),
        ("Some Artist", "Some Artist"), ("Some Channel", "Some Artist"), ("-/-", "Some Artist"),
    ])
    def test_other_tags(self, artist, title):
        assert _kept("Some Artist - Some Title", {"artist": artist, "title": title}) == ("Some Artist", "Some Title")

    @pytest.mark.parametrize("title", ["Some Title - Part Two", "Some Title Reprise", "Some Title - Some Title Reprise"])
    def test_a_file_name_that_says_more_than_the_tags(self, title):
        assert _kept(f"Some Artist - {title}", RIGHT) == ("Some Artist", title)

    def test_an_artist_that_is_the_title_of_the_tags(self):
        tags = {"artist": "Some Channel", "title": "Some Artist"}
        assert _kept("Some Artist - Some Title Lyrics", tags) == ("Some Artist", "Some Title Lyrics")

    @pytest.mark.parametrize("title, tags", [
        ("Live", {"title": "Some Title"}), ("Part 2", {"title": "Some Title"}), ("Live", {"artist": "Some Artist"}),
    ])
    def test_one_tag_does_not_tell_a_title_from_an_artist(self, title, tags):
        assert split_file_name(f"Some Title - {title}", tags) == ("Some Title", title)

    def test_a_part_is_no_title(self):
        assert split_file_name("Some Title - Part 2", {"artist": "Some Artist"}) == ("", "Some Title - Part 2")

    @pytest.mark.parametrize("name, artist, title", [
        ("Some Artist - Some Title", "Some Artist", "Some Title"), ("some_file", "", "some_file"),
        ("Some Artist – Some Title", "", "Some Artist – Some Title"),
        ("03 - Some Artist - Some Title", "03", "Some Artist - Some Title"), ("Some Title - Live", "Some Title", "Live"),
    ])
    def test_a_file_without_tags_is_split_at_the_first_dash(self, name, artist, title):
        assert split_file_name(name, {}) == (artist, title)


@pytest.mark.parametrize("other, same", [
    (("SOME  Artist", "Some title (Official Video)"), True), (("Some-Artist", "Some Title_ - Live"), True),
    (("Some Title", "Some Artist"), False), (("Some Artist", "Some Title (Part 2)"), False),
    (("Other Artist", "Some Title"), False), (("Some Artist | Some Label", "Some Title"), False),
    (("Some Artist", "Some Title - Some Label Official Video"), False),
])
def test_the_same_name(other, same):
    assert same_name(("Some Artist", "Some Title"), other) is same


class TestSongTags:
    @pytest.mark.parametrize("title", ["Track 13", "track01", "AudioTrack 14", "Audio Track 05", "Pista Audio 13", "Titel 4",
                                       "Piste 3", "Дорожка 7"])
    def test_the_title_of_a_ripper_is_none(self, title):
        assert song_tags({"artist": "Unknown Artist", "title": title, "year": "2013"}) == {
            "artist": "Unknown Artist", "year": "2013"}

    @pytest.mark.parametrize("title", ["Track of Some Title", "Some Track 13", "Track 13 of Some Title", "Track 1979", "13"])
    def test_a_title_with_a_word_or_a_number_of_it(self, title):
        assert song_tags({"title": title}) == {"title": title}

    @pytest.mark.parametrize("said, title", [
        ("Some Artist - Some Title", "Some Title"), ("SOME ARTIST – Some Title - Live", "Some Title - Live"),
        ("Some Title - Some Artist (Official Video)", "Some Title"), ("Some Artist - Some Artist", "Some Artist"),
        ("Other Artist - Some Title", "Other Artist - Some Title"), ("Some Title – Live", "Some Title – Live"),
        # A song called like its artist
        ("Some Artist - 2015 Remaster", "Some Artist - 2015 Remaster"), ("Some Artist - Remastered", "Some Artist - Remastered"),
        ("Some Artist - Live at Some Place", "Some Artist - Live at Some Place"),
        ("Some Artist - Some Artist - 2015 Digital Remaster", "Some Artist - 2015 Digital Remaster"),
        ("Some Artist - Digitally Remastered in 2009", "Some Artist - Digitally Remastered in 2009"),
        ("Some Artist - Remastered Version 2009", "Some Artist - Remastered Version 2009"),
        ("Some Artist - Remastered Edition", "Some Artist - Remastered Edition"),
        ("Some Artist - 2015 Remaster (Official Video)", "Some Artist - 2015 Remaster (Official Video)"),
        ("Some Artist - 2015 Remaster HD", "Some Artist - 2015 Remaster HD"),
        # ... and not one: titles that read like an addition
        ("Some Artist - Live in Some Place", "Live in Some Place"), ("Some Artist - Radio Some Title", "Radio Some Title"),
        ("Some Artist - 1979", "1979"), ("Some Artist - 1979 Remastered", "1979 Remastered"), ("Some Artist - Live", "Live"),
        ("Some Artist - Remastered Hearts", "Remastered Hearts"), ("Some Artist - Remaster of Some Place", "Remaster of Some Place"),
    ])
    def test_the_artist_in_the_title(self, said, title):
        assert song_tags({"artist": "Some Artist", "title": said})["title"] == title

    @pytest.mark.parametrize("artist", [None, "", "-/-"])
    def test_a_title_without_an_artist_to_compare(self, artist):
        assert song_tags({"artist": artist, "title": "?! - Some Title"})["title"] == "?! - Some Title"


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
