"""Queue manager for batch conversion of multiple items."""

from __future__ import annotations

import copy
import logging
import re
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QThread, Qt, Signal

from .models import QueueItem
from .own_lyrics import write_own_lyrics
from .remote_pc import HERE, ON_PC, PC_EXIT_CODES, PcGate, pc_name
from .ultrasinger_runner import UltraSingerRunner

if TYPE_CHECKING:
    from .media_interceptor import MediaInterceptor

logger = logging.getLogger(__name__)


def _other_version(info: dict) -> bool:
    """Whether the found lyrics, by the lengths their lookup printed, may be
    of another recording than the audio (see ``other_recording``)."""
    try:
        from modules.lrclib_client import other_recording
    except ImportError:  # the queue must go on without the label
        logger.debug("Lyrics lengths not compared", exc_info=True)
        return False
    return other_recording(info.get("lyrics_length_s"), info.get("audio_length_s"))


class QueueManager(QObject):
    """Manages a queue of conversion items and runs them sequentially."""

    item_added = Signal(object)  # QueueItem
    item_removed = Signal(str)  # item_id
    item_status_changed = Signal(str, str)  # item_id, new_status
    queue_started = Signal()
    queue_finished = Signal(int, bool)  # failed_count, was_cancelled

    # Forwarded from the runner for the currently active item
    line_output = Signal(str)
    stage_changed = Signal(str)
    item_result_info = Signal(str, dict)  # item_id, result_info dict

    # The PC cannot convert (PcAnswer): a window asks what to do (see answer_pc);
    # and that no answer is needed any more
    pc_question = Signal(object)
    pc_question_over = Signal()
    pc_line_changed = Signal(str, str)  # what the PC answered last, and its tooltip

    # A song that could not be started (see _run_next): item_id
    _item_not_started = Signal(str)
    # Cancelled while its PC was asked or waited for: item_id
    _item_cancelled = Signal(str)

    # Whether the current song is on the PC
    _on_pc = False
    # Whether it was cancelled (its end may be under way already)
    _cancel_asked = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[QueueItem] = []
        self._runner = UltraSingerRunner(self)
        self._running = False
        self._current_item: QueueItem | None = None
        self._global_config: dict = {}
        self._media_interceptor: MediaInterceptor | None = None
        self._potoken_available = False  # bgutil PO-token provider is running
        self._download_thread: QThread | None = None
        self._download_worker = None  # MediaDownloadWorker | None
        # Item, merged config and target path of the running pre-download
        self._predownload: tuple[QueueItem, dict, str] | None = None
        # The browser audio of the current song, once downloaded: a second try takes it
        self._downloaded_audio: str | None = None
        # The other PC (see remote_pc.PcGate)
        self._gate = PcGate(self)
        self._gate.decided.connect(self._on_place_decided)
        self._gate.question.connect(self.pc_question)
        self._gate.question_over.connect(self.pc_question_over)
        self._gate.line_changed.connect(self.pc_line_changed)
        self._gate.said.connect(self.line_output)
        self._gate.stage_changed.connect(self.stage_changed)

        self._runner.line_output.connect(self.line_output.emit)
        self._runner.line_output.connect(self._parse_output_line)
        self._runner.stage_changed.connect(self.stage_changed.emit)
        # Use QueuedConnection so _on_item_finished runs on the main thread,
        # avoiding races with add_item/remove_item/cancel_all.
        self._runner.finished.connect(
            self._on_item_finished, Qt.ConnectionType.QueuedConnection
        )
        # Queued too: a song that cannot be started ends from the event loop, as
        # one whose conversion ended (many of them in a row are no call in a call)
        self._item_not_started.connect(
            self._on_item_not_started, Qt.ConnectionType.QueuedConnection
        )
        self._item_cancelled.connect(
            self._on_item_cancelled, Qt.ConnectionType.QueuedConnection
        )

    @property
    def runner(self) -> UltraSingerRunner:
        return self._runner

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def items(self) -> list[QueueItem]:
        return list(self._items)

    def set_global_config(self, config: dict):
        """Set the global config used as base for all conversions."""
        self._global_config = dict(config)

    def set_signin_allowed(self, allowed: bool):
        """Whether the conversions may get the browser's cookies (the global
        "Allow signing in" setting). Applies at once, also to the songs a
        running queue has not started yet."""
        self._global_config["allow_platform_signin"] = allowed

    def set_pc(self, host: str, folder: str, chosen: bool):
        """The PC of the settings, and whether the queue converts there. Applies
        to the songs a running queue has not started yet, and at once to one
        that waits for the PC."""
        self._global_config.update(remote_host=host, remote_folder=folder, convert_on_pc=chosen)
        if not self._pc_chosen:
            self._gate.convert_here()
        self._gate.set_pc(host, folder)

    @property
    def _pc_chosen(self) -> bool:
        return self._global_config.get("convert_on_pc") is True and bool(self._global_config.get("remote_host"))

    @property
    def is_converting_on_pc(self) -> bool:
        """Whether a song is on the PC now: its graphics card is in use by this queue."""
        return self._on_pc and self._runner.is_running

    def answer_pc(self, choice: str):
        """The answer to ``pc_question`` (one of remote_pc.CONVERT_HERE, ...)."""
        self._gate.answer(choice)

    def set_media_interceptor(self, interceptor: MediaInterceptor):
        """Set the media interceptor for capturing browser audio URLs."""
        self._media_interceptor = interceptor

    def set_potoken_available(self, available: bool):
        """Mark whether the bgutil PO-token provider is running.

        When it is, plain yt-dlp downloads any URL in full quality (via the
        plugin + provider), so the browser stream-interception path and its
        bot-detection warnings are unnecessary.
        """
        self._potoken_available = available

    def add_item(
        self, source: str, input_type: str, title: str
    ) -> QueueItem:
        """Add an item to the queue. Returns the new item."""
        item = QueueItem(
            input_source=source,
            input_type=input_type,
            title=title,
        )
        self._items.append(item)
        self.item_added.emit(item)
        logger.info("Queue: added '%s' (%s)", title, input_type)
        return item

    def add_items(self, items: list[QueueItem]):
        """Add ready-made items (a restored or imported queue)."""
        for item in items:
            self._items.append(item)
            self.item_added.emit(item)
        if items:
            logger.info("Queue: added %d item(s) from a queue file", len(items))

    def clone_item(self, item_id: str) -> QueueItem | None:
        """Clone a pending or finished item — a new waiting one with the same
        per-song settings (of a finished one nothing of its run)."""
        for item in self._items:
            if item.id == item_id and item.status in ("pending", "done"):
                clone = QueueItem(
                    input_source=item.input_source,
                    input_type=item.input_type,
                    title=item.title,
                    video_id=item.video_id,
                    settings_overrides=copy.deepcopy(item.settings_overrides),
                )
                self._items.append(clone)
                self.item_added.emit(clone)
                logger.info("Queue: cloned '%s'", item.title)
                return clone
        return None

    def remove_item(self, item_id: str):
        """Remove a pending, failed or cancelled item from the queue."""
        for i, item in enumerate(self._items):
            if item.id == item_id and item.status in ("pending", "failed", "cancelled"):
                self._items.pop(i)
                self.item_removed.emit(item_id)
                logger.info("Queue: removed '%s'", item.title)
                return

    def retry_item(self, item_id: str) -> bool:
        """Let a failed or cancelled item wait again, in its place and with its
        per-song settings. Returns whether it waits.

        Start All converts it; a running queue converts it too.
        """
        for item in self._items:
            if item.id == item_id and item.status in ("failed", "cancelled"):
                item.status = "pending"
                # Nothing of the run that ended may show as the next one's
                item.exit_code = None
                item.result_info = {}
                item.resolved_config = {}
                self.item_status_changed.emit(item.id, "pending")
                logger.info("Queue: '%s' waits again", item.title)
                return True
        return False

    def clear_pending(self):
        """Remove all pending items from the queue."""
        pending = [it for it in self._items if it.status == "pending"]
        for item in pending:
            self._items.remove(item)
            self.item_removed.emit(item.id)

    def clear_completed(self):
        """Remove all done/failed/cancelled items."""
        finished = [
            it for it in self._items
            if it.status in ("done", "failed", "cancelled")
        ]
        for item in finished:
            self._items.remove(item)
            self.item_removed.emit(item.id)

    def pending_count(self) -> int:
        return sum(1 for it in self._items if it.status == "pending")

    def start_all(self):
        """Start processing all pending items sequentially."""
        if self._running:
            logger.warning("Queue is already running")
            return
        if self.pending_count() == 0:
            return

        self._running = True
        self._gate.start_run()
        self.queue_started.emit()
        self._run_next()

    def cancel_current(self):
        """Cancel the currently running item (runner, pre-download or the wait
        for the PC).

        A cancelled pre-download ends the item in _on_predownload_finished.
        """
        self._cancel_asked = True
        if self._gate.stop() and self._current_item is not None:
            self._item_cancelled.emit(self._current_item.id)
        if self._download_worker is not None:
            self._download_worker.cancel()
        if self._current_item and self._runner.is_running:
            self._runner.cancel()

    def cancel_all(self):
        """Cancel current and mark remaining pending items as cancelled."""
        self.cancel_current()
        for item in self._items:
            if item.status == "pending":
                item.status = "cancelled"
                self.item_status_changed.emit(item.id, "cancelled")

    def shutdown(self):
        """Cancel all work and wait for its threads (the window is closing).

        A QThread destroyed while it runs aborts the application.
        """
        self.cancel_all()
        thread = self._download_thread
        if thread is not None:
            thread.quit()
            # No timeout: cancel() has killed the ffmpeg process run() waits for
            thread.wait()
        self._gate.shutdown()
        self._runner.shutdown()

    def _emit_finished(self, cancelled: bool = False):
        """Emit queue_finished with summary counts."""
        failed = sum(1 for it in self._items if it.status == "failed")
        self.queue_finished.emit(failed, cancelled)

    def _run_next(self):
        """Pick the next pending item and start conversion."""
        next_item = next(
            (it for it in self._items if it.status == "pending"), None
        )
        if next_item is None:
            self._running = False
            self._current_item = None
            self._emit_finished()
            return

        self._current_item = next_item
        next_item.status = "running"

        # Defensive reset: clear run-scoped parsed metadata so that
        # retry/restart paths don't carry stale flags (reference_recovered,
        # initial_language, etc.) into the new run.
        next_item.result_info = {}
        self._downloaded_audio = None
        self._on_pc = self._cancel_asked = False

        self.item_status_changed.emit(next_item.id, "running")
        merged = self._merged_config(next_item)
        next_item.resolved_config = dict(merged)

        self.line_output.emit(
            f"[Queue] Starting: {next_item.title}"
        )
        self.line_output.emit("")

        # The song's own lyrics have to be there for its conversion, which would
        # make the chart from other lyrics and report success without them:
        # the song fails here, before anything is downloaded or started
        lyrics_text = merged["lyrics_text"]
        if isinstance(lyrics_text, str) and lyrics_text.strip():
            try:
                write_own_lyrics(lyrics_text)
            except OSError as error:
                self.line_output.emit(
                    f"[Queue] ERROR: The lyrics of this song could not be saved "
                    f"for its conversion ({error}) - not converted."
                )
                self._item_not_started.emit(next_item.id)
                return

        if self._pc_chosen:
            # The PC is asked first: nothing is downloaded for one that is off
            self._gate.set_pc(self._global_config["remote_host"], self._global_config.get("remote_folder", ""))
            self._gate.begin(needs_gpu=not merged.get("force_cpu"))
        else:
            self._start_item(on_pc=False)

    def _on_place_decided(self, where: str):
        """Convert the current song on the PC or here, or stop the queue."""
        if self._current_item is None:
            return
        if where in (ON_PC, HERE):
            if where == HERE:
                self.line_output.emit("[Queue] Converting on this computer")
            self._start_item(on_pc=where == ON_PC)
            return
        # "Cancel" in the window: this song and those after it go on waiting
        item = self._current_item
        item.status = "pending"
        self.item_status_changed.emit(item.id, item.status)
        self.line_output.emit("[Queue] Stopped. The songs that are not converted yet go on waiting.")
        self._running = False
        self._current_item = None
        self._emit_finished(cancelled=True)

    def _merged_config(self, next_item: QueueItem) -> dict:
        """The settings of one song: the global ones with its own over them. In auto
        language mode the CLI reads the video platform's language itself (from the
        URL, or from --video_url for an intercepted download) and, unlike a
        --language, does not trust it to reject lyrics."""
        merged = {**self._global_config, **next_item.settings_overrides}
        # Own lyrics are those of one song: a value in the global settings never applies
        merged["lyrics_text"] = next_item.settings_overrides.get("lyrics_text") or ""
        # So are its artist and title as typed (the chart of an UltraStar txt keeps its own),
        # and the note after its title
        for key in ("song_artist", "song_title"):
            merged[key] = "" if next_item.keeps_chart_name else next_item.settings_overrides.get(key) or ""
        merged["title_note"] = next_item.settings_overrides.get("title_note") or ""
        # And the Deezer track that names it (a chart, and a song that is a Deezer link, has its name)
        merged["streaming_url"] = ("" if next_item.keeps_chart_name or next_item.named_by_link
                                   else next_item.settings_overrides.get("streaming_url") or "")
        # The PC is that of the general settings, for the whole queue (_start_item says whether)
        for key in ("remote_host", "remote_folder"):
            merged[key] = self._global_config.get(key) or ""
        merged["convert_on_pc"] = merged["remote_ignore_gpu_use"] = False
        return merged

    def _start_item(self, on_pc: bool):
        """Start the conversion of the current song, on the PC or here (also
        again, when the PC was gone in the middle of it)."""
        next_item = self._current_item
        assert next_item is not None
        next_item.result_info = {}  # nothing of a first try counts
        self._on_pc = on_pc
        merged = self._merged_config(next_item)
        merged["convert_on_pc"] = on_pc
        merged["remote_ignore_gpu_use"] = on_pc and self._gate.ignore_gpu_use
        next_item.resolved_config = dict(merged)

        # Ensure per-provider API keys are available for build_args
        provider_id = merged.get("llm_provider_id", "")
        if provider_id and f"llm_api_key_{provider_id}" not in merged:
            try:
                from .secrets import get_secret
                key = get_secret(f"llm_api_key_{provider_id}", merged)
                if key:
                    merged[f"llm_api_key_{provider_id}"] = key
            except ImportError:
                pass

        # On the PC: sound that the browser has caught is downloaded here and sent, every
        # other link is downloaded by the PC, which the provider of this computer cannot help
        if on_pc and next_item.input_type == "url" and not next_item.named_by_link:
            if self._downloaded_audio and Path(self._downloaded_audio).exists():
                self._run_downloaded_audio(next_item, merged, self._downloaded_audio)
                return
            stream = self._media_interceptor.get_stream(next_item.video_id) if (
                self._media_interceptor is not None and next_item.video_id) else None
            if stream:
                self.line_output.emit(
                    "[Queue] The browser has caught the sound of this video - "
                    f"downloading it here for {pc_name(merged['remote_host'])}"
                )
                self._start_intercepted_download(next_item, merged, stream)
                return

        # Preferred path: the bgutil PO-token provider. When it runs, plain
        # yt-dlp (with the plugin; no cookies needed) downloads any URL in
        # full quality — no interception needed.
        if next_item.input_type == "url" and self._potoken_available and not on_pc:
            self.line_output.emit(
                "[Queue] Using yt-dlp with the PO-token provider - "
                "full-quality download"
            )

        # Next: a session PO token captured from the browser (legacy path;
        # empty under SABR delivery).
        po_token = ""
        if (
            next_item.input_type == "url"
            and self._media_interceptor is not None
            and not self._potoken_available
        ):
            po_token = getattr(self._media_interceptor, "get_po_token", lambda: "")()
            if po_token:
                merged["yt_po_token"] = po_token
                self.line_output.emit(
                    "[Queue] Browser PO token captured - using yt-dlp with "
                    "full-quality formats"
                )

        if next_item.input_type == "url" and on_pc:
            self.line_output.emit(f"[Queue] The link is downloaded by {pc_name(merged['remote_host'])}")

        # Interceptor stream path for URL items (fallback when no provider
        # and no PO token)
        # A link of a streaming service names no video of the browser: it is
        # resolved by the CLI (N6a), so there is nothing to intercept
        if (
            next_item.input_type == "url"
            and not next_item.named_by_link
            and self._media_interceptor is not None
            and not self._potoken_available
            and not po_token
            and not on_pc
        ):
            if not next_item.video_id:
                self.line_output.emit(
                    "[Queue] No video ID on this item - browser interception "
                    "unavailable, falling back to yt-dlp"
                )
            elif self._downloaded_audio and Path(self._downloaded_audio).exists():
                # Downloaded for the PC, which then could not convert it
                self._run_downloaded_audio(next_item, merged, self._downloaded_audio)
                return
            else:
                stream, status = self._media_interceptor.get_stream_with_status(
                    next_item.video_id
                )
                if stream:
                    self.line_output.emit(
                        f"[Queue] Browser audio stream available "
                        f"(expires in {stream.seconds_until_expiry:.0f}s)"
                    )
                    self._start_intercepted_download(next_item, merged, stream)
                    return
                if self._potoken_available:
                    # yt-dlp with a PO token is the intended full-quality
                    # path — no browser capture needed, nothing to warn about.
                    reason = ("expired" if status == "expired"
                              else "not captured")
                    self.line_output.emit(
                        f"[Queue] Browser stream {reason} - downloading via "
                        f"yt-dlp with PO token (full quality)."
                    )
                elif status == "expired":
                    self.line_output.emit(
                        "[Queue] WARNING: Intercepted browser stream has EXPIRED - "
                        "falling back to plain yt-dlp (bot-detection risk). "
                        "Re-play the video in the browser tab shortly before "
                        "starting the queue to refresh it."
                    )
                else:
                    self.line_output.emit(
                        "[Queue] WARNING: No intercepted browser stream for this video - "
                        "falling back to plain yt-dlp (bot-detection risk). "
                        "Play the video for a few seconds in the browser tab "
                        "before queueing so the audio stream can be captured."
                    )

        # Fallback: standard yt-dlp path
        args = self._runner.build_args(merged, next_item.input_source)
        self._log_cookie_file(args, next_item)

        self._runner.start(
            args, proxy_config=merged, extra_env=self._runner.build_env(merged)
        )

    def _start_intercepted_download(
        self, item: QueueItem, merged: dict, stream,
    ):
        """Pre-download audio via ffmpeg, then run UltraSinger with local file.

        This bypasses yt-dlp entirely — the URL was captured from the
        real Chromium browser, so the video platform sees it as normal playback.
        """
        from .media_downloader import start_media_download

        # Choose file extension from stream mime type.  Muxed progressive
        # streams (video/mp4) are kept as full videos: UltraSinger demuxes
        # the audio itself and the output song gets its background video.
        is_muxed = getattr(stream, "is_muxed", False)
        _MIME_EXT = {
            "audio/webm": ".webm",
            "audio/mp4": ".m4a",
            "video/mp4": ".mp4",
        }
        ext = _MIME_EXT.get(stream.mime_type, ".mp4" if is_muxed else ".webm")

        if is_muxed:
            self.line_output.emit(
                "[Queue] No separate audio stream available (SABR delivery) - "
                "downloading the progressive stream (360p video + AAC audio)"
            )

        # Always download into the configured output folder so UltraSinger
        # derives the correct output directory from the local file path.
        output_dir = merged.get("output_folder", "") or tempfile.gettempdir()
        audio_path = str(
            Path(output_dir) / f"_intercepted_{item.video_id}{ext}"
        )

        thread, worker = start_media_download(
            stream.url, audio_path, keep_video=is_muxed, parent=self
        )
        self._download_thread = thread
        self._download_worker = worker
        self._predownload = (item, merged, audio_path)

        worker.progress.connect(self.line_output.emit)
        # Queued: the worker emits from the download thread, the queue must
        # continue on the GUI thread
        worker.finished.connect(
            self._on_predownload_finished, Qt.ConnectionType.QueuedConnection
        )

        thread.start()

    def _on_predownload_finished(self, success: bool, _path: str, error_msg: str):
        """Handle completion of the intercepted audio pre-download."""
        if self._predownload is None:
            return
        item, merged, audio_path = self._predownload
        worker = self._download_worker
        thread = self._download_thread
        self._predownload = None
        self._download_thread = None
        self._download_worker = None
        if thread is not None:
            thread.quit()
            thread.wait()  # the worker has returned
            thread.deleteLater()

        # The user cancelled while downloading: end the item and the queue
        if worker is not None and worker.is_cancelled:
            try:
                Path(audio_path).unlink(missing_ok=True)
            except OSError:
                pass
            self._on_item_finished(-2)
            return

        # The conversion has not started yet: the sign-in setting as it is now
        # applies (switching it off during the pre-download must reach this song)
        merged["allow_platform_signin"] = self._global_config.get("allow_platform_signin") is True

        if success and Path(audio_path).exists():
            self.line_output.emit(
                "[Queue] Using browser-intercepted audio (yt-dlp bypassed)"
            )
            self._downloaded_audio = audio_path
            if self._goes_elsewhere_now(merged):
                return
            self._run_downloaded_audio(item, merged, audio_path)
        else:
            # Fallback to yt-dlp
            self.line_output.emit(
                f"[Queue] Browser download failed: {error_msg}"
            )
            # Clean up failed download
            try:
                Path(audio_path).unlink(missing_ok=True)
            except OSError:
                pass

            if self._goes_elsewhere_now(merged):
                return
            self.line_output.emit(
                "[Queue] Falling back to yt-dlp..."
            )
            args = self._runner.build_args(merged, item.input_source)
            self._log_cookie_file(args, item)
            self._runner.start(
                args, proxy_config=merged, extra_env=self._runner.build_env(merged)
            )

    def _goes_elsewhere_now(self, merged: dict) -> bool:
        """Whether the song, whose sound was downloaded for the PC of ``merged``, does
        not go there any more, as this computer, another PC or another folder there was
        chosen meanwhile. It is then started here, or when the PC of now is ready."""
        if not self._on_pc:
            return False
        if not self._pc_chosen:
            self._on_place_decided(HERE)
            return True
        if all(merged[key] == (self._global_config.get(key) or "") for key in ("remote_host", "remote_folder")):
            return False
        self._gate.begin(needs_gpu=not merged.get("force_cpu"))
        return True

    def _run_downloaded_audio(self, item: QueueItem, merged: dict, audio_path: str):
        """Run UltraSinger with the audio of the browser as input, but pass the
        original video URL so metadata (title, artist) can still be fetched via
        yt-dlp extract_info(download=False)."""
        merged["video_url"] = item.input_source
        # Keep the stored snapshot in sync with the config actually passed
        # to build_args (video_url is injected only on the intercepted path).
        item.resolved_config = dict(merged)
        args = self._runner.build_args(merged, audio_path)
        self._runner.start(
            args, proxy_config=merged, extra_env=self._runner.build_env(merged)
        )

    def _log_cookie_file(self, args: list[str], item: QueueItem):
        """Name the cookie file in the console when the download of a video gets
        one (only while signing in is allowed)."""
        if item.input_type == "url" and "--cookiefile" in args[:-1]:
            self.line_output.emit(
                f"[Queue] Cookie file: {args[args.index('--cookiefile') + 1]}"
            )

    def _parse_output_line(self, line: str):
        """Extract pipeline metadata from UltraSinger stdout lines."""
        item = self._current_item
        if item is None:
            return

        info = item.result_info

        # Strip ANSI escape codes for regex matching
        clean = re.sub(r"\x1b\[[0-9;]*m", "", line)

        # The steps that failed (the last lines of a run): the count, then one line each. First,
        # as the error text of a line may look like one of the lines below
        m = re.search(r"(\d+) steps? failed, the chart was made without (?:them|it)", clean)
        if m:
            info["failures"] = int(m.group(1))
            info["failure_lines"] = []
            return
        m = re.match(r"\[UltraSinger\]   (\S.* -> .+)$", clean)
        if m and len(info.get("failure_lines", [])) < info.get("failures", 0):
            info["failure_lines"].append(m.group(1))
            return

        # The audio is not as long as the Deezer track that names the song (told at once and at the end)
        m = re.match(r"\[UltraSinger\] Warning: (the audio is \d+ s \w+ than the Deezer track .+)$", clean)
        if m:
            info["other_length"] = m.group(1)
            return

        # Real game score (ptAKF via ultrastar-score)
        m = re.search(r"Game score \(ptAKF\):\s*(.+)", clean)
        if m:
            info["uscore"] = m.group(1).strip()
            return

        # Language detection (fast Whisper tiny, full transcription, video platform metadata, or --language)
        lang_pat = r"([A-Za-z0-9_-]+)"
        m = (re.search(rf"Language detected:\s*{lang_pat}", clean)
             or re.search(rf"Detected language:\s*{lang_pat}", clean)
             or re.search(rf"Using video platform language metadata:\s*{lang_pat}", clean)
             or re.search(rf"Language set:\s*{lang_pat}", clean))
        if m:
            new_lang = m.group(1)
            if "language" in info and info["language"] != new_lang:
                info["language_changed"] = True
                info.setdefault("initial_language", info["language"])
            info["language"] = new_lang
            return

        # Low-confidence fallback to English (non-core language detected)
        m = re.search(rf"falling back to\s+{lang_pat}", clean)
        if m and "confidence" in clean.lower():
            new_lang = m.group(1)
            if "language" in info and info["language"] != new_lang:
                info["language_changed"] = True
                info.setdefault("initial_language", info["language"])
            info["language"] = new_lang
            return

        # Lyrics found (on a lyrics database, on a lyrics source of the user, or
        # in the user's own lyrics file) — parse what types are available
        m = re.search(r"Found lyrics (?:on|in) [^:]+:.*\[(.*?)\]"
                      r"(?:, (\d+(?:\.\d+)?) s long \(the audio: (\d+(?:\.\d+)?) s\))?", clean)
        if m:
            details = m.group(1).lower()
            # The lengths of the found version and of the audio, when both
            # are known (a later lookup's lyrics replace an earlier one's)
            if m.group(2):
                info["lyrics_length_s"] = float(m.group(2))
                info["audio_length_s"] = float(m.group(3))
            else:
                info.pop("lyrics_length_s", None)
                info.pop("audio_length_s", None)
            if "synced" in details:
                info["lrclib_result"] = "synced"
            elif "plain" in details:
                info["lrclib_result"] = "plain"
            elif "instrumental" in details:
                info["lrclib_result"] = "instrumental"
            else:
                info["lrclib_result"] = "found"
            return

        # No lyrics on LRCLIB
        if "No lyrics found on LRCLIB" in clean:
            info["lrclib_result"] = "none"
            return

        # Synced lyrics found — skipping the transcription (reference pipeline;
        # older versions said "skipping Whisper transcription")
        if "Synced lyrics found" in clean and "skipping" in clean:
            info["whisper_skipped"] = True
            return

        # Reference-first pipeline produced results
        if "Reference-first pipeline:" in clean:
            info["pipeline"] = "reference"
            # (also after a failed first try: synced lyrics that replaced the found ones)
            info.pop("whisper_fallback", None)
            return

        # Reference pipeline recovered after language correction
        if "Reference pipeline recovered" in clean:
            info["pipeline"] = "reference"
            info["reference_recovered"] = True
            info.pop("whisper_fallback", None)
            return

        # Reference pipeline fell back to the transcription (the aligner's own
        # messages, for an alignment that found no words, are in lower case)
        if "falling back to standard pipeline" in clean.lower():
            info["whisper_fallback"] = True
            info["pipeline"] = "whisper"
            return

        # Plain lyrics, or the text of remote speech-to-text, were aligned and
        # made the notes (also after synced lyrics failed to align); the text of
        # the hosted model is placed by the words of the local transcription
        if "Plain lyrics pipeline:" in clean:
            info["pipeline"] = "plain"
            info.pop("whisper_fallback", None)
            return
        if "Remote STT transcription aligned locally" in clean or "Remote STT text aligned locally" in clean:
            info["pipeline"] = "remote"
            info.pop("whisper_fallback", None)
            return

        # Output folder — derive from "Creating UltraStar file <path>".
        m = re.search(r"Creating UltraStar file\s+(.+)", clean)
        if m:
            try:
                raw_path = m.group(1).strip()
                path_obj = (
                    PureWindowsPath(raw_path)
                    if "\\" in raw_path or re.match(r"^[A-Za-z]:", raw_path)
                    else PurePosixPath(raw_path)
                )
                info["output_folder"] = str(path_obj.parent)
            except (ValueError, OSError):
                pass
            return

        # Output folder fallback — from create_folder() calls.
        m = re.search(r"Creating output folder\.\s*->\s*(.+)", clean)
        if m:
            folder = m.group(1).strip()
            if not folder.endswith(("cache", "cache/", "cache\\")):
                info["output_folder"] = folder
            return

    def _on_item_not_started(self, item_id: str):
        """End the song that could not be started as a failed one, then run next."""
        item = self._current_item
        if item is not None and item.id == item_id and item.status == "running":
            self._on_item_finished(1)

    def _on_item_cancelled(self, item_id: str):
        """End the song that was cancelled while its PC was asked or waited for."""
        item = self._current_item
        if item is not None and item.id == item_id and item.status == "running":
            self._on_item_finished(-2)

    def _on_item_finished(self, exit_code: int):
        """Handle completion of a single item, then run next."""
        item = self._current_item
        if item is None:
            return
        if self._on_pc and exit_code in PC_EXIT_CODES:
            # Not about the song: it starts again when the PC is back, or here
            if self._cancel_asked:
                exit_code = -2
            elif self._pc_chosen:
                if item.resolved_config.get("remote_host") == self._global_config["remote_host"]:
                    self._gate.lost(exit_code)
                else:  # another PC since then
                    self._gate.begin(needs_gpu=not item.resolved_config.get("force_cpu"))
                return
            else:
                self._on_place_decided(HERE)
                return

        item.exit_code = exit_code
        if exit_code == 0:
            item.status = "done"
        elif exit_code == -2:
            item.status = "cancelled"
        else:
            item.status = "failed"

        # Derive final lyrics_source from collected info
        info = item.result_info
        if exit_code == 0:
            if info.get("pipeline") == "reference":
                info["lyrics_source"] = "synced"
            elif info.get("pipeline") == "plain":
                info["lyrics_source"] = "plain"
            elif info.get("pipeline") == "remote":
                # A speech-to-text text, like the transcription's (after found
                # synced lyrics failed to align: as for the local fallback)
                info["lyrics_source"] = ("synced (fallback)" if info.get("lrclib_result") == "synced"
                                         else "transcribed")
            elif info.get("lrclib_result") == "synced" and info.get("whisper_fallback"):
                info["lyrics_source"] = "synced (fallback)"
                if info.get("language_changed"):
                    info["language_caused_fallback"] = True
            elif info.get("lrclib_result") in ("plain", "found"):
                info["lyrics_source"] = "plain"
            elif info.get("lrclib_result") == "none":
                info["lyrics_source"] = "transcribed"
                info.setdefault("pipeline", "whisper")
            else:
                # The transcription made the notes (also when no line above told more)
                info["lyrics_source"] = "transcribed"
                info.setdefault("pipeline", "whisper")
            # Found lyrics that made the notes but are of a version much longer
            # or shorter than the audio (a live one with an extra part): they
            # miss passages, and their times may not have fitted
            if info["lyrics_source"] in ("synced", "plain") and _other_version(info):
                info["lyrics_source"] = "other version"

        if exit_code == 0 and self._on_pc:
            info["converted_on"] = pc_name(item.resolved_config.get("remote_host", ""))
        if exit_code == 0 and info:
            self.item_result_info.emit(item.id, dict(info))

        self.item_status_changed.emit(item.id, item.status)
        self.line_output.emit("")

        status_text = {
            "done": "completed",
            "cancelled": "cancelled",
            "failed": f"failed (exit code {exit_code})",
        }.get(item.status, item.status)
        self.line_output.emit(
            f"[Queue] {item.title}: {status_text}"
        )
        self.line_output.emit("")

        # If cancelled, don't continue the queue. Only cancel_all() cancels,
        # and it cancelled the waiting items already: a song retried since
        # then waits for the next Start All.
        if item.status == "cancelled":
            self._running = False
            self._current_item = None
            self._emit_finished(cancelled=True)
            return

        # Run next pending item
        self._run_next()
