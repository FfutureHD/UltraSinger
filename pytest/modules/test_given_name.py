"""The name a user gives a song (modules.given_name): it stays as given, and
takes the place of what a file or a video gives and of what a lookup finds."""

from __future__ import annotations

import pytest

from modules.given_name import GivenName
from modules.musicbrainz_client import SongInfo

NOTHING, ARTIST, TITLE = GivenName(), GivenName(artist="Mira Quill"), GivenName(title="Paper Boats")
BOTH = GivenName(artist="Mira Quill", title="Paper Boats")


def test_a_year_alone_is_no_name():
    assert not NOTHING and not GivenName(year="1999", genres="Pop")
    assert ARTIST and TITLE and BOTH


@pytest.mark.parametrize("given, source, expected", [
    (NOTHING, ("Some Channel", "Song"), ("Some Channel", "Song")),
    (NOTHING, (None, "Song"), ("", "Song")),
    (BOTH, ("Some Channel", "Song"), ("Mira Quill", "Paper Boats")),
    (ARTIST, ("Some Channel", "Paper Boats"), ("Mira Quill", "Paper Boats")),
    (ARTIST, (None, "Paper Boats"), ("Mira Quill", "Paper Boats")),
    (TITLE, ("Mira Quill", "Track"), ("Mira Quill", "Paper Boats")),
    (TITLE, ("", "Track"), ("", "Paper Boats")),
    # "Title - Artist": the one that is given shows that the two are the wrong way round
    (ARTIST, ("Paper Boats", "Mira Quill"), ("Mira Quill", "Paper Boats")),
    (ARTIST, ("Paper Boats", "MIRA QUILL (Official Video)"), ("Mira Quill", "Paper Boats")),
    (TITLE, ("Paper Boats", "Mira Quill"), ("Mira Quill", "Paper Boats")),
    (TITLE, ("Paper Boats", "Mira Quill (Live)"), ("Mira Quill", "Paper Boats")),
    # (a song called like its artist is not)
    (ARTIST, ("Mira Quill", "Mira Quill"), ("Mira Quill", "Mira Quill")),
    (ARTIST, ("Paper Boats", "Mira Quill - Live at Some Place"), ("Mira Quill", "Paper Boats")),
    (ARTIST, ("Paper Boats", "Mira Quill - Lyrics"), ("Mira Quill", "Paper Boats")),
    (ARTIST, ("Some Records", "Mira Quill - Radio (Official Video)"), ("Mira Quill", "Radio (Official Video)")),
    # (one with a number or a word more is another one)
    (TITLE, ("Paper Boats 2", "Lantern"), ("Paper Boats 2", "Paper Boats")),
    # A title that says the artist again goes without
    (ARTIST, ("Some Records", "Mira Quill \u2013 Paper Boats"), ("Mira Quill", "Paper Boats")),
    (ARTIST, ("Some Records", "Mira Quill \u2013 1979 (Official Video)"), ("Mira Quill", "1979 (Official Video)")),
    (ARTIST, ("Mira Quill", "Mira Quill - Official Video"), ("Mira Quill", "Mira Quill - Official Video")),
    # An artist that the source has stays, whatever stands before a dash in the title
    (TITLE, ("Mira Quill", "Some Musical - Paper Boats"), ("Mira Quill", "Paper Boats")),
    (TITLE, ("Mira Quill", "Paper Boats - Part 2"), ("Mira Quill", "Paper Boats")),
])
def test_in_the_place_of_the_source(given, source, expected):
    assert given.instead_of(*source) == expected


def test_a_source_that_cannot_have_them_the_wrong_way_round():
    """The artist is the channel: a title like the artist is that of a song called like its artist."""
    assert ARTIST.instead_of("Some Records", "Mira Quill", crossed=False) == ("Mira Quill", "Mira Quill")
    assert TITLE.instead_of("Paper Boats", "Lantern", crossed=False) == ("Paper Boats", "Paper Boats")


@pytest.mark.parametrize("name, by_artist, by_title", [
    ("Mira Quill \u2013 Paper Boats", ("Mira Quill", "Paper Boats"), ("Mira Quill", "Paper Boats")),
    ("Paper Boats", ("", "Paper Boats"), ("", "Paper Boats")),
    # A dash without spaces is only one between the two when what is given is before or after it
    ("Mira Quill-Paper Boats", ("Mira Quill", "Paper Boats"), ("Mira Quill", "Paper Boats")),
    ("Semi-Final", ("", "Semi-Final"), ("", "Semi-Final")),
    ("Jay-Q - Lantern", ("Jay-Q", "Lantern"), ("Jay-Q", "Lantern")),
    # A track number, or a song called like one
    ("03 - Paper Boats", ("", "Paper Boats"), ("", "Paper Boats")),
    ("03 - Mira Quill - Paper Boats", ("Mira Quill", "Paper Boats"), ("Mira Quill", "Paper Boats")),
    ("19 - Mira Quill", ("19", "Mira Quill"), ("", "Mira Quill")),
    ("Mira Quill - 1999", ("Mira Quill", "1999"), ("Mira Quill", "1999")),
    ("311 - Paper Boats", ("311", "Paper Boats"), ("311", "Paper Boats")),  # (an artist)
    # What is given tells which dash it is, also after a word like "Hof-" and before what goes on with the title
    ("Hof- und Talfahrt - Mira Quill", ("Hof- und Talfahrt", "Mira Quill"), ("Hof- und Talfahrt", "Mira Quill")),
    ("Paper Boats - Mira Quill - Lyrics", ("Paper Boats", "Mira Quill - Lyrics"), ("Paper Boats", "Mira Quill - Lyrics")),
    ("Lantern-Mira Quill - Live", ("Lantern", "Mira Quill - Live"), ("Lantern-Mira Quill", "Live")),
    ("Some Records - Mira Quill \u2013 Paper Boats", ("Some Records", "Mira Quill \u2013 Paper Boats"), ("Some Records", "Paper Boats")),
    ("Paper Boats-Karaoke", ("", "Paper Boats-Karaoke"), ("", "Paper Boats-Karaoke")),  # (or the id of a video)
    # Else the first dash with a space on one side at least
    ("DJ Someone- Paper Boats", ("DJ Someone", "Paper Boats"), ("DJ Someone", "Paper Boats")),
    ("Jay-Q -Paper Boats - Acoustic", ("Jay-Q", "Paper Boats - Acoustic"), ("Jay-Q", "Paper Boats - Acoustic")),
    ("Mira Quill-Paper Boats - Official Video", ("Mira Quill", "Paper Boats - Official Video"),
     ("Mira Quill", "Paper Boats - Official Video")),
    # What goes on with the title is no title and no artist
    ("Paper Boats - Live at Some Place", ("", "Paper Boats - Live at Some Place"), ("", "Paper Boats - Live at Some Place")),
    ("Paper Boats - Acoustic", ("Paper Boats", "Acoustic"), ("", "Paper Boats - Acoustic")),
    ("Paper Boats - Someone Official Video", ("Paper Boats", "Someone Official Video"), ("Paper Boats", "Someone Official Video")),
    ("Mira Quill - Official Video", ("", "Mira Quill - Official Video"), ("", "Mira Quill - Official Video")),
    ("Mira Quill - Video", ("Mira Quill", "Video"), ("Mira Quill", "Video")),
    ("Mira Quill - ", ("", "Mira Quill - "), ("", "Mira Quill - ")),
])
def test_the_name_of_a_file_or_a_video(name, by_artist, by_title):
    assert (ARTIST.split(name), TITLE.split(name)) == (by_artist, by_title)


def test_a_dash_in_the_title_of_a_video():
    """Without spaces it is one between the two as ever, unless what is given has it."""
    assert ARTIST.split("DJ Someone-Paper Boats", in_words=True) == ("DJ Someone", "Paper Boats")
    assert GivenName(title="Semi-Final").split("Semi-Final (Official Video)", in_words=True) == ("", "Semi-Final (Official Video)")
    assert ARTIST.split("Paper-Boats - Live at Some Place", in_words=True) == ("Paper", "Boats - Live at Some Place")
    assert ARTIST.split("Jay-Q - Radio", in_words=True) == ("Jay-Q", "Radio")
    assert TITLE.split("Paper Boats-Lyrics", in_words=True) == ("", "Paper Boats-Lyrics")


@pytest.mark.parametrize("name", ["Jay-Q - Radio [HD]", "Radio - Jay-Q", "Radio- Jay-Q Official Video", "Radio-Jay-Q", "Jay-Q-Radio"])
def test_what_is_given_has_a_dash_itself(name):
    for given in (GivenName(artist="Jay-Q"), GivenName(title="Radio")):
        artist, title = given.instead_of(*given.split(name, in_words=True))
        assert (artist, title.removesuffix(" [HD]").removesuffix(" Official Video")) == ("Jay-Q", "Radio")


def test_another_song_found(capsys):
    """Its year and cover are not those of the song."""
    # A lookup by "Mira Quill" and the title "Lantern" also finds the song "Mira Quill" of "Lantern"
    crossed = SongInfo(title="Mira Quill", artist="Lantern", year="1999", cover_url="https://covers/1", found=True)
    assert ARTIST.asked_for(crossed, "Mira Quill", "Lantern") == SongInfo(title="Lantern", artist="Mira Quill")
    assert "another song" in capsys.readouterr().out
    found = SongInfo(title="Lantern (Remastered)", artist="Mira Quill & Friends", found=True)
    assert ARTIST.asked_for(found, "Mira Quill", "Lantern") is found
    # A title without an artist finds what is only contained in it ("Paper" of "Boats")
    part = SongInfo(title="Paper", artist="Boats", year="1999", found=True)
    assert TITLE.asked_for(part, None, "Paper Boats") == SongInfo(title="Paper Boats", artist="Unknown Artist")
    found = SongInfo(title="Paper Boats (Remastered)", artist="Mira Quill", found=True)
    assert TITLE.asked_for(found, None, "Paper Boats") is found
    # Without a name given all is as ever (a video title can be "Title - Artist"), and no answer stays none
    assert NOTHING.asked_for(crossed, "Mira Quill", "Lantern") is crossed
    silent = SongInfo(title="Lantern", artist="Mira Quill", unanswered=True)
    assert ARTIST.asked_for(silent, "Mira Quill", "Lantern") is silent


def test_named(capsys):
    found = SongInfo(title="Found", artist="Finder", year="2001", genres="Pop", cover_url="https://covers/1", found=True)

    def name(given):
        song = given.named(found)
        assert (song.cover_url, song.found) == ("https://covers/1", True)
        return song.artist, song.title, song.year, song.genres

    assert NOTHING.named(found) is found
    assert capsys.readouterr().out == ""
    assert name(BOTH) == ("Mira Quill", "Paper Boats", "2001", "Pop")
    assert "Song named as given" in capsys.readouterr().out
    assert name(ARTIST) == ("Mira Quill", "Found", "2001", "Pop")
    assert name(TITLE) == ("Finder", "Paper Boats", "2001", "Pop")
    assert name(GivenName(title="T", year="1999", genres="Rock")) == ("Finder", "T", "1999", "Rock")
    # An empty year and empty genres are given too: the song has none
    assert name(GivenName(title="T", year="", genres="")) == ("Finder", "T", None, None)
