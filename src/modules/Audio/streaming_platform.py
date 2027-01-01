"""A song named by a link to a streaming service (Deezer).

The link names the song: Deezer's public API (no key) gives the artist, the
title, the length, the ISRC and the cover. No audio comes from the service
(it is protected, and taking it from there breaks its terms and the law
against circumventing copy protection): the audio is the video of the same
recording on YouTube Music, then YouTube (see ``matching_videos``), or a file
or video that the user chose (--streaming_url).
"""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Callable

import yt_dlp

from modules.Audio.video_platform import (
    DownloadLimits,
    _FilteredLogger,
    _apply_po_token,
    download_from_video_platform,
    find_song,
    get_video_info,
    video_title_from_info,
)
from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted, gold_highlighted
from modules.errors import InputError
from modules.given_name import GivenName
from modules.musicbrainz_client import SongInfo, song_info_by_isrc
from modules.name_matching import (
    MIN_MATCH_SIMILARITY,
    artist_from_channel,
    is_live_title,
    similarity,
    titles_match,
)
from modules.ProcessData import MediaInfo

_API_URL = "https://api.deezer.com"
_REQUEST_TIMEOUT_S = 15
_MAX_RETRIES = 3
# Answers of a busy or briefly unavailable server; the request is tried again
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
# Deezer's error codes inside an answer with HTTP status 200: 4 is the quota
# (a short pause helps), 800 "no data" (no such track)
_QUOTA_ERROR = 4
_QUOTA_PAUSE_S = 5.0
_NO_DATA_ERROR = 800
_DEEZER_HOSTS = ("deezer.com", "www.deezer.com")
_SHORT_LINK_HOST = "link.deezer.com"
# Firebase dynamic links, shut down in 2025: they lead nowhere any more
_DEAD_LINK_HOSTS = ("deezer.page.link", "dzr.page.link")
_TRACK_PATH_RE = re.compile(r"^/(?:[a-z]{2}(?:-[a-z]{2,4})?/)?track/(\d+)/?$", re.IGNORECASE)
_COLLECTION_PATH_RE = re.compile(r"^/(?:[a-z]{2}(?:-[a-z]{2,4})?/)?(playlist|album)/(\d+)/?$", re.IGNORECASE)
# Deezer allows about 50 requests in 5 seconds: the pages of a list come at this distance
_PAGE_PAUSE_S = 0.2
_PAGE_SIZE = 100
# Pages of one list that are read at most (5000 tracks; a playlist holds 2000, an album far fewer)
_MAX_PAGES = 50
# The most that the audio may be off the track's length, in seconds
MAX_LENGTH_DIFFERENCE_S = 3.0
# From this difference to the track's length on, in seconds, the audio that the user
# chose for it (--streaming_url) is told to be of another length
OTHER_LENGTH_S = 10.0
# Candidate videos of one search that are looked at in full (one request each)
_MAX_CANDIDATES = 6
# Videos that are shown to the user who chooses one
_MAX_SHOWN = 8
# In the platform's messages when it refuses this computer, whatever the video: the bot
# check and the limit of requests
_REFUSED = re.compile(r"not a bot|captcha|rate.?limit|HTTP Error 429|likely being blocked", re.IGNORECASE)
# In the messages of a request without an answer (yt-dlp names the cause of such an error),
# or with one that an outdated yt-dlp gets for every video
_NO_ANSWER = re.compile(r"try again later|caused by|HTTP Error|timed out|unable to download|on this app", re.IGNORECASE)
# In the messages about the video itself, which cannot be downloaded either. Not "Requested
# format is not available" and "DRM protected": an outdated yt-dlp gets them for every video
_VIDEO_BLOCKED = re.compile(
    r"video (is )?(unavailable|not available|no longer available|private)|private video|removed|deleted|terminated"
    r"|recording is not available|video isn.t available any"
    r"|members|your age|age.restricted|inappropriate|your country|copyright|premiere|live event|requires payment",
    re.IGNORECASE)
# Of these, the videos that are there for an account of the right age or a member
_ACCOUNT_ASKED = re.compile(r"members|your age|age.restricted|inappropriate", re.IGNORECASE)
# The error of a track without a matching video (the GUI then lets the user choose one)
NO_SURE_VIDEO = "no video on YouTube Music or YouTube matches"
# YouTube Music's search filter "Songs"
_SONGS_FILTER = "EgWKAQIIAWoMEA4QChADEAQQCRAF"


@dataclass
class DeezerTrack:
    """The track of a Deezer link, as the public API names it."""
    id: int
    artist: str
    title: str
    # The title without "Remastered 2011" and the like: what a video is searched by
    title_short: str
    duration: float
    isrc: str = ""
    cover_url: str = ""
    # The release date of the track's album (a compilation's date is not the song's)
    release_date: str = ""
    # Every artist of the track, the main one first
    artists: list[str] = field(default_factory=list)


def is_streaming_link(path: str) -> bool:
    """Whether the input (-i) is a link of Deezer (also the ones that end with
    an error: an artist's, a playlist's, a dead link)."""
    try:
        host = (urllib.parse.urlparse(path.strip()).hostname or "").lower()
    except ValueError:  # "http://[abc": a video link for yt-dlp to refuse
        return False
    return host in _DEEZER_HOSTS or host == _SHORT_LINK_HOST or host in _DEAD_LINK_HOSTS


def _deezer_path(link: str) -> tuple[str, urllib.parse.ParseResult]:
    """The link, stripped, and its parts on deezer.com (a short link
    resolved first).

    Raises:
        InputError: for a dead Firebase link and a host that is not Deezer's."""
    link = link.strip()
    parsed = urllib.parse.urlparse(link)
    host = (parsed.hostname or "").lower()
    if host in _DEAD_LINK_HOSTS:
        raise InputError(f"{ULTRASINGER_HEAD} the link {blue_highlighted(link)} is a Firebase link of Deezer, "
                         f"which no longer works: open it in the browser and give the link of the track "
                         f"(deezer.com/track/<id>)")
    if host == _SHORT_LINK_HOST:
        parsed = urllib.parse.urlparse(_resolved(link))
        host = (parsed.hostname or "").lower()
    if host not in _DEEZER_HOSTS:
        raise InputError(f"{ULTRASINGER_HEAD} the link {blue_highlighted(link)} is no link of a Deezer track")
    return link, parsed


def deezer_link_kind(link: str) -> tuple[str, int]:
    """What a Deezer link names: ``("track", id)``, ``("playlist", id)`` or
    ``("album", id)`` (a short link is resolved first).

    Raises:
        InputError: for a link that names none of them."""
    link, parsed = _deezer_path(link)
    match = _TRACK_PATH_RE.match(parsed.path)
    if match:
        return "track", int(match.group(1))
    match = _COLLECTION_PATH_RE.match(parsed.path)
    if match:
        return match.group(1).lower(), int(match.group(2))
    kind = next((k for k in ("artist", "podcast", "episode", "show") if f"/{k}/" in f"{parsed.path}/"), None)
    raise InputError(f"{ULTRASINGER_HEAD} {blue_highlighted(link)} is no link of a Deezer track, playlist "
                     f"or album" + (f" (a Deezer {kind} cannot be converted)" if kind else ""))


def deezer_track_id(link: str, own_audio: bool = False) -> int:
    """The id of the track that a Deezer link names (``deezer.com/<lang>/track/<id>``,
    with or without ``www.`` and the language, query parameters dropped); a
    short link (``link.deezer.com/s/...``) is resolved first.

    Raises:
        InputError: for a link that names no track (a playlist or album
            link says to use the GUI, which queues their tracks; with
            ``own_audio``, the user's file or video that the link names, to
            give the link of its track)."""
    kind, track_id = deezer_link_kind(link)
    if kind != "track" and own_audio:
        raise InputError(f"{ULTRASINGER_HEAD} {blue_highlighted(link.strip())} is a Deezer {kind}: to name your file or "
                         f"video by it, open its song on Deezer and give the link of that track")
    if kind != "track":
        raise InputError(f"{ULTRASINGER_HEAD} {blue_highlighted(link.strip())} is a Deezer {kind}: the command "
                         f"line converts one song, give the link of a track, or add the {kind} in the GUI, "
                         f"which queues each of its tracks")
    return track_id


class _DeezerRedirects(urllib.request.HTTPRedirectHandler):
    """Follows the redirects of a short link only to hosts of Deezer."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if (urllib.parse.urlparse(newurl).hostname or "").lower() not in (*_DEEZER_HOSTS, _SHORT_LINK_HOST):
            raise urllib.error.URLError(f"it leads to {newurl.split('?')[0]}, not to Deezer")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _resolved(link: str, opener: urllib.request.OpenerDirector | None = None) -> str:
    """Where a short link of Deezer leads: the address that its redirects end at."""
    opener = opener or urllib.request.build_opener(_DeezerRedirects)
    request = urllib.request.Request(link, method="GET", headers={"User-Agent": "UltraSinger/1.0"})
    try:
        with opener.open(request, timeout=_REQUEST_TIMEOUT_S) as response:
            target = response.geturl()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise InputError(f"{ULTRASINGER_HEAD} the short link {blue_highlighted(link)} cannot be opened ({error})")
    if (urllib.parse.urlparse(target).hostname or "").lower() == _SHORT_LINK_HOST:
        raise InputError(f"{ULTRASINGER_HEAD} the short link {blue_highlighted(link)} does not lead to a track: "
                         f"give the link of the track (deezer.com/track/<id>)")
    return target


def _get_json(url: str, opener: Callable[..., Any] = urllib.request.urlopen,
              sleep: Callable[[float], None] = time.sleep, what: str = "track") -> dict:
    """The JSON answer of Deezer's API. A busy server (HTTP 429, 5xx) and the
    quota error (HTTP 200 with an ``error`` object, code 4) are tried again
    after a pause; other errors in the body (800 no data) end with an InputError
    that names ``what`` was asked for."""
    request = urllib.request.Request(url, headers={"User-Agent": "UltraSinger/1.0"})
    failure = ""
    for attempt in range(_MAX_RETRIES + 1):
        if attempt:
            sleep(_QUOTA_PAUSE_S * attempt)
        try:
            with opener(request, timeout=_REQUEST_TIMEOUT_S) as response:
                answer = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            failure = f"HTTP {error.code}"
            if error.code in _RETRY_STATUS:
                continue
            raise InputError(f"{ULTRASINGER_HEAD} Deezer does not answer ({failure})")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException) as error:
            failure = str(error)
            continue
        if not isinstance(answer, dict):
            failure = "an answer that is no object"
            continue
        error_object = answer.get("error")
        if not error_object:
            return answer
        if not isinstance(error_object, dict):
            error_object = {"message": str(error_object)}
        code = error_object.get("code")
        failure = f"{error_object.get('message', 'error')}, code {code}"
        if code == _QUOTA_ERROR:
            continue
        if code == _NO_DATA_ERROR:
            raise InputError(f"{ULTRASINGER_HEAD} Deezer has no such {what} (private, removed or a wrong link)")
        raise InputError(f"{ULTRASINGER_HEAD} Deezer refused the request ({failure})")
    raise InputError(f"{ULTRASINGER_HEAD} Deezer does not answer ({failure})")


def get_deezer_track(track_id: int, **kwargs: Any) -> DeezerTrack:
    """The track with this id, from Deezer's public API."""
    data = _get_json(f"{_API_URL}/track/{track_id}", **kwargs)
    artist = ((data.get("artist") or {}).get("name") or "").strip()
    title = (data.get("title") or "").strip()
    if not artist or not title:
        raise InputError(f"{ULTRASINGER_HEAD} Deezer gave no artist or title for the track {track_id}")
    album = data.get("album") or {}
    artists = [artist] + [name for name in (c.get("name", "").strip() for c in data.get("contributors") or [])
                          if name and name != artist]
    return DeezerTrack(
        id=track_id, artist=artist, title=title,
        title_short=(data.get("title_short") or title).strip(),
        duration=float(data.get("duration") or 0),
        isrc=(data.get("isrc") or "").strip().upper(),
        cover_url=album.get("cover_xl") or album.get("cover_big") or "",
        release_date=(data.get("release_date") or album.get("release_date") or "").strip(),
        artists=artists,
    )


def track_of_link(link: str, own_audio: bool = False) -> DeezerTrack:
    """The track that a Deezer link names, told in the console (``own_audio``:
    see ``deezer_track_id``).

    Raises:
        InputError: for a link that is no track's, a track that Deezer does not
            know and a server that does not answer."""
    track = get_deezer_track(deezer_track_id(link, own_audio))
    print(f"{ULTRASINGER_HEAD} Deezer track: {blue_highlighted(track.artist)} - "
          f"{blue_highlighted(track.title_short)} ({track.duration:.0f} s)")
    return track


def other_length(track: DeezerTrack, audio_s: float | None) -> str | None:
    """What the user is told about an audio of ``audio_s`` seconds that is much
    longer or shorter than the track (from ``OTHER_LENGTH_S`` on): it may be of
    another version. None for one that is not, or without both lengths."""
    if not audio_s or not track.duration or abs(audio_s - track.duration) < OTHER_LENGTH_S:
        return None
    return (f"the audio is {abs(audio_s - track.duration):.0f} s {'longer' if audio_s > track.duration else 'shorter'} "
            f"than the Deezer track ({audio_s:.0f} s, the track {track.duration:.0f} s): it may be another version "
            f"of the song")


@dataclass
class CollectionTrack:
    """One track of a playlist or album, as its listing names it."""
    id: int
    artist: str
    title: str

    @property
    def link(self) -> str:
        return f"https://www.deezer.com/track/{self.id}"

    @property
    def display(self) -> str:
        return f"{self.artist} - {self.title}" if self.artist else self.title


def _api_page_url(url: str) -> str:
    """The ``next`` of a listing, which is followed only on Deezer's API."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != urllib.parse.urlparse(_API_URL).hostname:
        raise InputError(f"{ULTRASINGER_HEAD} Deezer's list points to {url.split('?')[0]}, not to its API")
    return url


def get_deezer_collection(kind: str, collection_id: int, *, pause: Callable[[float], None] = time.sleep,
                          cancelled: Callable[[], bool] = lambda: False, problems: list[str] | None = None,
                          **kwargs: Any) -> tuple[str, list[CollectionTrack]]:
    """The title and the tracks of a public playlist or album, page by page
    (``next``), with a pause between the requests for Deezer's rate limit.
    A track without an id (removed from the list) is left out. A page that
    fails after the first keeps the tracks read so far (its message is added to
    ``problems``); ``cancelled`` is asked before each page and ends the reading.

    Raises:
        InputError: for a private or deleted list (Deezer's ``error`` object),
            an empty one or a server that does not answer."""
    if kind not in ("playlist", "album"):
        raise ValueError(f"no such kind of list: {kind}")
    head = _get_json(f"{_API_URL}/{kind}/{collection_id}", what=kind, **kwargs)
    title = (head.get("title") or "").strip() or f"{kind} {collection_id}"
    tracks: list[CollectionTrack] = []
    url = f"{_API_URL}/{kind}/{collection_id}/tracks?limit={_PAGE_SIZE}"
    for _ in range(_MAX_PAGES):
        if cancelled():
            break
        pause(_PAGE_PAUSE_S)
        try:
            page = _get_json(url, what=kind, **kwargs)
        except InputError as error:
            if not tracks:
                raise
            if problems is not None:
                problems.append(f"only the first {len(tracks)} tracks of {blue_highlighted(title)} were read: {error}")
            break
        for entry in page.get("data") or []:
            if not isinstance(entry, dict):
                continue
            track_id = entry.get("id")
            name = (entry.get("title") or "").strip()
            if not isinstance(track_id, int) or track_id <= 0 or not name:
                continue
            artist = ((entry.get("artist") or {}).get("name") or "").strip()
            tracks.append(CollectionTrack(track_id, artist, name))
        next_url = page.get("next")
        if not next_url:
            break
        url = _api_page_url(next_url)
    if not tracks:
        raise InputError(f"{ULTRASINGER_HEAD} the Deezer {kind} {blue_highlighted(title)} has no tracks")
    return title, tracks


def _search_urls(track: DeezerTrack) -> list[str]:
    """The searches, in order: YouTube Music's songs, all its results, then YouTube."""
    query = f"{track.artist} {track.title_short}"
    quoted = urllib.parse.quote_plus(query)
    return [
        f"https://music.youtube.com/search?q={quoted}&sp={_SONGS_FILTER}",
        f"https://music.youtube.com/search?q={quoted}",
        f"ytsearch10:{query}",
    ]


def _list_candidates(search: str, cookiefile: str | None, po_token: str | None,
                     problems: list[str] | None = None) -> list[dict]:
    """The videos of a search, listed flat (no request for each): their id, URL
    and title, and the channel and the length where the search knows them (YouTube's
    does, YouTube Music's does not). Why the search failed is added to ``problems``."""
    options = _apply_po_token({"cookiefile": cookiefile, "logger": _FilteredLogger(),
                               "extract_flat": True, "skip_download": True}, po_token)
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(search, download=False)
    except yt_dlp.utils.YoutubeDLError as error:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the search {search.split('?')[0]} failed "
              f"({_first_line(error)}) - the next one is tried")
        if problems is not None:
            problems.append(_first_line(error))
        return []
    return [e for e in (info or {}).get("entries") or []
            if e and e.get("id") and "/browse/" not in (e.get("url") or "") and e.get("ie_key", "Youtube") == "Youtube"]


def _first_line(error: Exception) -> str:
    return str(error).splitlines()[0] if str(error) else repr(error)


def _refusal(problems: list[str]) -> str:
    """The problem that is the platform's refusal of this computer, or ""."""
    return next((problem for problem in problems if _REFUSED.search(problem)), "")


def video_is_blocked(message: str) -> bool:
    """Whether an error of yt-dlp is about the video (private, blocked in the country, ...).
    Any other one leaves it open whether it is the recording of the track."""
    return (not (_REFUSED.search(message) or _NO_ANSWER.search(message))
            and _VIDEO_BLOCKED.search(message) is not None)


def _needs_account(message: str) -> bool:
    """Whether a video is blocked only without the account it asks for."""
    return video_is_blocked(message) and _ACCOUNT_ASKED.search(message) is not None


def _same_title(track: DeezerTrack, info: dict) -> bool:
    """Whether the video (its yt-dlp info) has the title of the track."""
    _, video_track, video_title, _ = video_title_from_info(info, verbose=False)
    return any(titles_match(wanted, found) for wanted in (track.title_short, track.title)
               for found in (video_track, video_title))


def _other_take(track: DeezerTrack, info: dict) -> bool:
    """Whether the video is a live take of a track that is none (a live recording
    of the track's own is looked for as a live one)."""
    video_title = video_title_from_info(info, verbose=False)[2]
    return is_live_title(video_title, track.title_short) and not is_live_title(track.title, track.title_short)


def _same_artist(track: DeezerTrack, info: dict) -> bool:
    """Whether the video is by an artist of the track: its ``artist`` (several
    ones may be named, "A, B") or its channel (a "Topic" channel without its
    addition, see ``artist_from_channel``) is one of them."""
    names = [n.strip() for n in re.split(r",|&|\band\b|\bx\b", info.get("artist") or "", flags=re.IGNORECASE)]
    names.append((info.get("artist") or "").strip())
    names.append(artist_from_channel((info.get("channel") or info.get("uploader") or "").strip()))
    return any(similarity(name, artist, artist=True) >= MIN_MATCH_SIMILARITY
               for name in names if name for artist in track.artists)


def video_matches(track: DeezerTrack, info: dict) -> bool:
    """Whether the video (its yt-dlp info) is the recording of the track: the
    title and the artist match, it is no live take, and its length is within
    ``MAX_LENGTH_DIFFERENCE_S`` of the track's."""
    if not _same_title(track, info) or not _same_artist(track, info) or _other_take(track, info):
        return False
    length = info.get("duration")
    return length is not None and abs(float(length) - track.duration) <= MAX_LENGTH_DIFFERENCE_S


@dataclass
class VideoCandidate:
    """A video that the searches for a track found."""
    url: str
    # Its yt-dlp info: in full, or what the search lists of a video that was not looked at
    info: dict
    # Whether it is the recording of the track (see video_matches)
    sure: bool = False
    # It could not be looked at without an account (age-restricted, members only)
    needs_account: bool = False


def _searched_videos(track: DeezerTrack, cookiefile: str | None, po_token: str | None, problems: list[str] | None,
                     look: Callable[[], bool] = lambda: True) -> Iterator[VideoCandidate]:
    """The videos that the searches for the track list (see ``matching_videos``),
    the sure ones and the others; one can come again, from a later search. Without
    ``look`` (asked before each) no video is looked at in full any more, and none is sure."""
    seen: set[str] = set()
    for search in _search_urls(track):
        looked_at = 0
        for entry in _list_candidates(search, cookiefile, po_token, problems):
            if entry["id"] in seen:
                continue
            url = entry.get("url") or f"https://www.youtube.com/watch?v={entry['id']}"
            title = entry.get("title") or ""
            listed_length = entry.get("duration")
            if (looked_at >= _MAX_CANDIDATES
                    or title and not (titles_match(track.title_short, title) or search.startswith("ytsearch"))
                    or listed_length and abs(float(listed_length) - track.duration) > MAX_LENGTH_DIFFERENCE_S
                    or not look()):
                yield VideoCandidate(url, entry)
                continue
            seen.add(entry["id"])
            looked_at += 1
            try:
                info = get_video_info(url, cookiefile, po_token)
            except yt_dlp.utils.YoutubeDLError as error:
                if _needs_account(str(error)):
                    yield VideoCandidate(url, entry, needs_account=True)
                elif problems is not None and not video_is_blocked(str(error)):
                    problems.append(_first_line(error))
                    yield VideoCandidate(url, entry)
                continue
            yield VideoCandidate(url, info, video_matches(track, info))


def matching_videos(track: DeezerTrack, cookiefile: str | None = None, po_token: str | None = None,
                    problems: list[str] | None = None) -> Iterator[tuple[str, dict]]:
    """The videos of the track's recording, as (URL, yt-dlp info), the best
    search's first: YouTube Music's songs, all its results, then YouTube. The
    searches list the candidates flat; only a candidate whose listed title
    matches (and, where listed, whose length fits) is extracted in full, up to
    ``_MAX_CANDIDATES`` for each search, and the next search is made only when
    the caller asks for more. Why a search failed or a video could not be looked
    at is added to ``problems``: there may be a matching video all the same."""
    for candidate in _searched_videos(track, cookiefile, po_token, problems):
        if candidate.sure:
            yield candidate.url, candidate.info


@dataclass
class VideoSearch:
    """What the search for the video of a track found (see ``find_videos``)."""
    track: DeezerTrack
    # The video of the track's recording, when there is one
    sure: VideoCandidate | None = None
    # Everything that was found (see to_choose_from)
    videos: list[VideoCandidate] = field(default_factory=list)
    # Why the search could not tell whether there is a sure one ("" when it could)
    problem: str = ""
    # The problem is that the platform refuses this computer: the next search would end the same way
    refused: bool = False
    # Whether every search was made (not ended at the first sure video)
    complete: bool = False
    # There is no sure one, but one that a search with an account may find to be sure
    needs_account: bool = False

    def to_choose_from(self, has_account: bool = False) -> list[VideoCandidate]:
        """The videos to choose from, the closest to the track first. Those that need
        an account count only for a conversion that has one (``has_account``)."""
        return _closest_first(self.track, [video for video in self.videos if has_account or not video.needs_account])


def _only_lacks_account(track: DeezerTrack, video: VideoCandidate) -> bool:
    """Whether the video may be the recording of the track, but needs an account to be looked at."""
    return video.needs_account and _same_title(track, video.info) and not _other_take(track, video.info)


def _closest_first(track: DeezerTrack, videos: list[VideoCandidate]) -> list[VideoCandidate]:
    """The videos to choose from: those with the title of the track (all, when none
    has it, or only some that need an account), a sure one first, then one that may
    be it but needs an account (its length is often not listed), then by the artist,
    no live take, and the length."""
    named = [video for video in videos if _same_title(track, video.info)]
    if not all(video.needs_account for video in named):
        videos = named

    def distance(video: VideoCandidate) -> tuple:
        length = video.info.get("duration")
        return (not video.sure, not _only_lacks_account(track, video), length is None,
                not _same_artist(track, video.info), _other_take(track, video.info),
                abs(float(length or 0) - track.duration))

    return sorted(videos, key=distance)[:_MAX_SHOWN]


def find_videos(track: DeezerTrack, *, all_videos: bool = False,
                cancelled: Callable[[], bool] = lambda: False) -> VideoSearch:
    """Searches the video of the track as ``matching_videos`` does, and keeps those
    that are not sure, for the user to choose from. It ends at the first sure one
    (``all_videos``: only when all searches are through), when it is ``cancelled``,
    and when the platform refuses this computer (with ``all_videos`` it goes on with
    what the searches list, without looking at a video in full)."""
    search = VideoSearch(track)
    problems: list[str] = []
    found: dict[str, VideoCandidate] = {}
    for video in _searched_videos(track, None, None, problems, look=lambda: not _refusal(problems)):
        key = video.info.get("id") or video.url
        # (a video that was looked at stays; of the others the one whose length is listed)
        if key not in found or video.sure or not found[key].info.get("duration"):
            found[key] = video
        if video.sure and search.sure is None:
            search.sure = video
        if cancelled() or not all_videos and (search.sure or _refusal(problems)):
            break
    else:
        search.complete = True
    search.videos = list(found.values())
    if search.sure is None:
        search.refused = bool(_refusal(problems))
        search.problem = _refusal(problems) or next(iter(problems), "")
        search.needs_account = any(_only_lacks_account(track, video) for video in search.videos)
    return search


def _download_cover(url: str, opener: Callable[..., Any] = urllib.request.urlopen) -> bytes | None:
    """The cover image at ``url``, or None (the song then gets the video's
    thumbnail, as without a cover from the song database)."""
    try:
        with opener(urllib.request.Request(url, headers={"User-Agent": "UltraSinger/1.0"}),
                    timeout=_REQUEST_TIMEOUT_S) as response:
            return response.read() or None
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the cover of Deezer could not be loaded ({error})")
        return None


def song_of_track(track: DeezerTrack, given: GivenName = GivenName(), look_up: bool = True) -> SongInfo:
    """The song as the chart names it: Deezer's artist, title and cover; the
    year and genres from MusicBrainz by the track's ISRC, then from its
    search by name for what the ISRC lacked (an unknown ISRC, 404, goes
    straight to it), the album date of Deezer last (wrong for compilations).
    What the user has ``given`` (see ``given_name``) stands in the place of
    Deezer's. Without ``look_up`` MusicBrainz is not asked at all."""
    artist, title = given.instead_of(track.artist, track.title_short, crossed=False)
    found = song_info_by_isrc(track.isrc, track.duration) if track.isrc and look_up else None
    year, genres = (found.year, found.genres) if found else (None, None)
    if look_up and not (year and genres):
        # (Deezer named the song already: a busy song database is not waited for long)
        named = find_song(artist, title, track.title_short, duration=track.duration,
                          fallback=True, given=given)
        if named.found:
            year, genres = year or named.year, genres or named.genres
    year = year or (track.release_date[:4] if track.release_date[:4].isdigit() else None)
    song = given.named(SongInfo(title=title, artist=artist, year=year, genres=genres, found=True))
    if track.cover_url:
        song.cover_image_data = _download_cover(track.cover_url)
        if song.cover_image_data:
            song.cover_url = track.cover_url
    return song


def download_from_streaming_link(link: str, output_folder_path: str, cookiefile: str | None = None, *,
                                 keep_audio_in_video: bool = False,
                                 po_token: str | None = None,
                                 limits: DownloadLimits = DownloadLimits(),
                                 title_note: str | None = None,
                                 given: GivenName = GivenName()) -> tuple[str, str, str, MediaInfo]:
    """The song of a Deezer track link, downloaded from the video that matches
    it (see ``matching_videos``); the same result as ``download_from_video_platform``.
    A video that fails to download (blocked in the country, age-restricted,
    members only) gives way to the next one. A name that the user has ``given``
    names the song only: the video is that of the track.

    Raises:
        InputError: for a link that is no track's, a track Deezer does not know,
            a track without a matching video (the audio can be given as a local
            file or another video, with the link as --streaming_url), one whose
            video cannot be downloaded, and a platform that cannot be searched."""
    track = track_of_link(link)
    song = song_of_track(track, given)
    problems: list[str] = []
    failed = ""
    for url, info in matching_videos(track, cookiefile, po_token, problems):
        print(f"{ULTRASINGER_HEAD} Audio from the video {blue_highlighted(url)}")
        try:
            return download_from_video_platform(
                url, output_folder_path, cookiefile, keep_audio_in_video=keep_audio_in_video,
                po_token=po_token, limits=limits, title_note=title_note, song_info=song, info=info)
        except Exception as error:  # noqa: BLE001 - the failed song folder is removed; another video may work
            print(f"{ULTRASINGER_HEAD} {gold_highlighted('Warning:')} the video cannot be downloaded "
                  f"({_first_line(error)}) - the next one is tried")
            failed = failed or _first_line(error)
    name = f"{track.artist} - {track.title_short} ({track.duration:.0f} s)"
    own_audio = ("give the audio as a local file or a video link of your own (-i) and this link with "
                 "--streaming_url, which takes the name and the cover from it")
    # (not downloaded and not searched are not the same as not found: see NO_SURE_VIDEO)
    if failed:
        raise InputError(f"{ULTRASINGER_HEAD} the video that matches {name} cannot be downloaded ({failed}): "
                         f"try again later, or {own_audio}")
    if problems:
        raise InputError(f"{ULTRASINGER_HEAD} the videos for {name} cannot be searched now "
                         f"({_refusal(problems) or problems[0]}): try again later, or {own_audio}")
    raise InputError(f"{ULTRASINGER_HEAD} {NO_SURE_VIDEO} {name}: {own_audio} (in the GUI: Choose... at the song)")
