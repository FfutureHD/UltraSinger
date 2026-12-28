"""The name a user gives a song (--song_artist, --song_title, --song_year and
--song_genre; in the GUI the fields "Artist" and "Title" of one song).

What is given stays exactly as it is, a typing mistake too. The song is still
looked up, by what is given together with what its file or video gives for the
rest: that adds the year, the genres and the cover, and the artist or the title
when only the other one is given. The name of a lookup made so is the user's,
not the video's: it is not remembered for the video, and a name remembered for
it does not take its place (see ``song_name_memory``)."""

import dataclasses
import itertools
import re
from collections import Counter

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted
from modules.file_song_name import (
    _DASH_RE,
    _NO_ARTIST_RE,
    _UPLOAD_END_RE,
    is_after_title,
    title_without_artist,
)
from modules.musicbrainz_client import UNKNOWN_ARTIST, SongInfo
from modules.name_matching import (
    MIN_MATCH_SIMILARITY,
    normalize_name,
    similarity,
    strip_title_additions,
    titles_match,
)

# Any dash, with the spaces before and after it
_ANY_DASH_RE = re.compile(r"(\s*)[-–—](\s*)")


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
        or a video of which one is given: at the dash that has what is given
        before or after it, else as a name is split without it, at the first
        one ("Artist - Title"). Dashes between spaces come first, then those
        with a space on one side ("Artist- Title"), then, for what is given or
        with ``in_words`` (the title of a video), those without ("Artist-Title",
        but not "Semi-Final" when that is given). A track number is left out,
        and a name that goes on with the title after the dash ("Title - Live at
        Some Place", after the title that is given also "Title - Acoustic") is
        all title."""
        given = self.artist or self.title or ""
        if _ANY_DASH_RE.search(given) and _same(given, name, exactly=True):
            return "", name
        # What is before and after each dash, its spaces, and whether the name is split there anyway
        cuts = [(name[:dash.start()], name[dash.end():], bool(dash[1]) + bool(dash[2]), in_words and dash[0] == "-")
                for dash in _ANY_DASH_RE.finditer(name) if name[:dash.start()].strip() and name[dash.end():].strip()]
        cuts.sort(key=lambda cut: cut[2], reverse=True)
        # (a song can be called "19": what is given tells it from a track number; an artist rather "1999")
        if (cuts and cuts[0][2] and _NO_ARTIST_RE.fullmatch(cuts[0][0]) and not re.fullmatch(r"\d{3,}", cuts[0][0])
                and not _is(given, cuts[0][0]) and not (self.artist and _is(given, cuts[0][1]))):
            return self.split(cuts[0][1], in_words)
        for exactly, (before, after, spaces, usual) in itertools.product((True, False), cuts):
            if _is(given, before, exactly):
                if is_after_title(after, additions=not self.artist):
                    return "", name
                # (after the title that is given, a dash without spaces has anything: "Title-Karaoke")
                if self.artist or spaces or usual:
                    return before, after
            elif _is(given, after, exactly):
                return _DASH_RE.split(before)[0] if self.title else before, after
        cuts = [cut for cut in cuts if cut[2] or cut[3]]
        for before, after, *_ in cuts:
            if not is_after_title(after, additions=True):
                return before, after
        return cuts[0][:2] if cuts and not is_after_title(cuts[0][1]) else ("", name)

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
            if crossed and _is(self.artist, title) and not _same(self.artist, artist):
                title = artist
            shorter = title_without_artist(title, self.artist)
            title = title if is_after_title(shorter, additions=True) else shorter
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

    def in_name(self, name: str, of_video: bool = False) -> str:
        """How a list shows a song that it knew as ``name`` (the title of a
        video, ``of_video``, or a file name): "Artist - Title" with what is
        given; of one alone, with the rest of a name "Artist - Title". A title
        alone, for a name without an artist, has the name after it, unless that
        says the same."""
        if not self:
            return name
        artist, title = self.instead_of(*self.split(name, in_words=of_video))
        if artist:
            return f"{artist} - {title}"
        return title if title.casefold() == name.casefold() else f"{title} ({name})"


def _same(name: str, other: str, exactly: bool = False) -> bool:
    """Whether two names are the same, additions aside, maybe with a typing
    mistake (not with ``exactly``). One with a word more is another one, also
    with one that a search passes over ("Radio - Name", "311- Name")."""
    name, other = (normalize_name(_UPLOAD_END_RE.sub("", text), artist=True) for text in (name, other))
    if name == other or exactly:
        return bool(name) and name == other
    words, others = Counter(name.split()), Counter(other.split())
    return not (words <= others or others <= words) and similarity(name, other, artist=True) >= MIN_MATCH_SIMILARITY


def _is(given: str, name: str, exactly: bool = False) -> bool:
    """Whether a name, or a part of one, is what is ``given``, maybe with what
    goes on with it after a dash ("Mira Quill - Live at Some Place", but not
    "Mira Quill - 1979")."""
    song, *after = _DASH_RE.split(name, maxsplit=1)
    return _same(given, song, exactly) and (not after or is_after_title(after[0], additions=True))
