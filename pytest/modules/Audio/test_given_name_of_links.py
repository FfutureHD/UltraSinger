"""A song's name as given (modules.given_name), for a video link and a Deezer
track link: it stays exactly as given, and the song is looked up by it."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules import song_name_memory
from modules.Audio import streaming_platform, video_platform
from modules.given_name import GivenName
from modules.musicbrainz_client import SongInfo

LINK = "https://www.youtube.com/watch?v=abc"
FOUND = SongInfo(title="Found Title", artist="Found Artist", year="2001", genres="Pop",
                 cover_url="https://covers/1", found=True)


class _Lookups(list):
    """The searches of the song database (title, artist), which finds ``found`` by each. Only for a Deezer
    track, which has its name already, a busy one is not waited for long."""

    def __init__(self, monkeypatch, found, has_a_name=False):
        super().__init__()

        def search(title, artist, fallback=False, **kwargs):
            assert fallback == has_a_name
            self.append((title, artist))
            return found if found is not None else SongInfo(title=title, artist=artist or "Unknown Artist")
        monkeypatch.setattr(video_platform, "search_musicbrainz", search)


class TestVideo:
    INFO = {"title": "Some Title - Some Artist (Live)", "channel": "Some Channel", "id": "abc", "extractor_key": "Site",
            "duration": 180, "thumbnail": "https://thumbnail"}

    def _download(self, tmp_path, monkeypatch, found, given, info=None):
        lookups = _Lookups(monkeypatch, found)

        def download(url, basename, folder, *args):
            path = Path(folder, f"{basename}.mp4")
            path.write_bytes(b"")
            return str(path)
        monkeypatch.setattr(video_platform, "get_video_info", lambda *args: dict(info or self.INFO))
        monkeypatch.setattr(video_platform, "__download_video_with_audio", download)
        monkeypatch.setattr(video_platform, "separate_audio_video", lambda *args, **kwargs: ("a.mp3", "v.mp4", "mp3", "mp4"))
        monkeypatch.setattr(video_platform, "__download_thumbnail", lambda *args, **kwargs: "https://thumbnail")
        monkeypatch.setattr(video_platform, "save_image", lambda *args: None)
        tmp_path.mkdir(parents=True, exist_ok=True)
        basename, _, _, media_info = video_platform.download_from_video_platform(LINK, str(tmp_path), given=given)
        return basename, media_info, lookups

    def test_looked_up_and_named_as_given(self, tmp_path, monkeypatch):
        song_name_memory.remember("Site:abc", SongInfo(title="Remembered", artist="Somebody", found=True))
        found = SongInfo(title="Paper Boats", artist="Mira Quill", year="2001", genres="Pop", found=True,
                         cover_url="https://covers/1", cover_image_data=b"image")
        given = GivenName("Mira Quil", "paper boats")
        basename, media_info, lookups = self._download(tmp_path, monkeypatch, found, given)
        assert lookups == [("paper boats", "Mira Quil")]
        assert basename == "Mira Quil - paper boats"
        assert (media_info.year, media_info.genre) == ("2001", "Pop")
        assert media_info.cover_url == "https://thumbnail"  # (a live recording, by the video's own title)
        _, media_info, _ = self._download(tmp_path, monkeypatch, found, given, {**self.INFO, "title": "Mira Quill - Paper Boats"})
        assert media_info.cover_url == "https://covers/1"
        assert song_name_memory.remembered("Site:abc").title == "Remembered"

    def test_one_alone(self, tmp_path, monkeypatch):
        """A video title "Title - Artist", put right by the one that is given; the title that is not given
        has the marks of the video."""
        for number, (given, name) in enumerate(((GivenName(artist="Some Artist"), "Some Artist - Some Title (Live)"),
                                                (GivenName(title="Some Title"), "Some Artist - Some Title"))):
            basename, _, lookups = self._download(tmp_path / str(number), monkeypatch, None, given)
            assert len(lookups) == 1
            assert basename == name

    def test_no_lookup_with_the_tags_only(self, tmp_path, monkeypatch):
        basename, media_info, lookups = self._download(
            tmp_path, monkeypatch, FOUND, GivenName(artist="Some Artist", lookup=False))
        assert lookups == []
        assert basename == "Some Artist - Some Title (Live)"
        assert media_info.cover_url == "https://thumbnail"

    @pytest.mark.parametrize("title, given, name", [
        # A long dash is one between the artist and the title too
        ("Mira Quill \u2013 Paper Boats (Official Video)", GivenName(artist="Mira Quill"), ("Mira Quill", "Paper Boats")),
        ("Mira Quill \u2013 Paper Boats (Official Video)", GivenName(title="Paper Boats"), ("Mira Quill", "Paper Boats")),
        # A song called like its artist: the channel is not its title
        ("Mira Quill (Official Video)", GivenName(artist="Mira Quill"), ("Mira Quill", "Mira Quill")),
        ("Paper Boats - Live at Some Place", GivenName(title="Paper Boats"), ("Some Records", "Paper Boats")),
        ("Paper Boats - Mira Quill Official Video", GivenName(title="Paper Boats"), ("Mira Quill", "Paper Boats")),
        ("Paper Boats - Mira Quill - Lyrics", GivenName(artist="Mira Quill"), ("Mira Quill", "Paper Boats")),
        # As without a name given: any dash
        ("DJ Someone- Paper Boats (Official Video)", GivenName(artist="Mira Quill"), ("Mira Quill", "Paper Boats")),
        ("Mira Quill-Lodki na vode", GivenName(title="Paper Boats"), ("Mira Quill", "Paper Boats")),
        ("03 - Paper Boats", GivenName(artist="Mira Quill"), ("Mira Quill", "Paper Boats")),
    ])
    def test_the_title_of_the_video(self, title, given, name):
        artist, song, video_title, _ = video_platform.video_title_from_info(
            {"title": title, "channel": "Some Records"}, given=given)
        assert (artist, song.removesuffix(" (Official Video)"), video_title) == (*name, title)

    def test_the_own_channel_of_the_artist(self):
        """A dash without spaces is one in a word of the title there."""
        for channel, song in (("MiraQuillVEVO", "Semi-Final"), ("Some Records", "Final")):
            assert video_platform.video_title_from_info(
                {"title": "Semi-Final", "channel": channel}, given=GivenName(artist="Mira Quill"))[:2] == ("Mira Quill", song)

    def test_artist_and_track_of_a_label(self):
        """They are never the wrong way round, and the artist stays."""
        info = {"title": "Lantern", "artist": "Some Label Band", "track": "Mira Quill"}
        assert video_platform.video_title_from_info(info, given=GivenName(artist="Mira Quill"))[:2] == ("Mira Quill", "Mira Quill")
        assert video_platform.video_title_from_info(info, given=GivenName(title="Lantern"))[:2] == ("Some Label Band", "Lantern")
        info["track"] = "Some Musical - Lantern"
        assert video_platform.video_title_from_info(info, given=GivenName(title="Lantern"))[:2] == ("Some Label Band", "Lantern")

    def test_another_song_found(self, tmp_path, monkeypatch):
        """The song "Mira Quill" of "Lantern" is not the song "Lantern" of "Mira Quill"."""
        crossed = SongInfo(title="Mira Quill", artist="Lantern", year="1999", cover_url="https://covers/1", found=True)
        basename, media_info, _ = self._download(tmp_path, monkeypatch, crossed, GivenName(artist="Mira Quill"),
                                                 {**self.INFO, "title": "Lantern"})
        assert (basename, media_info.year, media_info.cover_url) == ("Mira Quill - Lantern", None, "https://thumbnail")


class TestDeezerTrack:
    """The link names the song, and so its video and cover; the year and genres are looked up by its ISRC,
    then by what is given."""

    TRACK = streaming_platform.DeezerTrack(id=9, title="Paper Boats (2011 Remaster)", title_short="Paper Boats",
                                           artist="Mira Quill", duration=180.0, isrc="XX1234567890",
                                           release_date="2011-01-01", cover_url="")

    def _song(self, monkeypatch, given):
        asked = []
        monkeypatch.setattr(streaming_platform, "song_info_by_isrc", lambda isrc, length: asked.append(isrc))
        lookups = _Lookups(monkeypatch, SongInfo(title="Paper Boats", artist="Mira Quill", year="1999", found=True),
                           has_a_name=True)
        song = streaming_platform.song_of_track(self.TRACK, given)
        return (song.artist, song.title, song.year), asked, lookups

    def test_named_as_given(self, monkeypatch):
        assert self._song(monkeypatch, GivenName(title="Paper Boats (Acoustic)")) == (
            ("Mira Quill", "Paper Boats (Acoustic)", "1999"), ["XX1234567890"], [("Paper Boats (Acoustic)", "Mira Quill")])
        assert self._song(monkeypatch, GivenName())[0] == ("Mira Quill", "Paper Boats", "1999")

    def test_no_lookup_with_the_tags_only(self, monkeypatch):
        assert self._song(monkeypatch, GivenName(artist="M. Quill", lookup=False)) == (
            ("M. Quill", "Paper Boats", "2011"), [], [])

    def test_the_video_is_that_of_the_track(self, monkeypatch):
        seen = []
        monkeypatch.setattr(streaming_platform, "get_deezer_track", lambda track_id: self.TRACK)
        monkeypatch.setattr(streaming_platform, "song_of_track", lambda track, given: SongInfo(title="T", artist=given.artist))
        monkeypatch.setattr(streaming_platform, "matching_videos",
                            lambda track, *args: seen.append(track) or iter([(LINK, {})]))
        monkeypatch.setattr(streaming_platform, "download_from_video_platform",
                            lambda *args, **kwargs: kwargs["song_info"].artist)
        assert streaming_platform.download_from_streaming_link(
            "https://www.deezer.com/track/9", "out", given=GivenName("M. Quill")) == "M. Quill"
        assert seen == [self.TRACK]
