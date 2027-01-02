"""Data models for the UltraSinger GUI."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

from modules.Audio.streaming_platform import VideoSearch, is_streaming_link
from modules.given_name import GivenName

from .config import clean_song_name


@dataclass
class LLMProvider:
    """An LLM API provider configuration.

    API keys are stored in the system keyring under
    ``llm_api_key_{id}`` — never in this dataclass or config.json.
    """

    name: str = ""  # display name, e.g. "Groq Free"
    api_base_url: str = ""  # e.g. "https://api.groq.com/openai/v1"
    default_model: str = ""  # e.g. "qwen/qwen3-32b"
    is_default: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    def to_dict(self) -> dict:
        """Serialize for JSON config (no API key!)."""
        return {
            "id": self.id,
            "name": self.name,
            "api_base_url": self.api_base_url,
            "default_model": self.default_model,
            "is_default": self.is_default,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "LLMProvider":
        """Deserialize from JSON config (values of a wrong type, e.g. hand-edited, become text)."""
        def text(key: str) -> str:
            value = data.get(key)
            return value if isinstance(value, str) else ("" if value is None else str(value))

        return cls(
            id=text("id") or uuid.uuid4().hex[:8],
            name=text("name"),
            api_base_url=text("api_base_url"),
            default_model=text("default_model"),
            is_default=data.get("is_default") is True,
        )


def is_web_address(text: str) -> bool:
    """Whether the text is a link that names a host (not "https://[link](https://...)")."""
    try:
        address = urlparse(text)
        return address.scheme.lower() in ("http", "https") and bool(address.hostname) and not re.search(r"\s", text)
    except ValueError:
        return False


@dataclass
class SongAudio:
    """Where the audio of a song that is a Deezer link comes from: the video that
    was found for it, or the video or the file that the user chose."""

    source: str  # URL or file path
    source_type: str  # "url" or "file"
    title: str = ""
    channel: str = ""
    length: float = 0.0  # seconds, 0 = unknown
    chosen: bool = False  # by the user (else found: a sure match)

    @property
    def video_id(self) -> str:
        """The ID of the video on YouTube ("" for a file and the link of another site)."""
        if self.source_type != "url" or not is_web_address(self.source):
            return ""
        address = urlparse(self.source)
        host = (address.hostname or "").removeprefix("www.")
        if host == "youtu.be":
            video_id = address.path.strip("/")
        elif host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
            video_id = parse_qs(address.query).get("v", [""])[0]
        else:
            return ""
        # (it becomes part of a file name: the download of a browser stream)
        return video_id if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", video_id) else ""

    def is_same(self, other: SongAudio) -> bool:
        """Whether it is the same file or video (one video has several addresses)."""
        return self.source == other.source or bool(self.video_id) and self.video_id == other.video_id


@dataclass
class QueueItem:
    """A single item in the conversion queue."""

    input_source: str  # URL or file path
    input_type: str  # "url" or "file"
    title: str  # display title (from browser or filename)
    status: str = "pending"  # pending | running | done | failed | cancelled
    settings_overrides: dict = field(default_factory=dict)
    resolved_config: dict = field(default_factory=dict)  # filled at run time
    video_id: str = ""  # Video ID (for interceptor lookup)
    exit_code: int | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    result_info: dict = field(default_factory=dict)
    # result_info keys (populated during/after conversion):
    #   language: str          — detected language code (e.g. "en", "de")
    #   lyrics_source: str     — "synced" | "plain" | "other version" | "transcribed"
    #   pipeline: str          — "reference" | "plain" | "remote" | "whisper"
    #   whisper_fallback: bool — True if reference pipeline failed
    #   failures: int          — how many steps failed while the conversion went on
    #   failure_lines: list    — one "step: error -> used instead" line each
    #   other_length: str      — that the audio is much longer or shorter than the Deezer track of the song
    #   video: str             — URL of the video that the conversion of a Deezer link found itself
    #   output_folder: str     — path to the song output folder
    # Of a song that is a Deezer link (see video_search):
    audio: SongAudio | None = None  # None: not searched yet, or no sure video
    no_sure_video: bool = False  # searched without a sure match: the user chooses
    search: VideoSearch | None = None  # what the search found, to choose from (not saved)

    @property
    def keeps_chart_name(self) -> bool:
        """Whether the song is an UltraStar txt: it keeps the artist and title of
        its chart, so the typed ones (``song_artist``, ``song_title``) do not apply."""
        return self.input_source.lower().endswith(".txt")

    @property
    def named_by_link(self) -> bool:
        """Whether the song is a Deezer link: it names its track itself, so another
        one (``streaming_url``) does not apply."""
        return is_streaming_link(self.input_source)

    @property
    def needs_choice(self) -> bool:
        """Whether the song waits for the user to choose its video: it is not converted before."""
        return self.no_sure_video and self.audio is None

    @property
    def taken_audio(self) -> SongAudio | None:
        """The video or file that the song has (``audio``); of a finished one, what it was
        converted from, also when its conversion found the video itself (None: not known)."""
        found = self.result_info.get("video") if self.status == "done" else None
        return SongAudio(found, "url") if self.audio is None and found else self.audio

    @property
    def audio_source(self) -> str:
        """What is converted: the video or the file of a Deezer link that has one
        (the link then names the song only), else the song's own source."""
        return self.audio.source if self.audio is not None else self.input_source

    @property
    def audio_type(self) -> str:
        """The type of ``audio_source``, as ``input_type``."""
        return self.audio.source_type if self.audio is not None else self.input_type

    @property
    def audio_video_id(self) -> str:
        """The video ID of ``audio_source``, for the streams that the browser has caught."""
        return self.audio.video_id if self.audio is not None else self.video_id

    @property
    def shown_title(self) -> str:
        """The name of the song in the queue list: its title, or with the artist
        and title that are typed in its settings."""
        if self.keeps_chart_name:
            return self.title
        return GivenName(clean_song_name(self.settings_overrides.get("song_artist")),
                         clean_song_name(self.settings_overrides.get("song_title"))).in_name(
                             self.title, of_video=self.input_type == "url")
