"""The video of a Deezer song in the GUI: searched in the background, kept with the
song and in the queue file, chosen by the user in a window when none is sure, and
given to the conversion as its input, with the link that names the song. No test
goes online; the songs are invented."""

import copy
import json
import os
import time
from dataclasses import replace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from modules.Audio.streaming_platform import NO_SURE_VIDEO, DeezerTrack, VideoCandidate, VideoSearch
from modules.errors import InputError
from src.gui import main_window, queue_file, video_search
from src.gui.config import _DEFAULTS
from src.gui.models import QueueItem, SongAudio
from src.gui.queue_manager import QueueManager
from src.gui.queue_tab import QueueTab
from src.gui.video_search import VideoSearches
from src.gui.widgets.queue_list import QueueListWidget
from src.gui.widgets.video_choice import VideoChoiceDialog, length_text
from src.UltraSinger import init_settings

_app = QApplication.instance() or QApplication([])

LINKS = [f"https://www.deezer.com/track/{number}" for number in range(1, 5)]
LINK = LINKS[0]


def _video(key, length=221, sure=False, title="Slow Harbour", channel="The Lanterns"):
    return VideoCandidate(f"https://www.youtube.com/watch?v={key}",
                          {"id": key, "title": title, "channel": channel, "duration": length}, sure)


def _search(*videos, problem="", refused=False, complete=True):
    track = DeezerTrack(id=1, artist="The Lanterns", title="Slow Harbour", title_short="Slow Harbour", duration=200)
    return VideoSearch(track, next((video for video in videos if video.sure), None), list(videos), problem,
                       refused, complete)


SURE = _search(_video("sure", 200, True), complete=False)
UNSURE = _search(_video("a"), _video("b", 170))
FOUND = SongAudio("https://music.youtube.com/watch?v=sure", "url", "Slow Harbour", "The Lanterns", 200.0)
CHOSEN = SongAudio("https://www.youtube.com/watch?v=a", "url", "Slow Harbour", "The Lanterns", 221.0, chosen=True)


def _until(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        _app.processEvents()
        time.sleep(0.005)
    return condition()


def _manager(*links):
    manager = QueueManager()
    manager._runner.start = MagicMock()
    manager.set_global_config({**_DEFAULTS, "cookie_file": ""})
    manager.lines = []
    manager.line_output.connect(manager.lines.append)
    return manager, [manager.add_item(link, "url", f"Song {number}") for number, link in enumerate(links, start=1)]


def _args(manager):
    return manager._runner.start.call_args.args[0]


class TestTheConversion:
    @pytest.mark.parametrize("audio", [FOUND, CHOSEN, SongAudio("/music/own.flac", "file", chosen=True)])
    def test_its_audio_is_the_input_and_the_link_names_it(self, audio):
        manager, [item] = _manager(LINK)
        assert manager.set_audio(item.id, audio)
        manager.start_all()
        settings = init_settings(_args(manager))
        assert (settings.input_file_path, settings.streaming_url) == (audio.source, LINK)
        assert item.input_source == LINK  # (the song in the queue stays the link)

    def test_without_one_the_link_is_the_input_as_before(self):
        manager, _ = _manager(LINK)
        manager.start_all()
        assert _args(manager)[:2] == ["-i", LINK] and "--streaming_url" not in _args(manager)

    def test_a_link_typed_for_another_song_does_not_matter(self):
        """(from a queue file; the field is switched off for a Deezer link)"""
        manager, [item] = _manager(LINK)
        item.settings_overrides = {"streaming_url": LINKS[1]}
        manager.set_audio(item.id, CHOSEN)
        manager.start_all()
        assert init_settings(_args(manager)).streaming_url == LINK

    def test_the_stream_of_the_browser_is_used_when_the_user_watched_it(self, tmp_path, monkeypatch):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, CHOSEN)
        stream = MagicMock(seconds_until_expiry=60)
        interceptor = MagicMock()
        interceptor.get_po_token.return_value = ""
        interceptor.get_stream.side_effect = lambda video_id: stream if video_id == "a" else None
        interceptor.get_stream_with_status.return_value = (stream, "ok")
        manager.set_media_interceptor(interceptor)
        started = MagicMock()
        monkeypatch.setattr(manager, "_start_intercepted_download", started)
        manager.start_all()
        assert started.call_args.args[0] is item and started.call_args.args[2] is stream
        (audio := tmp_path / "audio.webm").write_bytes(b"x")
        manager._predownload = (item, started.call_args.args[1], str(audio))
        manager._on_predownload_finished(True, str(audio), "")
        settings = init_settings(_args(manager))
        assert (settings.input_file_path, settings.video_url, settings.streaming_url) == (
            str(audio), CHOSEN.source, LINK)
        # The stream that failed: the video itself
        manager._predownload = (item, started.call_args.args[1], str(tmp_path / "gone.webm"))
        manager._on_predownload_finished(False, "", "expired")
        assert init_settings(_args(manager)).input_file_path == CHOSEN.source

    def test_a_failure_with_the_stream_of_the_browser_is_a_failed_song(self, tmp_path):
        """(its audio was there: another video would not help)"""
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, FOUND)
        manager.start_all()
        (audio := tmp_path / "audio.webm").write_bytes(b"x")
        manager._predownload = (item, {**_DEFAULTS}, str(audio))
        manager._on_predownload_finished(True, str(audio), "")
        manager._parse_output_line("ERROR: ERROR: [youtube] sure: Unable to download webpage")  # (its language)
        manager._on_item_finished(1)
        assert item.status == "failed" and item.audio == FOUND

    def test_the_stream_is_saved_under_the_id_of_the_video(self, tmp_path, monkeypatch):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, CHOSEN)
        start = MagicMock(return_value=(MagicMock(), MagicMock()))
        monkeypatch.setattr("src.gui.media_downloader.start_media_download", start)
        manager._start_intercepted_download(item, {"output_folder": str(tmp_path)},
                                            MagicMock(mime_type="audio/webm", is_muxed=False))
        assert start.call_args.args[1] == str(tmp_path / "_intercepted_a.webm")
        manager._predownload = manager._download_thread = manager._download_worker = None

    def test_no_warning_about_a_stream_of_a_video_that_nobody_watched(self):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, FOUND)
        manager.set_media_interceptor(MagicMock(get_po_token=lambda: "", get_stream=lambda _id: None))
        manager.start_all()
        assert _args(manager)[:2] == ["-i", FOUND.source]
        assert not any("browser" in line for line in manager.lines)


class TestStartAll:
    def test_a_song_without_a_choice_is_skipped_and_goes_on_waiting(self):
        manager, [first, second, third] = _manager(*LINKS[:3])
        ended = MagicMock()
        manager.queue_finished.connect(ended)
        manager.set_no_sure_video(first.id)
        manager.set_audio(second.id, FOUND)
        manager.start_all()
        assert second.status == "running"
        manager.set_no_sure_video(third.id)
        manager._on_item_finished(0)
        assert [item.status for item in (first, second, third)] == ["pending", "done", "pending"]
        assert manager.choice_count() == 2
        ended.assert_called_once_with(0, False)
        [line] = [line for line in manager.lines if "no sure video" in line]
        assert line.startswith("[Queue] 2 songs have no sure video and were not converted")

    def test_a_choice_made_while_the_queue_runs_is_converted_too(self):
        manager, [first, second] = _manager(*LINKS[:2])
        manager.set_no_sure_video(first.id)
        manager.start_all()
        manager.set_audio(first.id, CHOSEN)
        manager._on_item_finished(0)
        assert (second.status, first.status) == ("done", "running")
        assert _args(manager)[:2] == ["-i", CHOSEN.source]
        manager._on_item_finished(0)
        assert not any("no sure video" in line for line in manager.lines)

    def test_nothing_starts_when_every_song_needs_a_choice(self):
        manager, [item] = _manager(LINK)
        started = MagicMock()
        manager.queue_started.connect(started)
        manager.set_no_sure_video(item.id)
        manager.start_all()
        started.assert_not_called()
        assert not manager.is_running and item.status == "pending"

    def test_the_window_says_why_nothing_starts(self):
        window = MagicMock()
        window._queue_mgr.choice_count.return_value = window._queue_mgr.pending_count.return_value = 2
        main_window.MainWindow._on_start_all(window)
        window._queue_mgr.start_all.assert_not_called()
        assert "2 songs have no sure video" in window._queue_tab.append_log.call_args.args[0]

    @pytest.mark.parametrize("failed, cancelled, choices, text", [
        (0, False, 0, "Queue completed!"),
        (0, False, 1, "Queue completed, 1 song still needs a video: Choose\u2026 in the queue"),
        (2, False, 3, "Completed with 2 error(s), 3 songs still need a video"),
        (0, True, 1, "Queue cancelled"),
    ])
    def test_the_status_line_at_the_end(self, failed, cancelled, choices, text):
        tab = QueueTab()
        tab.on_queue_finished(failed, cancelled, choices)
        assert tab._status_label.text() == text


class TestAConversionWithoutAVideo:
    def test_its_own_search_finds_none(self):
        """Not searched in the background yet: no failed song, it waits for a choice."""
        manager, [item, after] = _manager(*LINKS[:2])
        manager.start_all()
        manager._parse_output_line(f"[UltraSinger] {NO_SURE_VIDEO} The Lanterns - Slow Harbour (200 s): give ...")
        manager._on_item_finished(1)
        assert item.status == "pending" and item.needs_choice and item.result_info == {}
        assert after.status == "running"  # (no second try of the same song)

    def test_another_error_is_a_failed_song(self):
        manager, [item] = _manager(LINK)
        manager.start_all()
        manager._parse_output_line("[UltraSinger] the videos for X cannot be searched now (not a bot)")
        manager._on_item_finished(1)
        assert item.status == "failed" and not item.no_sure_video

    @pytest.mark.parametrize("lines", [
        ["ERROR: ERROR: [youtube] sure: Video unavailable"],
        ["[UltraSinger] Downloading from the video platform",
         "ERROR: ERROR: [youtube] sure: HTTP Error 403: Forbidden",
         "[UltraSinger] Removed the folder of the failed download: /songs/x"],
    ])
    def test_a_found_video_that_is_gone_is_searched_again_once(self, lines):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, FOUND)
        manager.start_all()
        manager.line_output.connect((told := []).append)
        for line in lines:
            manager._parse_output_line(line)
        manager._on_item_finished(1)
        assert item.status == "running" and item.audio is None
        assert any("cannot be downloaded - searching once more" in line for line in told)
        assert _args(manager)[:2] == ["-i", LINK] and "--streaming_url" not in _args(manager)
        manager._on_item_finished(1)
        assert item.status == "failed"

    @pytest.mark.parametrize("lines", [
        [], ["[UltraSinger] Deezer does not answer"],
        ["[UltraSinger] Downloading from the video platform", "ERROR: out of memory"],
        ["ERROR: ERROR: [youtube] sure: Sign in to confirm you're not a bot"],
        ["ERROR: ERROR: [youtube] sure: Requested format is not available. Use --list-formats"],
        ["ERROR: ERROR: [youtube] sure: Unable to download API page: timed out (caused by TransportError())"],
    ])
    def test_a_failure_for_another_reason_keeps_the_video(self, lines):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, FOUND)
        manager.start_all()
        for line in lines:
            manager._parse_output_line(line)
        manager._on_item_finished(1)
        assert item.status == "failed" and item.audio == FOUND

    def test_what_happened_to_one_song_says_nothing_about_the_next(self):
        manager, [first, second, third] = _manager(*LINKS[:3])
        for item in (first, third):
            manager.set_audio(item.id, CHOSEN)
        manager.start_all()
        manager._parse_output_line("ERROR: ERROR: [youtube] a: Video unavailable")
        manager._parse_output_line(f"[UltraSinger] {NO_SURE_VIDEO} X")
        manager._on_item_finished(1)
        manager._on_item_finished(1)
        assert second.status == "failed" and not second.no_sure_video
        third.audio = FOUND
        manager._on_item_finished(1)
        assert third.status == "failed" and third.audio == FOUND

    def test_a_song_that_failed_just_before_the_cancel_does_not_start_again(self):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, FOUND)
        manager.start_all()
        manager._parse_output_line("ERROR: ERROR: [youtube] sure: Video unavailable")
        manager.cancel_all()
        manager._on_item_finished(1)
        assert item.status == "failed" and manager._runner.start.call_count == 1

    def test_the_users_own_choice_is_never_replaced(self):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, CHOSEN)
        manager.start_all()
        manager._on_item_finished(1)
        assert item.status == "failed" and item.audio == CHOSEN

    def test_cancelled(self):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, FOUND)
        manager.start_all()
        manager._on_item_finished(-2)
        assert item.status == "cancelled" and item.audio == FOUND
        assert manager.retry_item(item.id) and item.audio == FOUND


class TestTheSong:
    def test_only_a_waiting_deezer_song_gets_one(self):
        manager, [item] = _manager(LINK)
        other = manager.add_item("/music/a.mp3", "file", "A")
        assert not manager.set_audio(other.id, CHOSEN)
        item.status, item.exit_code = "failed", 1
        assert manager.set_audio(item.id, FOUND) and item.status == "pending" and item.exit_code is None
        item.audio = None
        item.status = "running"
        assert not manager.set_audio(item.id, CHOSEN)
        manager.set_no_sure_video(item.id)
        assert item.audio is None and not item.no_sure_video

    def test_a_clone_has_the_choice_of_its_own(self):
        manager, [item] = _manager(LINK)
        manager.set_audio(item.id, CHOSEN)
        item.search = UNSURE
        clone = manager.clone_item(item.id)
        assert clone.audio == CHOSEN and clone.audio is not item.audio and clone.search is UNSURE
        manager.set_no_sure_video(item.id)
        assert manager.clone_item(item.id).needs_choice
        # Another one for the clone only
        clone = manager.clone_item(item.id, FOUND)
        assert clone.audio == FOUND and not clone.no_sure_video and item.needs_choice

    def test_the_video_that_its_conversion_found(self):
        manager, [item] = _manager(LINK)
        manager.start_all()
        for line in ("Audio from the video https://video.invalid/gone", "Downloading from the video platform",
                     "Warning: the video cannot be downloaded (gone) - the next one is tried",
                     "Audio from the video \x1b[34mhttps://video.invalid/x\x1b[0m",
                     "Downloading from the video platform"):
            manager._parse_output_line(f"\x1b[35m[UltraSinger]\x1b[0m {line}")
        assert item.taken_audio is None  # (it may still fail)
        manager._on_item_finished(0)
        assert item.status == "done" and item.audio is None
        assert item.taken_audio == SongAudio("https://video.invalid/x", "url")
        # A song that is queued again is searched again, as one of which nothing is known
        assert manager.clone_item(item.id).taken_audio is None

    def test_a_failed_song_keeps_no_video_of_its_conversion(self):
        manager, [item] = _manager(LINK)
        manager.start_all()
        manager._parse_output_line("[UltraSinger] Audio from the video https://video.invalid/x")
        manager._on_item_finished(1)
        assert item.status == "failed" and item.taken_audio is None

    def test_one_video_has_several_addresses(self):
        assert FOUND.is_same(replace(FOUND, source="https://youtu.be/sure", title="")) and not FOUND.is_same(CHOSEN)
        own = SongAudio("/music/own.flac", "file")
        assert own.is_same(replace(own, chosen=True)) and not own.is_same(replace(own, source="/music/other.flac"))

    @pytest.mark.parametrize("source, source_type, video_id", [
        ("https://music.youtube.com/watch?v=abc&list=x", "url", "abc"),
        ("https://youtu.be/abc?t=4", "url", "abc"),
        ("https://www.youtube.com/watch", "url", ""),
        ("https://video.invalid/?v=abc", "url", ""),
        ("https://www.youtube.com/watch?v=../../abc", "url", ""),
        ("https://[www.youtube.com/watch?v=abc](https://www.youtube.com/watch?v=abc)", "url", ""),
        ("/music/watch?v=abc", "file", ""),
    ])
    def test_video_id(self, source, source_type, video_id):
        assert SongAudio(source, source_type).video_id == video_id


class TestTheQueueFile:
    def _again(self, tmp_path, item, imported=False):
        queue_file.write_queue_file(tmp_path / "queue.json", [item])
        [again], notes = queue_file.read_queue_file(tmp_path / "queue.json", imported)
        return again, notes

    @pytest.mark.parametrize("imported", [False, True])
    @pytest.mark.parametrize("audio", [FOUND, CHOSEN, SongAudio(os.path.abspath("own.mp3"), "file", "own.mp3", chosen=True)])
    def test_the_video_or_file_stays(self, tmp_path, audio, imported):
        again, notes = self._again(tmp_path, QueueItem(LINK, "url", "Song", audio=audio), imported)
        assert (again.audio, again.needs_choice, notes) == (audio, False, [])

    def test_no_sure_video_stays(self, tmp_path):
        again, _ = self._again(tmp_path, QueueItem(LINK, "url", "Song", no_sure_video=True, search=UNSURE))
        assert again.needs_choice and again.search is None

    def test_a_song_without_either_is_written_as_before(self, tmp_path):
        self._again(tmp_path, QueueItem(LINK, "url", "Song"))
        [entry] = json.loads((tmp_path / "queue.json").read_text(encoding="utf-8"))["items"]
        assert set(entry) == {"input_type", "input_source", "title", "video_id", "status", "settings_overrides"}

    def _read(self, tmp_path, **entry):
        path = tmp_path / "queue.json"
        path.write_text(json.dumps({"version": 1, "items": [
            {"input_type": "url", "input_source": LINK, "title": "Song", **entry}]}), encoding="utf-8")
        [item], notes = queue_file.read_queue_file(path, imported=True)
        return item, notes

    @pytest.mark.parametrize("audio", [
        "x", [], {}, {"source_type": "url"}, {"source_type": "url", "source": "-i"},
        {"source_type": "url", "source": "https://[abc"}, {"source_type": "url", "source": "https://"},
        {"source_type": "url", "source": "file:///etc/passwd"}, {"source_type": "file", "source": "own.mp3"},
        {"source_type": "url", "source": LINKS[1]}, {"source_type": "file", "source": os.path.abspath("song.TXT")},
        {"source_type": "program", "source": "https://x.invalid"}, {"source_type": "url", "source": 5},
    ])
    def test_one_that_cannot_be_used_is_left_out_with_a_note(self, tmp_path, audio):
        """The song stays and is searched again."""
        item, [note] = self._read(tmp_path, audio=audio, no_sure_video=False)
        assert item.input_source == LINK and item.audio is None and not item.needs_choice
        assert "its video ignored" in note

    @pytest.mark.parametrize("length", [None, "200", True, -1, 1e9, float("nan"), float("inf")])
    def test_details_of_a_wrong_type(self, tmp_path, length):
        item, notes = self._read(tmp_path, audio={"source_type": "url", "source": CHOSEN.source, "title": 5,
                                                  "channel": None, "length": length, "chosen": "yes"})
        assert (item.audio, notes) == (SongAudio(CHOSEN.source, "url"), [])

    def test_only_for_a_deezer_link(self, tmp_path):
        item, _ = self._read(tmp_path, input_source="https://video.invalid/x", no_sure_video=True,
                             audio={"source_type": "url", "source": CHOSEN.source})
        assert item.audio is None and not item.needs_choice

    def test_duplicates_are_told_apart_by_the_users_choice_only(self):
        def song(**values):
            return QueueItem(LINK, "url", "Song", **values)

        for imported, waiting, added in (
                (song(), song(audio=FOUND), 0), (song(audio=FOUND), song(no_sure_video=True), 0),
                (song(audio=CHOSEN), song(audio=CHOSEN), 0), (song(audio=CHOSEN), song(), 1)):
            assert len(queue_file.without_duplicates([imported], [waiting])[0]) == added


class TestTheSearch:
    """VideoSearches with a stand-in for the search itself."""

    @pytest.fixture
    def start(self, monkeypatch):
        monkeypatch.setattr(video_search, "PAUSE_MS", 0)
        started = []

        def start(results, *links, items=(), **options):
            asked = []

            def search_link(link, all_videos=False, cancelled=lambda: False):
                asked.append((link, all_videos))
                result = results[link]
                return (None, result) if isinstance(result, str) else (result, result.problem)

            monkeypatch.setattr(video_search, "search_link", search_link)
            manager, songs = _manager(*links)
            manager.add_items(list(items))
            searches = VideoSearches(manager, **options)
            searches.lines = []
            searches.said.connect(searches.lines.append)
            started.append(searches)
            return manager, songs, searches, asked

        yield start
        for searches in started:
            searches.shutdown()

    def test_one_song_after_the_other(self, start):
        manager, [first, second], searches, asked = start({LINKS[0]: SURE, LINKS[1]: UNSURE}, *LINKS[:2])
        assert _until(lambda: searches.lines)
        assert asked == [(LINKS[0], False), (LINKS[1], False)]
        assert first.audio == SongAudio("https://www.youtube.com/watch?v=sure", "url", "Slow Harbour", "The Lanterns",
                                        200.0)
        assert second.needs_choice and second.search is UNSURE
        [line] = searches.lines
        assert "1 found, 1 without a sure video" in line

    def test_a_video_that_needs_an_account_is_left_to_a_conversion_that_has_one(self, start):
        locked = replace(_search(replace(_video("locked"), needs_account=True)), needs_account=True)
        results = {LINKS[0]: locked, LINKS[1]: UNSURE}
        manager, [first, second], searches, asked = start(results, *LINKS[:2], has_account=lambda: True)
        assert _until(lambda: searches.lines)
        assert not first.needs_choice and first.audio is None and second.needs_choice
        assert "1 with a video that needs an account" in searches.lines[0]
        assert asked == [(LINKS[0], False), (LINKS[1], False)] and not searches._timer.isActive()
        # Start All converts it from its link
        manager._runner = MagicMock()
        manager.start_all()
        assert first.status == "running"

    def test_without_an_account_it_is_no_sure_video(self, start):
        locked = replace(_search(replace(_video("locked"), needs_account=True)), needs_account=True)
        _, [item], searches, _ = start({LINKS[0]: locked}, LINKS[0])
        assert _until(lambda: searches.lines) and item.needs_choice

    def test_it_goes_on_after_a_search_for_the_user(self, start):
        """(the song of the window was the only one that waited, and another one came meanwhile)"""
        manager, [first, second], searches, asked = start({LINKS[0]: UNSURE, LINKS[1]: SURE}, *LINKS[:2])
        searches._timer.stop()
        searches._asked.add(first.id)
        searches._on_ended(first.id, True, UNSURE, "")
        assert first.needs_choice
        assert _until(lambda: second.audio is not None) and asked == [(LINKS[1], False)]

    def test_only_what_waits_and_was_not_searched(self, start):
        """Restored songs keep their result; files, other links and failed songs are not searched."""
        items = [QueueItem(LINKS[1], "url", "B", audio=FOUND), QueueItem(LINKS[2], "url", "C", no_sure_video=True),
                 QueueItem(LINKS[3], "url", "D", status="failed"), QueueItem("/music/a.mp3", "file", "E"),
                 QueueItem("https://video.invalid/x", "url", "F")]
        manager, _, searches, asked = start({LINK: SURE, LINKS[3]: SURE}, LINK, items=items)
        assert _until(lambda: searches.lines)
        assert asked == [(LINK, False)]
        manager.retry_item(items[2].id)  # (it waits again)
        assert _until(lambda: len(asked) == 2) and asked[1] == (LINKS[3], False)

    def test_a_failed_search_says_nothing_about_the_song(self, start):
        _, [first, second], searches, asked = start({LINKS[0]: "Deezer does not answer", LINKS[1]: SURE}, *LINKS[:2])
        assert _until(lambda: len(searches.lines) == 2)
        assert first.audio is None and not first.no_sure_video and second.audio is not None
        # It is told, and made again later
        assert "1 found" in searches.lines[0]
        assert "1 Deezer song could not" in searches.lines[1] and "Deezer does not answer" in searches.lines[1]
        assert len(asked) == 2 and searches._timer.interval() == 10 * 60_000
        searches._search_next()
        assert _until(lambda: len(asked) == 3) and asked[2] == (LINKS[0], False)

    def test_after_three_failures_in_a_row_it_waits(self, start):
        _, _, searches, asked = start({link: "no network" for link in LINKS}, *LINKS)
        assert _until(lambda: searches.lines)
        assert len(asked) == 3 and searches._timer.interval() == 10 * 60_000
        assert "no network" in searches.lines[0] and "10 minutes" in searches.lines[0]

    def test_a_song_added_while_a_failed_one_waits_is_searched_at_once(self, start):
        manager, [first], searches, asked = start({LINKS[0]: "no such track", LINKS[1]: SURE}, LINKS[0])
        assert _until(lambda: searches.lines) and searches._timer.interval() == 10 * 60_000
        second = manager.add_item(LINKS[1], "url", "Song")
        assert _until(lambda: len(searches.lines) == 3) and second.audio is not None
        # The failed one still waits for its next try
        assert [link for link, _ in asked] == LINKS[:2] and searches._tries == {first.id: 1}
        assert searches._timer.interval() == 10 * 60_000

    def test_two_dead_links_do_not_hold_up_a_song_added_later(self, start):
        """(the next failure of one of them is not the third in a row)"""
        results = {**dict.fromkeys(LINKS[:2], "no such track"), LINKS[2]: SURE}
        manager, _, searches, asked = start(results, *LINKS[:2])
        assert _until(lambda: searches.lines) and len(asked) == 2
        assert "2 Deezer songs could not" in searches.lines[0]
        searches._search_next()
        assert _until(lambda: len(asked) == 4 and len(searches.lines) == 2)
        assert "2 Deezer songs could not" in searches.lines[1]
        third = manager.add_item(LINKS[2], "url", "Song")
        assert _until(lambda: third.audio is not None)

    def test_a_refusal_in_a_search_of_the_window_stops_it_for_long_too(self, start):
        refused = _search(_video("a"), problem="not a bot", refused=True)
        manager, [first], searches, asked = start({LINKS[0]: refused}, LINKS[0])
        searches._timer.stop()
        searches._asked.add(first.id)
        manager.set_no_sure_video(first.id)  # (no song waits for its search: it is told all the same)
        searches._on_ended(first.id, True, refused, "refused")
        assert searches._timer.interval() == 2 * 60 * 60_000 and "120 minutes" in searches.lines[-1]
        manager.add_item(LINKS[1], "url", "Song")
        assert searches._timer.interval() == 2 * 60 * 60_000 and not asked

    def test_a_sure_video_found_late_ends_the_wait_for_a_choice(self, start):
        """(the song was marked in an earlier session)"""
        manager, [item], searches, _ = start({LINKS[0]: UNSURE}, LINKS[0])
        assert _until(lambda: item.needs_choice)
        searches._on_ended(item.id, True, SURE, "")
        assert not item.needs_choice and item.audio is not None and not item.audio.chosen
        # Not for a cancelled one: it would start to wait again by itself
        manager.set_no_sure_video(item.id)
        item.audio, item.no_sure_video, item.status = None, True, "cancelled"
        searches._on_ended(item.id, True, SURE, "")
        assert item.audio is None and item.status == "cancelled"

    def test_dead_links_do_not_hold_up_the_others(self, start, monkeypatch):
        monkeypatch.setattr(video_search, "_PAUSE_AFTER_FAILURES_MS", 0)
        results = {**dict.fromkeys(LINKS[:3], "no such track"), LINKS[3]: SURE}
        _, songs, searches, asked = start(results, *LINKS)
        assert _until(lambda: searches.lines and "not searched" in searches.lines[-1])
        links = [link for link, _ in asked]
        assert links[:4] == LINKS  # (the last one right after the pause)
        # Each is tried three times, then left to its conversion
        assert [links.count(link) for link in LINKS] == [3, 3, 3, 1] and not searches._timer.isActive()
        assert "3 not searched (no such track)" in searches.lines[-1]
        assert not any(song.no_sure_video for song in songs)

    def test_a_refusal_stops_it_for_long(self, start):
        """(more requests only prolong it)"""
        blocked = _search(_video("a"), problem="Sign in to confirm you're not a bot", refused=True, complete=False)
        manager, [first, _], searches, asked = start(dict.fromkeys(LINKS, blocked), *LINKS[:2])
        assert _until(lambda: searches.lines)
        assert searches._timer.interval() == 2 * 60 * 60_000 and "120 minutes" in searches.lines[0]
        manager.add_item(LINKS[2], "url", "C")
        _until(lambda: len(asked) > 1, timeout=0.1)
        assert len(asked) == 1 and not first.no_sure_video
        assert not searches._tries  # (it says nothing about the song)

    def test_a_choice_or_a_start_during_the_search_wins(self, start, monkeypatch):
        manager, [first, second], searches, _ = start({LINKS[0]: SURE, LINKS[1]: UNSURE}, *LINKS[:2])
        manager.set_audio(first.id, CHOSEN)
        second.status = "running"
        searches._on_ended(first.id, False, SURE, "")
        searches._on_ended(second.id, False, UNSURE, "")
        searches._on_ended("gone", False, SURE, "")
        assert first.audio == CHOSEN and second.audio is None and not second.no_sure_video

    def test_all_videos_for_the_user(self, start):
        everything = _search(_video("sure", 200, True), _video("a"))
        manager, [item], searches, asked = start({LINK: everything}, LINK)
        manager.set_audio(item.id, FOUND)
        searched = MagicMock()
        searches.searched.connect(searched)
        searches.search_now(item.id)
        searches.search_now(item.id)  # (one search at a time for a song)
        assert searches.is_searching(item.id)
        assert _until(lambda: searched.called)
        assert asked == [(LINK, True)] and not searches.is_searching(item.id)
        assert item.search is everything and item.audio == FOUND
        searched.assert_called_once_with(item.id, "")
        # The shorter list of a search in the background that ends after it is not taken
        searches._on_ended(item.id, False, SURE, "")
        assert item.search is everything

    def test_nothing_after_the_window_closed(self, start):
        manager, [item], searches, asked = start({LINK: SURE}, LINK)
        searches.shutdown()
        manager.add_item(LINKS[1], "url", "B")
        searches.search_now(item.id)
        searches._on_ended(item.id, False, SURE, "")
        _until(lambda: asked, timeout=0.1)
        assert not asked and item.audio is None


class TestSearchLink:
    def test_the_track_of_the_link(self, monkeypatch):
        get, find = MagicMock(), MagicMock(return_value=SURE)
        monkeypatch.setattr(video_search, "get_deezer_track", get)
        monkeypatch.setattr(video_search, "find_videos", find)
        assert video_search.search_link(LINK, True) == (SURE, "")
        get.assert_called_once_with(1)
        assert find.call_args.args == (get.return_value,) and find.call_args.kwargs["all_videos"] is True

    def test_a_refusal_in_words_of_our_own(self, monkeypatch):
        """(the platform's own ones advise to sign in, which downloads do not need)"""
        refused = _search(problem="Sign in to confirm you're not a bot. Use --cookies", refused=True)
        monkeypatch.setattr(video_search, "get_deezer_track", MagicMock())
        monkeypatch.setattr(video_search, "find_videos", MagicMock(return_value=refused))
        search, problem = video_search.search_link(LINK)
        assert search is refused and "refuses more requests" in problem and "cookies" not in problem

    @pytest.mark.parametrize("error, text", [
        (InputError("\x1b[95m[UltraSinger]\x1b[0m Deezer has no such track"), "Deezer has no such track"),
        (RuntimeError("boom"), "boom"),
    ])
    def test_an_error_is_told_in_plain_text(self, monkeypatch, error, text):
        monkeypatch.setattr(video_search, "get_deezer_track", MagicMock(side_effect=error))
        assert video_search.search_link(LINK) == (None, text)


class TestTheRow:
    def _row(self, item):
        queue = QueueListWidget()
        queue.add_item(item)
        return queue, queue._item_widgets[item.id]

    def test_no_sure_video(self):
        item = QueueItem(LINK, "url", "Song", no_sure_video=True)
        queue, row = self._row(item)
        assert not row._choice_row.isHidden() and row._video_btn.isHidden()
        assert "No sure video" in [label.text() for label in row._choice_row.findChildren(QLabel)]
        assert "#ffa726" in row._status_dot.styleSheet()
        asked = MagicMock()
        queue.choose_requested.connect(asked)
        row._choose_btn.click()
        asked.assert_called_once_with(item.id)
        # Once one is chosen, the row is as any other
        item.audio, item.no_sure_video = CHOSEN, False
        queue.set_audio(item)
        assert row._choice_row.isHidden() and not row._video_btn.isHidden()
        assert "#ffa726" not in row._status_dot.styleSheet()
        assert row._video_btn.toolTip().startswith("Your video for this song: Slow Harbour \u00B7 The Lanterns")

    def test_every_deezer_song_opens_the_window(self):
        item = QueueItem(LINK, "url", "Song")
        queue, row = self._row(item)
        asked = MagicMock()
        queue.choose_requested.connect(asked)
        assert not row._video_btn.isHidden() and "No video is kept" in row._video_btn.toolTip()
        row._video_btn.click()
        asked.assert_called_once_with(item.id)

    @pytest.mark.parametrize("item", [QueueItem("/music/a.mp3", "file", "A"),
                                      QueueItem("https://video.invalid/x", "url", "B")])
    def test_no_other_song(self, item):
        queue, row = self._row(item)
        for status in ("pending", "done"):
            queue.update_status(item.id, status)
            assert row._video_btn.isHidden() and row._choice_row.isHidden()

    @pytest.mark.parametrize("status, choice, button", [
        ("pending", True, False), ("cancelled", False, True), ("failed", False, True), ("running", False, False),
        ("done", False, True)])
    def test_not_while_it_is_converted(self, status, choice, button):
        item = QueueItem(LINK, "url", "Song", no_sure_video=True)
        queue, row = self._row(item)
        queue.update_status(item.id, status)
        assert (not row._choice_row.isHidden(), not row._video_btn.isHidden()) == (choice, button)
        assert row._video_btn.toolTip().startswith("Converted; which" if status == "done" else "No video is sure")

    @pytest.mark.parametrize("audio, info, text", [
        (FOUND, {}, "Converted from the video: Slow Harbour \u00B7 The Lanterns\n"),
        (SongAudio("/music/own.flac", "file", "own.flac", chosen=True), {}, "Converted from your file: own.flac\n"),
        (None, {"video": "https://video.invalid/x"}, "Converted from the video: https://video.invalid/x\n"),
        (None, {}, "Converted; which video it was converted from is not known.\n")])
    def test_a_finished_song_names_what_it_was_converted_from(self, audio, info, text):
        item = QueueItem(LINK, "url", "Song", audio=audio)
        queue, row = self._row(item)
        item.status, item.result_info = "done", info
        queue.update_status(item.id, "done")
        assert row._video_btn.toolTip() == (
            text + "Click to see the videos of this song, and to convert it once more from another one.")


def _buttons(dialog, text):
    # (Qt shows new rows, and deletes the hidden ones that they replace, from the event loop)
    _app.processEvents()
    return [button for button in dialog.findChildren(QPushButton) if button.text() == text and button.isVisibleTo(dialog)]


class TestTheWindow:
    def _dialog(self, item, others=0, searching=False, problem=""):
        dialog = VideoChoiceDialog()
        dialog.show_song(item, others, searching, problem)
        dialog.taken = MagicMock()
        dialog.audio_chosen.connect(dialog.taken)
        return dialog

    def _texts(self, dialog):
        return [label.text() for label in dialog._list.findChildren(QLabel) if label.text()]

    def test_it_blocks_nothing(self):
        assert not self._dialog(QueueItem(LINK, "url", "Song")).isModal()

    def test_the_videos_of_the_song(self):
        item = QueueItem(LINK, "url", "The Lanterns - Slow Harbour", no_sure_video=True, search=UNSURE)
        dialog = self._dialog(item, others=2)
        assert dialog._heading.text() == "The Lanterns - Slow Harbour \u00B7 3:20 on Deezer"
        assert self._texts(dialog) == ["Slow Harbour", "The Lanterns \u00B7 3:41 (+ 21 s)",
                                       "Slow Harbour", "The Lanterns \u00B7 2:50 (\u2212 30 s)"]
        assert dialog._next.text() == "Next song (2 more)" and not dialog._next.isHidden()
        watched = MagicMock()
        dialog.watch_requested.connect(watched)
        _buttons(dialog, "Watch")[1].click()
        watched.assert_called_once_with("https://www.youtube.com/watch?v=b")
        _buttons(dialog, "Take this one")[0].click()
        dialog.taken.assert_called_once_with(item.id, CHOSEN)

    def test_the_one_it_has_is_marked_also_when_it_was_not_listed(self):
        own = SongAudio("/music/own.flac", "file", "own.flac", chosen=True)
        dialog = self._dialog(QueueItem(LINK, "url", "Song", audio=own, search=UNSURE))
        assert self._texts(dialog)[:2] == ["own.flac", "Your file"]
        assert len(_buttons(dialog, "Watch")) == 2 and len(_buttons(dialog, "Take this one")) == 2
        [taken] = _buttons(dialog, "Taken")
        assert not taken.isEnabled() and dialog._next.isHidden()

    @pytest.mark.parametrize("options, text", [
        ({"searching": True}, "Searching for videos"), ({"problem": "no network"}, "no network"),
        ({}, "No video comes close")])
    def test_what_it_says_without_videos(self, options, text):
        assert text in self._dialog(QueueItem(LINK, "url", "Song", no_sure_video=True), **options)._note.text()

    def test_a_video_that_needs_an_account_is_shown_to_those_who_use_one(self):
        item = QueueItem(LINK, "url", "Song", search=_search(replace(_video("locked"), needs_account=True), _video("a")))
        dialog = self._dialog(item)
        assert len(_buttons(dialog, "Take this one")) == 1 and "needs an account" not in " ".join(self._texts(dialog))
        dialog.show_song(item, 0, False, has_account=True)
        _app.processEvents()
        assert len(_buttons(dialog, "Take this one")) == 2
        assert sum("needs an account" in text for text in self._texts(dialog)) == 1

    def test_the_one_it_has_is_listed_once_under_another_address(self):
        item = QueueItem(LINK, "url", "Song", search=UNSURE, audio=SongAudio("https://youtu.be/b", "url", chosen=True))
        dialog = self._dialog(item)
        assert len(_buttons(dialog, "Watch")) == 2
        [taken] = _buttons(dialog, "Taken")
        assert taken.toolTip() == "The song is converted from this one"

    def test_a_finished_song_says_that_another_video_adds_it_once_more(self):
        item = QueueItem(LINK, "url", "Song", status="done", search=UNSURE,
                         result_info={"video": "https://www.youtube.com/watch?v=a"})
        dialog = self._dialog(item)
        [taken], [other] = _buttons(dialog, "Taken"), _buttons(dialog, "Take this one")
        assert not taken.isEnabled() and taken.toolTip() == "The song was converted from this one"
        assert other.toolTip().startswith("Adds the song to the queue once more")
        for options, text in (({}, "keeps its name and cover"), ({"searching": True}, "Searching for videos"),
                              ({"problem": "no network"}, "no network")):
            dialog.show_song(item, 0, options.get("searching", False), options.get("problem", ""))
            assert dialog._note.text().startswith("This song is converted. Another video adds it to the queue")
            assert text in dialog._note.text()
        # The search for the window still runs: the video that the conversion found is there already
        item.search = None
        dialog.show_song(item, 0, True)
        [taken] = _buttons(dialog, "Taken")
        assert taken.parent().toolTip() == "https://www.youtube.com/watch?v=a" and not _buttons(dialog, "Take this one")
        item.result_info = {}
        dialog.show_song(item, 0, False)
        assert dialog._note.text().startswith("This song is converted.") and "No video comes" in dialog._note.text()

    def test_it_says_that_no_video_is_sure(self):
        """(one that was not looked at in full may have the title, the artist and the length)"""
        dialog = self._dialog(QueueItem(LINK, "url", "Song", no_sure_video=True, search=UNSURE))
        assert dialog._note.text().startswith("No video is sure to be the recording")

    @pytest.mark.parametrize("status", ["cancelled", "failed"])
    def test_a_sure_one_found_for_a_song_that_no_longer_waits_is_named(self, status):
        """(its mark stays: the song would wait again by itself)"""
        sure = _search(_video("sure", 200, True), _video("a"))
        dialog = self._dialog(QueueItem(LINK, "url", "Song", status=status, no_sure_video=True, search=sure))
        assert dialog._note.text().startswith("The first video has the title")

    def test_an_own_file(self, monkeypatch):
        item = QueueItem(LINK, "url", "Song")
        dialog = self._dialog(item)
        for path, taken in (("", 0), ("/music/chart.TXT", 0), ("/music/own.flac", 1)):
            monkeypatch.setattr("src.gui.widgets.video_choice.QFileDialog.getOpenFileName", lambda *_a, p=path: (p, ""))
            _buttons(dialog, "Own file\u2026")[0].click()
            assert dialog.taken.call_count == taken
        dialog.taken.assert_called_once_with(item.id, SongAudio("/music/own.flac", "file", "own.flac", chosen=True))

    def test_another_link(self):
        item = QueueItem(LINK, "url", "Song")
        dialog = self._dialog(item)
        assert dialog._link_row.isHidden()
        _buttons(dialog, "Other link\u2026")[0].click()
        assert not dialog._link_row.isHidden()
        for link in ("", "slow harbour", "file:///x", LINKS[1], "https://[a](https://video.invalid/x)", "https://a b"):
            dialog._link.setText(link)
            dialog._take_link()
            assert not dialog._error.isHidden() and not dialog.taken.called
        dialog._link.setText("  https://video.invalid/x ")
        dialog._link.returnPressed.emit()
        dialog.taken.assert_called_once_with(item.id, SongAudio("https://video.invalid/x", "url", chosen=True))
        # The next song starts without it
        dialog.show_song(QueueItem(LINKS[1], "url", "Next"), 0, False)
        assert dialog._link_row.isHidden() and dialog._link.text() == "" and dialog._error.isHidden()

    @pytest.mark.parametrize("length, track, text", [
        (221.4, 200, "3:41 (+ 21 s)"), (200.3, 200, "3:20 (as long as the track)"), (0, 200, "length unknown"),
        (119.6, 0, "2:00")])
    def test_lengths(self, length, track, text):
        assert length_text(length, track) == text


class _Searches(QObject):
    """Stand-in for VideoSearches in a window."""
    searched, said = Signal(str, str), Signal(str)

    def __init__(self, _queue, parent=None, *, has_account):
        super().__init__(parent)
        self.has_account = has_account
        self.asked = []
        self.shutdown = MagicMock()

    def search_now(self, item_id):
        self.asked.append(item_id)

    def is_searching(self, item_id):
        return item_id in self.asked


class TestTheMainWindow:
    @pytest.fixture
    def window(self, monkeypatch):
        from test_queue_cancel_and_close import _FakeBrowserTab
        monkeypatch.setattr(main_window, "BrowserTab", _FakeBrowserTab)
        monkeypatch.setattr(main_window, "VideoSearches", _Searches)
        for start in ("_start_potoken_provider", "_start_ytdlp_update_check", "_start_app_update_check"):
            monkeypatch.setattr(main_window.MainWindow, start, lambda self: None)
        window = main_window.MainWindow({**_DEFAULTS, "cookie_file": ""})
        window._queue_mgr._runner.start = MagicMock()
        yield window
        window._queue_mgr._running = False  # (after a failed test: the window would ask before it closes)
        window.close()
        window._video_searches.shutdown.assert_called_once()

    def _songs(self, window, *needs_choice):
        items = [window._queue_mgr.add_item(link, "url", f"Song {number}")
                 for number, link in enumerate(LINKS[:len(needs_choice)], start=1)]
        for item, needs in zip(items, needs_choice):
            item.search = UNSURE
            if needs:
                window._queue_mgr.set_no_sure_video(item.id)
            else:
                window._queue_mgr.set_audio(item.id, FOUND)
        return items

    @pytest.mark.parametrize("allowed, in_browser, exported, gets", [
        (True, False, False, False), (True, True, False, True), (True, False, True, True), (False, True, True, False)])
    def test_whether_a_conversion_has_an_account(self, window, tmp_path, allowed, in_browser, exported, gets):
        """(the search asks before Start All, which exports the browser's cookies)"""
        if exported:
            (tmp_path / "cookies.txt").write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        window._config.update(allow_platform_signin=allowed, cookie_file=str(tmp_path / "cookies.txt"))
        window._browser_tab.cookie_manager.has_video_cookies = in_browser
        assert window._video_searches.has_account() is gets
        [item] = self._songs(window, True)
        item.search = _search(replace(_video("locked"), needs_account=True), _video("a"))
        window._on_choose_video(item.id)
        assert len(_buttons(window._video_dialog, "Take this one")) == (2 if gets else 1)
        window._config.update(allow_platform_signin=False, cookie_file="")

    def test_after_a_choice_the_next_song_without_one(self, window):
        first, second, third = self._songs(window, True, False, True)
        window._sidebar.queue_list.choose_requested.emit(third.id)
        dialog = window._video_dialog
        assert dialog.item_id == third.id and dialog._next.text() == "Next song (1 more)"
        assert not window._video_searches.asked  # (all its videos are known)
        _buttons(dialog, "Take this one")[0].click()
        assert third.audio == CHOSEN
        assert dialog.isVisible() and dialog.item_id == first.id  # (from the top again)
        _buttons(dialog, "Take this one")[1].click()
        assert first.audio.source.endswith("v=b") and not dialog.isVisible()
        assert second.audio == FOUND
        assert window._sidebar.queue_list._item_widgets[first.id]._choice_row.isHidden()

    def test_next_song_leaves_it_as_it_is(self, window):
        first, second = self._songs(window, True, True)
        window._on_choose_video(first.id)
        window._video_dialog._next.click()
        assert window._video_dialog.item_id == second.id and first.needs_choice

    def test_a_song_with_a_video_is_changed_alone(self, window):
        first, _second = self._songs(window, False, True)
        window._on_choose_video(first.id)
        assert window._video_dialog._next.isHidden()
        _buttons(window._video_dialog, "Take this one")[0].click()
        assert first.audio == CHOSEN and not window._video_dialog.isVisible()

    def test_the_videos_are_searched_when_it_opens(self, window):
        [item] = self._songs(window, False)
        item.search = SURE  # (ended at the first sure one)
        window._on_choose_video(item.id)
        searches = window._video_searches
        assert searches.asked == [item.id] and "Searching" in window._video_dialog._note.text()
        searches.asked.clear()
        item.search = UNSURE
        searches.searched.emit(item.id, "")
        assert "Searching" not in window._video_dialog._note.text()
        assert len(_buttons(window._video_dialog, "Take this one")) == 2

    def test_a_search_that_failed_is_told_and_not_repeated_by_itself(self, window):
        [item] = self._songs(window, True)
        item.search = None
        window._on_choose_video(item.id)
        searches = window._video_searches
        searches.asked.clear()
        searches.searched.emit(item.id, "no network")
        assert "no network" in window._video_dialog._note.text() and not searches.asked
        window._on_choose_video(item.id)  # (opened again: another try)
        assert searches.asked == [item.id]

    def test_watch_plays_it_in_the_browser_and_the_window_stays(self, window):
        [item] = self._songs(window, True)
        window._browser_tab.navigate = MagicMock()
        window._on_choose_video(item.id)
        window._video_dialog.watch_requested.emit("https://music.youtube.com/watch?v=a")
        window._browser_tab.navigate.assert_called_once_with("https://www.youtube.com/watch?v=a")
        assert window._stack.currentIndex() == window._TAB_VIDEO and window._video_dialog.isVisible()

    def test_the_end_of_another_search_does_not_change_the_song_shown(self, window):
        first, second = self._songs(window, True, True)
        window._on_choose_video(first.id)
        window._video_searches.searched.emit(second.id, "")
        assert window._video_dialog.item_id == first.id

    def test_a_failed_song_gets_another_video_and_waits_again(self, window):
        first, second = self._songs(window, False, True)
        window._queue_mgr.start_all()
        window._queue_mgr._on_item_finished(1)
        assert first.status == "failed"
        window._on_choose_video(first.id)
        _buttons(window._video_dialog, "Take this one")[0].click()
        assert first.status == "pending" and first.audio == CHOSEN and second.needs_choice

    def _finished(self, window):
        """The first of two songs, converted from the video that was found for it; the second needs a choice."""
        first, second = self._songs(window, False, True)
        first.settings_overrides = {"language": "fr"}
        window._queue_mgr.start_all()
        window._queue_mgr._parse_output_line("[UltraSinger] Creating UltraStar file /songs/Song 1/Song 1.txt")
        window._queue_mgr._on_item_finished(0)
        assert first.status == "done" and not window._queue_mgr.is_running
        return first, second

    def test_a_finished_song_is_added_once_more_with_another_video(self, window, monkeypatch):
        first, second = self._finished(window)
        window._queue_mgr.remove_item(second.id)
        settings, before = MagicMock(), copy.deepcopy(first)
        monkeypatch.setattr(main_window, "PerSongSettingsDialog", settings)
        row = window._sidebar.queue_list._item_widgets[first.id]
        assert not row._video_btn.isHidden() and row._video_btn.toolTip().startswith("Converted from the video")
        row._video_btn.click()
        dialog = window._video_dialog
        assert dialog.item_id == first.id and dialog.isVisible() and dialog._next.isHidden()
        assert window._queue_mgr.items == [first] and first == before  # (looking changes nothing)
        window._update_queue_buttons()
        assert not window._sidebar._start_btn.isEnabled()
        _buttons(dialog, "Take this one")[0].click()
        [_, new] = window._queue_mgr.items
        assert first == before and new.status == "pending" and new.result_info == {} and new.exit_code is None
        assert (new.input_source, new.audio, new.settings_overrides) == (LINK, CHOSEN, {"language": "fr"})
        assert not dialog.isVisible() and not settings.called and window._sidebar._start_btn.isEnabled()
        assert "Added once more: Song 1" in window._queue_tab._log.toPlainText()

    def test_a_finished_song_is_added_once_more_with_an_own_file(self, window, monkeypatch):
        first, second = self._finished(window)
        window._on_choose_video(first.id)
        monkeypatch.setattr("src.gui.widgets.video_choice.QFileDialog.getOpenFileName",
                            lambda *_a: ("/music/own.flac", ""))
        _buttons(window._video_dialog, "Own file\u2026")[0].click()
        [_, _, new] = window._queue_mgr.items
        assert new.audio == SongAudio("/music/own.flac", "file", "own.flac", chosen=True) and new.status == "pending"
        assert (first.status, first.audio) == ("done", FOUND) and second.needs_choice

    def test_a_finished_song_added_once_more_is_converted_in_the_same_run(self, window):
        first, second = self._songs(window, False, False)
        window._queue_mgr.start_all()
        window._queue_mgr._on_item_finished(0)
        assert (first.status, second.status) == ("done", "running")
        window._on_choose_video(first.id)
        _buttons(window._video_dialog, "Take this one")[0].click()
        window._queue_mgr._on_item_finished(0)
        new = window._queue_mgr.items[-1]
        assert new.status == "running" and _args(window._queue_mgr)[:2] == ["-i", CHOSEN.source]
        window._queue_mgr._on_item_finished(0)

    def test_the_window_of_a_finished_song_shows_what_its_search_finds(self, window):
        first, second = self._finished(window)
        first.search = SURE
        window._on_choose_video(second.id)  # (from a song without a video, which goes on with the next)
        window._on_choose_video(first.id)
        assert window._video_searches.asked == [first.id] and "Searching" in window._video_dialog._note.text()
        window._video_searches.asked.clear()
        first.search = UNSURE
        window._video_searches.searched.emit(first.id, "")
        assert len(_buttons(window._video_dialog, "Take this one")) == 2
        window._video_dialog.audio_chosen.emit(first.id, CHOSEN)
        assert not window._video_dialog.isVisible() and second.needs_choice

    def test_a_file_picked_for_a_waiting_song_that_was_converted_meanwhile_is_told(self, window):
        """(the window never said that it would be added once more)"""
        first, second = self._songs(window, False, True)
        window._on_choose_video(first.id)
        window._queue_mgr.start_all()
        window._queue_mgr._on_item_finished(0)
        window._queue_tab.append_log = MagicMock()
        window._video_dialog.audio_chosen.emit(first.id, SongAudio("/music/own.flac", "file", "own.flac", chosen=True))
        assert "own.flac was chosen too late" in window._queue_tab.append_log.call_args.args[0]
        assert window._queue_mgr.items == [first, second]

    def test_a_choice_that_comes_too_late_is_told(self, window):
        first, _second = self._songs(window, False, True)
        window._on_choose_video(first.id)
        window._queue_mgr.start_all()
        window._queue_tab.append_log = MagicMock()
        window._video_dialog.audio_chosen.emit(first.id, SongAudio("/music/own.flac", "file", "own.flac", chosen=True))
        assert "own.flac was chosen too late" in window._queue_tab.append_log.call_args.args[0]
        assert first.audio == FOUND and not window._video_dialog.isVisible()
        window._queue_mgr._on_item_finished(0)

    def test_it_closes_when_its_song_starts_or_goes(self, window):
        first, second = self._songs(window, False, True)
        window._on_choose_video(first.id)
        window._queue_mgr.start_all()
        assert first.status == "running" and not window._video_dialog.isVisible()
        window._on_choose_video(first.id)  # (too late)
        assert not window._video_dialog.isVisible()
        window._on_choose_video(second.id)
        window._queue_mgr.remove_item(second.id)
        assert not window._video_dialog.isVisible()
        window._queue_mgr._on_item_finished(0)  # (a window with a running conversion asks before it closes)

    def test_the_choice_is_saved_with_the_queue(self, window):
        [item] = self._songs(window, True)
        window._queue_save_timer.stop()
        window._queue_mgr.set_audio(item.id, CHOSEN)
        assert window._queue_save_timer.isActive()
