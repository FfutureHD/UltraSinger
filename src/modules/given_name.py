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
from modules.musicbrainz_client import SongInfo
from modules.name_matching import MIN_MATCH_SIMILARITY, similarity, strip_title_additions

# Between the artist and the title of a name, as in file_song_name
_DASH_RE = re.compile(r"\s+[-–—]\s+")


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

    @property
    def is_whole(self) -> bool:
        """Whether both artist and title are given: then a lookup only adds to
        the name, and a busy song database is not waited for long."""
        return bool(self.artist and self.title)

    def instead_of(self, artist: str | None, title: str | None) -> tuple[str, str]:
        """The ``artist`` and ``title`` that a file or a video gives its song,
        with what is given in their place. When the one that is given is what
        the source has for the other, the source has them the wrong way round
        ("Title - Artist (Official Video)"), and the other one is what is left."""
        artist, title = artist or "", title or ""
        if artist and title:
            if self.artist and not self.title and _same(self.artist, title) and not _same(self.artist, artist):
                title = artist
            elif self.title and not self.artist and _same(self.title, artist) and not _same(self.title, title):
                artist = strip_title_additions(title) or title
        return self.artist or artist, self.title or title

    def right_way_round(self, song: SongInfo, artist: str | None, title: str) -> SongInfo:
        """The ``song`` that a lookup by ``artist`` and ``title`` (see
        ``instead_of``) found. The song database also finds a song whose artist
        is the title asked for and whose title is the artist: with one of the
        two given, the other one is then as it was asked for, or both would
        say the same."""
        if not self or self.is_whole or not song.found or not artist:
            return song
        as_asked = similarity(song.artist, artist, artist=True) + similarity(song.title, title)
        crossed = similarity(song.artist, title, artist=True) + similarity(song.title, artist)
        return dataclasses.replace(song, artist=artist, title=title) if crossed > as_asked else song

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
        artist, has the name after it."""
        if not self:
            return name
        artist, *rest = _DASH_RE.split(name, maxsplit=1)
        artist, title = self.instead_of(artist if rest else "", rest[0] if rest else name)
        return f"{artist} - {title}" if artist else f"{title} ({name})"


def _same(name: str, other: str) -> bool:
    return similarity(name, other, artist=True) >= MIN_MATCH_SIMILARITY
