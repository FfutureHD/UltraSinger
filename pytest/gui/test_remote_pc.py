"""The conversion on another PC in the GUI (src/gui/remote_pc.py): asking the PC
without a job, where each song of the queue is converted, the window for a PC that
cannot convert, its card in the settings and the two buttons above Start All."""

import functools
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

import modules.remote_conversion as remote
from modules.errors import PC_BUSY, PC_LOST, PC_NOT_SET_UP, PC_UNREACHABLE
from src.gui import queue_file, remote_pc
from src.gui.config import _DEFAULTS
from src.gui.preferences_tab import PreferencesTab
from src.gui.queue_manager import QueueManager
from src.gui.remote_pc import CANCEL, CONVERT_HERE, TRY_AGAIN, USE_ANYWAY, PcAnswer, PcAsker, PcCheck, PcGate
from src.gui.settings_tab import ConversionSettingsForm
from src.gui.ultrasinger_runner import UltraSingerRunner
from src.gui.widgets.pc_dialog import PcDialog
from src.gui.widgets.sidebar import Sidebar
from src.UltraSinger import init_settings

_app = QApplication.instance() or QApplication([])

# (pytest/fixtures is no package)
_spec = importlib.util.spec_from_file_location(
    "pretend_pc", Path(__file__).resolve().parents[1] / "fixtures" / "pretend_pc.py")
_pretend_pc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_pretend_pc)
FAKE_ULTRASINGER, SRC, pc = _pretend_pc.FAKE_ULTRASINGER, _pretend_pc.SRC, _pretend_pc.pc

linux_only = pytest.mark.skipif(sys.platform != "linux", reason="the PC's side runs on Linux")

HOST, FOLDER = "me@my-pc", "~/Ultra Singer"
READY = PcAnswer("my-pc", 0, "ready, graphics card free", "Ready", "14:32")
OFF = PcAnswer("my-pc", PC_UNREACHABLE, "cannot be reached", "me@my-pc cannot be reached", "14:32")
BUSY = PcAnswer("my-pc", PC_BUSY, "graphics card in use (94 %)", "The GPU of me@my-pc is in use", "14:32")
OTHER_VERSION = PcAnswer("my-pc", PC_NOT_SET_UP, "it has version 1, not 2", "me@my-pc has UltraSinger 1", "14:32")


def _until(condition, timeout=30.0):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "waited too long"
        _app.processEvents()
        time.sleep(0.01)


def _ssh(tmp_path, script: str) -> None:
    (tmp_path / "programs" / "ssh").write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")


def _asked(host=HOST, folder=FOLDER, needs_gpu=True) -> PcAnswer:
    asker, answers = PcAsker(), []
    asker.answered.connect(answers.append)
    asker.ask(host, folder, needs_gpu)
    _until(lambda: answers)
    asker.shutdown()
    return answers[0]


@linux_only
class TestAsking:
    def test_a_pc_that_can_convert(self, pc, tmp_path):
        answer = _asked()
        assert answer.ready and answer.short == "ready, graphics card free"
        assert answer.text == "Ready: same version, graphics card free (6 % in use)"
        assert answer.line == f"my-pc: ready, graphics card free \u00B7 {answer.time}"
        assert not (tmp_path / "cache" / "ultrasinger").exists()  # no job

    def test_a_graphics_card_in_use(self, pc, tmp_path):
        (tmp_path / "programs" / "nvidia-smi").write_text("#!/bin/sh\necho 15000, 16000\n", encoding="utf-8")
        answer = _asked()
        assert (answer.code, answer.short) == (PC_BUSY, "graphics card in use (94 %)")
        assert answer.text == "The GPU of me@my-pc is in use (94% of its memory)"
        assert _asked(needs_gpu=False).short == "ready, graphics card in use"

    def test_a_pc_without_a_word_about_its_card(self, pc, tmp_path):
        (tmp_path / "programs" / "nvidia-smi").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        assert _asked().text == "Ready"

    def test_another_state_of_the_same_version_is_told(self, pc, monkeypatch):
        monkeypatch.setattr(remote_pc, "check_pc", lambda *_: "the UltraSinger on \x1b[94mme@my-pc\x1b[0m is another state")
        answer = _asked()
        assert answer.ready and answer.text == ("Ready: graphics card free (6 % in use). "
                                                "The UltraSinger on me@my-pc is another state")

    def test_no_ultrasinger_there(self, pc):
        answer = _asked(folder="~/elsewhere")
        assert (answer.code, answer.short) == (PC_NOT_SET_UP, "no UltraSinger in its folder")
        assert "correct its folder in the settings" in answer.text

    @pytest.mark.parametrize("said, code", [("Connection timed out", PC_UNREACHABLE),
                                            ("Permission denied (publickey).", PC_NOT_SET_UP),
                                            ("Host key verification failed.", PC_NOT_SET_UP)])
    def test_what_ssh_says(self, pc, tmp_path, said, code):
        _ssh(tmp_path, f"echo '{said}' >&2; exit 255")
        asker, answers, lines = PcAsker(), [], []
        asker.answered.connect(answers.append)
        asker.said.connect(lines.append)
        asker.ask(HOST, FOLDER)
        _until(lambda: answers and lines)
        asker.shutdown()
        assert answers[0].code == code and lines == [f"[ssh] {said}"]
        # A sentence for a window: no colours, no head, no option of the command line
        assert not any(part in answers[0].text for part in ("\x1b", "[UltraSinger]", "Error", "--remote"))

    def test_a_host_that_is_none_and_no_ssh(self, monkeypatch):
        answer = _asked(host="me@my pc")
        assert answer.code == PC_NOT_SET_UP and answer.text.startswith("The PC is written as user@host")
        monkeypatch.setattr(remote.shutil, "which", lambda name: None)
        answer = _asked()
        assert answer.code == PC_NOT_SET_UP and "OpenSSH client" in answer.text and "--remote" not in answer.text

    def test_no_answer_at_all(self, pc, tmp_path, monkeypatch):
        """E.g. a login that waits for a confirmation in a browser."""
        _ssh(tmp_path, "exec sleep 300")
        monkeypatch.setattr(PcCheck, "LIMIT_S", 0.3)
        answer = _asked()
        assert (answer.code, answer.short) == (PC_UNREACHABLE, "no answer")

    def test_a_question_that_is_stopped_ends_at_once(self, pc, tmp_path):
        _ssh(tmp_path, f"echo $$ > {tmp_path}/pid; exec sleep 300")
        asker, answers = PcAsker(), []
        asker.answered.connect(answers.append)
        asker.ask(HOST, FOLDER)
        _until((tmp_path / "pid").exists)
        started = time.monotonic()
        asker.shutdown()
        assert time.monotonic() - started < 5
        _app.processEvents()
        assert not answers and not Path(f"/proc/{(tmp_path / 'pid').read_text().strip()}").exists()

    def test_a_new_question_ends_the_one_before(self, pc, tmp_path):
        ssh = (tmp_path / "programs" / "ssh").read_text(encoding="utf-8")
        _ssh(tmp_path, f"touch {tmp_path}/first; exec sleep 300")
        asker, answers = PcAsker(), []
        asker.answered.connect(answers.append)
        asker.ask(HOST, FOLDER)
        _until((tmp_path / "first").exists)
        (tmp_path / "programs" / "ssh").write_text(ssh, encoding="utf-8")
        asker.ask(HOST, FOLDER)
        _until(lambda: answers)
        asker.shutdown()
        assert [answer.ready for answer in answers] == [True]


class _Queue:
    """A queue whose conversions and questions to the PC do not run: the test
    ends the one and answers the other."""

    def __init__(self, tmp_path, monkeypatch, songs=3, **config):
        self.now = 1000.0
        monkeypatch.setattr(remote_pc.time, "monotonic", lambda: self.now)
        self.manager = QueueManager()
        self.manager._runner.start = MagicMock()
        self.gate = self.manager._gate
        self.gate._asker.ask = MagicMock()
        self.lines, self.questions, self.over, self.finished, self.states = [], [], [], [], []
        self.manager.line_output.connect(self.lines.append)
        self.manager.pc_question.connect(self.questions.append)
        self.manager.pc_question_over.connect(lambda: self.over.append(True))
        self.manager.queue_finished.connect(lambda failed, cancelled: self.finished.append((failed, cancelled)))
        self.details: list[str] = []
        self.manager.pc_line_changed.connect(lambda line, _details: self.states.append(line))
        self.manager.pc_line_changed.connect(lambda _line, details: self.details.append(details))
        self.manager.set_global_config({**_DEFAULTS, "cookie_file": "", "remote_host": HOST, "remote_folder": FOLDER,
                                        "convert_on_pc": True, "output_folder": str(tmp_path), **config})
        self.items = []
        for number in range(songs):
            song = tmp_path / f"song {number}.mp3"
            song.write_bytes(b"x")
            self.items.append(self.manager.add_item(str(song), "file", song.stem))

    @property
    def statuses(self):
        return [item.status for item in self.items]

    @property
    def asked(self) -> int:
        return self.gate._asker.ask.call_count

    def answers(self, answer: PcAnswer):
        self.gate._on_answered(answer)

    def started(self) -> list[str]:
        """The arguments of the conversion that was started since the last look."""
        self.manager._runner.start.assert_called_once()
        args = self.manager._runner.start.call_args.args[0]
        self.manager._runner.start.reset_mock()
        return args

    def nothing_started(self) -> bool:
        return not self.manager._runner.start.called

    def ends(self, exit_code: int):
        self.manager._on_item_finished(exit_code)

    def pause_is_over(self, seconds: float = 15.0):
        assert self.gate._pause.isActive()
        self.gate._pause.stop()
        self.now += seconds
        self.gate._ask()


@pytest.fixture
def queue(tmp_path, monkeypatch):
    return functools.partial(_Queue, tmp_path, monkeypatch)


def _on_pc(args: list[str]) -> bool:
    there = "--remote_host" in args
    if there:
        assert args[args.index("--remote_host") + 1] == HOST and args[args.index("--remote_folder") + 1] == FOLDER
    else:
        assert not any(arg.startswith("--remote_") and arg != "--remote_stt" for arg in args)
    return there


class TestWhereASongIsConverted:
    def test_a_ready_pc_gets_every_song_after_a_question(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.gate._asker.ask.assert_called_once_with(HOST, FOLDER, True)
        assert q.nothing_started() and q.statuses == ["running", "pending"]
        q.answers(READY)
        args = q.started()
        assert _on_pc(args) and "--remote_ignore_gpu_use" not in args
        assert q.states == [READY.line]
        with patch.object(type(q.manager.runner), "is_running", True):
            assert q.manager.is_converting_on_pc
        assert not q.manager.is_converting_on_pc
        infos = []
        q.manager.item_result_info.connect(lambda _id, info: infos.append(info))
        q.ends(0)
        assert infos[0]["converted_on"] == "my-pc"
        assert q.asked == 2 and q.nothing_started()
        q.answers(READY)
        assert _on_pc(q.started())
        q.ends(0)
        assert q.statuses == ["done", "done"] and q.finished == [(0, False)] and not q.questions

    def test_the_arguments_are_the_command_lines(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        settings = init_settings(q.started())
        assert (settings.remote_host, settings.remote_folder, settings.remote_ignore_gpu_use) == (HOST, FOLDER, False)

    @pytest.mark.parametrize("config", [{"convert_on_pc": False}, {"remote_host": ""}])
    def test_nobody_is_asked_for_this_computer(self, queue, config):
        q = queue(songs=1, **config)
        q.manager.start_all()
        assert not _on_pc(q.started()) and q.asked == 0
        q.ends(PC_LOST)  # (an exit code like any other here)
        assert q.statuses == ["failed"]

    def test_the_settings_of_a_song_do_not_move_it(self, queue):
        q = queue(songs=2, convert_on_pc=False)
        overrides = {"remote_host": "them@their-pc", "remote_folder": "/x", "convert_on_pc": True,
                     "remote_ignore_gpu_use": True}
        q.items[0].settings_overrides = dict(overrides)
        q.items[1].settings_overrides = dict(overrides)
        q.manager.start_all()
        assert not _on_pc(q.started())
        q.manager.set_pc(HOST, FOLDER, True)
        q.ends(0)
        q.answers(READY)
        args = q.started()
        assert _on_pc(args) and "--remote_ignore_gpu_use" not in args

    def test_a_song_on_the_cpu_does_not_need_the_card(self, queue):
        q = queue(songs=1)
        q.items[0].settings_overrides = {"force_cpu": True}
        q.manager.start_all()
        q.gate._asker.ask.assert_called_once_with(HOST, FOLDER, False)

    def test_a_song_that_fails_by_itself_fails(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(1)
        assert q.statuses == ["failed", "running"] and q.asked == 2

    def test_the_choice_counts_from_the_next_song_on(self, queue):
        q = queue()
        q.manager.start_all()
        q.answers(READY)
        assert _on_pc(q.started())
        q.manager.set_pc(HOST, FOLDER, False)
        assert q.statuses[0] == "running" and q.nothing_started()
        q.ends(0)
        assert not _on_pc(q.started()) and q.asked == 1
        q.manager.set_pc(HOST, FOLDER, True)
        q.ends(0)
        q.answers(READY)
        assert _on_pc(q.started())


class TestAPcThatCannotConvert:
    def test_the_window_comes_once_and_the_pc_is_taken_again_when_ready(self, queue):
        q = queue(songs=4)
        q.manager.start_all()
        q.answers(OFF)
        assert q.questions == [OFF] and q.nothing_started() and q.states == [OFF.line]
        q.manager.answer_pc(CONVERT_HERE)
        assert not _on_pc(q.started()) and q.over == [True]
        assert "[Queue] Converting on this computer" in q.lines
        q.ends(0)
        assert "converted_on" not in q.items[0].result_info
        q.answers(BUSY)  # no second window
        assert not _on_pc(q.started())
        q.ends(0)
        q.answers(READY)
        assert _on_pc(q.started())
        q.ends(0)
        q.answers(OFF)
        assert not _on_pc(q.started()) and q.questions == [OFF]
        q.ends(0)
        assert q.statuses == ["done"] * 4

    def test_the_next_start_all_asks_the_pc_and_the_user_again(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(OFF)
        q.manager.answer_pc(CONVERT_HERE)
        q.started()
        q.ends(1)
        q.manager.retry_item(q.items[0].id)
        q.manager.start_all()
        q.answers(BUSY)
        assert q.questions == [OFF, BUSY]

    def test_use_the_pc_anyway_counts_for_the_rest_of_the_run(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(BUSY)
        q.manager.answer_pc(USE_ANYWAY)
        args = q.started()
        assert _on_pc(args) and "--remote_ignore_gpu_use" in args
        q.ends(0)
        q.gate._asker.ask.assert_called_with(HOST, FOLDER, False)
        q.answers(READY)
        assert "--remote_ignore_gpu_use" in q.started()
        q.ends(1)
        q.manager.retry_item(q.items[1].id)
        q.manager.start_all()
        q.gate._asker.ask.assert_called_with(HOST, FOLDER, True)  # not in the next one

    def test_try_again(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(OFF)
        q.manager.set_pc(HOST, "~/right", True)  # corrected in the settings behind the window
        q.manager.answer_pc(TRY_AGAIN)
        q.gate._asker.ask.assert_called_with(HOST, "~/right", True)
        q.answers(OTHER_VERSION)
        assert q.questions == [OFF, OTHER_VERSION]  # the user waits for this answer
        q.manager.answer_pc(TRY_AGAIN)
        q.answers(READY)
        assert "~/right" in q.started()
        q.ends(0)
        q.answers(OFF)
        assert len(q.questions) == 2 and "--remote_host" not in q.started()

    def test_another_pc_saved_while_the_old_one_is_asked(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.manager.set_pc(HOST, FOLDER, True)  # the same: no new question
        assert q.asked == 1
        q.manager.set_pc("me@other", FOLDER, True)
        assert q.asked == 2
        q.gate._asker.ask.assert_called_with("me@other", FOLDER, True)
        q.answers(READY)
        assert "me@other" in q.started()
        q.manager.set_pc(HOST, FOLDER, True)  # a song runs: it is for the next one
        assert q.asked == 2

    def test_the_pc_anyway_is_not_said_to_another_pc(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(BUSY)
        q.manager.answer_pc(USE_ANYWAY)
        assert "--remote_ignore_gpu_use" in q.started()
        q.manager.set_pc(HOST, "~/right", True)  # the same card
        assert q.gate.ignore_gpu_use
        q.manager.set_pc("me@other", FOLDER, True)
        q.ends(0)
        q.gate._asker.ask.assert_called_with("me@other", FOLDER, True)
        q.answers(READY)
        args = q.started()
        assert "me@other" in args and "--remote_ignore_gpu_use" not in args

    def test_the_pc_anyway_when_another_pc_was_saved_behind_the_window(self, queue):
        """The window told of the card of the first one: the other one is asked."""
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(BUSY)
        q.manager.set_pc("me@other", FOLDER, True)
        assert q.asked == 1  # not behind the open window
        q.manager.answer_pc(USE_ANYWAY)
        assert q.nothing_started() and q.asked == 2
        q.gate._asker.ask.assert_called_with("me@other", FOLDER, True)
        q.answers(BUSY)
        assert q.questions == [BUSY, BUSY]
        q.manager.answer_pc(USE_ANYWAY)  # this one is about the other PC
        args = q.started()
        assert "me@other" in args and "--remote_ignore_gpu_use" in args

    def test_a_pc_asked_while_its_folder_is_typed_leaves_the_window_of_the_run(self, queue):
        q = queue(songs=4)
        q.manager.start_all()
        q.manager.set_pc("me@other", FOLDER, True)  # asked at once, with the folder of the old one
        q.answers(OTHER_VERSION)
        assert q.questions == [OTHER_VERSION]
        q.manager.set_pc("me@other", "~/its folder", True)
        assert q.asked == 2  # the window is open
        q.manager.answer_pc(CONVERT_HERE)
        q.started()
        q.ends(0)
        q.gate._asker.ask.assert_called_with("me@other", "~/its folder", True)
        q.answers(OFF)
        assert q.questions == [OTHER_VERSION, OFF]  # the one of the run
        q.manager.answer_pc(CONVERT_HERE)
        q.started()
        q.manager.set_pc("me@other", FOLDER, True)
        q.ends(0)
        q.answers(OFF)
        assert len(q.questions) == 2 and "--remote_host" not in q.started()

    def test_a_pc_that_has_to_be_set_up_and_is_not_changed_brings_one_window(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(OTHER_VERSION)
        q.manager.answer_pc(CONVERT_HERE)
        q.started()
        q.manager.set_pc(HOST, FOLDER, True)  # the settings were saved, without a change
        q.ends(0)
        q.answers(OTHER_VERSION)
        assert q.questions == [OTHER_VERSION] and not _on_pc(q.started())

    def test_cancel_leaves_the_songs_waiting(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(OFF)
        q.manager.answer_pc(CANCEL)
        assert q.statuses == ["pending", "pending"] and q.finished == [(0, True)]
        assert not q.manager.is_running and q.nothing_started()
        q.manager.start_all()
        q.answers(READY)
        assert _on_pc(q.started())

    def test_this_computer_chosen_behind_the_window(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(OFF)
        q.manager.set_pc(HOST, FOLDER, False)
        assert not _on_pc(q.started()) and q.over == [True]
        q.manager.answer_pc(CONVERT_HERE)  # a late click
        assert q.nothing_started()


class TestTheConnectionIsLost:
    def test_the_song_starts_again_when_the_pc_is_back(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.manager._parse_output_line("Language detected: de")
        q.ends(PC_LOST)
        assert q.statuses == ["running", "pending"] and q.nothing_started() and not q.questions
        assert "connection lost, trying until" in q.states[-1]
        q.pause_is_over()
        q.answers(OFF)
        assert "cannot be reached, trying until" in q.states[-1]
        q.pause_is_over()
        q.answers(BUSY)  # most likely the lost song, which the PC ends after a minute
        q.pause_is_over()
        q.answers(READY)
        assert _on_pc(q.started()) and not q.questions
        assert q.items[0].result_info == {}  # nothing of the first try
        q.ends(0)
        assert q.statuses == ["done", "running"]

    def test_after_ten_minutes_the_window_comes(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        assert q.details[-1].endswith("a window asks what to do")
        q.pause_is_over(590)
        q.answers(OFF)
        assert not q.questions
        q.pause_is_over()
        q.answers(OFF)
        assert q.questions == [OFF]
        q.manager.answer_pc(CONVERT_HERE)
        assert not _on_pc(q.started())

    def test_without_a_window_when_it_came_already(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(OFF)
        q.manager.answer_pc(CONVERT_HERE)
        q.started()
        q.ends(0)
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        assert q.details[-1].endswith("it is converted on this computer")
        q.pause_is_over(601)
        q.answers(OFF)
        assert not _on_pc(q.started()) and q.questions == [OFF]

    def test_a_song_that_always_breaks_the_connection_ends_somewhere(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        for _ in range(3):
            assert _on_pc(q.started())
            q.now += 240
            q.ends(PC_LOST)
            if not q.questions:
                q.pause_is_over()
                q.answers(READY)
        q.started()
        q.now += 240
        q.ends(PC_LOST)
        assert [question.code for question in q.questions] == [PC_LOST]

    def test_a_pc_that_has_to_be_set_up_is_not_waited_for(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        q.pause_is_over()
        q.answers(OTHER_VERSION)
        assert q.questions == [OTHER_VERSION]

    @pytest.mark.parametrize("exit_code", [PC_UNREACHABLE, PC_BUSY, PC_NOT_SET_UP])
    def test_a_pc_that_refuses_after_it_said_yes_is_asked_once_more(self, queue, exit_code):
        """No connection was lost, so nothing is waited for."""
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(exit_code)
        assert q.statuses == ["running"] and q.asked == 2 and not q.gate._pause.isActive()
        q.answers(READY)
        assert _on_pc(q.started())
        q.ends(exit_code)  # this could go on for ever
        assert q.asked == 2 and [question.code for question in q.questions] == [exit_code]
        assert "did not take the song" in q.states[-1]

    def test_a_folder_saved_after_the_pc_refused_once_is_asked_too(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(PC_NOT_SET_UP)
        q.answers(READY)
        q.started()
        q.manager.set_pc(HOST, "~/right", True)
        q.ends(PC_NOT_SET_UP)
        assert q.asked == 3 and not q.questions
        q.gate._asker.ask.assert_called_with(HOST, "~/right", True)
        q.answers(READY)
        assert "~/right" in q.started()
        q.ends(PC_NOT_SET_UP)
        assert q.asked == 3 and [question.code for question in q.questions] == [PC_NOT_SET_UP]

    def test_a_pc_that_has_to_be_set_up_after_a_loss_is_not_waited_for(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        q.pause_is_over()
        for _ in range(2):  # it says yes and refuses, twice
            q.answers(READY)
            q.started()
            q.ends(PC_NOT_SET_UP)
            assert not q.gate._pause.isActive()
        assert [question.code for question in q.questions] == [PC_NOT_SET_UP]

    @pytest.mark.parametrize("before_the_loss", [True, False])
    def test_another_pc_was_not_lost(self, queue, before_the_loss):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        if before_the_loss:
            q.manager.set_pc("me@other", FOLDER, True)
        q.ends(PC_LOST)
        if not before_the_loss:
            q.manager.set_pc("me@other", FOLDER, True)
        assert q.asked == 2 and not q.gate._pause.isActive()
        q.gate._asker.ask.assert_called_with("me@other", FOLDER, True)
        assert not any("connection to other" in line for line in q.lines)
        q.answers(OFF)
        assert q.questions == [OFF]  # no 10 minutes for it

    def test_a_folder_changed_in_the_pause_is_asked_when_it_is_over(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        q.manager.set_pc(HOST, "~/right", True)
        assert q.asked == 1
        q.pause_is_over()
        q.gate._asker.ask.assert_called_with(HOST, "~/right", True)

    def test_a_connection_that_breaks_while_the_pc_is_asked_again(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        q.pause_is_over()
        q.answers(PcAnswer("my-pc", PC_LOST, "the connection was lost", "The connection was lost", "14:32"))
        assert not q.questions and q.gate._pause.isActive()

    @pytest.mark.parametrize("host", [HOST, ""])
    def test_this_computer_chosen_before_the_connection_was_lost(self, queue, host):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.manager.set_pc(host, FOLDER, False)
        q.ends(PC_LOST)
        assert not _on_pc(q.started()) and q.asked == 1 and q.statuses == ["running", "pending"]

    def test_this_computer_chosen_while_the_pc_is_waited_for(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        q.manager.set_pc(HOST, FOLDER, False)
        assert not _on_pc(q.started())
        assert "connection lost" in q.states[-1] and "trying until" not in q.states[-1]

    def test_cancelled_while_the_loss_is_on_its_way(self, queue):
        q = queue(songs=2)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.manager.cancel_all()
        q.ends(PC_LOST)
        assert q.statuses == ["cancelled", "cancelled"] and q.finished and q.nothing_started()
        q.manager.retry_item(q.items[0].id)
        q.manager.start_all()  # the cancel was for the last run
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)
        assert q.statuses[0] == "running" and q.gate._pause.isActive()


class TestCancel:
    def _asking(self, q):
        pass

    def _waiting(self, q):
        q.answers(READY)
        q.started()
        q.ends(PC_LOST)

    def _window(self, q):
        q.answers(OFF)

    @pytest.mark.parametrize("state", ["_asking", "_waiting", "_window"])
    @pytest.mark.parametrize("how", ["cancel_all", "shutdown"])
    def test_ends_every_wait_for_the_pc(self, queue, state, how):
        q = queue(songs=2)
        q.manager.start_all()
        getattr(self, state)(q)
        getattr(q.manager, how)()
        _until(lambda: q.finished)
        assert q.finished == [(0, True)] and q.statuses == ["cancelled", "cancelled"]
        assert not q.manager.is_running and not q.gate._deciding and not q.gate._pause.isActive()
        assert not q.states or "trying until" not in q.states[-1]
        assert bool(q.over) == (state == "_window")  # the window closes
        # What comes too late starts nothing
        q.answers(READY)
        q.manager.answer_pc(CONVERT_HERE)
        assert q.nothing_started()

    def test_a_cancelled_song_waits_for_no_pc(self, queue):
        q = queue(songs=1)
        q.manager.start_all()
        q.answers(READY)
        q.started()
        q.ends(-2)
        assert q.statuses == ["cancelled"] and q.finished == [(0, True)]


class TestLinks:
    LINK = "https://video.invalid/watch?v=abc"

    def _with_link(self, q, stream, provider=True):
        q.manager.set_media_interceptor(MagicMock(
            get_po_token=MagicMock(return_value=""), get_stream=MagicMock(return_value=stream),
            get_stream_with_status=MagicMock(return_value=(stream, "ok" if stream else "missing"))))
        q.manager.set_potoken_available(provider)
        item = q.manager.add_item(self.LINK, "url", "Song")
        item.video_id = "abc"
        return item

    def test_is_downloaded_by_the_pc(self, queue):
        q = queue(songs=0)
        self._with_link(q, None)
        q.manager.start_all()
        q.answers(READY)
        args = q.started()
        assert args[:2] == ["-i", self.LINK] and _on_pc(args)
        assert not any("PO-token provider" in line for line in q.lines)  # that of this computer
        assert any("downloaded by my-pc" in line for line in q.lines)

    @pytest.mark.parametrize("provider", [True, False])
    def test_sound_that_the_browser_caught_is_downloaded_here_and_sent(self, queue, tmp_path, provider):
        q = queue(songs=0)
        stream = SimpleNamespace(url="https://media.invalid/x", mime_type="audio/webm", seconds_until_expiry=600,
                                 is_muxed=False)
        self._with_link(q, stream, provider)
        worker = MagicMock(is_cancelled=False)
        with patch("src.gui.media_downloader.start_media_download", return_value=(MagicMock(), worker)) as download:
            q.manager.start_all()
            download.assert_not_called()  # nothing for a PC that may be off
            q.answers(READY)
            sound = Path(download.call_args.args[1])
            sound.write_bytes(b"x")
            q.manager._on_predownload_finished(True, str(sound), "")
            args = q.started()
            assert args[:2] == ["-i", str(sound)] and _on_pc(args)
            assert args[args.index("--video_url") + 1] == self.LINK
            # The connection is lost: the file is there already, for the PC and for this computer
            q.ends(PC_LOST)
            q.pause_is_over()
            q.answers(READY)
            assert q.started()[:2] == ["-i", str(sound)]
            q.ends(PC_LOST)
            q.manager.set_pc(HOST, FOLDER, False)
            args = q.started()
            # (here a running provider gets the whole video)
            assert args[:2] == ["-i", self.LINK if provider else str(sound)] and not _on_pc(args)
            download.assert_called_once()

    @pytest.mark.parametrize("success", [True, False])
    def test_this_computer_chosen_while_the_sound_is_downloaded(self, queue, success):
        q = queue(songs=0)
        self._with_link(q, SimpleNamespace(url="https://media.invalid/x", mime_type="audio/webm",
                                           seconds_until_expiry=600, is_muxed=False))
        with patch("src.gui.media_downloader.start_media_download",
                   return_value=(MagicMock(), MagicMock(is_cancelled=False))) as download:
            q.manager.start_all()
            q.answers(READY)
            sound = Path(download.call_args.args[1])
            if success:
                sound.write_bytes(b"x")
            q.manager.set_pc(HOST, FOLDER, False)
            q.manager._on_predownload_finished(success, str(sound), "")
            args = q.started()
        assert args[:2] == ["-i", self.LINK] and not _on_pc(args)  # (the provider runs here)

    @pytest.mark.parametrize("pc_now", [("me@other", FOLDER), (HOST, "~/right")])
    @pytest.mark.parametrize("success", [True, False])
    def test_another_pc_saved_while_the_sound_is_downloaded(self, queue, success, pc_now):
        """Neither the song nor the keys go to the one before."""
        q = queue(songs=0)
        self._with_link(q, SimpleNamespace(url="https://media.invalid/x", mime_type="audio/webm",
                                           seconds_until_expiry=600, is_muxed=False))
        with patch("src.gui.media_downloader.start_media_download",
                   side_effect=lambda *_, **__: (MagicMock(), MagicMock(is_cancelled=False))) as download:
            q.manager.start_all()
            q.answers(BUSY)
            q.manager.answer_pc(USE_ANYWAY)
            sound = Path(download.call_args.args[1])
            q.manager.set_pc(*pc_now, True)
            assert q.asked == 1  # the download goes on
            if success:
                sound.write_bytes(b"x")
            q.manager._on_predownload_finished(success, str(sound), "")
            assert q.nothing_started() and q.asked == 2
            another = pc_now[0] != HOST
            q.gate._asker.ask.assert_called_with(*pc_now, another)  # "anyway" was for the card of the first one
            q.answers(READY)
            if not success:  # the sound is tried once more, then the PC downloads the link
                assert q.nothing_started() and download.call_count == 2
                q.manager._on_predownload_finished(False, str(sound), "")
            args = q.started()
        assert download.call_count == (1 if success else 2) and q.asked == 2
        assert args[:2] == ["-i", str(sound) if success else self.LINK]
        assert (args[args.index("--remote_host") + 1], args[args.index("--remote_folder") + 1]) == pc_now
        assert ("--remote_ignore_gpu_use" in args) is not another
        config = q.manager.items[0].resolved_config
        assert (config["remote_host"], config["remote_folder"]) == pc_now

    def test_another_pc_that_is_off_when_the_sound_is_there(self, queue):
        """The sound is kept for this computer."""
        q = queue(songs=0)
        self._with_link(q, SimpleNamespace(url="https://media.invalid/x", mime_type="audio/webm",
                                           seconds_until_expiry=600, is_muxed=False), provider=False)
        with patch("src.gui.media_downloader.start_media_download",
                   return_value=(MagicMock(), MagicMock(is_cancelled=False))) as download:
            q.manager.start_all()
            q.answers(READY)
            sound = Path(download.call_args.args[1])
            sound.write_bytes(b"x")
            q.manager.set_pc("me@other", FOLDER, True)
            q.manager._on_predownload_finished(True, str(sound), "")
            q.answers(OFF)
            assert q.questions == [OFF] and q.nothing_started()
            q.manager.answer_pc(CONVERT_HERE)
            args = q.started()
            download.assert_called_once()
        assert args[:2] == ["-i", str(sound)] and not _on_pc(args)


# What the runner starts instead of UltraSinger.py, which loads PyTorch
LIGHT_CLI = f'''
import sys
sys.path.insert(0, {str(SRC)!r})
import modules.remote_conversion as remote
from modules.errors import UltraSingerError
from modules.remote_conversion_host import installed_version
argv = sys.argv[1:]
class S:
    input_file_path, output_folder_path = argv[argv.index("-i") + 1], argv[argv.index("-o") + 1]
    remote_host, remote_folder = argv[argv.index("--remote_host") + 1], argv[argv.index("--remote_folder") + 1]
    lyrics_sources_dir, interactive_mode, force_cpu = "none", False, False
    remote_ignore_gpu_use, APP_VERSION = "--remote_ignore_gpu_use" in argv, installed_version()
try:
    remote.convert_on_pc(argv, S, False)
except UltraSingerError as error:
    print(error.message)
    sys.exit(error.exit_code)
'''


@linux_only
def test_a_queue_on_the_pretend_pc(pc, tmp_path, monkeypatch):
    """The whole way: the PC is gone in the middle of the first song and comes back,
    the second song is converted, the third one is cancelled."""
    monkeypatch.setattr("src.gui.ultrasinger_runner._build_command",
                        lambda _root: [sys.executable, "-c", LIGHT_CLI])
    monkeypatch.setattr(PcGate, "PAUSE_MS", 50)
    (pc / "src" / "UltraSinger.py").write_text(FAKE_ULTRASINGER.replace(
        'if "--fail" in argv:',
        f'gone, name = {str(tmp_path / "gone")!r}, os.path.basename(source)\n'
        '    if name == "one.mp3" and not os.path.exists(gone):\n'
        '        open(gone, "w").close(); os.kill(os.getppid(), 9)\n'
        '    if name == "three.mp3":\n'
        '        print("three runs", flush=True); time.sleep(300)\n'
        '    if "--fail" in argv:'), encoding="utf-8")
    output = tmp_path / "songs"
    manager = QueueManager()
    manager.set_global_config({**_DEFAULTS, "cookie_file": "", "output_folder": str(output), "remote_host": HOST,
                               "remote_folder": FOLDER, "convert_on_pc": True, "disable_chart_confidence": True})
    lines, finished, infos = [], [], []
    manager.line_output.connect(lines.append)
    manager.queue_finished.connect(lambda failed, cancelled: finished.append((failed, cancelled)))
    manager.item_result_info.connect(lambda _id, info: infos.append(info))
    items = []
    for name in ("one", "two", "three"):
        (tmp_path / f"{name}.mp3").write_bytes(b"x")
        items.append(manager.add_item(str(tmp_path / f"{name}.mp3"), "file", name))
    manager.start_all()
    try:
        _until(lambda: any("three runs" in line for line in lines), 60)
        manager.cancel_all()
        _until(lambda: finished)
    finally:
        manager.shutdown()
    assert [item.status for item in items] == ["done", "done", "cancelled"] and finished == [(0, True)]
    assert any("The connection to my-pc was lost" in line for line in lines)
    assert sorted(folder.name for folder in output.iterdir()) == ["one", "two"]
    # The songs open from the queue like local ones
    assert [info["output_folder"] for info in infos] == [str(output / "one"), str(output / "two")]
    assert [info["converted_on"] for info in infos] == ["my-pc", "my-pc"]
    seen = json.loads((output / "two" / "two.txt").read_text(encoding="utf-8"))
    assert not any(arg.startswith("--remote_host") for arg in seen["argv"])


class TestTheWindow:
    def _dialog(self, answer):
        dialog, answers = PcDialog(answer), []
        dialog.answered.connect(answers.append)
        dialog.show()
        return dialog, answers

    def test_offers_the_pc_anyway_only_when_its_card_is_in_use(self):
        assert set(self._dialog(OFF)[0].buttons) == {CANCEL, TRY_AGAIN, CONVERT_HERE}
        assert set(self._dialog(BUSY)[0].buttons) == {CANCEL, TRY_AGAIN, USE_ANYWAY, CONVERT_HERE}

    @pytest.mark.parametrize("choice", [CANCEL, TRY_AGAIN, USE_ANYWAY, CONVERT_HERE])
    def test_each_button_answers_once_and_closes(self, choice):
        dialog, answers = self._dialog(BUSY)
        dialog.buttons[choice].click()
        dialog.buttons[choice].click()
        assert answers == [choice] and not dialog.isVisible() and not dialog._timer.isActive()

    def test_without_an_answer_it_converts_here_after_60_seconds(self):
        dialog, answers = self._dialog(OFF)
        assert dialog._timer.interval() == 1000 and "60 seconds" in dialog._countdown.text()
        for _ in range(59):
            dialog._tick()
        assert not answers and "in 1 second." in dialog._countdown.text()
        dialog._tick()
        assert answers == [CONVERT_HERE] and not dialog.isVisible()

    def test_enter_converts_here(self):
        """It may come from somebody who types while the window opens."""
        dialog, answers = self._dialog(BUSY)
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_Return)
        assert answers == [CONVERT_HERE]

    @pytest.mark.parametrize("how", ["close", "reject"])
    def test_closing_it_is_cancel(self, how):
        dialog, answers = self._dialog(OFF)
        getattr(dialog, how)()
        assert answers == [CANCEL]

    def test_dismissed_it_answers_nothing(self):
        dialog, answers = self._dialog(OFF)
        dialog.dismiss()
        assert not answers and not dialog.isVisible()

    def test_it_blocks_nothing(self):
        assert not self._dialog(OFF)[0].isModal()

    def test_what_ssh_said_is_no_markup(self):
        dialog, _ = self._dialog(PcAnswer("my-pc", PC_UNREACHABLE, "x", "<b>the connection failed</b>", "14:32"))
        label = next(label for label in dialog.findChildren(QLabel) if "<b>" in label.text())
        assert label.textFormat() == Qt.TextFormat.PlainText


class TestTheButtons:
    def test_only_with_a_pc_in_the_settings(self):
        sidebar = Sidebar()
        assert sidebar._place_row.isHidden()
        sidebar.set_pc("my-pc", False)
        assert not sidebar._place_row.isHidden() and "not asked yet" in sidebar._pc_line.text()
        assert (sidebar._here_btn.text(), sidebar._pc_btn.text()) == ("\u25CF This computer", "my-pc")
        sidebar.set_pc("", False)
        assert sidebar._place_row.isHidden()

    def test_a_click_chooses(self):
        sidebar, chosen = Sidebar(), []
        sidebar.convert_on_pc_chosen.connect(chosen.append)
        sidebar.set_pc("a&b", False)
        assert not chosen
        sidebar._pc_btn.click()
        assert (sidebar._here_btn.text(), sidebar._pc_btn.text()) == ("This computer", "\u25CF a&&b")
        sidebar._here_btn.click()
        assert chosen == [True, False]

    def test_the_line_stays_while_the_pc_is_the_same(self):
        sidebar = Sidebar()
        sidebar.set_pc("my-pc", True)
        sidebar.set_pc_line(OFF.line, OFF.text)
        sidebar.set_pc("my-pc", False)
        assert sidebar._pc_line.text() == OFF.line and sidebar._pc_line.toolTip() == OFF.text
        sidebar.set_pc("other", False)
        assert sidebar._pc_line.text().startswith("other:")

    def test_a_long_name_does_not_widen_the_sidebar(self):
        sidebar = Sidebar()
        width = sidebar.minimumSizeHint().width()
        sidebar.set_pc("a-very-long-name-of-a-pc-" * 5, True)
        assert sidebar.minimumSizeHint().width() <= max(width, Sidebar.DEFAULT_WIDTH)


class TestTheCard:
    def test_a_pc_applies_and_is_saved_when_it_is_typed(self):
        config = dict(_DEFAULTS)
        tab, changes = PreferencesTab(config), []
        tab.pc_changed.connect(lambda host, folder: changes.append((host, folder)))
        assert not tab._pc_test_btn.isEnabled()
        with patch("src.gui.config.save_config") as save:
            tab._pc_host.setText(f" {HOST} ")
            tab._pc_host.editingFinished.emit()
            tab._pc_host.editingFinished.emit()  # nothing new
            assert changes == [(HOST, "~/UltraSinger")]
            save.assert_called_once()
            assert save.call_args.args[0]["remote_host"] == HOST
            tab._pc_folder.setText("")
            tab._pc_folder.editingFinished.emit()
            assert len(changes) == 1  # empty is the default
            tab._reset_pc_field(tab._pc_host, "remote_host")
            assert changes[-1] == ("", "~/UltraSinger") and not tab._pc_test_btn.isEnabled()

    def test_the_values_are_collected(self):
        tab = PreferencesTab({**_DEFAULTS, "remote_host": HOST, "remote_folder": FOLDER})
        values = tab.collect_all()
        assert (values["remote_host"], values["remote_folder"]) == (HOST, FOLDER)
        assert "convert_on_pc" not in values  # chosen above Start All

    def test_the_test_takes_what_is_typed_and_shows_the_answer(self):
        tab, tests = PreferencesTab(dict(_DEFAULTS)), []
        tab.pc_test_requested.connect(lambda host, folder: tests.append((host, folder)))
        tab._pc_host.setText(HOST)
        tab._pc_test_btn.click()
        assert tests == [(HOST, "~/UltraSinger")] and not tab._pc_test_btn.isEnabled()
        tab.show_pc_answer(OFF)
        assert OFF.text in tab._pc_result.text() and "14:32" in tab._pc_result.text() and tab._pc_test_btn.isEnabled()
        tab._pc_host.setText("me@other")
        assert tab._pc_result.text() == ""

    def test_not_in_the_settings_of_a_song(self):
        values = ConversionSettingsForm(dict(_DEFAULTS), per_song=True).collect_config()
        assert not any(key.startswith("remote_") and not key.startswith("remote_stt") for key in values)
        assert "convert_on_pc" not in values

    @pytest.mark.parametrize("imported", [True, False])
    def test_not_from_a_queue_file(self, tmp_path, imported):
        song = tmp_path / "a.mp3"
        song.write_bytes(b"x")
        manager = QueueManager()
        item = manager.add_item(str(song), "file", "Song")
        item.settings_overrides = {"remote_host": "them@their-pc", "remote_folder": "/x", "convert_on_pc": True,
                                   "remote_ignore_gpu_use": True, "octave_shift": "1"}
        path = tmp_path / "queue.json"
        queue_file.write_queue_file(path, [item])
        # also from one that was made by hand
        text = path.read_text(encoding="utf-8")
        assert "their-pc" not in text
        path.write_text(text.replace('"octave_shift"', '"remote_host": "them@their-pc", "octave_shift"'),
                        encoding="utf-8")
        assert "their-pc" in path.read_text(encoding="utf-8")
        items, _problems = queue_file.read_queue_file(path, imported=imported)
        assert items[0].settings_overrides == {"octave_shift": "1"}

    def test_the_runner_names_the_pc_only_when_told(self):
        config = {**_DEFAULTS, "remote_host": HOST, "remote_ignore_gpu_use": True}
        assert "--remote_host" not in UltraSingerRunner().build_args(config, "a.mp3")
        args = UltraSingerRunner().build_args({**config, "convert_on_pc": True}, "a.mp3")
        assert args[-5:] == ["--remote_host", HOST, "--remote_folder", "~/UltraSinger", "--remote_ignore_gpu_use"]


class _FakeBrowserTab(QWidget):
    convert_requested = Signal(str, str)
    settings_requested = Signal()

    def __init__(self, signin_allowed=False):
        super().__init__()
        self.cookie_manager = MagicMock(has_video_cookies=False)
        self.media_interceptor = MagicMock()
        self.refresh_quality_badge = MagicMock()
        self.shutdown = MagicMock()


@pytest.fixture
def window(monkeypatch):
    from src.gui import main_window
    from src.gui.widgets import llm_provider_list

    monkeypatch.setattr(llm_provider_list, "_shutting_down", False)
    # Plain functions: PySide crashes on mocks in the class while connecting slots
    for name in ("_start_potoken_provider", "_start_app_update_check", "_start_ytdlp_update_check"):
        monkeypatch.setattr(main_window.MainWindow, name, lambda self: None)
    monkeypatch.setattr(main_window, "BrowserTab", _FakeBrowserTab)
    monkeypatch.setattr(main_window, "save_config", MagicMock())
    win = main_window.MainWindow({**_DEFAULTS, "cookie_file": "", "remote_host": HOST, "remote_folder": FOLDER})
    win._pc_asker.ask = MagicMock()
    win.saved = main_window.save_config
    yield win
    win._queue_mgr.shutdown()
    win._pc_asker.shutdown()


class TestMainWindow:
    def test_this_computer_is_chosen_at_first(self, window):
        assert not window._sidebar._place_row.isHidden() and window._sidebar._here_btn.isChecked()
        assert not window._queue_mgr._pc_chosen
        window._pc_asker.ask.assert_not_called()  # never by itself

    def test_a_click_on_the_pc_chooses_saves_and_asks_it(self, window):
        window._sidebar._pc_btn.click()
        assert window._config["convert_on_pc"] is True and window._queue_mgr._pc_chosen
        window.saved.assert_called_once()
        window._pc_asker.ask.assert_called_once_with(HOST, FOLDER, needs_gpu=True)
        window._on_pc_answered(OFF)
        assert window._sidebar._pc_line.text() == OFF.line
        assert window._settings_tab._pc_result.text() == ""  # it was no test
        assert window._pc_dialog is None  # there is no song to ask about
        window._sidebar._here_btn.click()
        assert window._config["convert_on_pc"] is False and window._pc_asker.ask.call_count == 1

    def test_while_the_queue_runs_only_the_queue_asks(self, window):
        window._queue_mgr._running = True
        window._sidebar._pc_btn.click()
        window._pc_asker.ask.assert_not_called()
        window._queue_mgr._running = False

    def test_a_test_while_a_song_is_on_the_pc(self, window):
        """Its graphics card is in use by that song: that is no answer to the question."""
        with patch.object(type(window._queue_mgr), "is_converting_on_pc", True):
            window._settings_tab._pc_test_btn.click()
        window._pc_asker.ask.assert_called_once_with(HOST, FOLDER, needs_gpu=False)

    def test_the_answer_of_a_test_comes_to_the_card_and_the_line(self, window):
        window._settings_tab._pc_test_btn.click()
        window._sidebar._pc_btn.click()  # ends the question of the card, which still waits
        window._on_pc_answered(READY)
        assert "Ready" in window._settings_tab._pc_result.text()
        assert window._sidebar._pc_line.text() == READY.line

    def test_the_answer_of_a_pc_that_is_no_longer_there(self, window):
        window._settings_tab._pc_test_btn.click()
        window._settings_tab._pc_host.setText("me@other")
        window._settings_tab._pc_host.editingFinished.emit()
        window._on_pc_answered(READY)
        assert window._settings_tab._pc_result.text() == "" and window._settings_tab._pc_test_btn.isEnabled()
        assert window._sidebar._pc_line.text().startswith("other:")

    def test_a_pc_typed_and_saved_without_leaving_the_field(self, window):
        window._settings_tab._pc_host.setText("")
        window._settings_tab._save()
        assert window._sidebar._place_row.isHidden()

    def test_the_window_of_the_queue(self, window, tmp_path):
        (tmp_path / "a.mp3").write_bytes(b"x")
        manager = window._queue_mgr
        manager._runner.start = MagicMock()
        manager._gate._asker.ask = MagicMock()
        window._sidebar._pc_btn.click()
        manager.add_item(str(tmp_path / "a.mp3"), "file", "a")
        window._update_queue_buttons()
        window._sidebar._start_btn.click()
        manager._gate._asker.ask.assert_called_once_with(HOST, FOLDER, True)
        manager._gate._on_answered(OFF)
        dialog = window._pc_dialog
        assert dialog.isVisible() and window._sidebar._pc_line.text() == OFF.line
        dialog.buttons[CONVERT_HERE].click()
        assert window._pc_dialog is None and not dialog.isVisible()
        manager._runner.start.assert_called_once()
        assert window._sidebar._pc_btn.isChecked()  # the next Start All asks the PC again
        manager._on_item_finished(1)

        manager.retry_item(manager.items[0].id)
        window._sidebar._start_btn.click()
        manager._gate._on_answered(OFF)
        dialog = window._pc_dialog
        window._queue_tab._cancel_btn.click()
        assert not dialog.isVisible() and window._pc_dialog is None
        _until(lambda: not manager.is_running)
        assert manager.items[0].status == "cancelled"
