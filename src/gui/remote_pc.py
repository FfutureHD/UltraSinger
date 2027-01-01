"""The PC that converts songs for this computer (--remote_host), in the GUI:
asks whether it can, and decides song by song where the queue converts."""

from __future__ import annotations

import functools
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from modules.errors import (
    PC_BUSY,
    PC_LOST,
    PC_NOT_SET_UP,
    PC_UNREACHABLE,
    RemotePcError,
    UltraSingerError,
)
from modules.remote_conversion import MAX_GPU_USED_PCT, PcConnection, check_pc

logger = logging.getLogger(__name__)

# The exit codes of a conversion whose PC could not convert (it is not about the song)
PC_EXIT_CODES = (PC_UNREACHABLE, PC_BUSY, PC_NOT_SET_UP, PC_LOST)

# What the errors of the command line say about its options, as the GUI says it
_IN_THE_GUI = (
    ("or give its folder with --remote_folder", "or correct its folder in the settings"),
    (". Try again later, or convert anyway with --remote_ignore_gpu_use", ""),
    ("--remote_host needs user@host", "the PC is written as user@host"),
    ("--remote_host needs the OpenSSH client", "it belongs to the OpenSSH client"),
)


def pc_name(host: str) -> str:
    """The PC of ``user@host`` as the GUI calls it."""
    return host.rpartition("@")[2].strip()


def plain_error(message: str, host: str) -> str:
    """An error of the command line about the PC ``host`` as a sentence for a
    window: without its colours, its head and the options it names."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", message)
    text = re.sub(r"^\s*\[UltraSinger\]\s*(Error:\s*)?", "", text)
    for option, gui in _IN_THE_GUI:
        text = text.replace(option, gui)
    return text if text.startswith(host) else text[:1].upper() + text[1:]


@dataclass(frozen=True)
class PcAnswer:
    """Whether the PC can convert, and why not."""

    name: str  # of the PC
    code: int  # 0 when it can, else one of PC_EXIT_CODES
    short: str  # for the line above Start All
    text: str  # for the window, the settings and the tooltip of the line
    time: str  # when it was asked (14:32)

    @property
    def ready(self) -> bool:
        return self.code == 0

    @property
    def line(self) -> str:
        return f"{self.name}: {self.short} \u00B7 {self.time}"


def _now() -> str:
    return time.strftime("%H:%M")


def _not_ready(host: str, error: UltraSingerError) -> PcAnswer:
    # (an error of another kind, e.g. a host that is none or no ssh here, is for the user to set right)
    code = error.exit_code if error.exit_code in PC_EXIT_CODES else PC_NOT_SET_UP
    short = error.short if isinstance(error, RemotePcError) and error.short else "not set up"
    return PcAnswer(pc_name(host), code, short, plain_error(error.message, host), _now())


def _ready(host: str, used: float | None, note: str) -> PcAnswer:
    if used is None:
        short = text = "ready"
    else:
        card = "graphics card in use" if used > MAX_GPU_USED_PCT else "graphics card free"
        short = f"ready, {card}"
        text = f"ready: same version, {card} ({used:.0f} % in use)"
    if note:
        text = f"{text.replace('same version, ', '')}. {plain_error(note, host)}"
    return PcAnswer(pc_name(host), 0, short, text[:1].upper() + text[1:], _now())


class PcCheck:
    """One question to the PC, without a job. ``ask`` waits for the answer (up to
    a minute); ``stop`` ends it from another thread. ``said`` gets the lines of
    ssh, e.g. the link that confirms the login."""

    LIMIT_S = 60.0

    def __init__(self, host: str, folder: str, needs_gpu: bool, said: Callable[[str], None]):
        self._host, self._folder, self._needs_gpu, self._said = host, folder, needs_gpu, said
        self._stopped, self._timed_out = threading.Event(), threading.Event()
        self._pc: PcConnection | None = None

    def stop(self) -> None:
        self._stopped.set()
        self._end_connection()

    def _time_out(self) -> None:
        self._timed_out.set()
        self._end_connection()

    def _end_connection(self) -> None:
        if self._pc is not None:
            self._pc.stop()

    def ask(self) -> PcAnswer:
        limit = threading.Timer(self.LIMIT_S, self._time_out)
        limit.daemon = True
        limit.start()
        try:
            self._pc = PcConnection(self._host, self._folder, said=lambda line: self._said(line.rstrip("\n")))
            if self._stopped.is_set() or self._timed_out.is_set():
                self._pc.stop()  # the end came before there was a connection
            with self._pc as pc:
                from modules.remote_conversion_host import installed_version
                note = check_pc(pc.hello, self._host, installed_version(), self._needs_gpu)
                return _ready(self._host, pc.hello.get("gpu_used_pct"), note)
        except UltraSingerError as error:
            if self._timed_out.is_set():
                return PcAnswer(pc_name(self._host), PC_UNREACHABLE, "no answer",
                                f"{pc_name(self._host)} did not answer within {self.LIMIT_S:.0f} seconds", _now())
            return _not_ready(self._host, error)
        except Exception as error:  # a thread must not end silently
            logger.exception("Asking the PC failed")
            return PcAnswer(pc_name(self._host), PC_UNREACHABLE, "could not be asked",
                            f"{pc_name(self._host)} could not be asked ({error})", _now())
        finally:
            limit.cancel()


class PcAsker(QObject):
    """Asks the PC in a thread, one question at a time: a new one ends the one before."""

    answered = Signal(object)  # PcAnswer
    said = Signal(str)

    _came = Signal(int, object)  # from the thread: the number of the question, PcAnswer

    def __init__(self, parent=None):
        super().__init__(parent)
        self._number = 0  # of the last question; only its answer counts
        self._check: PcCheck | None = None
        self._threads: list[threading.Thread] = []
        self._came.connect(self._on_came, Qt.ConnectionType.QueuedConnection)

    def ask(self, host: str, folder: str, needs_gpu: bool = True):
        self.stop()
        check = PcCheck(host, folder, needs_gpu, functools.partial(self._emit, self.said))
        self._check = check
        thread = threading.Thread(target=self._run, args=(check, self._number), daemon=True)
        self._threads = [other for other in self._threads if other.is_alive()] + [thread]
        thread.start()

    def _run(self, check: PcCheck, number: int):
        self._emit(self._came, number, check.ask())

    @staticmethod
    def _emit(signal, *values):
        """``signal`` from a thread that may outlive this object."""
        try:
            signal.emit(*values)
        except RuntimeError:
            logger.debug("An answer of the PC came after the window was closed")

    def stop(self):
        """End the question; no answer comes any more."""
        self._number += 1
        if self._check is not None:
            self._check.stop()
            self._check = None

    def shutdown(self):
        """End the question and wait until its connection is closed."""
        self.stop()
        for thread in self._threads:
            thread.join(timeout=10)

    def _on_came(self, number: int, answer: PcAnswer):
        if number == self._number:
            self._check = None
            self.answered.emit(answer)


# Where a song is converted (PcGate.decided); STOP: nowhere, the queue ends
ON_PC, HERE, STOP = "pc", "here", "stop"
# The answers of the window
CONVERT_HERE, TRY_AGAIN, USE_ANYWAY, CANCEL = "convert_here", "try_again", "use_anyway", "cancel"


class PcGate(QObject):
    """Decides for each song of a run of the queue whether the PC converts it.

    ``begin`` asks the PC for a song and ``decided`` says where it is converted.
    A PC that cannot convert is asked about in a window, once in a run
    (``question``, ``answer``); the songs after it go to this computer without
    one, until the PC is ready again. ``lost`` is for a song that the PC did not
    finish: one that was gone in the middle is asked again for 10 minutes first.
    """

    decided = Signal(str)  # ON_PC, HERE or STOP
    question = Signal(object)  # PcAnswer: why the PC cannot convert
    question_over = Signal()  # no answer is needed any more
    line_changed = Signal(str, str)  # the line above Start All and its tooltip
    said = Signal(str)  # for the console
    stage_changed = Signal(str)

    # How long a lost PC is asked again, counted from the first loss of a song,
    # and the pause before each time
    TRY_AGAIN_S = 600.0
    PAUSE_MS = 15_000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._host = self._folder = ""
        self._needs_gpu = True
        self._deciding = False
        self._window_open = False
        self._window_was_shown = False
        self._window_host = ""  # the PC that the last window was about
        self._window_to_set_up = False  # and whether it has to be set up first
        self._show_again = False  # "Try again": its result comes into a window too
        self._until: float | None = None  # a lost PC is asked again up to then
        self._refused = False  # the PC said yes to this song and did not take it
        self._line_after = ""  # the line when a wait for the PC ends without an answer
        self.ignore_gpu_use = False  # "Use the PC anyway", for the rest of the run
        self._asker = PcAsker(self)
        self._asker.answered.connect(self._on_answered)
        self._asker.said.connect(self.said)
        self._pause = QTimer(self)
        self._pause.setSingleShot(True)
        self._pause.timeout.connect(self._ask)

    @property
    def name(self) -> str:
        return pc_name(self._host)

    def set_pc(self, host: str, folder: str):
        """The PC of the settings. Another one is asked at once while the old one is
        asked or waited for. A changed folder alone is asked at once too, but in the
        pause after a loss only when the pause is over. While the window is open,
        both are asked with "Try again"."""
        if (host, folder) == (self._host, self._folder):
            return
        another = host != self._host
        if pc_name(host) != self.name:
            self._line_after = ""
        self._host, self._folder = host, folder
        self._refused = False  # (not as it is now)
        if another:  # it was not lost, and "Use the PC anyway" was not said to it
            self._until, self.ignore_gpu_use = None, False
        if self._window_to_set_up:
            # That window was about what the user has changed now, maybe one field after the
            # other (the new PC was asked with the old folder): it is not the one of the run
            self._window_was_shown = self._window_to_set_up = False
        if self._deciding and not self._window_open and (another or not self._pause.isActive()):
            self._pause.stop()
            self._ask()

    def start_run(self):
        """A new run of the queue: nothing of the last one counts."""
        self.ignore_gpu_use = self._window_was_shown = self._window_to_set_up = self._show_again = False

    def begin(self, needs_gpu: bool):
        """Decide for the next song."""
        self._needs_gpu, self._until, self._refused, self._deciding = needs_gpu, None, False, True
        self._ask()

    def lost(self, exit_code: int):
        """The conversion ended with one of PC_EXIT_CODES before the song was
        finished: decide again."""
        self._deciding = True
        now = time.monotonic()
        if exit_code == PC_LOST:
            short, text = "connection lost", f"The connection to {self.name} was lost again in the middle of the song"
            if self._until is None:
                self._until = now + self.TRY_AGAIN_S
                self.said.emit(f"[Queue] The connection to {self.name} was lost. {self.name} is asked again for "
                               f"{self.TRY_AGAIN_S / 60:.0f} minutes; the song then starts from its beginning.")
        else:
            short, text = "did not take the song", f"{self.name} did not take the song, the console says why"
            if (self._until is None or exit_code == PC_NOT_SET_UP) and not self._refused:
                # Its card may have been taken since it was asked: one more question tells
                self._refused = True
                self.said.emit(f"[Queue] {self.name} did not take the song. It is asked again.")
                self._ask()
                return
        if self._until is not None and now < self._until and exit_code != PC_NOT_SET_UP:
            self._wait(short)
        else:
            answer = PcAnswer(self.name, exit_code, short, text, _now())
            self._show(answer)
            self._cannot_convert(answer)

    def answer(self, choice: str):
        """The answer of the window."""
        if not self._window_open:
            return
        self._close_window()
        if choice == USE_ANYWAY and self._window_host != self._host:
            choice = TRY_AGAIN  # another PC was saved behind the window, which said nothing about that one
        if choice == TRY_AGAIN:
            self._show_again, self._until, self._refused = True, None, False
            self._ask()
        elif choice == CANCEL:
            self._decide(STOP)
        elif choice == USE_ANYWAY:
            self.ignore_gpu_use = True
            self._decide(ON_PC)
        else:
            self._decide(HERE)

    def convert_here(self):
        """This computer was chosen while the PC was waited for."""
        if self._deciding:
            self._decide(HERE)

    def stop(self) -> bool:
        """End the decision without one; whether there was one to end."""
        was_deciding, self._deciding = self._deciding, False
        self._asker.stop()
        self._pause.stop()
        self._close_window()
        if self._line_after:  # nobody tries any more
            line, self._line_after = self._line_after, ""
            self.line_changed.emit(line, "")
        return was_deciding

    def shutdown(self):
        self.stop()
        self._asker.shutdown()

    def _ask(self):
        self.stage_changed.emit(f"Asking {self.name}...")
        self._asker.ask(self._host, self._folder, self._needs_gpu and not self.ignore_gpu_use)

    def _wait(self, short: str):
        assert self._until is not None
        until = time.strftime("%H:%M", time.localtime(time.time() + self._until - time.monotonic()))
        then = "it is converted on this computer" if self._window_was_shown else "a window asks what to do"
        self.stage_changed.emit(f"Waiting for {self.name}...")
        self.line_changed.emit(f"{self.name}: {short}, trying until {until}",
                               f"The song starts again when {self.name} is back. After {until}, {then}")
        self._line_after = f"{self.name}: {short} \u00B7 {_now()}"
        self._pause.start(self.PAUSE_MS)

    def _show(self, answer: PcAnswer):
        self._line_after = ""
        self.line_changed.emit(answer.line, answer.text)

    def _on_answered(self, answer: PcAnswer):
        if not self._deciding:
            return
        # (within the 10 minutes a card in use may be held by the lost song: the
        # PC ends it only when it has heard nothing from here for a minute)
        if (self._until is not None and answer.code in (PC_UNREACHABLE, PC_BUSY, PC_LOST)
                and time.monotonic() < self._until):
            self._wait(answer.short)
            return
        self._show(answer)
        if answer.ready:
            self._decide(ON_PC)
        else:
            self._cannot_convert(answer)

    def _cannot_convert(self, answer: PcAnswer):
        self.said.emit(f"[Queue] {answer.text}")
        if self._window_was_shown and not self._show_again:
            self._decide(HERE)
            return
        self._window_was_shown, self._show_again, self._window_open = True, False, True
        self._window_host, self._window_to_set_up = self._host, answer.code == PC_NOT_SET_UP
        self.stage_changed.emit("Waiting for an answer...")
        self.question.emit(answer)

    def _close_window(self):
        if self._window_open:
            self._window_open = False
            self.question_over.emit()

    def _decide(self, where: str):
        self.stop()
        self._show_again = False
        self.stage_changed.emit("")
        self.decided.emit(where)
