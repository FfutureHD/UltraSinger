"""The name a user gives a song (--song_artist, --song_title, --song_year and
--song_genre; in the GUI the fields "Artist" and "Title" of one song).

What is given stays exactly as it is, a typing mistake too. The song is still
looked up, by what is given together with what its file or video gives for the
rest: that adds the year, the genres and the cover, and the artist or the title
when only the other one is given. The name of a lookup made so is the user's,
not the video's: it is not remembered for the video, and a name remembered for
it does not take its place (see ``song_name_memory``)."""

import dataclasses
import re

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted
from modules.file_song_name import (
    _DASH_RE,
    _NO_ARTIST_RE,
    is_after_title,
    title_without_artist,
)
from modules.musicbrainz_client import UNKNOWN_ARTIST, SongInfo
from modules.name_matching import MIN_MATCH_SIMILARITY, similarity, strip_title_additions, titles_match

# A dash with a space on one side at least: "Artist- Title"
_FIRST_DASH_RE = re.compile(r"\s+[-–—]\s*|[-–—]\s+")


@dataclasses.dataclass(frozen=True)
class GivenName:
    """The name given to a song; false without an artist and a title. A year or
    genres of "" are given as well: the song has none, whatever is found.
    ``lookup``: the song is looked up (not with --metadata_source tags)."""

    artist: str | None = None
    title: str | None = None
    year: str | None = None
    genres: str | None = None
    lookup: bool = True

    def __bool__(self) -> bool:
        return bool(self.artist or self.title)

    def split(self, name: str, in_words: bool = False) -> tuple[str, str]:
        """The artist ("" without one) and the title in the ``name`` of a file
        or a video of which one is given: at the first dash with a space
        ("Artist- Title" too), after a track number, else at one without (see
        ``_split_in_word``). A name whose part after the dash goes on with the
        title ("Title - Live at Some Place", after the title that is given
        also "Title - Acoustic") is all title."""
        artist, *rest = _FIRST_DASH_RE.split(name, maxsplit=1)
        if not rest or not artist.strip() or not rest[0].strip():
            return self._split_in_word(name, in_words) or ("", name)
        title, given = rest[0], self.artist or self.title or ""
        # (a song can be called "19": what is given tells it from a track number; an artist rather "1999")
        if (_NO_ARTIST_RE.fullmatch(artist) and not re.fullmatch(r"\d{3,}", artist)
                and not _same(given, title if self.artist else artist) and not _same(given, artist)):
            return self.split(title, in_words)
        goes_on = is_after_title(title, additions=not self.artist and _same(given, artist))
        if goes_on or is_after_title(title, additions=True):
            both = self._split_in_word(artist, in_words and goes_on)
            if both:
                return both[0], f"{both[1]} - {title}"
        return ("", name) if goes_on else (artist, title)

    def _split_in_word(self, name: str, in_words: bool) -> tuple[str, str] | None:
        """The artist and the title of a name with a dash without spaces, when
        what is given is before or after it ("Mira Quill-Paper Boats"); with
        ``in_words``, as the title of a video is split, at any but one that is
        given ("Semi-Final")."""
        artist, *rest = re.split("[-–—]", name, maxsplit=1)
        given = self.artist or self.title or ""
        if not rest or not artist.strip() or not rest[0].strip():
            return None
        if _same(given, artist) or _same(given, rest[0]) or in_words and "-" in name and not _same(given, name):
            return artist.strip(), rest[0].strip()
        return None

    def instead_of(self, artist: str | None, title: str | None, crossed: bool = True) -> tuple[str, str]:
        """The ``artist`` and ``title`` that a file or a video gives its song,
        with what is given in their place. When the one that is given is what
        the source has for the other, the source has them the wrong way round
        ("Title - Artist (Official Video)"), and the other one is what is left.
        Not ``crossed``: the source cannot have them so. Its artist is the
        channel of the video, or both are those of a record label or a shop,
        and a title like the artist is that of a song called like its artist.
        A title that says the artist again ("Artist - Title") goes without."""
        artist, title = artist or "", title or ""
        crossed = crossed and bool(artist and title)
        if self.artist and not self.title:
            song, *after = _DASH_RE.split(title, maxsplit=1)
            if (crossed and _same(self.artist, song) and not _same(self.artist, artist)
                    and (not after or is_after_title(after[0]))):
                title = artist
            shorter = title_without_artist(title, self.artist)
            title = title if is_after_title(shorter) else shorter
        elif self.title and not self.artist:
            if crossed and _same(self.title, artist) and not _same(self.title, title):
                artist = strip_title_additions(title) or title
        return self.artist or artist, self.title or title

    def asked_for(self, song: SongInfo, artist: str | None, title: str) -> SongInfo:
        """The ``song`` that a lookup by ``artist`` and ``title`` (see
        ``instead_of``) found, or none when it is another one, whose year and
        cover are not those of the song. The song database also finds a song
        whose artist is the title asked for and whose title is the artist, and
        by a title without an artist one with another title."""
        if not self or not song.found:
            return song
        if artist:
            as_asked = similarity(song.artist, artist, artist=True) + similarity(song.title, title)
            crossed = similarity(song.artist, title, artist=True) + similarity(song.title, artist)
            same = as_asked >= crossed
        else:
            same = titles_match(song.title, title)
        if same:
            return song
        print(f"{ULTRASINGER_HEAD} That is another song - going on without it")
        return SongInfo(title=title, artist=artist or UNKNOWN_ARTIST)

    def named(self, song: SongInfo) -> SongInfo:
        """The ``song`` with all that is given in the place of its own."""
        if not self:
            return song
        song = dataclasses.replace(
            song, artist=self.artist or song.artist, title=self.title or song.title,
            year=song.year if self.year is None else self.year or None,
            genres=song.genres if self.genres is None else self.genres or None)
        print(f"{ULTRASINGER_HEAD} Song named as given: {blue_highlighted(song.artist)} - "
              f"{blue_highlighted(song.title)}")
        return song

    def in_name(self, name: str) -> str:
        """How a list shows a song that it knew as ``name`` (a video title, a
        file name): "Artist - Title" with what is given; of one alone, with the
        rest of a name "Artist - Title". A title alone, for a name without an
        artist, has the name after it, unless that says the same."""
        if not self:
            return name
        artist, title = self.instead_of(*self.split(name))
        if artist:
            return f"{artist} - {title}"
        return title if title.casefold() == name.casefold() else f"{title} ({name})"


def _same(name: str, other: str) -> bool:
    return similarity(name, other, artist=True) >= MIN_MATCH_SIMILARITY
