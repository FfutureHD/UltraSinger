"""A process that converts songs one after the other, for ``chart_benchmark.py convert --worker``.

It imports PyTorch and UltraSinger once and converts what it is asked to, so the
models that stay loaded for the rest of a process (SwiftF0, the segmentation and
the pitch context model) are loaded once, not for every song. Not a user's tool:
the protocol is one JSON object per line.

    stdin   {"argv": [UltraSinger's command line without the program], "log": "path"}
    stdout  {"ready": true} when UltraSinger is imported, then for each request
            {"returncode": n}, as ``python src/UltraSinger.py`` would have ended

What the conversion prints (both its streams, also what libraries and programs it
starts write to the process's own) goes to the file ``log``. A conversion that
fails ends with ``returncode`` != 0, and the caller starts the worker again: what a
failed conversion leaves in the process is not trusted.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import logging
import os
import signal
import sys
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MODULE_ENV = "ULTRASINGER_CONVERT_MODULE"


def _text_stream(fd: int) -> io.TextIOWrapper:
    return io.TextIOWrapper(os.fdopen(fd, "wb", closefd=False), encoding="utf-8", errors="replace",
                            line_buffering=True)


@contextlib.contextmanager
def _output_to(log_path: str, idle: int):
    """The process's stdout and stderr (the file descriptors, so what a program started by
    the conversion writes too) go to ``log_path``; ``idle`` takes them back after."""
    with open(log_path, "wb") as log:
        for fd in (1, 2):
            os.dup2(log.fileno(), fd)
        out, err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = _text_stream(1), _text_stream(2)
        try:
            yield
        finally:
            for stream in (sys.stdout, sys.stderr):
                with contextlib.suppress(Exception):
                    stream.flush()
            sys.stdout, sys.stderr = out, err
            for fd in (1, 2):
                os.dup2(idle, fd)


@contextlib.contextmanager
def _log_levels():
    """UltraSinger's ``mark_log_levels`` for this conversion's stderr: its handler keeps the
    stream it was made with, so each conversion gets its own."""
    modules_logger = logging.getLogger("modules")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    modules_logger.addHandler(handler)
    modules_logger.propagate = False
    try:
        yield
    finally:
        modules_logger.removeHandler(handler)


def convert_one(ultrasinger, argv: list[str]) -> int:
    """``python src/UltraSinger.py *argv``: the exit code, the traceback printed
    of an error that was not UltraSinger's own."""
    try:
        with _log_levels():
            return ultrasinger.convert(argv) or 0
    except SystemExit as exit_:  # ``-h`` or an option parser's error
        code = exit_.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    except Exception:  # noqa: BLE001 - what Python prints of an uncaught error, and its exit code
        traceback.print_exc()
        return 1


def serve(requests, replies, ultrasinger, idle: int) -> None:
    """Convert what ``requests`` (lines of JSON) ask for until they end."""
    for line in requests:
        if not line.strip():
            continue
        request = json.loads(line)
        with _output_to(request["log"], idle):
            returncode = convert_one(ultrasinger, request["argv"])
        replies.write(json.dumps({"returncode": returncode}) + "\n")
        replies.flush()


def main() -> int:
    # A Ctrl-C ends the worker as it ends a conversion of its own (the caller reads the signal)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    # The protocol has its own descriptors: a conversion (and a program it starts) must not
    # read the requests or write into the replies
    requests = os.fdopen(os.dup(0), "r", encoding="utf-8")
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.chdir(REPO)
    sys.path.insert(0, str(REPO / "src"))
    # The module that converts is UltraSinger's (imports PyTorch, which is what the worker
    # keeps); the tests of the worker name a stand-in. Its import errors reach the caller
    # through stderr, which is the caller's own until the first conversion
    ultrasinger = importlib.import_module(os.environ.get(MODULE_ENV, "UltraSinger"))
    idle = os.open(os.devnull, os.O_WRONLY)
    for fd in (1, 2):
        os.dup2(idle, fd)
    devnull_in = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull_in, 0)

    replies.write(json.dumps({"ready": True}) + "\n")
    replies.flush()
    serve(requests, replies, ultrasinger, idle)
    return 0


if __name__ == "__main__":
    sys.exit(main())
