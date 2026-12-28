"""The name a local file gives its song (--metadata_source): the artist and
title tags of the file, or a file name of the form "Artist - Title"."""

import dataclasses
import re

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted
from modules.musicbrainz_client import SongInfo
from modules.name_matching import strip_title_additions, title_without_part
from modules.os_helper import clean_title_note

# Between the artist and the title; downloaded files also have the long dash of a video title
_DASH_RE = re.compile(r"\s+[-–—]\s+")
# What a file name has before the dash when it names no artist: "03 - Title", "Track 03 - Title", "CD1 - 03 - Title"
_NO_ARTIST_RE = re.compile(r"\s*(?:(?:track|cd|dis[ck])\s*\d)?[\d\s.()\[\]#_-]*", re.IGNORECASE)
# The title that a CD ripper gives a track it does not know, in the languages of the common ones: "Track 13",
# "AudioTrack 14", "Pista Audio 13". The song database lists some as songs (of "Unknown Artist")
_RIPPED_RE = re.compile(
    r"(?:audio\s*)?(?:track|title|titel|piste|pista|traccia|faixa|spår|spor|raita|stopa|ścieżka|parça|дорожка|трек|トラック)"
    r"\s*(?:audio\s*)?\d{1,3}", re.IGNORECASE)
# What an upload adds to its title without brackets: "Artist - Title Lyrics"
_UPLOAD_END_RE = re.compile(r"(?:\s+(?:official|music|lyrics?|video|audio|visuali[sz]er|hd|hq|4k))+$", re.IGNORECASE)
# What after a dash is a release of the song before it, and hardly ever a title: "2015 Remaster", "Remastered 2009",
# "Live at Some Place" ("1979 Remastered" is a song called "1979", "Remastered Hearts" one as well)
_RELEASE_RE = re.compile(
    r"(?:(?:\d{4}\s+)?(?:digital\s+)?remaster|(?:digitally\s+)?remastered)(?:\s+(?:in|version|edition|\d{4}))*\s*(?:[(\[].*)?$"
    r"|live\s+at\b", re.IGNORECASE)
# What is an addition, but as likely the whole title: "Radio (Official Video)", but not "Radio Edit"
_TITLE_TOO_RE = re.compile(r"\s*(?:radio|video)\s*(?:[^\w\s]|$)", re.IGNORECASE)
# The song's number on its album, before the artist or the title: "03. ", "1-03 ", "(03) ", as _said gives them
_NUMBER = r"(?:\d{1,2} )?\d{1,3} "


def _said(name: str) -> str:
    """What a name says, to compare it: its words without case and
    punctuation ("_" stands for what a file name cannot hold), with "|" for
    the dashes between its parts."""
    return "|".join(" ".join(re.findall(r"[^\W_]+", part)) for part in _DASH_RE.split(name.casefold()))


def _without_additions(title: str) -> str:
    """A title without additions like "(Official Video)" and "- Live at Some
    Place". A part after a dash is only taken off when it begins as an
    addition ("2015 Remaster": after its year) and still is one without what
    an upload adds at its end. strip_title_additions alone also takes off a
    part that only ends as one, and with it the title of "Artist - Title
    Lyrics", "Artist - Radio Title Official Video" and "Artist - 1979
    Lyrics"."""
    song, *rest = _DASH_RE.split(title, maxsplit=1)
    part = _UPLOAD_END_RE.sub("", strip_title_additions(rest[0])) if rest else ""
    first = next((word for word in part.split() if not word.isdigit()), "")
    if rest and (not first or strip_title_additions(f"x - {first}") != "x" or strip_title_additions(f"x - {part}") != "x"):
        return f"{strip_title_additions(song)} - {_without_additions(rest[0])}"
    return strip_title_additions(title)


def _tagged(tags: dict) -> tuple[str, str]:
    """What the artist and the title of the tags say, without additions, "" for one that is not there."""
    return _said(_without_additions(tags.get("artist") or "")), _said(_without_additions(tags.get("title") or ""))


def title_without_artist(title: str, artist: str) -> str:
    """A title that says the ``artist`` again ("Artist - Title", "Title -
    Artist") without it. Only when nothing but a release is left of it
    (_RELEASE_RE: "Artist - 2015 Remaster") it is a song called like its
    artist, and keeps the name."""
    said, parts = _said(artist), _DASH_RE.split(title)
    again = [part for part in parts if said and _said(strip_title_additions(part)) == said]
    if not again:
        return title
    others = [part for part in parts if part not in again]
    return " - ".join(again[:1] + others if all(_RELEASE_RE.match(_UPLOAD_END_RE.sub("", part)) for part in others) else others)


def is_after_title(part: str, additions: bool = False) -> bool:
    """Whether the ``part`` of a name after a dash goes on with the title
    before it ("Part 2", "Live at Some Place", "Official Video"): then it is no
    title itself (as "1979", "Radio" and "Video" are). With ``additions`` also
    when it is any other addition ("Acoustic", "Lyrics"): for what follows a
    title for certain."""
    return bool(_RELEASE_RE.match(part) or title_without_part(f"x {part}") == "x" and not part.strip().isdigit()
                or len(part.split()) > 1 and _UPLOAD_END_RE.fullmatch(f" {part}")
                or additions and _without_additions(f"x - {part}") == "x" and not _TITLE_TOO_RE.match(part))


def song_tags(tags: dict) -> dict:
    """The tags of a file (``read_media_metadata``) that are not blank, on one
    line and without control characters, as a title note: they go into names
    and the chart. The title that a CD ripper gives a track it does not know
    ("Track 13") is none, and one that says the artist again goes without
    (see title_without_artist)."""
    tags = {key: clean_title_note(value) for key, value in tags.items()}
    title = tags.get("title", "")
    tags["title"] = "" if _RIPPED_RE.fullmatch(title) else title_without_artist(title, tags.get("artist", ""))
    return {key: value for key, value in tags.items() if value}


def split_file_name(name: str, tags: dict) -> tuple[str, str]:
    """The artist and the title in a file name "Artist - Title" (without its
    extension). A name without an artist is all title: one without a dash;
    for a file whose ``tags`` name the artist, also one with a part after the
    dash ("Title - Part 2"), and one that is their title with an addition or
    the artist after it ("Title - Live", "Title - Artist"), which only they
    tell from an artist and a title. A track number before both ("03 - Artist
    - Title") is left out. (A file without tags is named as ever: split at
    the first " - ".)"""
    if not tags:
        artist, dash, title = name.partition(" - ")
        return (artist, title) if dash else ("", name)
    artist, *rest = _DASH_RE.split(name, maxsplit=1)
    if not rest:
        return "", name
    if _NO_ARTIST_RE.fullmatch(artist) and _DASH_RE.search(_without_additions(rest[0])):
        return split_file_name(rest[0], tags)
    by, song = _tagged(tags)
    # (a title tag with a dash of its own can be the "Artist - Title" of an upload)
    if by and (title_without_part(f"x {rest[0]}") == "x" or song and "|" not in song and re.fullmatch(
            rf"(?:{_NUMBER})?{re.escape(song)}(?:\|{re.escape(by)})?", _said(_without_additions(name)))):
        return "", name
    return artist, rest[0]


def same_name(name: tuple[str, str], other: tuple[str, str]) -> bool:
    """Whether two names (artist and title) are the same for the song
    database: case and punctuation aside, and additions to the title like
    "(Official Video)", which it is asked without."""
    return _said(name[0]) == _said(other[0]) and _said(_without_additions(name[1])) == _said(_without_additions(other[1]))


def is_song_name(artist: str, title: str, tags: dict) -> bool:
    """Whether a file name (its ``artist`` and ``title``, see
    split_file_name) is a name "Artist - Title" that the song keeps when the
    song database finds nothing. It is none when it only repeats the artist
    and the title of the ``tags`` in another form: with a track number before
    one of them ("03. Artist - Title") or with other parts around them
    ("Artist - Album - 03 Title"). (Not told from an artist: an album alone,
    "Album - 03 - Title", the side of a record, "A1 - Title", or a title with
    a dash of its own, "Title - Subtitle". A band whose name is a number, or
    "CD" and a number, is taken for a track.)"""
    if not title.strip() or _NO_ARTIST_RE.fullmatch(artist):
        return False
    # (a dash between the words of a tag or not: "Title: Subtitle" is "Title - Subtitle" in a file name)
    by, song = (re.sub(r"[ |]", "[ |]", said) for said in _tagged(tags))
    if not by or not song:
        return True
    name = _said(f"{strip_title_additions(artist)} - {title}")
    # "Artist - Title", maybe with more after it, but not the title again: of the title song of an album
    if re.match(rf"{by}\|{song}(?!(?:.*\|)?(?:{_NUMBER})?{song}$)", name):
        return True
    return not re.fullmatch(rf"(?:.*\|)?(?:{_NUMBER})?{by}\|(?:.*\|)?(?:{_NUMBER})?{song}(?:[ |].*)?", name)


def with_file_tags(song_info: SongInfo, tags: dict, name: bool = True, report: bool = True) -> SongInfo:
    """The song with the tags of its file (see song_tags) that it has, each on
    its own: artist, title, year (of a date) and genre; the others stay as
    they are. Without ``name``, the artist and title stay too: they are those
    of the file name. Of a tag with several values (two artists) the reader
    gives the first. ``report`` says what named the song."""
    artist, title = (tags.get("artist"), tags.get("title")) if name else (None, None)
    year, genre = re.search(r"(?<!\d)\d{4}(?!\d)", tags.get("year") or ""), tags.get("genre")
    song_info = dataclasses.replace(song_info, artist=artist or song_info.artist, title=title or song_info.title,
                                    year=year.group() if year else song_info.year, genres=genre or song_info.genres)
    more = " and ".join(what for what, tag in (("year", year), ("genre", genre)) if tag)
    if not report:
        return song_info
    named_by = ("tags of the file" if artist or title else
                "file name" + (f", with the {more} of its tags" if more else ""))
    print(f"{ULTRASINGER_HEAD} Named by the {named_by}: {blue_highlighted(song_info.artist)} - "
          f"{blue_highlighted(song_info.title)}")
    return song_info
