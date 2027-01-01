"""Data models for the UltraSinger GUI."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from modules.Audio.streaming_platform import is_streaming_link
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
    #   output_folder: str     — path to the song output folder
    #   converted_on: str      — the PC that converted the song (none: this computer)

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
    def shown_title(self) -> str:
        """The name of the song in the queue list: its title, or with the artist
        and title that are typed in its settings."""
        if self.keeps_chart_name:
            return self.title
        return GivenName(clean_song_name(self.settings_overrides.get("song_artist")),
                         clean_song_name(self.settings_overrides.get("song_title"))).in_name(
                             self.title, of_video=self.input_type == "url")
