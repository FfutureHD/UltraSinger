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
    assert BOTH.is_whole and not ARTIST.is_whole and not TITLE.is_whole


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
])
def test_in_the_place_of_the_source(given, source, expected):
    assert given.instead_of(*source) == expected


def test_a_song_found_the_other_way_round():
    """A lookup by "Mira Quill" and the title "Lantern" also finds the song "Mira Quill" of "Lantern"."""
    crossed = SongInfo(title="Mira Quill", artist="Lantern", year="1999", found=True)
    song = ARTIST.right_way_round(crossed, "Mira Quill", "Lantern")
    assert (song.artist, song.title, song.year) == ("Mira Quill", "Lantern", "1999")
    found = SongInfo(title="Lantern (Remastered)", artist="Mira Quill & Friends", found=True)
    assert ARTIST.right_way_round(found, "Mira Quill", "Lantern") is found
    # Not without a name given (a video title can be "Title - Artist"), with both, or without an artist
    assert NOTHING.right_way_round(crossed, "Mira Quill", "Lantern") is crossed
    assert BOTH.right_way_round(crossed, "Mira Quill", "Lantern") is crossed
    assert TITLE.right_way_round(crossed, None, "Paper Boats") is crossed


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
