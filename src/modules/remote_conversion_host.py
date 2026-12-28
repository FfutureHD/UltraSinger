"""The conversion on another PC (--remote_host): the side of the PC (Linux).

Started over SSH by ``modules.remote_conversion`` of the other computer, whose
frames it reads from stdin and answers on stdout. Each job has a folder of its
own, which holds everything the conversion writes, and a process group of its
own. When the connection ends or goes silent, both are gone: the other computer
may have been killed, so nothing it could do is relied on.
"""

from __future__ import annotations

import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

from modules.remote_conversion import (
    CACHE_FOLDER,
    CHUNK_BYTES,
    END,
    ERROR,
    FILE,
    HELLO,
    JOB,
    KEY_VARIABLES,
    LOG,
    LOST_AFTER_S,
    MAGIC,
    OUTPUT_FOLDER,
    START,
    ConnectionLost,
    checkout_commit,
    path_below,
    read_frame,
    receive_file,
    send_file,
    write_frame,
    write_json,
)

ROOT = Path(__file__).resolve().parents[2]
_LOCK = ".lock"
# A new job folder is not locked at once: a younger one is never taken for a left one
_LEFT_AFTER_S = 60.0


def jobs_root() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ultrasinger" / "remote"


def installed_version() -> str:
    """As ``Settings.read_app_version``, which needs PyTorch loaded to be imported."""
    with open(ROOT / "pyproject.toml", "rb") as file:
        return tomllib.load(file)["project"]["version"]


def gpu_used_pct() -> float | None:
    """How much of the memory of the first GPU is in use, None when nvidia-smi does not say."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL, check=True)
        used, total = (float(value) for value in out.stdout.splitlines()[0].split(","))
        return 100 * used / total
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, ZeroDivisionError):
        return None


def timed_reader(fd: int, timeout: float) -> Callable[[int], bytes]:
    """A ``read(size)`` of a pipe that raises ConnectionLost when nothing comes for ``timeout`` seconds."""
    def read(size: int) -> bytes:
        content = bytearray()
        while len(content) < size:
            if not select.select([fd], [], [], timeout)[0]:
                raise ConnectionLost()
            chunk = os.read(fd, size - len(content))
            if not chunk:
                break
            content += chunk
        return bytes(content)
    return read


def remove_left_folders(root: Path) -> None:
    """Remove the folders of jobs whose process is gone (e.g. the PC was switched off)."""
    import fcntl
    for folder in root.iterdir():
        try:
            if time.time() - folder.stat().st_mtime < _LEFT_AFTER_S:
                continue
            with open(folder / _LOCK, "ab") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue  # its job goes on


class Job:
    """The folder and the process group of one conversion."""

    def __init__(self, root: Path):
        import fcntl
        root.mkdir(parents=True, exist_ok=True)
        remove_left_folders(root)
        self.folder = Path(tempfile.mkdtemp(prefix="job-", dir=root))  # only for its user
        self._lock = open(self.folder / _LOCK, "wb")
        fcntl.flock(self._lock, fcntl.LOCK_EX)
        self.process: subprocess.Popen | None = None

    def start(self, arguments: list[str], keys: dict[str, str]) -> None:
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1",
               **{name: value for name, value in keys.items() if name in KEY_VARIABLES}}
        # The arguments go in over stdin as well: a command line is shown to every user of the PC
        self.process = subprocess.Popen(
            [sys.executable, "-m", "modules.remote_conversion_host", "convert"], cwd=ROOT / "src", env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        assert self.process.stdin
        with self.process.stdin as stdin:
            stdin.write(json.dumps(arguments).encode("ascii"))

    def end(self) -> None:
        """End what still runs of the job and remove its folder (also a second time)."""
        if self.process is not None:
            for sent in (signal.SIGTERM, signal.SIGKILL):
                try:
                    # (the group outlives its leader: start_new_session made the pid its id)
                    os.killpg(self.process.pid, sent)
                except (ProcessLookupError, PermissionError):
                    break
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        for _ in range(3):  # a process that just ended may have written into it meanwhile
            shutil.rmtree(self.folder, ignore_errors=True)
            if not self.folder.exists():
                break
            time.sleep(0.2)


def _with_paths(arguments: list, folder: Path) -> list[str]:
    return [str(path_below(folder, argument["path"])) if isinstance(argument, dict) else argument
            for argument in arguments]


def _watch(read: Callable[[int], bytes], job: Job, finished: threading.Event) -> None:
    """End everything when the other computer is gone."""
    try:
        while True:
            read_frame(read)
    except (ConnectionLost, OSError):
        if not finished.is_set():
            job.end()
            os._exit(1)


def _forward_output(process: subprocess.Popen, out) -> int:
    """Hand on what the conversion prints until it ends; returns its exit code."""
    assert process.stdout
    fd = process.stdout.fileno()
    while True:
        if select.select([fd], [], [], 1.0)[0]:
            output = os.read(fd, CHUNK_BYTES)
            if not output:
                break
            write_frame(out, LOG, output)
        elif process.poll() is not None:
            break  # a process it left behind still holds the pipe
    return process.wait()


def _send_songs(out, output: Path, taken: set[str]) -> None:
    """The files of the song folder the conversion made in ``output``."""
    for song in sorted(output.iterdir()):
        if song.name in taken or not song.is_dir():
            continue
        for folder, folders, names in os.walk(song):
            folders.sort()
            for name in sorted(names):
                file = Path(folder, name)
                if file.is_file() and not file.is_symlink():
                    send_file(out, file.relative_to(output).as_posix(), str(file))


def _stop_signals() -> tuple[int, ...]:
    return signal.SIGTERM, signal.SIGHUP, signal.SIGINT


def _ignore_signals() -> None:
    for number in _stop_signals():
        signal.signal(number, signal.SIG_IGN)


def _do_job(read: Callable[[int], bytes], out, request: dict) -> int:
    """Take the files, convert, hand the song back; returns the exit code."""
    job = Job(jobs_root())
    finished = threading.Event()
    try:
        write_json(out, JOB, {"folder": str(job.folder)})
        output = job.folder / OUTPUT_FOLDER
        output.mkdir()
        (job.folder / CACHE_FOLDER).mkdir()
        # An empty folder for every name that is taken on the other computer: the
        # conversion then names the song's folder as it would there ("... (1)")
        taken = set()
        for name in request["taken"]:
            try:
                path_below(output, name).mkdir()
                taken.add(name)
            except (OSError, ValueError):
                pass  # no name for a folder here, so none a song could get
        while True:
            kind, content = read_frame(read)
            if kind == START:
                break
            if kind != FILE:
                raise ConnectionLost()
            receive_file(read, json.loads(content), job.folder)

        job.start(_with_paths(request["arguments"], job.folder), request["keys"])
        assert job.process
        threading.Thread(target=_watch, args=(read, job, finished), daemon=True).start()
        exit_code = _forward_output(job.process, out)
        if exit_code == 0:
            _send_songs(out, output, taken)
        return exit_code
    finally:
        finished.set()
        _ignore_signals()  # one that comes now would cut the end of the job short
        job.end()


def serve(read: Callable[[int], bytes], out) -> None:
    """One job for the other computer."""
    out.write(MAGIC)
    write_json(out, HELLO, {"version": installed_version(), "commit": checkout_commit(ROOT),
                            "gpu_used_pct": gpu_used_pct()})
    try:
        kind, content = read_frame(read)
        if kind != JOB:
            return
        # (what is in the way of it is removed before the end is told)
        exit_code = _do_job(read, out, json.loads(content))
        write_json(out, END, {"exit_code": exit_code})
    except ConnectionLost:
        return  # also when only the connection was tested
    except BrokenPipeError:
        return
    except (OSError, ValueError) as error:  # (ValueError: a name that cannot be written)
        write_json(out, ERROR, {"message": str(error)})


def _convert() -> None:
    """The conversion itself, a process of its own: the CLI with the arguments from stdin."""
    arguments = json.loads(sys.stdin.buffer.read())
    import UltraSinger
    UltraSinger.mark_log_levels()
    UltraSinger.main(arguments)


def main() -> None:
    if sys.argv[1:] == ["convert"]:
        _convert()
        return

    def stop(*_):
        _ignore_signals()  # a second one would cut the end of the job short
        raise SystemExit(1)  # through the finally that ends the job
    for number in _stop_signals():
        signal.signal(number, stop)
    # The frames alone go to stdout: anything printed here goes to stderr
    out = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    serve(timed_reader(sys.stdin.fileno(), LOST_AFTER_S), out)


if __name__ == "__main__":
    main()
