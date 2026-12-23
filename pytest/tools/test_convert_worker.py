"""Tests for tools/convert_worker.py and the workers of ``chart_benchmark.py convert --worker``.

The worker converts with a stand-in module (``ULTRASINGER_CONVERT_MODULE``): the real one
imports PyTorch. What the stand-in does is told by the command line it is given."""

from __future__ import annotations

import contextlib
import json
import sys
import textwrap
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import chart_benchmark as cb  # noqa: E402

STAND_IN = '''
import os, subprocess, sys, time

def convert(argv):
    print("out", os.getpid(), argv)
    print("err", file=sys.stderr)
    subprocess.run([sys.executable, "-c", "print('child')"])  # a program the conversion starts
    what = next((a for a in argv if a in ("fail", "raise", "exit", "die", "hang", "help")), "")
    if what == "fail":
        return 2
    if what == "raise":
        raise ValueError("boom")
    if what == "exit":
        sys.exit(5)
    if what == "die":
        os._exit(3)
    if what == "hang":
        time.sleep(60)
    if what == "help":
        raise SystemExit(0)
    return None
'''


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    module = tmp_path / "stand_in"
    module.mkdir()
    (module / "fake_ultrasinger.py").write_text(textwrap.dedent(STAND_IN), encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(module))
    monkeypatch.setenv("ULTRASINGER_CONVERT_MODULE", "fake_ultrasinger")


@pytest.fixture
def worker(stand_in):
    made = cb.ConvertWorker(sys.executable)
    yield made
    made.close()


def convert(worker, tmp_path, *argv, timeout=60):
    log = tmp_path / f"log-{time.monotonic_ns()}.txt"
    returncode, note, timed_out = worker.convert(list(argv), log, timeout)
    return returncode, note, timed_out, log.read_text(encoding="utf-8") if log.exists() else ""


def test_a_conversion_writes_all_its_output_to_the_log(worker, tmp_path):
    returncode, _, timed_out, log = convert(worker, tmp_path, "ok")
    assert (returncode, timed_out) == (0, False)
    assert "out" in log and "err" in log and "child" in log


def test_the_next_conversion_runs_in_the_same_process(worker, tmp_path):
    pids = {convert(worker, tmp_path, "ok")[3].split()[1] for _ in range(2)}
    assert pids == {str(worker.proc.pid)} and worker.healthy


@pytest.mark.parametrize("what, code", [("fail", 2), ("raise", 1), ("exit", 5)])
def test_a_failed_conversion_returns_its_code_and_the_worker_is_not_used_again(worker, tmp_path, what, code):
    returncode, _, timed_out, log = convert(worker, tmp_path, what)
    assert (returncode, timed_out) == (code, False)
    assert not worker.healthy
    if what == "raise":
        assert "ValueError: boom" in log


def test_help_is_a_success(worker, tmp_path):
    assert convert(worker, tmp_path, "help")[0] == 0 and worker.healthy


def test_a_worker_that_dies_gives_its_code(worker, tmp_path):
    returncode, _, timed_out, _ = convert(worker, tmp_path, "die")
    assert (returncode, timed_out) == (3, False) and not worker.healthy


def test_a_conversion_out_of_time_is_recorded_and_the_worker_ended(worker, tmp_path):
    started = time.time()
    returncode, _, timed_out, log = convert(worker, tmp_path, "hang", timeout=1)
    assert (returncode, timed_out) == (-1, True)
    assert time.time() - started < 30 and worker.proc.poll() is not None
    assert "out" in log  # what it printed before


def test_a_worker_that_cannot_start_reports_why(tmp_path, monkeypatch):
    monkeypatch.setenv("ULTRASINGER_CONVERT_MODULE", "no_such_module_here")
    bad = cb.ConvertWorker(sys.executable)
    try:
        returncode, note, timed_out, _ = convert(bad, tmp_path, "ok")
        assert returncode != 0 and not timed_out and "no_such_module_here" in note
    finally:
        bad.close()


def _song(tmp_path):
    media = tmp_path / "lib" / "Artist - Title.mp3"
    media.parent.mkdir(exist_ok=True)
    media.write_bytes(b"x")
    return {"id": "song_001", "media": str(media), "audio": str(media)}


class TestConvertSongWithWorkers:
    def test_the_log_is_made_as_for_a_process_of_its_own(self, stand_in, tmp_path):
        pool = cb.WorkerPool(sys.executable)
        try:
            res = cb.convert_song(_song(tmp_path), tmp_path / "run", ["ok"], sys.executable, workers=pool)
        finally:
            pool.close()
        assert res["returncode"] == 0 and res["timed_out"] is False
        log = (tmp_path / "run" / "log.txt").read_text(encoding="utf-8")
        assert "'-i'" in log and "'--keep_cache'" in log and "child" in log
        assert "\x1b" not in log

    def test_the_pool_keeps_a_worker_and_replaces_a_failed_one(self, stand_in, tmp_path):
        pool = cb.WorkerPool(sys.executable)
        pids = []
        try:
            for i, what in enumerate(("ok", "ok", "fail", "ok")):
                run_dir = tmp_path / f"run-{i}"
                cb.convert_song(_song(tmp_path), run_dir, [what], sys.executable, workers=pool)
                line = next(w for w in (run_dir / "log.txt").read_text(encoding="utf-8").split("\n")
                            if w.startswith("out"))
                pids.append(line.split()[1])
        finally:
            pool.close()
        assert pids[0] == pids[1] == pids[2] and pids[3] != pids[2]

    def test_a_timeout_is_recorded_and_the_next_song_goes_on(self, stand_in, tmp_path):
        pool = cb.WorkerPool(sys.executable)
        try:
            lost = cb.convert_song(_song(tmp_path), tmp_path / "a", ["hang"], sys.executable,
                                   timeout_s=1, workers=pool)
            after = cb.convert_song(_song(tmp_path), tmp_path / "b", ["ok"], sys.executable, workers=pool)
        finally:
            pool.close()
        assert lost["timed_out"] is True and lost["returncode"] == -1
        assert "TIMEOUT" in (tmp_path / "a" / "log.txt").read_text(encoding="utf-8")
        assert after["returncode"] == 0

    def test_ctrl_c_in_the_worker_leaves_no_result(self, tmp_path):
        class Worker:
            def convert(self, argv, log, timeout):
                return -2, "", False

        class Pool:
            def lease(self):
                return contextlib.nullcontext(Worker())

        with pytest.raises(KeyboardInterrupt):
            cb.convert_song(_song(tmp_path), tmp_path / "run", [], "python", workers=Pool())
        assert not (tmp_path / "run" / "result.json").exists()


def test_convert_hands_the_pool_to_convert_song_with_worker(tmp_path, monkeypatch):
    work = tmp_path / "work"
    media = tmp_path / "a.mp3"
    media.write_bytes(b"x")
    work.mkdir()
    (work / "songs.json").write_text(json.dumps([{"id": "song_001", "media": str(media), "audio": str(media)}]),
                                     encoding="utf-8")
    seen = []

    def fake_convert(song, run_dir, extra_args, python, keep_audio, timeout, names_from, name_args, workers=None):
        seen.append(workers)
        return {"returncode": 0, "seconds": 0, "txt": None}
    monkeypatch.setattr(cb, "convert_song", fake_convert)
    cb.main(["convert", str(work), "--label", "a"])
    cb.main(["convert", str(work), "--label", "b", "--worker"])
    assert seen[0] is None and isinstance(seen[1], cb.WorkerPool)
    assert json.loads((work / "runs" / "b" / "convert.json").read_text(encoding="utf-8"))[0]["worker"] is True
    assert "worker" not in json.loads((work / "runs" / "a" / "convert.json").read_text(encoding="utf-8"))[0]
