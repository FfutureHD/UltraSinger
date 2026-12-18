"""The song's name as given (--song_artist, --song_title, --song_year,
--song_genre): a local file is named by it and not looked up in the song
database. The chart benchmark names its songs so as the run it compares with."""

from __future__ import annotations

import os

import pytest

import src.UltraSinger as us
from modules.errors import UsageError

NAME = ["--song_artist", "Some Artist", "--song_title", "Some Title"]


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

    def test_the_options(self):
        settings = us.init_settings(["-i", "test.mp3", *NAME, "--song_year", "1999",
                                     "--song_genre", "Pop, Rock"])
        assert (settings.song_artist, settings.song_title, settings.song_year, settings.song_genre) == (
            "Some Artist", "Some Title", "1999", "Pop, Rock")

    def test_an_artist_with_a_dash_stays_whole(self):
        settings = us.init_settings(["-i", "test.mp3", "--song_artist", "A - B", "--song_title", "C"])
        assert (settings.song_artist, settings.song_title) == ("A - B", "C")

    def test_in_the_help(self, capsys):
        from modules.common_print import print_help
        print_help()
        out = capsys.readouterr().out
        for flag in ("--song_artist", "--song_title", "--song_year", "--song_genre"):
            assert flag in out
        assert "instead of\nbeing looked up in the song database" in out.replace("  ", "")


class TestRefused:
    @pytest.mark.parametrize("argv", [
        ["-i", "test.mp3", "--song_artist", "Some Artist"],
        ["-i", "test.mp3", "--song_title", "Some Title", "--song_year", "1999"],
        ["-i", "song.txt", *NAME],
        ["-i", "https://www.youtube.com/watch?v=abc", *NAME],
        ["-i", "test.mp3", "--video_url", "https://www.youtube.com/watch?v=abc", *NAME],
        ["-i", "test.mp3", "--title_note", "[x]", *NAME],
    ])
    def test_where_it_cannot_be_used(self, argv):
        with pytest.raises(UsageError) as error:
            us.init_settings(argv)
        assert "the song's name" in str(error.value)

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
        assert "is only for a local audio or video file" in capsys.readouterr().out


class TestFileInput:
    def _infos(self, tmp_path, monkeypatch, *argv):
        source = tmp_path / "File Artist - File Title.mp3"
        source.write_bytes(b"ID3")
        lookups = []
        us.init_settings(["-i", str(source), "-o", str(tmp_path / "out"), *argv])
        monkeypatch.setattr(us, "search_musicbrainz", lambda *args, **kwargs: lookups.append(args))
        monkeypatch.setattr(us, "is_video_file", lambda path: False)
        monkeypatch.setattr(us, "save_image", lambda *args: lookups.append("cover"))
        return us.infos_from_audio_video_input_file(us.settings), lookups

    def test_named_as_given_without_a_lookup(self, tmp_path, monkeypatch):
        (basename, folder, _, media_info), lookups = self._infos(
            tmp_path, monkeypatch, *NAME, "--song_year", "1999", "--song_genre", "Pop, Rock")
        assert lookups == []  # neither the song nor its cover
        assert basename == "Some Artist - Some Title"
        assert os.path.basename(folder) == "Some Artist - Some Title"
        assert (media_info.artist, media_info.title, media_info.year, media_info.genre) == (
            "Some Artist", "Some Title", "1999", "Pop, Rock")
        assert media_info.cover_url is None

    def test_without_year_and_genres(self, tmp_path, monkeypatch):
        (_, _, _, media_info), lookups = self._infos(tmp_path, monkeypatch, *NAME)
        assert lookups == []
        assert (media_info.year, media_info.genre) == (None, None)
