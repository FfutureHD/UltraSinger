"""The pretend PC of the tests of the conversion on another PC: a folder of this
computer with a small UltraSinger in it, and ssh a program that runs the command
it is given. A test module takes ``pc`` (and what else it needs) from here."""

import os
import shutil
import sys
from pathlib import Path

import pytest

import modules.remote_conversion as remote

SRC = Path(__file__).resolve().parents[2] / "src"

# The UltraSinger of the PC: writes what it was given into a song folder, as the real one names it
FAKE_ULTRASINGER = '''
import json, os, sys, time
def mark_log_levels(): pass
def main(argv):
    from modules.os_helper import create_folder, get_unused_song_output_dir
    value = lambda flag: argv[argv.index(flag) + 1]
    source, output, cache = value("-i"), value("-o"), value("--cache_folder")
    if "--fail" in argv:
        print("Error: no notes"); sys.exit(3)
    name = os.path.splitext(os.path.basename(source))[0]
    folder = get_unused_song_output_dir(os.path.join(output, name))
    create_folder(folder)
    if "--hang" in argv:
        os.system(f"sleep 300 & echo $! > {value('--hang')}")
        with open(value("--hang"), "a") as file:
            print(os.getpid(), os.path.dirname(output), file=file)
        time.sleep(300)
    os.makedirs(os.path.join(folder, "cover"))
    open(os.path.join(cache, "stem.wav"), "w").close()
    with open(os.path.join(folder, "cover", "c.bin"), "wb") as file:
        file.write(bytes(range(256)) * 3000)
    seen = {"argv": argv, "key": os.environ.get("LLM_API_KEY"), "files": {}}
    for root, _, names in os.walk(os.path.dirname(output)):
        for file in names:
            path = os.path.join(root, file)
            if not path.startswith(output) and not file.startswith(".lock"):
                seen["files"][os.path.relpath(path, os.path.dirname(output))] = os.path.getsize(path)
    with open("/proc/self/cmdline") as file:
        seen["cmdline"] = file.read()
    with open(os.path.join(folder, name + ".txt"), "w") as file:
        json.dump(seen, file)
    print(f"Creating UltraStar file {folder}/{name}.txt")
    sys.stderr.write("a\\rb\\n")
    sys.exit()
'''


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """The PC: its UltraSinger's folder, with ssh a program that runs the command here."""
    folder = tmp_path / "home" / "Ultra Singer"
    (folder / "src").mkdir(parents=True)
    shutil.copytree(SRC / "modules", folder / "src" / "modules", ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "src" / "UltraSinger.py").write_text(FAKE_ULTRASINGER, encoding="utf-8")
    shutil.copy(SRC.parent / "pyproject.toml", folder)
    python = folder / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    programs = tmp_path / "programs"
    programs.mkdir()
    ssh = programs / "ssh"
    # The command is the last argument; a login script that prints something is before it
    ssh.write_text('#!/bin/sh\necho "Welcome"\nfor last; do :; done\nexec sh -c "$last"\n', encoding="utf-8")
    ssh.chmod(0o755)
    smi = programs / "nvidia-smi"
    smi.write_text("#!/bin/sh\necho 1000, 16000\n", encoding="utf-8")
    smi.chmod(0o755)
    monkeypatch.setenv("PATH", f"{programs}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    for name in remote.KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return folder
