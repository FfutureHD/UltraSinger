"""The song's name as given (--song_artist, --song_title, --song_year,
--song_genre): it stays exactly as given, and the song is looked up by it for
the year, the genres and the cover; of one alone, together with what the file
or the video gives for the other. A local file is not looked up at all with
--metadata_source tags: so the chart benchmark names its songs as the run it
compares with."""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image

import src.UltraSinger as us
from modules import song_name_memory
from modules.Audio import video_platform
from modules.Audio.video_platform import video_title_from_info
from modules.errors import UsageError
from modules.given_name import GivenName
from modules.musicbrainz_client import SongInfo
from modules.ProcessData import MediaInfo, ProcessData

ARTIST, TITLE = ["--song_artist", "Some Artist"], ["--song_title", "Some Title"]
NAME = [*ARTIST, *TITLE]
LINK = "https://www.youtube.com/watch?v=abc"
TAGS = {"title": "Tag Title", "artist": "Tag Artist", "album": None, "year": "2013-05-01", "genre": "Rock"}
FOUND = SongInfo(title="Found Title", artist="Found Artist", year="2001", genres="Pop",
                 cover_url="https://covers/1", found=True)


@pytest.fixture(autouse=True)
def _fresh_settings():
    us.init_settings(["-i", "test.mp3"])
    yield
    us.init_settings(["-i", "test.mp3"])  # reset the shared settings


class TestOptions:
    def test_off_by_default(self):
        settings = us.init_settings(["-i", "test.mp3"])
        assert (settings.song_artist, settings.song_title, settings.song_year, settings.song_genre) == (
            None, None, None, None)
        assert not us._given_name(settings)

    def test_the_options(self):
        settings = us.init_settings(["-i", "test.mp3", *NAME, "--song_year", "1999", "--song_genre", "Pop, Rock"])
        assert us._given_name(settings) == GivenName("Some Artist", "Some Title", "1999", "Pop, Rock")

    def test_an_artist_with_a_dash_stays_whole(self):
        settings = us.init_settings(["-i", "test.mp3", "--song_artist", "A - B", "--song_title", "C"])
        assert (settings.song_artist, settings.song_title) == ("A - B", "C")

    def test_in_the_help(self, capsys):
        from modules.common_print import print_help
        print_help()
        out = capsys.readouterr().out
        for flag in ("--song_artist", "--song_title", "--song_year", "--song_genre"):
            assert flag in out
        assert "stays exactly as given" in out


class TestAllowed:
    @pytest.mark.parametrize("argv", [
        ["-i", "test.mp3", *ARTIST],
        ["-i", "test.mp3", *TITLE, "--song_year", "1999"],
        ["-i", LINK, *NAME],
        ["-i", LINK, *TITLE],
        ["-i", "test.mp3", "--video_url", LINK, *NAME],
        ["-i", "test.mp3", "--title_note", "[x]", *NAME],
        # (nothing is given)
        ["-i", "song.txt", "--song_artist", " ", "--song_year", ""],
    ])
    def test_where_it_can_be_used(self, argv):
        us.init_settings(argv)

    @pytest.mark.parametrize("argv, problem", [
        (["-i", "test.mp3", "--song_year", "1999"], "needs --song_artist or --song_title"),
        (["-i", LINK, "--song_genre", "Pop"], "needs --song_artist or --song_title"),
        (["-i", "song.txt", *NAME], "keeps the name of its chart"),
        (["-i", "Song.TXT", *ARTIST], "keeps the name of its chart"),
    ])
    def test_where_it_cannot_be_used(self, argv, problem):
        with pytest.raises(UsageError) as error:
            us.init_settings(argv)
        assert "the song's name" in str(error.value) and problem in str(error.value)

    def test_also_for_the_input_of_the_interactive_mode(self, monkeypatch, capsys):
        def ask(settings):
            settings.input_file_path = "song.txt"
        monkeypatch.setattr(us, "print_version", lambda version: None)
        monkeypatch.setattr("modules.proxy_setup.setup_proxy_environment", lambda: None)
        monkeypatch.setattr(us, "init_settings_interactive", ask)
        monkeypatch.setattr(us, "run", lambda settings: pytest.fail("run without a usable song name"))
        with pytest.raises(SystemExit) as stop:
            us.main(["--interactive", *NAME])
        assert stop.value.code == 1
        assert "keeps the name of its chart" in capsys.readouterr().out


def _image(colour):
    data = io.BytesIO()
    Image.new("RGB", (8, 8), colour).save(data, "PNG")
    return data.getvalue()


class _Lookups(list):
    """The searches of the song database (title, artist), which knows ``found`` for every search or by
    (title, artist). A busy one is waited for as usual, for the year, the genres and the cover."""

    def __init__(self, monkeypatch, found):
        super().__init__()

        def search(title, artist, fallback=False, **kwargs):
            assert not fallback
            self.append((title, artist))
            song = found.get((title, artist)) if isinstance(found, dict) else found
            return song if song is not None else SongInfo(title=title, artist=artist or "Unknown Artist")
        monkeypatch.setattr(us, "search_musicbrainz", search)


class _FileInput:
    def _infos(self, tmp_path, monkeypatch, tags, found, *argv, name="File Artist - File Title.mp3", **infos):
        """The media info and the lookups; the picture in the file is red."""
        tmp_path.mkdir(parents=True, exist_ok=True)
        source = tmp_path / name
        source.write_bytes(b"ID3")
        us.init_settings(["-i", str(source), "-o", str(tmp_path / "out"), *argv])
        lookups = _Lookups(monkeypatch, found)
        monkeypatch.setattr(us, "read_media_metadata", lambda path: dict(tags))
        monkeypatch.setattr(us, "read_media_pictures", lambda path: [_image("red")])
        monkeypatch.setattr(us, "get_duration", lambda path: 180.0)
        monkeypatch.setattr(us, "is_video_file", lambda path: False)
        self.basename, folder, _, media_info = us.infos_from_audio_video_input_file(us.settings, **infos)
        self.cover = Path(folder, self.basename + " [CO].jpg")
        return media_info, lookups

    @staticmethod
    def _name(media_info):
        return media_info.artist, media_info.title, media_info.year, media_info.genre


class TestLocalFile(_FileInput):
    def test_looked_up_and_named_as_given(self, tmp_path, monkeypatch):
        """A typing mistake stays too; the year, the genres and the cover are those of the song found."""
        found = SongInfo(title="Paper Boats", artist="Mira Quill", year="2001", genres="Pop", found=True,
                         cover_url="https://covers/1", cover_image_data=_image("blue"))
        media_info, lookups = self._infos(tmp_path, monkeypatch, TAGS, found, "--song_artist", "Mira Quil",
                                          "--song_title", "paper boats")
        assert lookups == [("paper boats", "Mira Quil")]
        assert self._name(media_info) == ("Mira Quil", "paper boats", "2001", "Pop")
        assert self.basename == "Mira Quil - paper boats"
        assert media_info.cover_url == "https://covers/1" and self.cover.exists()

    def test_nothing_found(self, tmp_path, monkeypatch):
        """The year and the genre of the tags, and the picture in the file. The song is not looked up by
        its file name: that could find another one."""
        media_info, lookups = self._infos(tmp_path, monkeypatch, TAGS, None, *NAME)
        assert lookups == [("Some Title", "Some Artist")]
        assert self._name(media_info) == ("Some Artist", "Some Title", "2013", "Rock")
        assert media_info.cover_url is None and self.cover.exists()

    def test_the_file_name_only(self, tmp_path, monkeypatch):
        """Nothing of the file's tags."""
        media_info, lookups = self._infos(tmp_path, monkeypatch, TAGS, None, *NAME, "--metadata_source", "musicbrainz")
        assert lookups == [("Some Title", "Some Artist")]
        assert self._name(media_info) == ("Some Artist", "Some Title", None, None)
        assert not self.cover.exists()

    def test_year_and_genres_given(self, tmp_path, monkeypatch):
        given = [*TITLE, "--song_year", "1999", "--song_genre", "Folk"]
        for found in (FOUND, None):
            media_info, _ = self._infos(tmp_path / str(found is None), monkeypatch, TAGS, found, *given)
            assert (media_info.year, media_info.genre) == ("1999", "Folk")

    def test_one_alone_with_the_tags_then_the_file_name(self, tmp_path, monkeypatch):
        media_info, lookups = self._infos(tmp_path / "1", monkeypatch, TAGS, {("Some Title", "File Artist"): FOUND},
                                          *TITLE)
        assert lookups == [("Some Title", "Tag Artist"), ("Some Title", "File Artist")]
        assert self._name(media_info) == ("Found Artist", "Some Title", "2001", "Pop")
        media_info, lookups = self._infos(tmp_path / "2", monkeypatch, TAGS, FOUND, *ARTIST)
        assert lookups == [("Tag Title", "Some Artist")]
        assert self._name(media_info) == ("Some Artist", "Found Title", "2001", "Pop")

    def test_one_alone_and_nothing_found(self, tmp_path, monkeypatch):
        """The other one as usual: of a file name "Artist - Title", else of the tags."""
        media_info, _ = self._infos(tmp_path / "1", monkeypatch, TAGS, None, *TITLE)
        assert self._name(media_info) == ("File Artist", "Some Title", "2013", "Rock")
        for name in ("some_file.mp3", "03 - Tag Title.mp3"):
            media_info, lookups = self._infos(tmp_path / name, monkeypatch, TAGS, None, *ARTIST, name=name)
            assert lookups == [("Tag Title", "Some Artist")]
            assert self._name(media_info) == ("Some Artist", "Tag Title", "2013", "Rock")

    def test_the_file_of_an_upload(self, tmp_path, monkeypatch):
        """A channel as the artist, and the artist in the title tag."""
        tags = {"title": "Some Artist - Tag Title", "artist": "Some Channel"}
        media_info, lookups = self._infos(tmp_path, monkeypatch, tags, None, *ARTIST, name="some_file.mp3")
        assert lookups == [("Tag Title", "Some Artist")]
        assert self.basename == "Some Artist - Tag Title"

    @pytest.mark.parametrize("argv, tags, name", [
        (ARTIST, {"title": "Some Artist", "artist": "Some Title"}, "some_file.mp3"),
        (TITLE, {"title": "Some Artist", "artist": "Some Title"}, "some_file.mp3"),
        (ARTIST, {}, "Some Title - Some Artist.mp3"),
        (TITLE, {}, "Some Title - Some Artist.mp3"),
        (ARTIST, {"title": "Some Artist", "artist": "Some Title"}, "Some Title - Some Artist.mp3"),
    ])
    def test_the_wrong_way_round(self, tmp_path, monkeypatch, argv, tags, name):
        """One alone puts swapped tags, or a file name "Title - Artist", right."""
        media_info, lookups = self._infos(tmp_path / "1", monkeypatch, tags, None, *argv, name=name)
        assert lookups == [("Some Title", "Some Artist")]
        assert self.basename == "Some Artist - Some Title"
        media_info, lookups = self._infos(tmp_path / "2", monkeypatch, tags, None, *argv, "--metadata_source", "tags",
                                          name=name)
        assert lookups == []
        assert self.basename == "Some Artist - Some Title"

    @pytest.mark.parametrize("source", ["auto", "tags"])
    @pytest.mark.parametrize("argv", [ARTIST, TITLE])
    def test_a_file_name_with_a_long_dash(self, tmp_path, monkeypatch, argv, source):
        self._infos(tmp_path, monkeypatch, {}, None, *argv, "--metadata_source", source,
                    name="Some Artist \u2013 Some Title.mp3")
        assert self.basename == "Some Artist - Some Title"

    def test_another_song_found(self, tmp_path, monkeypatch):
        """The song of the tags the other way round: as nothing found, so the file name is asked for."""
        crossed = SongInfo(title="Some Artist", artist="Tag Title", year="1999", cover_url="https://covers/1", found=True)
        media_info, lookups = self._infos(tmp_path / "1", monkeypatch, TAGS, crossed, *ARTIST, name="some_file.mp3")
        assert self._name(media_info) == ("Some Artist", "Tag Title", "2013", "Rock")
        assert media_info.cover_url is None and self.cover.exists()  # (the picture in the file)
        # (then by the file name, where it counts as little)
        again = SongInfo(title="Some Artist", artist="File Title", year="1999", found=True)
        media_info, lookups = self._infos(tmp_path / "2", monkeypatch, TAGS, {
            ("Tag Title", "Some Artist"): crossed, ("File Title", "Some Artist"): again}, *ARTIST)
        assert lookups == [("Tag Title", "Some Artist"), ("File Title", "Some Artist")]
        assert self._name(media_info) == ("Some Artist", "File Title", "2013", "Rock")
        # (a title alone, of which the song database finds a part)
        part = SongInfo(title="Some", artist="Title", year="1999", found=True)
        media_info, _ = self._infos(tmp_path / "3", monkeypatch, {}, part, *TITLE, name="Track 07.mp3")
        assert self._name(media_info) == ("Unknown Artist", "Some Title", None, None)

    def test_the_marks_of_the_file(self, tmp_path, monkeypatch):
        """A title that is given has none; one that is found has them, also from a name the wrong way round."""
        name = "Some Title - Some Artist (Live).mp3"
        self._infos(tmp_path / "1", monkeypatch, {}, None, *ARTIST, name=name)
        assert self.basename == "Some Artist - Some Title (Live)"
        self._infos(tmp_path / "2", monkeypatch, {}, None, *TITLE, name="Some Artist - Song (Live) (Somebody Cover).mp3")
        assert self.basename == "Some Artist - Some Title"
        self._infos(tmp_path / "3", monkeypatch, {}, FOUND, "--song_title", "Some Title (Live)")
        assert self.basename == "Found Artist - Some Title (Live)"

    def test_with_a_title_note(self, tmp_path, monkeypatch):
        media_info, lookups = self._infos(tmp_path, monkeypatch, TAGS, FOUND, *NAME, "--title_note", "[x]")
        assert lookups == [("Some Title", "Some Artist")]
        assert self.basename == "Some Artist - Some Title [x]" and media_info.title == "Some Title"


class TestTheNameOfTheBenchmark(_FileInput):
    """--metadata_source tags: nothing is looked up. The benchmark gives all four, "" for what the chart it
    takes the name from does not have: the tags of the file add nothing."""

    def test_named_as_given_without_a_lookup(self, tmp_path, monkeypatch):
        monkeypatch.setattr(us, "get_duration", None)
        for year, genre in (("1999", "Pop, Rock"), ("", "")):
            media_info, lookups = self._infos(tmp_path / f"y{year}", monkeypatch, TAGS, FOUND, *NAME, "--song_year", year,
                                              "--song_genre", genre, "--metadata_source", "tags")
            assert lookups == []  # neither the song nor its cover
            assert self.basename == "Some Artist - Some Title"
            assert self._name(media_info) == ("Some Artist", "Some Title", year or None, genre or None)
            assert media_info.cover_url is None and self.cover.exists()

    def test_the_tags_when_nothing_is_said_of_the_year(self, tmp_path, monkeypatch):
        media_info, lookups = self._infos(tmp_path, monkeypatch, TAGS, FOUND, *TITLE, "--metadata_source", "tags")
        assert lookups == []
        assert self._name(media_info) == ("Tag Artist", "Some Title", "2013", "Rock")


class TestFileOfAVideo(_FileInput):
    """--video_url: the file that the GUI's browser downloaded."""

    def _infos(self, tmp_path, monkeypatch, tags, found, *argv, video_title="Some Title", **infos):
        given = us._given_name(us.init_settings(["-i", "test.mp3", *argv]))
        artist, title, _, _ = video_title_from_info({"title": video_title, "channel": "Some Channel"}, given=given)
        return super()._infos(tmp_path, monkeypatch, tags, found, *argv, "--video_url", LINK, artist=artist, title=title,
                              video_title=video_title, video_id="Site:abc", **infos)

    def test_the_other_one_from_the_video(self, tmp_path, monkeypatch):
        media_info, lookups = self._infos(tmp_path / "1", monkeypatch, TAGS, None, *ARTIST)
        assert lookups == [("Some Title", "Some Artist")]
        assert self._name(media_info) == ("Some Artist", "Some Title", None, None)  # (the tags are not read)
        found = replace(FOUND, cover_image_data=_image("blue"))
        for source in ("musicbrainz", "tags"):  # (they say where the name of a file comes from)
            media_info, lookups = self._infos(tmp_path / source, monkeypatch, TAGS, found, *ARTIST,
                                              "--metadata_source", source)
            assert lookups == [("Some Title", "Some Artist")]
            assert (media_info.year, media_info.genre, media_info.cover_url) == ("2001", "Pop", "https://covers/1")

    def test_the_names_of_the_video_are_left_alone(self, tmp_path, monkeypatch):
        """Neither is the remembered one taken, nor the one found remembered."""
        song_name_memory.remember("Site:abc", SongInfo(title="Remembered", artist="Somebody", found=True))
        silent = SongInfo(title="Some Title", artist="Some Artist", unanswered=True)
        for number, found in enumerate((silent, FOUND, None)):
            self._infos(tmp_path / str(number), monkeypatch, TAGS, found, *NAME)
            assert self.basename == "Some Artist - Some Title"
        assert song_name_memory.remembered("Site:abc").title == "Remembered"
        assert song_name_memory._entries("Site:abc")[1] is None

    def test_another_song_found(self, tmp_path, monkeypatch):
        crossed = SongInfo(title="Some Artist", artist="Some Title", year="1999", cover_url="https://covers/1", found=True)
        media_info, _ = self._infos(tmp_path, monkeypatch, TAGS, crossed, *ARTIST)
        assert self._name(media_info) == ("Some Artist", "Some Title", None, None) and media_info.cover_url is None

    def test_the_conversion_splits_the_title_of_the_video(self, tmp_path, monkeypatch):
        (source := tmp_path / "test.mp3").write_bytes(b"ID3")
        us.init_settings(["-i", str(source), "--video_url", LINK, *TITLE])
        monkeypatch.setattr(video_platform, "get_video_info",
                            lambda *args: {"title": "Some Artist \u2013 Some Title (Official Video)", "channel": "Some Channel"})
        infos = MagicMock(return_value=("b", "f", "a", MediaInfo(title="Title", artist="Artist")))
        monkeypatch.setattr(us, "infos_from_audio_video_input_file", infos)
        us.InitProcessData(us.settings)
        assert infos.call_args.args[1:3] == ("Some Artist", "Some Title")

    @pytest.mark.parametrize("video_title, expected", [
        ("Some Channel - Some Title", "database"),
        ("Some Channel - Some Title (Live)", "thumbnail"),
        ("Some Channel - Some Title (Somebody Cover)", "thumbnail"),
    ])
    def test_the_title_of_the_video_chooses_the_cover(self, tmp_path, monkeypatch, video_title, expected):
        monkeypatch.setattr("modules.Audio.video_platform.download_thumbnail", lambda *args, **kwargs: "https://thumbnail")
        found = SongInfo(title="Some Title", artist="Some Artist", found=True, cover_url="https://covers/1",
                         cover_image_data=_image("blue"))
        media_info, _ = self._infos(tmp_path, monkeypatch, {}, found, *NAME, video_title=video_title)
        assert self.basename == "Some Artist - Some Title"  # (without the mark)
        assert media_info.cover_url == {"database": "https://covers/1", "thumbnail": "https://thumbnail"}[expected]


class TestLink:
    @pytest.mark.parametrize("link, function", [(LINK, "download_from_video_platform"),
                                                ("https://www.deezer.com/track/9", "download_from_streaming_link")])
    def test_the_conversion_hands_it_over(self, monkeypatch, link, function):
        us.init_settings(["-i", link, *NAME, "--song_year", "1999", "--metadata_source", "tags"])
        download = MagicMock(return_value=("b", "f", "a", MediaInfo(title="Title", artist="Artist")))
        monkeypatch.setattr(us, function, download)
        us.InitProcessData(us.settings)
        assert download.call_args.kwargs["given"] == GivenName("Some Artist", "Some Title", "1999")


class TestInfoFile:
    def test_the_name_as_given_is_in_the_info_file(self, tmp_path):
        def info(*argv):
            settings = us.init_settings(["-i", "test.mp3", *argv])
            us._write_settings_info_file(ProcessData(output_folder_path=str(tmp_path)), settings, None, None)
            return (tmp_path / "ultrasinger_parameter.info").read_text(encoding="utf-8")
        assert "Artist as given:          Some Artist" in (text := info(*ARTIST)) and "Title as given" not in text
        assert "Title as given:           Some Title" in info(*TITLE)
        assert "as given" not in info()
