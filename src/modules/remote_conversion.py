"""The conversion on another PC (--remote_host): this computer's side.

One SSH connection carries the whole job. The command it runs starts
``modules.remote_conversion_host`` in the UltraSinger that is installed on the
PC; the options, the keys and the files go to it over stdin, the console lines
and the finished song folder come back over stdout, both as frames (see
``write_frame``). So no key and no file name is ever part of a command line,
and the end of the connection, however it comes, is what tells the PC to stop.

This module loads no PyTorch: what needs it is imported where it is used.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path, PurePosixPath
from typing import IO, Any

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted, gold_highlighted, red_highlighted
from modules.errors import (
    PC_BUSY,
    PC_LOST,
    PC_NOT_SET_UP,
    PC_UNREACHABLE,
    MissingToolError,
    RemotePcError,
    UltraSingerError,
    UsageError,
)
from modules.options import ON_PC_ITS_OWN, ON_PC_UPLOADED, OPTION_BY_FLAG, given_options
from modules.os_helper import get_unused_song_output_dir
from modules.progress import ProgressReporter

# --- what both sides know

PROTOCOL = 1
# Comes before the first frame: what a login script prints on the PC is before it
MAGIC = b"\nULTRASINGER-REMOTE-%d\n" % PROTOCOL
_HEADER = struct.Struct(">cI")  # the kind of a frame and the length of its content
MAX_FRAME_BYTES = 64 * 1024 * 1024
CHUNK_BYTES = 256 * 1024

HELLO = b"H"  # PC: its version and its GPU (JSON)
JOB = b"J"  # to the PC: options, keys, names (JSON); back: the job folder (JSON)
FILE = b"F"  # the path and the size of a file (JSON), its content follows in DATA frames
DATA = b"D"
START = b"S"  # to the PC: every file is there, convert
ALIVE = b"A"  # to the PC, every ALIVE_EVERY_S: this computer is still there
LOG = b"L"  # PC: output of the conversion
ERROR = b"E"  # PC: it could not do the job (JSON)
END = b"X"  # PC: the exit code of the conversion (JSON); nothing follows

ALIVE_EVERY_S = 10.0
# Without a frame for so long, the PC gives the job up
LOST_AFTER_S = 60.0

# The keys the CLI reads from its environment: they go to the PC with the job
KEY_VARIABLES = ("ULTRASINGER_MODEL_TOKEN", "LLM_API_KEY", "HF_TOKEN", "ULTRASINGER_REMOTE_STT_API_KEY",
                 "ULTRASINGER_REMOTE_STT_GEMINI_API_KEY", "ULTRASINGER_YT_PO_TOKEN")

# The folders of a job on the PC
INPUT_FOLDER = "in"
OPTIONS_FOLDER = "options"
OUTPUT_FOLDER = "out"
CACHE_FOLDER = "cache"

# More of the GPU's memory in use than this: something else runs on it
MAX_GPU_USED_PCT = 50.0


class ConnectionLost(Exception):
    """The connection ended in the middle of the job."""


def write_frame(stream: IO[bytes], kind: bytes, content: bytes = b"") -> None:
    """A frame: its kind (one byte), the length of its content (four) and the content."""
    stream.write(_HEADER.pack(kind, len(content)) + content)
    stream.flush()


def write_json(stream: IO[bytes], kind: bytes, value: Any) -> None:
    # (ASCII, so a lone surrogate of a file name on Windows goes through)
    write_frame(stream, kind, json.dumps(value).encode("ascii"))


def read_frame(read: Callable[[int], bytes]) -> tuple[bytes, bytes]:
    """The next frame, from a ``read`` that returns less than asked for only at the end.

    Raises:
        ConnectionLost: There is none.
    """
    header = read(_HEADER.size)
    if len(header) < _HEADER.size:
        raise ConnectionLost()
    kind, length = _HEADER.unpack(header)
    if length > MAX_FRAME_BYTES:
        raise ConnectionLost()
    content = read(length)
    if len(content) < length:
        raise ConnectionLost()
    return kind, content


def send_file(stream: IO[bytes], path: str, local_path: str, sent: Callable[[int], None] = lambda size: None) -> None:
    """A file as frames, under the name ``path`` (with "/")."""
    with open(local_path, "rb") as file:
        size = os.fstat(file.fileno()).st_size
        write_json(stream, FILE, {"path": path, "size": size})
        left = size
        while left:
            chunk = file.read(min(CHUNK_BYTES, left))
            if not chunk:
                raise OSError(f"{local_path} became shorter while it was read")
            write_frame(stream, DATA, chunk)
            left -= len(chunk)
            sent(len(chunk))


def receive_file(read: Callable[[int], bytes], info: dict, folder: Path,
                 received: Callable[[int], None] = lambda size: None) -> None:
    """The content of the file whose FILE frame is ``info``, written below ``folder``."""
    target = path_below(folder, info["path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    left = info["size"]
    with open(target, "xb") as file:
        while left > 0:
            kind, content = read_frame(read)
            if kind != DATA or len(content) > left:
                raise ConnectionLost()
            file.write(content)
            left -= len(content)
            received(len(content))


def is_safe_path(path: str) -> bool:
    """Whether a relative path with "/" stays in its folder, on Windows too."""
    parts = path.split("/")
    return not ("\\" in path or "\0" in path or any(part in ("", ".", "..") for part in parts)
                or (sys.platform == "win32" and ":" in path))


def path_below(folder: Path, path: str) -> Path:
    """The file ``path`` of the other side in ``folder``; never one outside of it."""
    if not is_safe_path(path):
        raise OSError(f"the file name {path!r} cannot be used here")
    return folder.joinpath(*path.split("/"))


def checkout_commit(root: Path) -> str | None:
    """The commit of an UltraSinger that is a git checkout, else None."""
    if not (root / ".git").exists():
        return None
    try:
        out = subprocess.run(["git", "rev-parse", "--short=10", "HEAD"], cwd=root, capture_output=True, text=True,
                             timeout=10, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None if out.returncode == 0 else None


# --- this computer

# (Windows would open a console window for a program the GUI's subprocess starts)
_NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# The exit codes of the command on the PC, for what it does not find there
_NO_ULTRASINGER, _NO_ENVIRONMENT, _TOO_OLD = 91, 92, 93

# Fixed; the folder is its only argument. "~" is the home folder on the PC.
_PC_COMMAND = (
    'case "$1" in "~") d=$HOME;; "~/"*) d=$HOME/${1#"~/"};; *) d=$1;; esac; '
    f'cd "$d" 2>/dev/null && [ -f src/UltraSinger.py ] || exit {_NO_ULTRASINGER}; '
    f'[ -x .venv/bin/python ] || exit {_NO_ENVIRONMENT}; '
    f'[ -f src/modules/remote_conversion_host.py ] || exit {_TOO_OLD}; '
    'cd src && export PYTHONUTF8=1 && exec ../.venv/bin/python -m modules.remote_conversion_host'
)


def _error(text: str, exit_code: int | None = None, short: str = "") -> RemotePcError:
    return RemotePcError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {text}", exit_code, short)


def _note(text: str) -> None:
    _print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} {text}\n")


def _print(text: str) -> None:
    """``text`` to the console, also one that cannot show all of its characters."""
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    sys.stdout.write(text.encode(encoding, "replace").decode(encoding))
    sys.stdout.flush()


def ssh_command(host: str, folder: str) -> list[str]:
    """The command that starts the PC's side."""
    ssh = shutil.which("ssh")
    if ssh is None:
        raise MissingToolError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} {blue_highlighted('ssh')} was not "
                               "found: --remote_host needs the OpenSSH client")
    # BatchMode: an error instead of a question that nobody can answer; the
    # host key is checked as the user's SSH configuration says
    return [ssh, "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=4", "-o", "ClearAllForwardings=yes", "--", host,
            f"sh -c {shlex.quote(_PC_COMMAND)} sh {shlex.quote(folder)}"]


def check_host(host: str) -> str:
    if host.startswith("-") or not host or re.search(r"[\s\x00-\x1f]", host):
        raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} --remote_host needs user@host or a name of "
                         f"the SSH configuration, got {blue_highlighted(host)}")
    return host


def connection_error(host: str, folder: str, exit_code: int | None, stderr: str) -> RemotePcError:
    """Why the PC's side did not start: by the exit code of ssh and what it said."""
    pc = blue_highlighted(host)
    where = f"{blue_highlighted(folder)} on {pc}"
    if exit_code == _NO_ULTRASINGER:
        return _error(f"there is no UltraSinger in {where}: install it there, or give its folder with --remote_folder",
                      PC_NOT_SET_UP, "no UltraSinger in its folder")
    if exit_code == _NO_ENVIRONMENT:
        return _error(f"the UltraSinger in {where} has no Python environment (.venv): run its install script there",
                      PC_NOT_SET_UP, "UltraSinger is not installed there")
    if exit_code == _TOO_OLD:
        return _error(f"the UltraSinger in {where} is too old to convert for another computer: update it",
                      PC_NOT_SET_UP, "its UltraSinger is too old")
    said = stderr.lower()
    if "host identification has changed" in said:
        return _error(f"the host key of {pc} is not the one this computer knows. If the PC was not set up anew, "
                      "something else may answer in its place. Otherwise remove the old key with "
                      f"{blue_highlighted('ssh-keygen -R <host>')}", PC_NOT_SET_UP, "another host key than before")
    if "host key verification failed" in said:
        return _error(f"the host key of {pc} is not known here: connect once with {blue_highlighted(f'ssh {host}')} "
                      "and confirm it", PC_NOT_SET_UP, "its host key is not known")
    if "permission denied" in said or "too many authentication failures" in said:
        return _error(f"{pc} refused the login: it has to work without a password (an SSH key; try "
                      f"{blue_highlighted(f'ssh {host}')})", PC_NOT_SET_UP, "it refused the login")
    if re.search(r"could not resolve|timed out|refused|no route to host|unreachable|host is down", said):
        return _error(f"{pc} cannot be reached: is it switched on, on the network, and does its SSH server run?",
                      PC_UNREACHABLE, "cannot be reached")
    last = stderr.strip().splitlines()[-1:] or [f"ssh ended with {exit_code}"]
    return _error(f"the connection to {pc} failed: {last[0]}", PC_UNREACHABLE, "the connection failed")


class PcConnection:
    """The connection to the PC's side; closing it ends the job there. The PC
    has answered (``hello``) once the ``with`` block begins; ``stop`` ends the
    wait for it from another thread. ``said`` gets what ssh says."""

    hello: dict

    def __init__(self, host: str, folder: str, said: Callable[[str], None] | None = None):
        self.host, self.folder, self._said = check_host(host), folder, said or _print
        self._stderr: list[str] = []
        self._closed = threading.Event()
        self._process = subprocess.Popen(ssh_command(host, folder), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
        assert self._process.stdin and self._process.stdout
        self.stdin, self.stdout = self._process.stdin, self._process.stdout
        self._stderr_reader = threading.Thread(target=self._read_stderr, daemon=True)
        self._stderr_reader.start()

    def __enter__(self) -> "PcConnection":
        try:
            self.hello = self._read_hello()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def _read_stderr(self) -> None:
        # Shown at once: ssh may ask for something there (e.g. to confirm the login in a browser)
        assert self._process.stderr
        for raw in self._process.stderr:
            line = raw.decode("utf-8", "replace").rstrip()
            if line:
                self._stderr.append(line)
                if not self._closed.is_set():  # (that it was ended from here is no news)
                    self._said(f"[ssh] {line}\n")

    def _read_hello(self) -> dict:
        seen = b""
        while not seen.endswith(MAGIC):
            byte = self.stdout.read(1)
            if not byte:
                exit_code = self._process.wait()
                self._stderr_reader.join(timeout=5)
                raise connection_error(self.host, self.folder, exit_code, "\n".join(self._stderr))
            seen = (seen + byte)[-len(MAGIC):]
        kind, content = self.read()
        if kind != HELLO:
            raise self.lost()
        return json.loads(content)

    def lost(self) -> RemotePcError:
        return _error(f"the connection to {blue_highlighted(self.host)} ended before the song was finished. "
                      "The PC stops the conversion; start it again", PC_LOST, "the connection was lost")

    def read(self) -> tuple[bytes, bytes]:
        """The next frame; an ERROR of the PC is raised."""
        try:
            kind, content = read_frame(self.stdout.read)
        except (ConnectionLost, OSError):
            raise self.lost() from None
        if kind == ERROR:
            raise _error(f"{blue_highlighted(self.host)}: {json.loads(content)['message']}")
        return kind, content

    def keep_alive(self) -> None:
        """Tell the PC from now on that this computer is still there."""
        def beat():
            while not self._closed.wait(ALIVE_EVERY_S):
                try:
                    write_frame(self.stdin, ALIVE)
                except (OSError, ValueError):
                    return
        threading.Thread(target=beat, daemon=True).start()

    def has_ended(self) -> bool:
        """Whether the connection ended (soon after a write to it failed)."""
        try:
            self._process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            return False
        return True

    def stop(self) -> None:
        """End ssh: a read of the PC's answer sees the end of the connection."""
        self._closed.set()
        if self._process.poll() is None:
            self._process.terminate()

    def close(self) -> None:
        self._closed.set()
        # Ends ssh at once rather than closing its stdin first: that could wait for a
        # beat that a dead connection holds up. The PC sees its stdin end either way.
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        for stream in (self.stdin, self.stdout):
            try:
                stream.close()
            except OSError:
                pass


def check_pc(hello: dict, host: str, version: str, needs_gpu: bool) -> str:
    """Whether the PC can convert for this computer, by what it says of itself;
    returns what is worth a note ("" for nothing).

    Raises:
        RemotePcError: It has another version, or its GPU is in use (``needs_gpu``).
    """
    pc = blue_highlighted(host)
    if hello.get("version") != version:
        raise _error(f"{pc} has UltraSinger {blue_highlighted(str(hello.get('version')))}, this computer "
                     f"{blue_highlighted(version)}: bring both to the same version", PC_NOT_SET_UP,
                     f"it has version {hello.get('version')}, not {version}")
    used = hello.get("gpu_used_pct")
    if needs_gpu and used is not None and used > MAX_GPU_USED_PCT:
        raise _error(f"the GPU of {pc} is in use ({used:.0f}% of its memory). Try again later, or convert anyway "
                     f"with {blue_highlighted('--remote_ignore_gpu_use')}", PC_BUSY,
                     f"graphics card in use ({used:.0f} %)")
    here, there = checkout_commit(Path(__file__).resolve().parents[2]), hello.get("commit")
    if here and there and here != there:
        return f"the UltraSinger on {pc} is another state of version {version} ({there}, here {here})"
    return ""


@dataclass
class Job:
    """What goes to the PC. A path there is written as ``{"path": <path in the job folder>}``."""

    arguments: list = field(default_factory=list)
    uploads: list[tuple[str, str]] = field(default_factory=list)  # (path in the job folder, file here)
    shown: list[tuple[str, str]] = field(default_factory=list)  # (path in the job folder, what it is here)

    def upload(self, path: str, local_path: str) -> None:
        """A file, or the files of a folder, as ``path`` in the job folder."""
        if not os.path.isdir(local_path):
            self.uploads.append((path, local_path))
            return
        for folder, folders, names in os.walk(local_path):
            folders[:] = sorted(name for name in folders if name != "__pycache__")
            for name in sorted(names):
                local = os.path.join(folder, name)
                if not os.path.isfile(local):
                    _note(f"{blue_highlighted(local)} is not uploaded: it is no file, or a link to nothing")
                    continue
                self.uploads.append((f"{path}/{Path(local).relative_to(local_path).as_posix()}", local))


def _chart_files(chart: str) -> list[str]:
    """The files an UltraStar .txt names (audio, cover, background, video)
    that lie in its folder, as it names them."""
    from modules.Ultrastar.ultrastar_parser import header_tag, read_chart_lines
    names = []
    for line in read_chart_lines(chart):
        if header_tag(line) in ("MP3", "AUDIO", "COVER", "BACKGROUND", "VIDEO"):
            name = line.partition(":")[2].rstrip("\n")
            if name and name not in names and os.path.isfile(os.path.join(os.path.dirname(chart), name)):
                names.append(name)
    return names


def prepare_job(argv: list[str], settings, input_is_link: bool) -> Job:
    """The job for the command line ``argv``: its options as the PC gets them (see
    ``Option.on_pc``) and the files that go with them."""
    from modules.lyrics_sources import default_sources_dir, sidecar_lyrics_file
    job = Job()

    # The input keeps its name: artist and title may come from it
    source = settings.input_file_path
    if input_is_link:
        job.arguments += ["-i", source]
    else:
        if not os.path.isfile(source):
            raise UltraSingerError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} the input "
                                   f"{blue_highlighted(source)} was not found")
        remote_input = f"{INPUT_FOLDER}/{os.path.basename(source)}"
        beside = {}
        if source.lower().endswith(".txt"):
            for name in _chart_files(source):
                if is_safe_path(name):
                    beside[name] = os.path.join(os.path.dirname(source), name)
                else:
                    _note(f"{blue_highlighted(name)}, which the chart names, is not uploaded: only files in "
                          "the folder of the chart are, named with / between folders")
        elif lyrics := sidecar_lyrics_file(source):
            beside[os.path.basename(lyrics)] = lyrics
        beside.pop(os.path.basename(source), None)
        for path, local in ((remote_input, source), *((f"{INPUT_FOLDER}/{name}", file)
                                                      for name, file in beside.items())):
            job.upload(path, local)
            job.shown.append((path, local))
        job.arguments += ["-i", {"path": remote_input}]
    job.arguments += ["-o", {"path": OUTPUT_FOLDER}, "--cache_folder", {"path": CACHE_FOLDER}]
    job.shown.append((OUTPUT_FOLDER, os.path.abspath(settings.output_folder_path)))

    given = given_options(argv)
    own_sources = default_sources_dir()
    if not settings.lyrics_sources_dir and own_sources.is_dir() and any(own_sources.iterdir()):
        given.append((OPTION_BY_FLAG["--lyrics_sources_dir"], str(own_sources)))
    for option, value in given:
        if option.on_pc == ON_PC_UPLOADED and value and os.path.exists(value):
            path = f"{OPTIONS_FOLDER}/{len(job.shown)}/{os.path.basename(os.path.abspath(value))}"
            job.upload(path, value)
            job.shown.append((path, value))
            job.arguments += [option.flag, {"path": path}]
        elif option.on_pc is None or option.on_pc == ON_PC_UPLOADED:
            # (a file that is not there, or the name of a model: the conversion says what it makes of it)
            job.arguments += [option.flag] if value is None else [option.flag, value]
        elif value and (option.on_pc == ON_PC_ITS_OWN or option.flag == "--cache_folder"):
            _note(f"{option.flag} is not used: the PC takes its own")
    return job


class LogPrinter:
    """Prints the output of the conversion line by line, its paths as those of this computer."""

    def __init__(self, job_folder: str, shown: list[tuple[str, str]]):
        paths = {f"{job_folder}/{path}": local for path, local in shown}
        # The longest first; a path ends where its name does ("out" is not in "output")
        found = "|".join(re.escape(path) for path in sorted(paths, key=len, reverse=True))
        self._paths, self._pattern = paths, re.compile(f"(?:{found})(?!\\w)")
        self._rest = b""

    def feed(self, output: bytes) -> None:
        *lines, self._rest = re.split(rb"(?<=[\r\n])", self._rest + output)
        self._show(b"".join(lines))

    def end(self) -> None:
        self._show(self._rest + (b"\n" if self._rest else b""))
        self._rest = b""

    def _show(self, output: bytes) -> None:
        if output:
            text = output.decode("utf-8", "replace")
            _print(self._pattern.sub(lambda match: self._paths[match[0]], text))


def _megabytes(size: int) -> str:
    return f"{size / 1e6:.1f} MB"


def _transfer(label: str, total: int) -> Callable[[int], None]:
    """Reports the progress of a transfer of ``total`` bytes, in kB."""
    progress, done = ProgressReporter(label, max(1, total // 1000)), 0

    def moved(size: int) -> None:
        nonlocal done
        done += size
        progress.update(done // 1000)
    return moved


def _send_job(pc: PcConnection, job: Job, output_folder: str) -> str:
    """Hand the job over; returns its folder on the PC."""
    total = sum(os.path.getsize(local) for _, local in job.uploads)
    # The names of the folders that are here, so the PC names the song's folder as a local run would
    taken = sorted(entry.name for entry in os.scandir(output_folder) if entry.is_dir())
    write_json(pc.stdin, JOB, {
        "arguments": job.arguments, "taken": taken,
        "keys": {name: os.environ[name] for name in KEY_VARIABLES if os.environ.get(name)},
    })
    kind, content = pc.read()
    if kind != JOB:
        raise pc.lost()
    if job.uploads:
        _print(f"{ULTRASINGER_HEAD} Uploading {len(job.uploads)} file(s), {_megabytes(total)}\n")
    sent = _transfer("Upload in kB", total)
    for path, local in job.uploads:
        send_file(pc.stdin, path, local, sent)
    write_frame(pc.stdin, START)
    return json.loads(content)["folder"]


# In the folder of a copy that is not complete: only such a folder is ever removed
_INCOMPLETE = ".incomplete"
_COPY_PREFIX = ".ultrasinger-"


def _remove_left_copies(output_folder: str) -> None:
    """Remove what a run that was killed while it copied a song back left a day ago or earlier."""
    for folder in Path(output_folder).glob(f"{_COPY_PREFIX}*"):
        try:
            if time.time() - (folder / _INCOMPLETE).stat().st_mtime > 24 * 3600:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue  # a complete one, or gone


def _receive_result(pc: PcConnection, log: LogPrinter, folder: Path) -> int:
    """Print the output of the conversion and write the files of the finished song
    into ``folder`` (made with the first one); returns the exit code."""
    while True:
        kind, content = pc.read()
        if kind == LOG:
            log.feed(content)
        elif kind == FILE:
            log.end()
            info = json.loads(content)
            folder.mkdir(exist_ok=True)
            (folder / _INCOMPLETE).touch()
            _print(f"{ULTRASINGER_HEAD} Copying back {blue_highlighted(PurePosixPath(info['path']).name)}, "
                   f"{_megabytes(info['size'])}\n")
            try:
                receive_file(pc.stdout.read, info, folder, _transfer("Copied kB", info["size"]))
            except ConnectionLost:
                raise pc.lost() from None
        elif kind == END:
            log.end()
            return int(json.loads(content)["exit_code"])
        else:
            raise pc.lost()


def _tried_again(change: Callable[[], None]) -> None:
    """Make a change to new files; again for a moment when a program (a virus
    scanner on Windows) still holds one of them."""
    for wait in (0.2, 0.5, 1.0, 2.0):
        try:
            return change()
        except PermissionError:
            time.sleep(wait)
    return change()


def _put_in_place(received: Path, output_folder: str) -> None:
    """Move the finished song folder into the output folder, never over one that is there.
    A song that cannot be moved stays in ``received``: the PC no longer has it."""
    with contextlib.suppress(OSError):
        _tried_again(lambda: (received / _INCOMPLETE).unlink(missing_ok=True))
    songs = sorted(entry for entry in received.iterdir() if entry.is_dir()) if received.is_dir() else []
    if not songs:
        raise _error("the PC finished without a song folder")
    for song in songs:
        wanted = os.path.join(output_folder, song.name)
        target = get_unused_song_output_dir(wanted)
        try:
            _tried_again(partial(os.rename, song, target))
        except OSError as error:
            raise _error(f"the finished song could not be moved to {blue_highlighted(target)} ({error}). "
                         f"It is in {blue_highlighted(str(song))}") from error
        if target != wanted:
            # Made here in the meantime, or a name that differs only in its case. The
            # GUI takes the song's folder from a line with this wording
            _note(f"{blue_highlighted(wanted)} is there already")
            _print(f"{ULTRASINGER_HEAD} Creating output folder. -> {target}\n")
        _print(f"{ULTRASINGER_HEAD} Song folder: {blue_highlighted(target)}\n")
    shutil.rmtree(received, ignore_errors=True)


def _signal_name(number: int) -> str:
    try:
        return signal.Signals(number).name
    except ValueError:  # (of the PC, not known on Windows)
        return "SIGKILL" if number == 9 else f"signal {number}"


@contextlib.contextmanager
def _handling(number: int, handler) -> Iterator[None]:
    """The signal ``number`` goes to ``handler`` meanwhile."""
    if threading.current_thread() is not threading.main_thread():
        yield  # only the main thread may set it
        return
    before = signal.signal(number, handler)
    try:
        yield
    finally:
        signal.signal(number, before)


def _cleaning_up_when_ended() -> contextlib.AbstractContextManager[None]:
    """SIGTERM, with which the GUI cancels, ends the run through its ``finally``."""
    def end(*_):
        raise SystemExit(1)
    return _handling(signal.SIGTERM, end)


@contextlib.contextmanager
def _cancelled_by_ctrl_c() -> Iterator[None]:
    """Ctrl+C ends the run with a line instead of a traceback; the end of the connection stops the PC."""
    try:
        yield
    except KeyboardInterrupt:
        raise UltraSingerError(f"\n{ULTRASINGER_HEAD} Cancelled: the PC stops the conversion and removes what it "
                               "has of the song", exit_code=130) from None


def convert_on_pc(argv: list[str], settings, input_is_link: bool) -> None:
    """Convert the song of the command line ``argv`` (read into ``settings``) on
    the PC of --remote_host and put its song folder into the output folder.

    Raises:
        UltraSingerError: It did not come to a finished song; of a conversion
            that failed on the PC with its exit code (its output says why).
    """
    host = check_host(settings.remote_host)
    if settings.interactive_mode:
        raise UsageError(f"{ULTRASINGER_HEAD} {red_highlighted('Error:')} --interactive cannot be used with "
                         "--remote_host: give the options on the command line")
    with _cancelled_by_ctrl_c():
        job = prepare_job(argv, settings, input_is_link)
    output_folder = os.path.abspath(settings.output_folder_path)

    _print(f"{ULTRASINGER_HEAD} Converting on {blue_highlighted(host)}\n")
    # (in this order: the connection is closed before the line says the run is cancelled)
    with _cancelled_by_ctrl_c(), _cleaning_up_when_ended(), PcConnection(host, settings.remote_folder) as pc:
        if note := check_pc(pc.hello, host, settings.APP_VERSION,
                            needs_gpu=not (settings.force_cpu or settings.remote_ignore_gpu_use)):
            _note(note)
        received, complete = None, False
        try:
            os.makedirs(output_folder, exist_ok=True)
            _remove_left_copies(output_folder)
            try:
                job_folder = _send_job(pc, job, output_folder)
            except OSError:
                if not pc.has_ended():
                    raise
                while True:  # the PC gave up: its last frame says why
                    pc.read()
            pc.keep_alive()
            # In the output folder, so that the finished folder is only renamed; made with the
            # first file, as the GUI's cancel leaves no time to remove it
            received = Path(output_folder, f"{_COPY_PREFIX}{secrets.token_hex(4)}")
            exit_code = _receive_result(pc, LogPrinter(job_folder, job.shown), received)
            if exit_code < 0:
                raise _error(f"the conversion on {blue_highlighted(host)} was ended by {_signal_name(-exit_code)}"
                             + (": most likely the PC ran out of memory" if exit_code == -9 else ""))
            if exit_code:
                raise UltraSingerError(exit_code=exit_code)
            # A cancel now would leave the finished song in the hidden folder: the move is quickly done
            with _handling(signal.SIGINT, signal.SIG_IGN), _handling(signal.SIGTERM, signal.SIG_IGN):
                complete = True
                _put_in_place(received, output_folder)
        except OSError as error:
            raise _error(f"the song could not be converted on {blue_highlighted(host)}: {error}") from error
        finally:
            if received is not None and not complete:
                shutil.rmtree(received, ignore_errors=True)
