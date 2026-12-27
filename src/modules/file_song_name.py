"""The name a local file gives its song (--metadata_source): the artist and
title tags of the file, or a file name of the form "Artist - Title"."""

import dataclasses
import re

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted
from modules.musicbrainz_client import SongInfo
from modules.name_matching import strip_title_additions

# The song's number on its album, before the artist or the title in a file name: "03 ", "03. ", "1-03 ", "(03) "
_NUMBER = r"(?:[(\[#]?(?:\d{1,2}[-.])?\d{1,3}[)\]]?[\s._)-]+)?"
# What a file name has before the dash when it names no artist: "03 - Title", "Track 03 - Title", "CD1 - 03 - Title"
_NO_ARTIST_RE = re.compile(r"\s*(?:(?:track|cd|dis[ck])\s*\d)?[\d\s.-]*", re.IGNORECASE)


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def split_file_name(name: str, tags: dict) -> tuple[str, str]:
    """The artist and the title in a file name "Artist - Title" (without its
    extension). A name without an artist is all title: one without a dash,
    and the title of the ``tags`` with an addition after the dash ("Title -
    Live"), which only the tags tell from an artist and a title. A track
    number before both ("03 - Artist - Title") is left out of the name of a
    file with tags; one without is named as ever."""
    artist, dash, title = name.partition(" - ")
    song, tag_title = (_plain(strip_title_additions(text or "")) for text in (name, tags.get("title")))
    if not dash or (tag_title and " - " not in song and re.fullmatch(_NUMBER + re.escape(tag_title), song)):
        return "", name
    if tags and _NO_ARTIST_RE.fullmatch(artist) and " - " in strip_title_additions(title):
        return split_file_name(title, tags)
    return artist, title


def same_name(name: tuple[str, str], other: tuple[str, str]) -> bool:
    """Whether two names (artist and title) are the same, case, spaces and
    additions like "(Official Video)" aside: the song database, which is
    asked without them, finds the same by both."""
    return all(_plain(strip_title_additions(a)) == _plain(strip_title_additions(b)) for a, b in zip(name, other))


def is_song_name(artist: str, title: str, tags: dict) -> bool:
    """Whether a file name (its ``artist`` and ``title``, see
    split_file_name) is a name "Artist - Title" that the song keeps when the
    song database finds nothing. It is none when it only repeats the artist
    and the title of the ``tags`` in another form: with a track number before
    one of them ("03. Artist - Title"), with other parts around the artist
    ("Artist - Album - 03 Title"), or swapped ("Title - Artist"). (Not told
    from an artist: an album alone, "Album - 03 - Title", or the side of a
    record, "A1 - Title". A band whose name is a number is taken for a track.)"""
    if not title.strip() or _NO_ARTIST_RE.fullmatch(artist):
        return False
    tagged = tags.get("artist") or "", tags.get("title") or ""
    if not all(tagged) or same_name((artist, title), tagged):
        return True
    name = f"{artist} - {title}"
    for said, tag_title in ((name, tagged[1]), (strip_title_additions(name), strip_title_additions(tagged[1]))):
        by, song = (_NUMBER + re.escape(_plain(text)) for text in (tagged[0], tag_title))
        if re.fullmatch(rf"(?:.* - )?(?:{by} - (?:.* - )?{song}|{song} - {by})", _plain(said)):
            return False
    return True


def with_file_tags(song_info: SongInfo, tags: dict, name: bool = True) -> SongInfo:
    """The song with the tags of its file (``read_media_metadata``, without
    blank ones) that it has, each on its own: artist, title, year (of a date)
    and genre; the others stay as they are. Without ``name``, the artist and
    title stay too: they are those of the file name. Of a tag with several
    values (two artists) the reader gives the first."""
    artist, title = (tags.get("artist"), tags.get("title")) if name else (None, None)
    year, genre = re.search(r"(?<!\d)\d{4}(?!\d)", tags.get("year") or ""), tags.get("genre")
    song_info = dataclasses.replace(song_info, artist=artist or song_info.artist, title=title or song_info.title,
                                    year=year.group() if year else song_info.year, genres=genre or song_info.genres)
    more = " and ".join(what for what, tag in (("year", year), ("genre", genre)) if tag)
    named_by = ("tags of the file" if artist or title else
                "file name" + (f", with the {more} of its tags" if more else ""))
    print(f"{ULTRASINGER_HEAD} Named by the {named_by}: {blue_highlighted(song_info.artist)} - "
          f"{blue_highlighted(song_info.title)}")
    return song_info
