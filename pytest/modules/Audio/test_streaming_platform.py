"""Tests for streaming_platform.py. The answers of Deezer and the searches are
made-up songs replayed from here: no test goes online."""

import contextlib
import http.client
import io
import json
import unittest
import urllib.error
import urllib.request
from unittest.mock import MagicMock, patch

import yt_dlp

from src.modules.Audio import streaming_platform as sp
from modules.errors import InputError
from src.modules.musicbrainz_client import SongInfo


def _answer(body):
    """What ``urlopen`` returns: a context manager with a readable body."""
    response = MagicMock()
    response.read.return_value = json.dumps(body).encode("utf-8")
    response.__enter__.return_value = response
    return response


def _track(**changes):
    values = dict(id=1, artist="Test Band", title="Blue Harbour (Remastered 2011)", title_short="Blue Harbour",
                  duration=200.0, isrc="XX1234500001", cover_url="https://cdn.invalid/cover.jpg",
                  release_date="2011-05-01", artists=["Test Band"])
    values.update(changes)
    return sp.DeezerTrack(**values)


def _info(**changes):
    values = dict(title="Blue Harbour", artist="Test Band", track="Blue Harbour", channel="Test Band - Topic",
                  duration=201)
    values.update(changes)
    return values


class TestDeezerTrackId(unittest.TestCase):
    def test_links_of_a_track(self):
        for link in ("https://www.deezer.com/track/42", "https://deezer.com/track/42",
                     "https://www.deezer.com/en/track/42", "http://www.deezer.com/fr/track/42/",
                     "https://www.deezer.com/pt-br/track/42?utm_source=deezer&utm_medium=web",
                     "  https://WWW.DEEZER.COM/track/42  "):
            with self.subTest(link=link):
                self.assertEqual(sp.deezer_track_id(link), 42)

    def test_only_deezer_hosts(self):
        for link in ("https://example.invalid/track/42", "https://deezer.com.example.invalid/track/42",
                     "https://example.invalid/?u=https://www.deezer.com/track/42"):
            with self.subTest(link=link), self.assertRaisesRegex(InputError, "no link of a Deezer track"):
                sp.deezer_track_id(link)

    def test_not_a_track(self):
        for link, kind in (("https://www.deezer.com/en/artist/27", "artist"),
                           ("https://www.deezer.com/show/9", "show"),
                           ("https://www.deezer.com/episode/9", "episode"),
                           ("https://www.deezer.com/en/podcast/9", "podcast")):
            with self.subTest(link=link), self.assertRaisesRegex(InputError, f"Deezer {kind} cannot"):
                sp.deezer_track_id(link)

    def test_album_and_playlist_ask_for_one_track(self):
        for link, kind in (("https://www.deezer.com/en/album/5", "album"),
                           ("https://www.deezer.com/playlist/5", "playlist")):
            with self.subTest(link=link), self.assertRaisesRegex(InputError, f"is a Deezer {kind}"):
                sp.deezer_track_id(link)

    def test_firebase_links_end_with_an_error(self):
        for link in ("https://deezer.page.link/abc", "https://dzr.page.link/abc"):
            with self.subTest(link=link), patch.object(sp, "_resolved", side_effect=AssertionError("no request")), \
                    self.assertRaisesRegex(InputError, "no longer works"):
                sp.deezer_track_id(link)

    @staticmethod
    def _opener(target=None, error=None):
        response = MagicMock()
        response.geturl.return_value = target
        response.__enter__.return_value = response
        opener = MagicMock()
        opener.open.side_effect = error
        if not error:
            opener.open.return_value = response
        return opener

    def test_short_link_is_resolved(self):
        opener = self._opener("https://www.deezer.com/en/track/7?utm=x")
        with patch.object(sp.urllib.request, "build_opener", return_value=opener):
            self.assertEqual(sp.deezer_track_id("https://link.deezer.com/s/abc"), 7)
        self.assertEqual(opener.open.call_args.args[0].full_url, "https://link.deezer.com/s/abc")

    def test_short_link_that_leads_elsewhere_is_refused(self):
        for target in ("https://www.deezer.com/deezer-links-404", "https://example.invalid/track/7"):
            with self.subTest(target=target), \
                    patch.object(sp.urllib.request, "build_opener", return_value=self._opener(target)), \
                    self.assertRaises(InputError):
                sp.deezer_track_id("https://link.deezer.com/s/abc")

    def test_short_link_that_serves_a_page_is_told_so(self):
        with patch.object(sp.urllib.request, "build_opener",
                          return_value=self._opener("https://link.deezer.com/s/abc")), \
                self.assertRaisesRegex(InputError, "does not lead to a track"):
            sp.deezer_track_id("https://link.deezer.com/s/abc")

    def test_short_link_that_cannot_be_opened(self):
        with patch.object(sp.urllib.request, "build_opener",
                          return_value=self._opener(error=urllib.error.URLError("offline"))), \
                self.assertRaisesRegex(InputError, "cannot be opened"):
            sp.deezer_track_id("https://link.deezer.com/s/abc")

    def test_redirects_only_to_deezer(self):
        handler = sp._DeezerRedirects()
        request = urllib.request.Request("https://link.deezer.com/s/abc")
        with self.assertRaisesRegex(urllib.error.URLError, "not to Deezer"):
            handler.redirect_request(request, None, 302, "Found", {}, "https://example.invalid/x")
        self.assertIsNotNone(handler.redirect_request(request, None, 302, "Found", {},
                                                      "https://www.deezer.com/track/1"))

    def test_input_that_cannot_be_parsed_is_no_deezer_link(self):
        self.assertFalse(sp.is_streaming_link("http://[abc"))

    def test_is_streaming_link(self):
        for link in ("https://www.deezer.com/track/1", "https://link.deezer.com/s/a", "https://deezer.page.link/x",
                     "https://www.deezer.com/en/album/1"):
            with self.subTest(link=link):
                self.assertTrue(sp.is_streaming_link(link))
        for link in ("https://www.youtube.com/watch?v=1", "https://example.invalid/deezer.com/track/1", "song.mp3"):
            with self.subTest(link=link):
                self.assertFalse(sp.is_streaming_link(link))


class TestGetJson(unittest.TestCase):
    def _get(self, answers):
        opener = MagicMock(side_effect=answers)
        sleeps = []
        result = sp._get_json("https://api.invalid/track/1", opener=opener, sleep=sleeps.append)
        return result, opener, sleeps

    def test_answer(self):
        result, opener, sleeps = self._get([_answer({"id": 1})])
        self.assertEqual(result, {"id": 1})
        self.assertEqual(sleeps, [])

    def test_no_data_is_an_error_of_the_input(self):
        with self.assertRaisesRegex(InputError, "no such track"):
            self._get([_answer({"error": {"type": "DataException", "message": "no data", "code": 800}})])

    def test_quota_error_is_tried_again(self):
        quota = {"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}
        result, opener, sleeps = self._get([_answer(quota), _answer({"id": 1})])
        self.assertEqual(result, {"id": 1})
        self.assertEqual(opener.call_count, 2)
        self.assertEqual(len(sleeps), 1)

    def test_quota_error_for_good_ends_with_an_error(self):
        quota = {"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}
        with self.assertRaisesRegex(InputError, "does not answer"):
            self._get([_answer(quota)] * (sp._MAX_RETRIES + 1))

    def test_busy_server_is_tried_again(self):
        busy = urllib.error.HTTPError("https://api.invalid", 503, "busy", None, None)
        result, _, _ = self._get([busy, _answer({"id": 1})])
        self.assertEqual(result, {"id": 1})

    def test_other_error_of_the_server_is_not(self):
        gone = urllib.error.HTTPError("https://api.invalid", 404, "gone", None, None)
        with self.assertRaisesRegex(InputError, "HTTP 404"):
            self._get([gone])

    def test_unknown_error_object(self):
        with self.assertRaisesRegex(InputError, "refused"):
            self._get([_answer({"error": {"message": "bad", "code": 999}})])

    def test_an_answer_that_is_no_object_is_tried_again_and_refused(self):
        with self.assertRaisesRegex(InputError, "does not answer"):
            self._get([_answer([1, 2])] * (sp._MAX_RETRIES + 1))

    def test_an_error_that_is_no_object(self):
        with self.assertRaisesRegex(InputError, "refused"):
            self._get([_answer({"error": "boom"})])

    def test_a_cut_off_answer_is_tried_again(self):
        result, _, _ = self._get([sp.http.client.IncompleteRead(b""), _answer({"id": 3})])
        self.assertEqual(result, {"id": 3})

    def test_dropped_connection_is_tried_again(self):
        result, _, _ = self._get([urllib.error.URLError("reset"), _answer({"id": 2})])
        self.assertEqual(result, {"id": 2})


class TestGetDeezerTrack(unittest.TestCase):
    _DATA = {
        "id": 5, "title": "Blue Harbour (Remastered 2011)", "title_short": "Blue Harbour", "isrc": "xx1234500001",
        "duration": 200, "release_date": "2011-05-01",
        "artist": {"name": "Test Band"},
        "contributors": [{"name": "Test Band"}, {"name": "Guest Singer"}],
        "album": {"cover_xl": "https://cdn.invalid/xl.jpg", "cover_big": "https://cdn.invalid/big.jpg",
                  "release_date": "2012-01-01"},
    }

    def test_fields(self):
        with patch.object(sp, "_get_json", return_value=dict(self._DATA)) as get:
            track = sp.get_deezer_track(5)
        self.assertEqual(get.call_args.args[0], "https://api.deezer.com/track/5")
        self.assertEqual((track.artist, track.title_short, track.duration, track.isrc),
                         ("Test Band", "Blue Harbour", 200.0, "XX1234500001"))
        self.assertEqual(track.title, "Blue Harbour (Remastered 2011)")
        self.assertEqual(track.artists, ["Test Band", "Guest Singer"])
        self.assertEqual((track.cover_url, track.release_date), ("https://cdn.invalid/xl.jpg", "2011-05-01"))

    def test_album_date_when_the_track_has_none(self):
        data = dict(self._DATA, release_date="")
        with patch.object(sp, "_get_json", return_value=data):
            self.assertEqual(sp.get_deezer_track(5).release_date, "2012-01-01")

    def test_without_short_title_and_cover(self):
        data = dict(self._DATA, title_short="", album={}, isrc=None)
        with patch.object(sp, "_get_json", return_value=data):
            track = sp.get_deezer_track(5)
        self.assertEqual((track.title_short, track.cover_url, track.isrc),
                         ("Blue Harbour (Remastered 2011)", "", ""))

    def test_a_track_without_artist_is_an_error(self):
        with patch.object(sp, "_get_json", return_value={"id": 5, "title": "T", "artist": {}}), \
                self.assertRaisesRegex(InputError, "no artist or title"):
            sp.get_deezer_track(5)


class TestVideoMatches(unittest.TestCase):
    def test_the_recording(self):
        self.assertTrue(sp.video_matches(_track(), _info()))

    def test_a_topic_channel_names_the_artist(self):
        self.assertTrue(sp.video_matches(_track(), _info(artist="", track="", title="Blue Harbour",
                                                         channel="Test Band - Topic")))

    def test_one_of_several_artists(self):
        self.assertTrue(sp.video_matches(_track(artists=["Test Band", "Guest Singer"]),
                                         _info(artist="Test Band, Guest Singer")))
        self.assertTrue(sp.video_matches(_track(artists=["Test Band", "Guest Singer"]),
                                         _info(artist="Guest Singer", channel="Some Label")))

    def test_a_live_track_matches_a_live_video(self):
        live = _track(title="Blue Harbour (Live)", title_short="Blue Harbour (Live)")
        self.assertTrue(sp.video_matches(live, _info(title="Blue Harbour (Live)", track="Blue Harbour (Live)")))

    def test_another_artist(self):
        self.assertFalse(sp.video_matches(_track(), _info(artist="Other Band", channel="Other Band - Topic")))

    def test_another_title(self):
        self.assertFalse(sp.video_matches(_track(), _info(title="Red Harbour", track="Red Harbour")))

    def test_a_live_take(self):
        self.assertFalse(sp.video_matches(_track(), _info(title="Blue Harbour (Live at Nowhere)", track="")))

    def test_length_within_three_seconds(self):
        self.assertTrue(sp.video_matches(_track(), _info(duration=203)))
        self.assertTrue(sp.video_matches(_track(), _info(duration=197)))
        self.assertFalse(sp.video_matches(_track(), _info(duration=203.5)))
        self.assertFalse(sp.video_matches(_track(), _info(duration=230)))

    def test_without_a_length(self):
        self.assertFalse(sp.video_matches(_track(), _info(duration=None)))


class TestMatchingVideos(unittest.TestCase):
    def _videos(self, listings, infos, track=None):
        """The matching videos of ``track`` when each search lists ``listings``
        (in order) and each video has the info of ``infos`` (by id)."""
        searches = []

        def list_candidates(search, cookiefile, po_token, problems=None):
            searches.append(search)
            return listings[len(searches) - 1] if len(searches) <= len(listings) else []

        def video_info(url, cookiefile=None, po_token=None):
            value = infos[url.rsplit("=", 1)[1]]
            if isinstance(value, Exception):
                raise value
            return value

        with patch.object(sp, "_list_candidates", side_effect=list_candidates), \
                patch.object(sp, "get_video_info", side_effect=video_info) as extract, \
                contextlib.redirect_stdout(io.StringIO()):
            found = list(sp.matching_videos(track or _track()))
        return found, searches, extract

    def test_youtube_music_songs_come_first(self):
        found, searches, _ = self._videos(
            [[{"id": "a", "title": "Blue Harbour", "url": "https://music.youtube.com/watch?v=a"}]],
            {"a": _info()})
        self.assertEqual([url for url, _ in found], ["https://music.youtube.com/watch?v=a"])
        self.assertIn("music.youtube.com/search?q=Test+Band+Blue+Harbour&sp=", searches[0])
        self.assertTrue(searches[1].startswith("https://music.youtube.com/search?q="))
        self.assertNotIn("&sp=", searches[1])
        self.assertEqual(searches[2], "ytsearch10:Test Band Blue Harbour")

    def test_a_listed_title_that_does_not_match_is_not_extracted(self):
        found, _, extract = self._videos(
            [[{"id": "a", "title": "Red Harbour"}, {"id": "b", "title": "Blue Harbour"}]],
            {"a": _info(), "b": _info()})
        self.assertEqual([url for url, _ in found], ["https://www.youtube.com/watch?v=b"])
        self.assertEqual(extract.call_count, 1)

    def test_a_listed_length_that_does_not_fit_is_not_extracted(self):
        found, _, extract = self._videos(
            [[{"id": "a", "title": "Blue Harbour", "duration": 260}]], {"a": _info()})
        self.assertEqual(found, [])
        extract.assert_not_called()

    def test_a_video_that_does_not_match_gives_way_to_the_next(self):
        found, _, _ = self._videos(
            [[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}]],
            {"a": _info(artist="Other Band", channel="Other Band"), "b": _info()})
        self.assertEqual([url for url, _ in found], ["https://www.youtube.com/watch?v=b"])

    def test_a_video_that_cannot_be_extracted_is_skipped(self):
        found, _, _ = self._videos(
            [[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}]],
            {"a": yt_dlp.utils.DownloadError("blocked"), "b": _info()})
        self.assertEqual([url for url, _ in found], ["https://www.youtube.com/watch?v=b"])

    def test_a_video_the_music_listing_filtered_out_is_looked_at_in_the_youtube_search(self):
        """Its title there reads "Artist - Title (Official Video)", which no flat title of the music search matches."""
        official = {"id": "y", "title": "Test Band - Blue Harbour (Official Video)", "duration": 201}
        found, _, _ = self._videos(
            [[], [dict(official, duration=None)], [official]],
            {"y": _info(title="Test Band - Blue Harbour (Official Video)", artist="", track="", channel="Test Band")})
        self.assertEqual([url for url, _ in found], ["https://www.youtube.com/watch?v=y"])

    def test_a_video_is_looked_at_once(self):
        _, _, extract = self._videos(
            [[{"id": "a", "title": "Blue Harbour"}], [{"id": "a", "title": "Blue Harbour"}]],
            {"a": _info(artist="Other Band", channel="Other Band")})
        self.assertEqual(extract.call_count, 1)

    def test_the_youtube_search_lists_full_titles(self):
        found, _, _ = self._videos(
            [[], [], [{"id": "y", "title": "Test Band - Blue Harbour (Official Audio)", "duration": 201}]],
            {"y": _info(title="Test Band - Blue Harbour (Official Audio)", artist="", track="",
                        channel="Test Band")})
        self.assertEqual([url for url, _ in found], ["https://www.youtube.com/watch?v=y"])

    def test_at_most_a_few_candidates_of_a_search_are_extracted(self):
        listing = [{"id": f"v{i}", "title": "Blue Harbour"} for i in range(20)]
        _, _, extract = self._videos([listing], {f"v{i}": _info(duration=10) for i in range(20)})
        self.assertEqual(extract.call_count, sp._MAX_CANDIDATES)

    def test_the_next_search_is_made_only_when_asked_for(self):
        searches = []

        def list_candidates(search, cookiefile, po_token, problems=None):
            searches.append(search)
            return [{"id": "a", "title": "Blue Harbour"}]

        with patch.object(sp, "_list_candidates", side_effect=list_candidates), \
                patch.object(sp, "get_video_info", return_value=_info()):
            next(sp.matching_videos(_track()))
        self.assertEqual(len(searches), 1)


_BOT = yt_dlp.utils.DownloadError("ERROR: [youtube] a: Sign in to confirm you\u2019re not a bot. Use --cookies")


class TestFindVideos(unittest.TestCase):
    """The search that keeps the videos that are not sure, for the user to choose from."""

    def _find(self, listings, infos, track=None, **options):
        """``listings``: what each search lists, an exception for one that fails."""
        answers = iter(listings)

        def extract_info(ydl, url, download):
            self.assertFalse(download)
            answer = next(answers, [])
            if isinstance(answer, Exception):
                raise answer
            return {"entries": answer}

        def video_info(url, cookiefile=None, po_token=None):
            self.assertEqual((cookiefile, po_token), (None, None))  # (no account for a search)
            value = infos[url.rsplit("=", 1)[1]]
            if isinstance(value, Exception):
                raise value
            return dict(value, id=url.rsplit("=", 1)[1])

        with patch.object(sp.yt_dlp.YoutubeDL, "extract_info", extract_info), \
                patch.object(sp, "get_video_info", side_effect=video_info) as self.looked_at, \
                contextlib.redirect_stdout(io.StringIO()):
            return sp.find_videos(track or _track(), **options)

    @staticmethod
    def _ids(search):
        return [video.info["id"] for video in search.to_choose_from()]

    def test_it_ends_at_the_first_sure_video(self):
        found = self._find([[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}]],
                           {"a": _info(), "b": _info()})
        self.assertEqual((found.sure.url, found.problem, found.complete),
                         ("https://www.youtube.com/watch?v=a", "", False))
        self.assertEqual(self.looked_at.call_count, 1)

    def test_all_videos_of_a_song_with_a_sure_one(self):
        found = self._find([[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}], [],
                            [{"id": "y", "title": "Test Band - Blue Harbour (Official Video)", "channel": "Test Band",
                              "duration": 221}]],
                           {"a": _info(duration=230), "b": _info()}, all_videos=True)
        self.assertTrue(found.complete)
        self.assertEqual(found.sure.info["id"], "b")
        self.assertEqual(self._ids(found), ["b", "y", "a"])  # (the sure one, then by the length)

    def test_without_a_sure_one_the_closest_comes_first(self):
        listed = [
            {"id": "live", "title": "Test Band - Blue Harbour (Live at Nowhere)", "channel": "Test Band", "duration": 205},
            {"id": "other", "title": "Blue Harbour", "channel": "Other Band", "duration": 215},
            {"id": "long", "title": "Test Band - Blue Harbour", "channel": "Test Band", "duration": 290},
            {"id": "near", "title": "Test Band - Blue Harbour (Official Video)", "channel": "Test Band", "duration": 221},
            {"id": "wrong", "title": "Test Band - Red Harbour", "channel": "Test Band", "duration": 260}]
        found = self._find([[], [], listed], {})  # (none has the length)
        self.assertIsNone(found.sure)
        self.assertEqual((found.problem, found.complete), ("", True))
        self.assertEqual(self._ids(found), ["near", "long", "live", "other"])

    def test_without_the_title_anywhere_all_are_shown(self):
        found = self._find([[], [], [{"id": "wrong", "title": "Test Band - Red Harbour", "duration": 260}]], {})
        self.assertEqual(self._ids(found), ["wrong"])

    def test_a_video_listed_twice_is_shown_once_with_its_length(self):
        found = self._find([[], [{"id": "y", "title": "Blue Harbour (Video)"}],
                            [{"id": "y", "title": "Test Band - Blue Harbour", "channel": "Test Band", "duration": 221}]],
                           {"y": _info(duration=221)})
        self.assertEqual([(video.info["id"], video.info["duration"]) for video in found.to_choose_from()], [("y", 221)])

    def test_at_most_a_few_are_shown(self):
        listed = [{"id": f"v{i}", "title": "Test Band - Blue Harbour", "duration": 300 + i} for i in range(20)]
        self.assertEqual(len(self._find([[], [], listed], {}).to_choose_from()), sp._MAX_SHOWN)

    def test_a_bot_check_is_not_no_sure_video(self):
        listing = [{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}]
        found = self._find([listing, listing, listing], {"a": _BOT, "b": _BOT})
        self.assertTrue(found.refused)
        self.assertIn("not a bot", found.problem)
        self.assertFalse(found.complete)
        self.assertEqual(self.looked_at.call_count, 1)  # (no more requests that are refused)

    def test_after_a_bot_check_the_listed_videos_are_shown_to_the_user(self):
        found = self._find([[{"id": "a", "title": "Blue Harbour"}], [],
                            [{"id": "y", "title": "Test Band - Blue Harbour", "channel": "Test Band", "duration": 201}]],
                           {"a": _BOT, "y": _BOT}, all_videos=True)
        self.assertEqual(self.looked_at.call_count, 1)
        self.assertEqual(self._ids(found), ["y", "a"])
        self.assertIsNone(found.sure)
        self.assertTrue(found.refused and found.complete)

    def test_a_sure_video_before_the_bot_check_counts(self):
        found = self._find([[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}]],
                           {"a": _info(), "b": _BOT}, all_videos=True)
        self.assertEqual((found.sure.info["id"], found.problem, found.refused), ("a", "", False))

    def test_the_sure_video_comes_before_one_with_a_closer_length(self):
        """(one that was not looked at any more)"""
        found = self._find([[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}], [],
                            [{"id": "y", "title": "Test Band - Blue Harbour", "channel": "Test Band", "duration": 200}]],
                           {"a": _info(duration=203), "b": _BOT}, all_videos=True)
        self.assertEqual(self._ids(found)[:2], ["a", "y"])

    def test_searches_that_all_fail_are_a_problem(self):
        offline = yt_dlp.utils.DownloadError("Failed to resolve host\nmore")
        found = self._find([offline] * 3, {})
        self.assertEqual((found.problem, found.refused, found.videos), ("Failed to resolve host", False, []))

    def test_one_failed_search_leaves_it_open(self):
        """(it may have listed the sure one)"""
        found = self._find([yt_dlp.utils.DownloadError("changed page"), [],
                            [{"id": "y", "title": "Test Band - Blue Harbour", "duration": 260}]], {})
        self.assertEqual((found.problem, self._ids(found)), ("changed page", ["y"]))

    def test_a_video_that_is_blocked_is_not_offered(self):
        for message in ("Private video. Sign in if you've been granted access", "Video unavailable",
                        "This video is unavailable", "This video is not available",
                        "This live stream recording is not available", "This video isn't available anymore",
                        "This video is no longer available because the account has been terminated",
                        "This video has been removed by the uploader", "This video requires payment to watch",
                        "The uploader has not made this video available in your country"):
            found = self._find([[{"id": "a", "title": "Blue Harbour"}]],
                               {"a": yt_dlp.utils.DownloadError(f"ERROR: [youtube] a: {message}")})
            self.assertEqual((found.videos, found.problem), ([], ""), message)

    def test_a_video_that_needs_an_account_is_told(self):
        """A conversion with the cookies of an account may find it to be sure."""
        listed = {"id": "a", "title": "Blue Harbour"}
        for message in ("Sign in to confirm your age. This video may be inappropriate for some users.",
                        "Join this channel to get access to members-only content"):
            error = yt_dlp.utils.DownloadError(f"ERROR: [youtube] a: {message}")
            found = self._find([[listed]], {"a": error})
            self.assertEqual((found.needs_account, found.videos[0].needs_account, found.problem), (True, True, ""))
            # Not a live take or another song, and not when there is a sure one
            for title in ("Blue Harbour (Live at the Pier)", "Green Valley"):
                self.assertFalse(self._find([[], [], [{**listed, "title": title, "duration": 200}]],
                                            {"a": error}).needs_account, title)
            found = self._find([[listed, {"id": "b", "title": "Blue Harbour"}]], {"a": error, "b": _info()})
            self.assertEqual((found.sure.info["id"], found.needs_account), ("b", False))
        found = self._find([[listed]], {"a": yt_dlp.utils.DownloadError("Video unavailable")})
        self.assertFalse(found.needs_account)

    def test_a_video_that_needs_an_account_does_not_change_the_list_without_one(self):
        """(it has the title of the track, which the others lack: they would all be left out)"""
        locked = {"id": "locked", "title": "Blue Harbour"}
        error = {"locked": yt_dlp.utils.DownloadError("Sign in to confirm your age")}
        others = [{"id": f"v{n}", "title": f"Harbour tune {n}", "channel": "Somebody", "duration": 230 + n}
                  for n in range(sp._MAX_SHOWN + 2)]
        named = [{**video, "title": "Test Band - Blue Harbour"} for video in others]
        for listed in (others, named):
            without = self._ids(self._find([[], [], listed], {}))
            self.assertEqual(len(without), sp._MAX_SHOWN)
            found = self._find([[locked], [], listed], error)
            self.assertEqual(self._ids(found), without)
            # With an account it may be the sure one, and stands first
            self.assertEqual(found.to_choose_from(has_account=True)[0].info["id"], "locked")
        self.assertEqual([video.info["id"] for video in found.to_choose_from(has_account=True)],
                         ["locked"] + without[:-1])

    def test_a_video_without_an_answer_leaves_it_open(self):
        """Whatever went wrong says nothing about the video: it may be the sure one."""
        for message, refused in (
                ("Video unavailable. This content isn't available, try again later. The current session has been "
                 "rate-limited by YouTube for up to an hour.", True),
                ("Unable to download API page: HTTP Error 429: Too Many Requests (caused by <HTTPError 429>)", True),
                ("Unable to download API page: HTTP Error 503: Service Unavailable (caused by <HTTPError 503>)", False),
                ("Unable to download webpage: The read operation timed out (caused by TransportError())", False),
                ("Video unavailable. YouTube is requiring a captcha challenge before playback", True),
                ("All player responses are invalid. Your IP is likely being blocked by Youtube", True),
                # (an outdated yt-dlp gets these for every video)
                ("Requested format is not available. Use --list-formats for a list of available formats", False),
                ("The following content is not available on this app. Watch on the latest version", False),
                ("This video is DRM protected", False),
                ("Failed to extract any player response", False)):
            found = self._find([[{"id": "a", "title": "Blue Harbour"}]],
                               {"a": yt_dlp.utils.DownloadError(f"ERROR: [youtube] a: {message}")})
            self.assertIn(message, found.problem)
            self.assertEqual((found.refused, self._ids(found)), (refused, ["a"]), message)

    def test_a_sure_video_after_one_without_an_answer(self):
        found = self._find([[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}]],
                           {"a": yt_dlp.utils.DownloadError("timed out"), "b": _info()})
        self.assertEqual((found.sure.info["id"], found.problem), ("b", ""))

    def test_cancelled(self):
        found = self._find([[{"id": "a", "title": "Blue Harbour"}, {"id": "b", "title": "Blue Harbour"}]],
                           {"a": _info(duration=10), "b": _info()}, cancelled=lambda: True)
        self.assertEqual((found.sure, found.complete), (None, False))


class TestListCandidates(unittest.TestCase):
    def _list(self, info=None, error=None):
        with patch.object(sp.yt_dlp, "YoutubeDL") as ydl, contextlib.redirect_stdout(io.StringIO()):
            extract = ydl.return_value.__enter__.return_value.extract_info
            if error:
                extract.side_effect = error
            else:
                extract.return_value = info
            return sp._list_candidates("https://music.youtube.com/search?q=x", None, None)

    def test_channels_and_playlists_are_left_out(self):
        entries = [{"id": "UC1", "url": "https://music.youtube.com/browse/UC1", "ie_key": "YoutubeTab"},
                   {"id": "a", "url": "https://music.youtube.com/watch?v=a", "ie_key": "Youtube"},
                   {"id": "", "url": "x"}, None]
        self.assertEqual([e["id"] for e in self._list({"entries": entries})], ["a"])

    def test_a_failed_search_is_an_empty_list(self):
        self.assertEqual(self._list(error=yt_dlp.utils.DownloadError("HTTP Error 429")), [])

    def test_no_entries(self):
        self.assertEqual(self._list({}), [])
        self.assertEqual(self._list(None), [])


class TestSongOfTrack(unittest.TestCase):
    def _song(self, track=None, isrc=None, named=None, cover=b"IMAGE"):
        with patch.object(sp, "song_info_by_isrc", return_value=isrc) as by_isrc, \
                patch.object(sp, "find_song", return_value=named or SongInfo(
                    title="x", artist="y")) as by_name, \
                patch.object(sp, "_download_cover", return_value=cover), \
                contextlib.redirect_stdout(io.StringIO()):
            return sp.song_of_track(track or _track()), by_isrc, by_name

    def test_year_and_genres_of_the_isrc_and_deezers_own_names(self):
        song, by_isrc, by_name = self._song(isrc=SongInfo(title="t", artist="", year="2009", genres="pop,",
                                                          found=True))
        self.assertEqual((song.artist, song.title, song.year, song.genres), ("Test Band", "Blue Harbour",
                                                                            "2009", "pop,"))
        by_isrc.assert_called_once_with("XX1234500001", 200.0)
        by_name.assert_not_called()
        self.assertEqual((song.cover_image_data, song.cover_url), (b"IMAGE", "https://cdn.invalid/cover.jpg"))

    def test_the_search_by_name_fills_what_the_isrc_lacks(self):
        song, _, by_name = self._song(
            isrc=SongInfo(title="t", artist="", year="2009", genres=None, found=True),
            named=SongInfo(title="Blue Harbour", artist="Test Band", year="2010", genres="rock,", found=True))
        self.assertEqual((song.year, song.genres), ("2009", "rock,"))
        by_name.assert_called_once()

    def test_a_busy_song_database_is_not_waited_for_long(self):
        """The song is named already: the search by name is one with a name to fall back on."""
        from modules.Audio import video_platform
        with patch.object(sp, "song_info_by_isrc", return_value=None), \
                patch.object(video_platform, "search_musicbrainz", return_value=SongInfo(
                    title="Blue Harbour", artist="Test Band", unanswered=True)) as search, \
                patch.object(sp, "find_song", video_platform.find_song), \
                patch.object(sp, "_download_cover", return_value=None), \
                contextlib.redirect_stdout(io.StringIO()):
            sp.song_of_track(_track())
        self.assertTrue(search.call_args.kwargs["fallback"])

    def test_an_unknown_isrc_goes_to_the_search_by_name(self):
        song, _, _ = self._song(isrc=None, named=SongInfo(title="Blue Harbour", artist="Test Band", year="2010",
                                                          genres="rock,", found=True))
        self.assertEqual((song.year, song.genres), ("2010", "rock,"))

    def test_the_album_date_of_deezer_is_the_last_resort(self):
        song, _, _ = self._song()
        self.assertEqual((song.year, song.genres), ("2011", None))

    def test_a_search_without_a_match_adds_nothing(self):
        song, _, _ = self._song(named=SongInfo(title="Blue Harbour", artist="Other", year="1999", found=False))
        self.assertEqual(song.year, "2011")

    def test_without_isrc_no_isrc_lookup(self):
        _, by_isrc, _ = self._song(track=_track(isrc=""))
        by_isrc.assert_not_called()

    def test_without_a_lookup(self):
        with patch.object(sp, "song_info_by_isrc") as by_isrc, patch.object(sp, "find_song") as by_name, \
                patch.object(sp, "_download_cover", return_value=b"IMAGE"):
            song = sp.song_of_track(_track(), look_up=False)
        by_isrc.assert_not_called()
        by_name.assert_not_called()
        self.assertEqual((song.artist, song.title, song.year, song.genres, song.cover_image_data),
                         ("Test Band", "Blue Harbour", "2011", None, b"IMAGE"))

    def test_without_a_cover(self):
        song, _, _ = self._song(cover=None)
        self.assertEqual((song.cover_image_data, song.cover_url), (None, None))
        song, _, _ = self._song(track=_track(cover_url=""))
        self.assertIsNone(song.cover_image_data)


class TestDownloadCover(unittest.TestCase):
    def test_image(self):
        response = MagicMock()
        response.read.return_value = b"IMAGE"
        response.__enter__.return_value = response
        self.assertEqual(sp._download_cover("https://cdn.invalid/c.jpg", opener=MagicMock(return_value=response)),
                         b"IMAGE")

    def test_failure_is_no_cover(self):
        for error in (urllib.error.URLError("offline"), http.client.IncompleteRead(b"IM")):
            with self.subTest(error=error), contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertIsNone(sp._download_cover("https://cdn.invalid/c.jpg", opener=MagicMock(side_effect=error)))
                self.assertIn("could not be loaded", log.getvalue())


class TestDownloadFromStreamingLink(unittest.TestCase):
    _RESULT = ("Test Band - Blue Harbour", "out/x", "out/x/a.mp3", object())

    def _download(self, videos, download, problems=()):
        def matching(_track, _cookiefile, _po_token, told):
            told.extend(problems)
            return iter(videos)

        song = SongInfo(title="Blue Harbour", artist="Test Band", found=True)
        with patch.object(sp, "get_deezer_track", return_value=_track()) as get, \
                patch.object(sp, "song_of_track", return_value=song), \
                patch.object(sp, "matching_videos", side_effect=matching), \
                patch.object(sp, "download_from_video_platform", side_effect=download) as downloaded, \
                contextlib.redirect_stdout(io.StringIO()) as log:
            try:
                return sp.download_from_streaming_link("https://www.deezer.com/track/9", "out", title_note="n"), \
                    downloaded, get, song, log.getvalue()
            except InputError as error:
                self.error = error
                raise

    def test_the_first_video_is_taken_with_the_song_of_deezer(self):
        result, downloaded, get, song, log = self._download([("https://v/1", {"id": 1})], [self._RESULT])
        self.assertIs(result, self._RESULT)
        get.assert_called_once_with(9)
        self.assertEqual(downloaded.call_args.args, ("https://v/1", "out", None))
        self.assertIs(downloaded.call_args.kwargs["song_info"], song)
        self.assertEqual(downloaded.call_args.kwargs["info"], {"id": 1})
        self.assertEqual(downloaded.call_args.kwargs["title_note"], "n")
        self.assertIn("https://v/1", log)

    def test_a_video_that_fails_to_download_gives_way_to_the_next(self):
        result, downloaded, _, _, log = self._download(
            [("https://v/1", {}), ("https://v/2", {})],
            [yt_dlp.utils.DownloadError("Video unavailable in your country"), self._RESULT])
        self.assertIs(result, self._RESULT)
        self.assertEqual([c.args[0] for c in downloaded.call_args_list], ["https://v/1", "https://v/2"])
        self.assertIn("the next one is tried", log)

    def test_no_matching_video_is_an_error_naming_the_search(self):
        with self.assertRaises(InputError) as caught:
            self._download([], [])
        message = str(caught.exception)
        self.assertIn("Test Band - Blue Harbour", message)
        self.assertIn("local file", message)
        self.assertIn("--streaming_url", message)

        self.assertIn(sp.NO_SURE_VIDEO, message)  # (the GUI reads it: the song then waits for a choice)
        self.assertIn("Choose...", message)

    def test_not_searched_is_not_called_no_match(self):
        """(the GUI would let the user choose a video for a song that may have a sure one)"""
        for problems, told in (([str(_BOT)], "not a bot"), (["offline", "x"], "offline"), (["x", str(_BOT)], "not a bot")):
            with self.assertRaisesRegex(InputError, f"cannot be searched now.*{told}.*try again later.*local file"
                                        ) as caught:
                self._download([], [], problems)
            self.assertNotIn(sp.NO_SURE_VIDEO, str(caught.exception))

    def test_any_failure_of_a_download_gives_way_to_the_next(self):
        result, _, _, _, _ = self._download(
            [("https://v/1", {}), ("https://v/2", {})],
            [Exception("Download failed: no downloaded file"), self._RESULT])
        self.assertIs(result, self._RESULT)

    def test_every_video_failing_is_an_error_of_the_download(self):
        """There is a sure video: the GUI must not say that there is none."""
        for error in (yt_dlp.utils.DownloadError("HTTP Error 403: Forbidden"), OSError("No space left"), _BOT):
            with self.assertRaisesRegex(InputError, "cannot be downloaded.*local file") as caught:
                self._download([("https://v/1", {}), ("https://v/2", {})], [error, Exception("second")])
            self.assertNotIn(sp.NO_SURE_VIDEO, str(caught.exception))
            self.assertIn(str(error), str(caught.exception))


class TestTrackOfLink(unittest.TestCase):
    def test_an_album_does_not_name_a_file(self):
        """The advice is another one than for a link as the input."""
        for own_audio, advice in ((True, "give the link of that track"), (False, "add the album in the GUI")):
            with self.assertRaisesRegex(InputError, advice):
                sp.track_of_link("https://www.deezer.com/album/7", own_audio)


class TestOtherLength(unittest.TestCase):
    def test_from_ten_seconds_on(self):
        for audio_s in (190.1, 200.0, 209.9, None, 0.0):
            self.assertIsNone(sp.other_length(_track(), audio_s))
        self.assertIsNone(sp.other_length(_track(duration=0.0), 200.0))
        self.assertIn("10 s longer than the Deezer track (210 s, the track 200 s)", sp.other_length(_track(), 210.0))
        self.assertIn("25 s shorter than the Deezer track (175 s, the track 200 s)", sp.other_length(_track(), 175.2))


class TestDeezerLinkKind(unittest.TestCase):
    def test_what_a_link_names(self):
        for link, expected in (("https://www.deezer.com/track/42", ("track", 42)),
                               ("https://www.deezer.com/en/playlist/7?utm_source=x", ("playlist", 7)),
                               ("https://deezer.com/fr/album/9/", ("album", 9)),
                               ("https://www.deezer.com/pt-br/album/9", ("album", 9))):
            with self.subTest(link=link):
                self.assertEqual(sp.deezer_link_kind(link), expected)

    def test_a_short_link_is_resolved(self):
        with patch.object(sp, "_resolved", return_value="https://www.deezer.com/en/playlist/7"):
            self.assertEqual(sp.deezer_link_kind("https://link.deezer.com/s/abc"), ("playlist", 7))

    def test_other_links_end_with_an_error(self):
        for link in ("https://www.deezer.com/en/artist/27", "https://www.deezer.com/", "https://example.invalid/album/5"):
            with self.subTest(link=link), self.assertRaises(InputError):
                sp.deezer_link_kind(link)

    def test_the_command_line_sends_a_playlist_to_the_gui(self):
        with self.assertRaisesRegex(InputError, "in the GUI"):
            sp.deezer_track_id("https://www.deezer.com/playlist/5")


def _page(ids, next_url=None):
    page = {"data": [{"id": i, "title": f"Song {i}", "artist": {"name": "Test Band"}} for i in ids]}
    if next_url:
        page["next"] = next_url
    return page


class TestGetDeezerCollection(unittest.TestCase):
    def _read(self, answers, kind="playlist"):
        pauses, urls = [], []

        def get_json(url, **kwargs):
            urls.append(url)
            return answers.pop(0)

        with patch.object(sp, "_get_json", side_effect=get_json):
            result = sp.get_deezer_collection(kind, 5, pause=pauses.append)
        return result, urls, pauses

    def test_pages_are_followed_with_a_pause_before_each_request(self):
        next_url = "https://api.deezer.com/playlist/5/tracks?limit=100&index=100"
        (title, tracks), urls, pauses = self._read([{"title": "Road Songs"}, _page([1, 2], next_url), _page([3])])
        self.assertEqual(title, "Road Songs")
        self.assertEqual([t.id for t in tracks], [1, 2, 3])
        self.assertEqual(urls[-1], next_url)
        self.assertEqual(pauses, [sp._PAGE_PAUSE_S] * 2)
        self.assertEqual(tracks[0].link, "https://www.deezer.com/track/1")
        self.assertEqual(tracks[0].display, "Test Band - Song 1")

    def test_album_tracks_come_from_the_album_listing(self):
        _, urls, _ = self._read([{"title": "Album"}, _page([1])], kind="album")
        self.assertTrue(urls[0].endswith("/album/5"))
        self.assertIn("/album/5/tracks", urls[1])

    def test_tracks_without_an_id_or_title_are_left_out(self):
        page = {"data": [{"id": 0, "title": "Gone"}, {"id": 2, "title": ""}, "x", {"id": 3, "title": "Kept"}]}
        (_, tracks), _, _ = self._read([{}, page])
        self.assertEqual([(t.id, t.artist, t.title) for t in tracks], [(3, "", "Kept")])
        self.assertEqual(tracks[0].display, "Kept")

    def test_a_next_page_off_deezers_api_is_refused(self):
        for url in ("https://example.invalid/page2", "http://api.deezer.com/page2"):
            with self.subTest(url=url), self.assertRaisesRegex(InputError, "not to its API"):
                self._read([{"title": "T"}, _page([1], url)])

    def test_an_empty_list_ends_with_an_error(self):
        with self.assertRaisesRegex(InputError, "has no tracks"):
            self._read([{"title": "Empty"}, _page([])], kind="album")

    def test_a_private_playlist_names_the_list_not_a_track(self):
        opener = MagicMock(return_value=_answer({"error": {"type": "DataException", "message": "no data",
                                                          "code": 800}}))
        with self.assertRaisesRegex(InputError, "no such playlist"):
            sp.get_deezer_collection("playlist", 5, opener=opener, pause=lambda _: None)

    def test_a_failing_later_page_keeps_the_tracks_read(self):
        next_url = "https://api.deezer.com/playlist/5/tracks?limit=100&index=100"
        answers = [{"title": "T"}, _page([1, 2], next_url), InputError("Deezer does not answer")]

        def get_json(url, **kwargs):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        problems = []
        with patch.object(sp, "_get_json", side_effect=get_json):
            _, tracks = sp.get_deezer_collection("playlist", 5, pause=lambda _: None, problems=problems)
        self.assertEqual([t.id for t in tracks], [1, 2])
        self.assertEqual(len(problems), 1)
        self.assertIn("first 2 tracks", problems[0])

    def test_a_failing_first_page_is_an_error(self):
        with patch.object(sp, "_get_json", side_effect=[{"title": "T"}, InputError("down")]), \
                self.assertRaisesRegex(InputError, "down"):
            sp.get_deezer_collection("playlist", 5, pause=lambda _: None)

    def test_cancelling_stops_before_the_next_page(self):
        calls = []
        with patch.object(sp, "_get_json", side_effect=lambda url, **k: calls.append(url) or {"title": "T"}), \
                self.assertRaisesRegex(InputError, "has no tracks"):
            sp.get_deezer_collection("playlist", 5, pause=lambda _: None, cancelled=lambda: True)
        self.assertEqual(len(calls), 1)  # the head only

    def test_only_playlists_and_albums(self):
        with self.assertRaises(ValueError):
            sp.get_deezer_collection("artist", 5)
