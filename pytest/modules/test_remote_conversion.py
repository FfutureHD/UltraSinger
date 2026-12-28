"""The conversion on another PC (modules/remote_conversion.py and its side on
the PC, remote_conversion_host.py). The PC is a folder of this computer with a
small UltraSinger in it, and ssh a program that runs the command it is given."""

import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import modules.remote_conversion as remote
from modules import lyrics_sources
from modules.errors import MissingToolError, RemotePcError, UltraSingerError, UsageError
from src.UltraSinger import init_settings, main

SRC = Path(__file__).resolve().parents[2] / "src"
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="the PC's side runs on Linux")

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


def _jobs(tmp_path) -> list:
    root = tmp_path / "cache" / "ultrasinger" / "remote"
    return list(root.iterdir()) if root.exists() else []


def _convert(*argv: str) -> None:
    argv = [*argv, "--remote_host", "me@pc", "--remote_folder", "~/Ultra Singer"]
    settings = init_settings(argv)
    remote.convert_on_pc(argv, settings, settings.input_file_path.startswith("http"))


def _seen(folder: Path) -> dict:
    import json
    return json.loads(next(folder.glob("*.txt")).read_text(encoding="utf-8"))


@linux_only
class TestWholeJob:
    def test_a_file_comes_back_as_a_song_folder(self, pc, tmp_path, monkeypatch, capsys):
        monkeypatch.setenv("LLM_API_KEY", "secret-key")
        song = tmp_path / "Zoë Quillfeather - Paper Lantern 'live' 日本.mp3"
        song.write_bytes(b"x" * 700_000)
        song.with_suffix(".lrc").write_text("[00:01.00]one\n[00:02.00]two\n", encoding="utf-8")
        output = tmp_path / "my songs"
        _convert("-i", str(song), "-o", str(output), "--hf_token", "hf_secret", "--octave", "-1")

        folder = output / song.stem
        assert [entry.name for entry in output.iterdir()] == [song.stem]  # nothing temporary is left
        assert (folder / "cover" / "c.bin").read_bytes() == bytes(range(256)) * 3000
        seen = _seen(folder)
        assert seen["files"] == {f"in/{song.name}": 700_000, f"in/{song.stem}.lrc": song.with_suffix(".lrc").stat().st_size,
                                 "cache/stem.wav": 0}
        assert seen["key"] == "secret-key"
        assert seen["argv"][-4:] == ["--hf_token", "hf_secret", "--octave", "-1"]
        assert not any(flag.startswith("--remote") for flag in seen["argv"])
        assert "secret" not in seen["cmdline"]
        assert _jobs(tmp_path) == []
        # The console shows the paths of this computer
        out = capsys.readouterr().out
        assert f"Creating UltraStar file {folder}/{song.stem}.txt\n" in out
        assert "a\rb\n" in out
        assert "Welcome" not in out

    def test_a_song_folder_that_is_there_stays(self, pc, tmp_path, capsys):
        (tmp_path / "a.mp3").write_bytes(b"x")
        output = tmp_path / "output"
        (output / "a").mkdir(parents=True)
        (output / "a" / "mine.txt").write_text("mine", encoding="utf-8")
        _convert("-i", str(tmp_path / "a.mp3"))
        assert sorted(entry.name for entry in output.iterdir()) == ["a", "a (1)"]
        assert [file.name for file in (output / "a").iterdir()] == ["mine.txt"]
        # The GUI opens the folder of this line
        assert f"Creating UltraStar file {output}/a (1)/a.txt" in capsys.readouterr().out

    def test_a_chart_with_the_files_it_names(self, pc, tmp_path, capsys):
        folder = tmp_path / "chart"
        (folder / "art").mkdir(parents=True)
        (folder / "art" / "c.jpg").write_bytes(b"jpg")
        (folder / "s.ogg").write_bytes(b"ogg")
        (tmp_path / "v.mp4").write_bytes(b"mp4")
        (folder / "s.txt").write_text("#TITLE:s\n#MP3:s.ogg\n#COVER:art/c.jpg\n#VIDEO:../v.mp4\n#BACKGROUND:no.jpg\n",
                                      encoding="utf-8")
        _convert("-i", str(folder / "s.txt"), "-o", str(tmp_path / "out"))
        assert set(_seen(tmp_path / "out" / "s")["files"]) == {"in/s.txt", "in/s.ogg", "in/art/c.jpg", "cache/stem.wav"}
        assert "v.mp4" in capsys.readouterr().out

    def test_the_exit_code_of_a_conversion_that_failed(self, pc, tmp_path, monkeypatch, capsys):
        (tmp_path / "a.mp3").write_bytes(b"x")
        prepare = remote.prepare_job

        def failing(*args):
            job = prepare(*args)
            job.arguments.append("--fail")
            return job
        monkeypatch.setattr(remote, "prepare_job", failing)
        with pytest.raises(UltraSingerError) as error:
            _convert("-i", str(tmp_path / "a.mp3"), "-o", str(tmp_path / "out"))
        assert (error.value.exit_code, error.value.message) == (3, "")
        assert "Error: no notes" in capsys.readouterr().out
        assert list((tmp_path / "out").iterdir()) == [] and _jobs(tmp_path) == []

    def test_a_conversion_that_was_killed_says_so(self, pc, tmp_path):
        """E.g. by the kernel, when the memory of the PC was used up: it prints nothing itself."""
        (tmp_path / "a.mp3").write_bytes(b"x")
        fake = pc / "src" / "UltraSinger.py"
        fake.write_text(FAKE_ULTRASINGER.replace('if "--fail" in argv:', "os.kill(os.getpid(), 9)\n    if False:"),
                        encoding="utf-8")
        with pytest.raises(RemotePcError, match="SIGKILL: most likely the PC ran out of memory") as error:
            _convert("-i", str(tmp_path / "a.mp3"))
        assert error.value.exit_code == 1

    def test_a_song_that_cannot_be_moved_is_kept(self, pc, tmp_path, monkeypatch):
        (tmp_path / "a.mp3").write_bytes(b"x")

        def refused(*_):
            raise PermissionError("held by a virus scanner")
        monkeypatch.setattr(remote.os, "rename", refused)
        monkeypatch.setattr(remote.time, "sleep", lambda seconds: None)
        with pytest.raises(RemotePcError, match="could not be moved") as error:
            _convert("-i", str(tmp_path / "a.mp3"))
        kept, = (tmp_path / "output").glob(".ultrasinger-*/a")
        assert str(kept) in error.value.message and (kept / "a.txt").is_file()
        # and no later run removes it
        os.utime(kept.parent, (1, 1))
        remote._remove_left_copies(str(tmp_path / "output"))
        assert kept.is_dir()

    @pytest.mark.parametrize("sent", [signal.SIGINT, signal.SIGTERM])
    def test_a_cancel_while_the_song_is_moved_costs_no_song(self, pc, tmp_path, monkeypatch, sent):
        (tmp_path / "a.mp3").write_bytes(b"x")
        rename = os.rename

        def cancelled(source, target):
            signal.raise_signal(sent)
            rename(source, target)
        monkeypatch.setattr(remote.os, "rename", cancelled)
        _convert("-i", str(tmp_path / "a.mp3"))
        assert [entry.name for entry in (tmp_path / "output").iterdir()] == ["a"]

    def test_a_marker_that_is_held_costs_no_song(self, pc, tmp_path, monkeypatch):
        (tmp_path / "a.mp3").write_bytes(b"x")
        unlink = Path.unlink

        def held(path, missing_ok=False):
            if path.name == ".incomplete":
                raise PermissionError("held")
            unlink(path, missing_ok)
        monkeypatch.setattr(Path, "unlink", held)
        monkeypatch.setattr(remote.time, "sleep", lambda seconds: None)
        _convert("-i", str(tmp_path / "a.mp3"))
        assert (tmp_path / "output" / "a" / "a.txt").is_file()

    def test_a_copy_that_was_cut_off_is_removed_later(self, tmp_path):
        old, new = tmp_path / ".ultrasinger-1", tmp_path / ".ultrasinger-2"
        for folder in (old, new):
            folder.mkdir()
            (folder / ".incomplete").touch()
        os.utime(old / ".incomplete", (1, 1))
        remote._remove_left_copies(str(tmp_path))
        assert not old.exists() and new.exists()

    @pytest.mark.parametrize("sent, to_group", [(signal.SIGTERM, False), (signal.SIGKILL, False),
                                                (signal.SIGINT, False), (signal.SIGINT, True)])
    def test_a_killed_laptop_leaves_nothing_on_the_pc(self, pc, tmp_path, sent, to_group):
        """Only the laptop's process is killed: the PC sees nothing but the end of its stdin.
        Ctrl+C in a terminal reaches ssh too (``to_group``)."""
        (tmp_path / "a.mp3").write_bytes(b"x")
        note = tmp_path / "running"
        code = ("import signal, sys; sys.path[:0] = [{src!r}]\n"
                "signal.signal(signal.SIGINT, signal.default_int_handler)\n"  # (ignored in a background job)
                "import modules.remote_conversion as remote\n"
                "from modules.errors import UltraSingerError\n"
                "class S:\n"
                "    input_file_path, output_folder_path = {song!r}, {out!r}\n"
                "    remote_host, remote_folder, lyrics_sources_dir = 'pc', '~/Ultra Singer', 'none'\n"
                "    interactive_mode = remote_ignore_gpu_use = False; force_cpu = True\n"
                "    APP_VERSION = remote_version = {version!r}\n"
                "prepare = remote.prepare_job\n"
                "def hanging(*args):\n"
                "    job = prepare(*args); job.arguments += ['--hang', {note!r}]; return job\n"
                "remote.prepare_job = hanging\n"
                "try:\n"
                "    remote.convert_on_pc([], S, False)\n"
                "except UltraSingerError as error:\n"
                "    print(error.message); sys.exit(error.exit_code)\n").format(
            src=str(SRC), song=str(tmp_path / "a.mp3"), out=str(tmp_path / "out"), note=str(note),
            version=_version())
        laptop = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  start_new_session=True)
        try:
            _wait(lambda: note.exists() and len(note.read_text().split()) == 3)
            child, conversion, folder = note.read_text().split()
            assert Path(folder).is_dir()
            assert list((tmp_path / "out").iterdir()) == []  # nor on the laptop, however it ends
            if to_group:
                os.killpg(laptop.pid, sent)
            else:
                laptop.send_signal(sent)
            out, err = (text.decode("utf-8", "replace") for text in laptop.communicate(timeout=10))
            if sent == signal.SIGINT:
                assert laptop.returncode == 130 and "Cancelled: the PC stops" in out
                assert "Traceback" not in out + err and "ended before" not in out
            _wait(lambda: not Path(folder).exists())
            _wait(lambda: not _runs(int(child)) and not _runs(int(conversion)))
        finally:
            laptop.kill()
            laptop.wait()

    def test_a_silent_connection_ends_the_job(self, tmp_path):
        """A network that is gone closes nothing: no sign of life for a while ends the job as well."""
        from modules.remote_conversion_host import timed_reader
        reading, writing = os.pipe()
        try:
            read = timed_reader(reading, 0.1)
            os.write(writing, b"ab")
            assert read(2) == b"ab"
            with pytest.raises(remote.ConnectionLost):
                read(1)
        finally:
            os.close(reading)
            os.close(writing)

    def test_the_folder_of_a_job_that_is_gone_is_removed(self, tmp_path):
        from modules import remote_conversion_host as host
        old, running, new = (tmp_path / name for name in ("old", "running", "new"))
        for folder in (old, running, new):
            folder.mkdir()
        import fcntl
        with open(running / ".lock", "wb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for folder in (old, running):
                os.utime(folder, (1, 1))
            (old / ".lock").touch()
            os.utime(old, (1, 1))
            host.remove_left_folders(tmp_path)
        assert sorted(folder.name for folder in tmp_path.iterdir()) == ["new", "running"]

    def test_another_version_is_named(self, pc, tmp_path):
        (tmp_path / "a.mp3").write_bytes(b"x")
        project = pc / "pyproject.toml"
        project.write_text(re.sub(r'(?m)^version = ".*"', 'version = "0.0.1"', project.read_text(encoding="utf-8")),
                           encoding="utf-8")
        with pytest.raises(RemotePcError, match=r"0\.0\.1.*" + re.escape(_version())):
            _convert("-i", str(tmp_path / "a.mp3"))

    def test_a_gpu_in_use(self, pc, tmp_path, monkeypatch):
        (tmp_path / "a.mp3").write_bytes(b"x")
        (tmp_path / "programs" / "nvidia-smi").write_text("#!/bin/sh\necho 15000, 16000\n", encoding="utf-8")
        with pytest.raises(RemotePcError, match="94%.*--remote_ignore_gpu_use"):
            _convert("-i", str(tmp_path / "a.mp3"))
        _convert("-i", str(tmp_path / "a.mp3"), "--remote_ignore_gpu_use")
        assert (tmp_path / "output" / "a").is_dir()
        _convert("-i", str(tmp_path / "a.mp3"), "--force_cpu")  # does not need the GPU
        assert (tmp_path / "output" / "a (1)").is_dir()

    @pytest.mark.parametrize("missing, message", [
        ("src/UltraSinger.py", "there is no UltraSinger"), (".venv/bin/python", "no Python environment"),
        ("src/modules/remote_conversion_host.py", "too old")])
    def test_what_is_missing_on_the_pc(self, pc, tmp_path, missing, message):
        (tmp_path / "a.mp3").write_bytes(b"x")
        (pc / missing).unlink()
        with pytest.raises(RemotePcError, match=message):
            _convert("-i", str(tmp_path / "a.mp3"))

    def test_an_error_of_the_pc_while_uploading(self, pc, tmp_path):
        (tmp_path / "a.mp3").write_bytes(b"x" * 5_000_000)
        (tmp_path / "cache").write_text("no folder", encoding="utf-8")
        with pytest.raises(RemotePcError, match="Not a directory|exists"):
            _convert("-i", str(tmp_path / "a.mp3"))

    def test_main_converts_there_and_checks_nothing_here(self, pc, tmp_path, monkeypatch):
        import src.UltraSinger as us
        monkeypatch.setattr(us, "check_requirements", lambda settings: pytest.fail("checked here"))
        (tmp_path / "a.mp3").write_bytes(b"x")
        with pytest.raises(SystemExit) as end:
            main(["-i", str(tmp_path / "a.mp3"), "--remote_host", "pc", "--remote_folder", str(pc)])
        assert not end.value.code
        assert (tmp_path / "output" / "a" / "a.txt").is_file()


def _version() -> str:
    from Settings import Settings
    return Settings.APP_VERSION


def _wait(condition) -> None:
    end = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.05)


def _runs(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


class TestJob:
    def _job(self, argv: list[str], link: bool = False) -> remote.Job:
        return remote.prepare_job(argv, init_settings(argv), link)

    def test_a_link_uploads_nothing(self):
        job = self._job(["-i", "https://example.org/v?a=1&b=2", "-o", "out"], link=True)
        assert job.uploads == []
        assert job.arguments == ["-i", "https://example.org/v?a=1&b=2", "-o", {"path": "out"},
                                 "--cache_folder", {"path": "cache"}]

    def test_options_that_name_files(self, tmp_path, capsys):
        song, lyrics, cookies = (tmp_path / name for name in ("a.mp3", "my words.txt", "cookies.txt"))
        for file in (song, lyrics, cookies):
            file.write_text("x", encoding="utf-8")
        align = tmp_path / "align"
        (align / "sub").mkdir(parents=True)
        (align / "__pycache__").mkdir()
        (align / "sub" / "model.bin").write_text("x", encoding="utf-8")
        (align / "__pycache__" / "x.pyc").write_text("x", encoding="utf-8")
        if sys.platform != "win32":
            (align / "gone").symlink_to(tmp_path / "nowhere")
        job = self._job(["-i", str(song), "--lyrics_file", str(lyrics), "--cookiefile", str(cookies),
                         "--whisper_align_model", str(align), "--ffmpeg", "C:\\ffmpeg", "--cache_folder", "D:\\cache",
                         "--segmentation_model", "not-there.npz", "--plot"])
        paths = [path for path, _ in job.uploads]
        assert paths[0] == "in/a.mp3"
        assert [path.split("/", 2)[2] for path in paths[1:]] == ["my words.txt", "cookies.txt", "align/sub/model.bin"]
        flags = [argument for argument in job.arguments if isinstance(argument, str)]
        # (a file that is not there: the conversion says so, as it does here)
        assert flags == ["-i", "-o", "--cache_folder", "--lyrics_file", "--cookiefile", "--whisper_align_model",
                         "--segmentation_model", "not-there.npz", "--plot"]
        assert "--ffmpeg is not used" in capsys.readouterr().out

    def test_the_name_of_an_align_model_stays_a_name(self, tmp_path):
        (tmp_path / "a.mp3").write_text("x", encoding="utf-8")
        job = self._job(["-i", str(tmp_path / "a.mp3"), "--whisper_align_model", "org/model"])
        assert job.arguments[-2:] == ["--whisper_align_model", "org/model"]

    def test_the_lyrics_sources_of_the_settings_folder(self, tmp_path):
        folder = lyrics_sources.default_sources_dir()
        folder.mkdir(parents=True)
        argv = ["-i", "https://example.org/v"]
        assert self._job(argv, link=True).uploads == []  # none in it
        (folder / "mine.py").write_text("def find_lyrics(*_): pass\n", encoding="utf-8")
        job = self._job(argv, link=True)
        assert [local for _, local in job.uploads] == [str(folder / "mine.py")]
        assert job.arguments[-2] == "--lyrics_sources_dir"

    def test_a_missing_input(self, tmp_path):
        with pytest.raises(UltraSingerError, match="was not found"):
            self._job(["-i", str(tmp_path / "no.mp3")])


class TestHost:
    @pytest.mark.parametrize("host", ["-oProxyCommand=x", "me@pc now", "", "pc\n"])
    def test_a_host_that_is_none(self, host):
        with pytest.raises(UsageError):
            remote.check_host(host)

    def test_not_with_the_interactive_mode(self):
        argv = ["--interactive", "--remote_host", "pc"]
        with pytest.raises(UsageError, match="--interactive"):
            remote.convert_on_pc(argv, init_settings(argv), False)

    def test_without_ssh(self, monkeypatch):
        monkeypatch.setattr(remote.shutil, "which", lambda name: None)
        with pytest.raises(MissingToolError):
            remote.ssh_command("pc", "~")

    def test_the_command_asks_nothing_and_ends_its_options(self, monkeypatch):
        monkeypatch.setattr(remote.shutil, "which", lambda name: name)
        command = remote.ssh_command("me@pc", "~/it's here")
        assert "BatchMode=yes" in command and command[-3:-1] == ["--", "me@pc"]
        assert not any("StrictHostKeyChecking" in part for part in command)

    @pytest.mark.parametrize("said, message", [
        ("ssh: connect to host pc port 22: Connection timed out", "cannot be reached"),
        ("ssh: Could not resolve hostname pc: Name or service not known", "cannot be reached"),
        ("me@pc: Permission denied (publickey,password).", "refused the login"),
        ("Host key verification failed.", "is not known here"),
        ("@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nHost key verification failed.", "ssh-keygen -R"),
        ("something else", "something else"), ("", "ended with 255")])
    def test_an_error_of_its_own_for_each(self, said, message):
        assert message in remote.connection_error("pc", "~", 255, said).message


class TestFrames:
    @pytest.mark.parametrize("path", ["../a", "a/../../b", "/etc/x", "a//b", "a\\b", "", ".", "a\0"])
    def test_no_file_outside_of_the_folder(self, path, tmp_path):
        with pytest.raises(OSError):
            remote.path_below(tmp_path, path)

    def test_a_path_becomes_that_of_this_computer(self, capsys):
        log = remote.LogPrinter("/j/1", [("out", "C:\\Songs"), ("in/a.mp3", "D:\\a.mp3"), ("in/a.mp3.txt", "D:\\t")])
        log.feed("read /j/1/in/a.mp3. é /j/1/in/a.mp3.txt\n/j/1/output /j/1/ou".encode())
        log.feed(b"t/A - B/x.txt")
        assert capsys.readouterr().out == "read D:\\a.mp3. é D:\\t\n"
        log.end()
        assert capsys.readouterr().out == "/j/1/output C:\\Songs/A - B/x.txt\n"

    def test_neither_side_loads_pytorch(self):
        code = ("import sys, modules.remote_conversion_host; "
                "sys.exit(any(name in sys.modules for name in ('torch', 'librosa', 'numpy')))")
        assert subprocess.run([sys.executable, "-c", code], cwd=SRC, timeout=60).returncode == 0
