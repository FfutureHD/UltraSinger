"""Tests for tools/remote_benchmark.py — nothing connects to a PC: the queue is a small program
that keeps the jobs in a folder and runs their scripts here, in a home folder of their own, with
the real chart_benchmark.py, a stand-in for uv and one for UltraSinger."""

from __future__ import annotations

import functools
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import remote_benchmark as rb  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONFIG = {"queue": "queue-of-the-pc --quiet", "submit_options": "--line songs", "work_folder": "~/bench"}
NEEDED = ("bash", "git", "flock", "tar", "xz", "base64", "awk")
runs_scripts = pytest.mark.skipif(sys.platform == "win32" or not all(map(shutil.which, NEEDED)),
                                  reason="the scripts for the PC need bash and the usual programs of Linux")


def pc() -> rb.Pc:
    return rb.Pc(CONFIG)


# ── names, places and the private file ───────────────────────────────────────

def test_remote_paths_use_home_not_tilde():
    assert pc().path("runs", "full-set") == "$HOME/bench/runs/full-set"
    assert rb.remote_path("/data/bench/", "repo") == "/data/bench/repo"


@pytest.mark.parametrize("ref", ["-x", "a b", "a;rm", "$(x)", ""])
def test_bad_branch_names_are_refused(ref):
    with pytest.raises(rb.RemoteError):
        rb.check_ref(ref)


def test_labels():
    assert rb.check_label("my-step_1.0") == "my-step_1.0"
    assert rb.label_for("agent/s2-benchmarks") == "agent-s2-benchmarks"


@pytest.mark.parametrize("label", [".", "..", "a/b"])
def test_dot_and_path_labels_are_refused(label):
    with pytest.raises(rb.RemoteError):
        rb.check_label(label)


@pytest.mark.parametrize("value", ["0", "-3"])
def test_count_must_be_positive(value):
    with pytest.raises(SystemExit):
        rb.build_parser().parse_args(["run", "main", "--count", value])


@pytest.mark.parametrize("command", ["sample", "run main"])
def test_the_research_set_is_a_set(command):
    args = rb.build_parser().parse_args(command.split() + ["--set", "research-set"])
    assert args.set == "research-set"


def test_lookup_and_names_from_are_not_given_together(capsys):
    with pytest.raises(SystemExit):
        rb.main(["run", "agent/x", "--names-from", "older", "--lookup"])
    assert "not allowed with argument" in capsys.readouterr().err


def test_load_config_needs_the_queue_and_the_work_folder(tmp_path):
    path = tmp_path / "benchmark-pc.json"
    with pytest.raises(rb.RemoteError, match="not found"):
        rb.load_config(path)
    # the file of before says how to reach the PC over SSH: that is no way past the queue
    path.write_text(json.dumps({"ssh": "ssh x", "work_folder": "~/bench"}), encoding="utf-8")
    with pytest.raises(rb.RemoteError, match="'queue'"):
        rb.load_config(path)
    path.write_text(json.dumps(CONFIG), encoding="utf-8")
    assert rb.load_config(path) == CONFIG


def test_the_private_file_is_in_the_shared_git_folder(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    git = tmp_path / ".git"
    assert rb.config_path(tmp_path) == git / "benchmark-pc.json"
    (git / "agents").mkdir()
    (git / "agents" / "gpu.json").touch()
    assert rb.config_path(tmp_path) == git / "agents" / "gpu.json"  # where it was before
    (git / "benchmark-pc.json").touch()
    assert rb.config_path(tmp_path) == git / "benchmark-pc.json"


def test_the_reports_stay_outside_every_checkout(tmp_path, monkeypatch):
    main = tmp_path / "main"
    subprocess.run(["git", "init", "-q", str(main)], check=True)
    monkeypatch.setattr(rb, "git_folder", lambda: main / ".git")
    for inside in (ROOT / "reports", main / "reports"):
        with pytest.raises(rb.RemoteError, match="outside the repository"):
            rb._report_folder(inside)
        assert not inside.exists()
    assert rb.default_dest() == tmp_path / "UltraSinger-benchmark-reports"
    assert rb._report_folder(tmp_path / "reports").is_dir()


def test_cuda_install_script_picks_the_cu128_wheels_of_torch_2_8():
    """The RTX 50 series needs CUDA 12.8 builds; the benchmark's checkouts switch the index the same way."""
    install = (ROOT / "install" / "CUDA" / "linux_cuda_gpu.sh").read_text(encoding="utf-8")
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f"s|whl/cpu|whl/{rb.CUDA_INDEX}|" in install and rb.CUDA_INDEX == "cu128"
    assert '"torch==2.8.0"' in pyproject and "https://download.pytorch.org/whl/cpu" in pyproject


def test_the_stop_file_has_the_name_that_convert_looks_for():
    import chart_benchmark
    assert rb.STOP_FILE_ENV == chart_benchmark.STOP_FILE_ENV


def test_the_starting_run_is_the_one_of_the_baseline_page():
    page = (ROOT / "docs" / "benchmark-baseline.md").read_text(encoding="utf-8")
    assert re.search(rf"`{rb.START_RUNS['full-set']}`,\s+the\s+starting\s+run", page)


def test_the_hours_of_a_run():
    assert rb.run_hours(99, 2, lookup=False, cpu=False) == pytest.approx(2.0, abs=0.1)
    assert rb.run_hours(99, 2, lookup=True, cpu=False) == pytest.approx(5.15, abs=0.1)
    assert rb.run_hours(99, 4, lookup=False, cpu=False) == rb.run_hours(99, 2, lookup=False, cpu=False)
    assert rb.run_hours(13, 1, lookup=False, cpu=True) == pytest.approx(2.8, abs=0.1)


# ── the lines of a job ───────────────────────────────────────────────────────

def test_run_script_converts_and_evaluates_the_songs():
    script = rb.run_script(pc(), "cpu-set", "new", "--chart_style score")
    assert script.startswith('export HF_HOME="$HOME/bench/cache/huggingface" '
                             "HF_HUB_DOWNLOAD_TIMEOUT=60 HF_HUB_DISABLE_XET=1")
    lines = script.splitlines()[1:]
    # a command of its own: its exit code (75: go on later) ends the job
    assert lines[0].startswith("uv run python tools/chart_benchmark.py convert") and "--only $ids" in lines[0]
    assert not re.search(r"[|&]", lines[0])
    assert "--args='--chart_style score'" in lines[0]
    assert "evaluate" in lines[1] and "--label new" in lines[1]
    assert len(lines) == 2


def test_run_script_passes_the_options_of_convert_on():
    plain = rb.run_script(pc(), "cpu-set", "new", "")
    assert not re.search("--jobs|--choose-by-free-memory|--names-from|--pitch-from", plain)
    script = rb.run_script(pc(), "cpu-set", "new", "", names_from="older", jobs=3, choose_by_free_memory=True,
                           pitch_from="base")
    convert, evaluate = script.splitlines()[1:]
    assert "--jobs 3" in convert and "--choose-by-free-memory" in convert and "--names-from older" in convert
    assert "--pitch-from base" in evaluate


# ── the whole way, with a queue that runs the jobs here ──────────────────────

QUEUE = '''
import argparse, json, os, shlex, subprocess, sys
from pathlib import Path

HERE = Path(__file__).parent
p = argparse.ArgumentParser()
sub = p.add_subparsers(dest="command", required=True)
s = sub.add_parser("submit")
for name in ("line", "name", "mem", "hours", "cwd", "sh"):
    s.add_argument("--" + name, required=True)
s.add_argument("--grace")
for flag in ("gpu", "resumable", "knows-stop-file"):
    s.add_argument("--" + flag, action="store_true")
for name in ("wait", "log", "run"):
    sub.add_parser(name).add_argument("job", type=int)
args = p.parse_args()
if (HERE / "off").exists():
    sys.exit("the PC cannot be reached")
if args.command == "submit":
    job = len(list(HERE.glob("*.json"))) + 1
    (HERE / f"{job}.json").write_text(json.dumps(vars(args)))
    print(job)
    sys.exit()
job, log, stop, home = json.loads((HERE / f"{args.job}.json").read_text()), HERE / f"{args.job}.log", HERE / "stop", HERE / "home"
if args.command == "log":
    print(log.read_text(), end="")
elif args.command == "run" or not log.exists():  # (wait runs a job that has not run yet)
    with open(log, "a") as out:
        print("== start: " + shlex.join(["bash", "-c", job["sh"]]), file=out, flush=True)
        code = subprocess.run(["bash", "-c", job["sh"]], cwd=job["cwd"].replace("~", str(home)), stdout=out, stderr=out, env={
            **os.environ, "HOME": str(home), "PATH": f"{HERE / 'bin'}:{os.environ['PATH']}", "GPU_QUEUE_STOP_FILE": str(stop)}).returncode
        print(f"== end: {code}", file=out)
    stop.unlink(missing_ok=True)
    sys.exit(code if args.command == "run" else 0)
'''

UV = f'''#!/usr/bin/env bash
echo "$(basename "$PWD"): $*" >> "$HOME/uv.log"
[ ! -e "$HOME/no-network" ] || [ "$1" = run ] || exit 2
case "$1" in
sync) mkdir -p .venv ;;
run) [ "$3" != -c ] || exit 0; shift 2; exec "{sys.executable}" "$@" ;;
esac
'''

# Hands out the chart and the pitch track of the "PC"'s home; the queue wants the PC during the song in stop-during
ULTRASINGER = '''
import argparse, os, shutil
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("-i")
p.add_argument("-o")
args, _ = p.parse_known_args()
song = Path(args.i).stem
out = Path(args.o) / song
(out / "cache").mkdir(parents=True)
shutil.copy(Path.home() / "chart.txt", out / f"{song}.txt")
shutil.copy(Path.home() / "pitch.json", out / "cache" / "swiftf0_aligned_1.json")
wanted = Path.home() / "stop-during"
if wanted.exists() and wanted.read_text() in song:
    wanted.unlink()
    Path(os.environ["GPU_QUEUE_STOP_FILE"]).touch()
print("version 1")
'''


def _git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args], cwd=folder,
                          check=True, capture_output=True, encoding="utf-8").stdout.strip()


class PretendPc:
    """The queue's folder with the "PC"'s home in it, a repository to push to and a checkout of it."""

    def __init__(self, tmp_path: Path, monkeypatch):
        self.queue, self.home = tmp_path / "queue", tmp_path / "queue" / "home"
        self.bench = self.home / "bench"
        self.origin, self.laptop, self.dest = tmp_path / "origin", tmp_path / "laptop", tmp_path / "reports"
        (self.queue / "bin").mkdir(parents=True)
        self.bench.mkdir(parents=True)
        (self.queue / "q.py").write_text(QUEUE, encoding="utf-8")
        for name, text in {"uv": UV, "nvidia-smi": "#!/bin/sh\necho 1000, 16303\n"}.items():
            (self.queue / "bin" / name).write_text(text, encoding="utf-8")
            (self.queue / "bin" / name).chmod(0o755)
        self._songs()
        (self.origin / "tools").mkdir(parents=True)
        (self.origin / "src").mkdir()
        for name in ("chart_benchmark.py", "compare_ultrastar.py"):
            shutil.copy(ROOT / "tools" / name, self.origin / "tools")
        (self.origin / "pyproject.toml").write_text('url = "https://example.org/whl/cpu"\n', encoding="utf-8")
        _git(self.origin, "init", "-q", "-b", "main")
        self.push("main", ULTRASINGER)
        _git(self.origin, "branch", "agent/x")
        _git(tmp_path, "clone", "-q", str(self.origin), str(self.laptop))
        self.config = tmp_path / "benchmark-pc.json"
        self.config.write_text(json.dumps({**CONFIG, "queue": f'"{sys.executable}" "{self.queue / "q.py"}"'}), encoding="utf-8")
        for name in ("pushed_commit", "require_stop_file", "origin_url"):
            monkeypatch.setattr(rb, name, functools.partial(getattr(rb, name), repo=self.laptop))

    def _songs(self):
        """Two sets of three songs, whose reference charts are what the stand-in for UltraSinger makes."""
        notes = [f": {i * 4} 2 {60 + i % 3} la{i % 7} " for i in range(120)]
        chart = "\n".join(["#TITLE:Title", "#ARTIST:Artist", "#MP3:song.mp3", "#BPM:300", "#GAP:1000", *notes, "E"])
        (self.home / "chart.txt").write_text(chart, encoding="utf-8")
        times = np.arange(0, 26, 0.016)
        beats = (times - 1.0) * 300 * 4 / 60  # the pitch of the note that begins at or before each time
        midi = 60 + np.clip(beats // 4, 0, 119).astype(int) % 3
        (self.home / "pitch.json").write_text(json.dumps({
            "times": times.tolist(), "frequencies": (440 * 2 ** ((midi - 69) / 12)).tolist(),
            "confidence": [0.95] * len(times)}), encoding="utf-8")
        for name in ("full-set", "cpu-set"):
            songs = []
            for number in (1, 2, 3):
                folder = self.bench / "library" / name / f"Artist - Title {number}"
                folder.mkdir(parents=True)
                (folder / "song.mp3").write_bytes(b"x")
                (folder / "song.txt").write_text(chart.replace("Title", f"Title {number}"), encoding="utf-8")
                songs.append({"id": f"song_00{number}", "txt": str(folder / "song.txt"), "artist": "Artist",
                              "title": f"Title {number}", "media": str(folder / "song.mp3"), "audio": str(folder / "song.mp3")})
            (self.bench / "runs" / name).mkdir(parents=True)
            (self.bench / "runs" / name / "songs.json").write_text(json.dumps(songs), encoding="utf-8")

    def push(self, branch: str, ultrasinger: str) -> str:
        """A commit of UltraSinger on a branch of the origin."""
        if branch != "main":
            _git(self.origin, "checkout", "-q", branch)
        (self.origin / "src" / "UltraSinger.py").write_text(ultrasinger, encoding="utf-8")
        _git(self.origin, "add", "-A")
        _git(self.origin, "commit", "-q", "-m", "A change")
        return _git(self.origin, "rev-parse", "HEAD")

    def main(self, *argv: str) -> int:
        return rb.main(["--config", str(self.config), *argv])

    def job(self, number: int) -> dict:
        return json.loads((self.queue / f"{number}.json").read_text(encoding="utf-8"))

    def jobs(self) -> int:
        return len(list(self.queue.glob("*.json")))

    def run(self, number: int) -> int:
        """The queue starts a job, once more when it has stopped; its exit code."""
        return subprocess.run([sys.executable, str(self.queue / "q.py"), "run", str(number)], check=False).returncode

    def log(self, number: int) -> str:
        """What a job printed the last time, without the script that the queue notes at the start."""
        script = "== start: " + rb.shlex.join(["bash", "-c", self.job(number)["sh"]])
        return (self.queue / f"{number}.log").read_text(encoding="utf-8").split(script)[-1]

    def submit_and_run(self, *argv: str) -> int:
        assert self.main("run", *argv) == 0
        return self.run(self.jobs())

    def label(self, name: str, set_name: str = "full-set") -> Path:
        return self.bench / "runs" / set_name / "runs" / name

    def checkouts(self) -> set[str]:
        return {path.name for path in (self.bench / "checkouts").glob("*") if path.is_dir()}

    def uv(self) -> list[str]:
        file = self.home / "uv.log"
        return file.read_text(encoding="utf-8").splitlines() if file.exists() else []


@pytest.fixture
def pretend(tmp_path, monkeypatch) -> PretendPc:
    return PretendPc(tmp_path, monkeypatch)


@runs_scripts
class TestJobs:
    def test_a_run_is_one_job_that_the_queue_may_stop(self, pretend, capsys):
        assert pretend.main("run", "agent/x", "--label", "new", "--names-from", "older", "--jobs", "2") == 0
        assert pretend.jobs() == 1 and not (pretend.bench / "checkouts").exists()  # it waits for its turn
        job = pretend.job(1)
        assert job["gpu"] and job["resumable"] and job["knows_stop_file"]
        assert (job["line"], job["name"], job["cwd"]) == ("songs", "full-set-new", "~/bench")
        assert (job["mem"], job["hours"], job["grace"]) == ("10", "2.0", "15")
        out = capsys.readouterr().out
        assert "job 1:" in out and "fetch new --set full-set" in out

    def test_a_run_on_the_cpu_leaves_the_gpu_alone(self, pretend):
        assert pretend.main("run", "agent/x", "--set", "cpu-set", "--args=--force_cpu", "--count", "2") == 0
        job = pretend.job(1)
        assert not job["gpu"] and job["resumable"] and job["knows_stop_file"]
        assert (job["name"], job["mem"], job["hours"], job["grace"]) == ("cpu-set-agent-x", "7", "0.6", "30")
        assert "cuda.is_available" not in job["sh"] and "nvidia-smi" not in job["sh"]

    def test_a_stopped_run_goes_on_and_its_numbers_come_back(self, pretend, capsys):
        start_run = rb.START_RUNS["full-set"]
        assert pretend.submit_and_run("main", "--label", start_run) == 0
        assert "against the starting run" not in pretend.log(1)
        assert pretend.submit_and_run("main", "--label", "base", "--names-from", start_run) == 0
        repo_head = _git(pretend.bench / "repo", "rev-parse", "HEAD")
        first = pretend.push("agent/x", ULTRASINGER + "# another chart\n")

        (pretend.home / "stop-during").write_text("Title 2", encoding="utf-8")
        assert pretend.submit_and_run("agent/x", "--label", "new", "--baseline", "base") == 75
        assert "1 of 3 songs are missing" in pretend.log(3)
        assert not (pretend.bench / "runs" / "full-set" / "reports" / "new.json").exists()
        assert pretend.checkouts() == {"full-set-new"}
        # nothing to fetch yet
        capsys.readouterr()
        assert pretend.main("fetch", "new", "--dest", str(pretend.dest)) == 1
        assert "no report of new on the full-set" in capsys.readouterr().err

        # the branch moves on while the run waits: it goes on with its own commit, without the network
        pretend.push("agent/x", ULTRASINGER.replace("version 1", "version 2"))
        (pretend.home / "no-network").touch()
        shutil.move(pretend.origin, pretend.origin.with_name("moved"))
        assert pretend.run(3) == 0
        label = pretend.label("new")
        assert [(label / f"song_00{i}" / "log.txt").read_text(encoding="utf-8").strip() for i in (1, 2, 3)] == ["version 1"] * 3
        assert (label / "commit.txt").read_text(encoding="utf-8").strip() == first
        sessions = json.loads((label / "convert.json").read_text(encoding="utf-8"))
        assert [session["songs"] for session in sessions] == [2, 1]
        assert pretend.uv().count("full-set-new: sync --quiet --extra scoring") == 1
        # its checkout is gone, repo/ was not moved
        assert pretend.checkouts() == set()
        assert _git(pretend.bench / "repo", "rev-parse", "HEAD") == repo_head
        assert "new" not in _git(pretend.bench / "repo", "worktree", "list")

        assert pretend.main("fetch", "new", "--dest", str(pretend.dest)) == 0
        out = capsys.readouterr().out
        assert out.count("Average change per song") == 2 and "Warning" not in out  # each on the tracks of the other run
        assert re.search(r"^chart_agreement_pct +100\.00 +100\.00 +\+0\.00  \(3 of 3 songs\)$", out, re.M)
        assert {path.name for path in pretend.dest.iterdir()} == {
            "full-set-new.md", "full-set-new.json", "full-set-base-vs-new.txt", f"full-set-{start_run}-vs-new.txt"}
        report = json.loads((pretend.dest / "full-set-new.json").read_text(encoding="utf-8"))
        assert report["pitch_from"] == "base" and len(report["songs"]) == 3

    def test_one_label_on_two_sets(self, pretend):
        for number, (set_name, options) in enumerate({"full-set": [], "cpu-set": ["--args=--force_cpu"]}.items(), 1):
            (pretend.home / "stop-during").write_text("Title 1", encoding="utf-8")
            assert pretend.submit_and_run("agent/x", "--label", "new", "--set", set_name, *options) == 75
            assert len(pretend.checkouts()) == number
        assert pretend.checkouts() == {"full-set-new", "cpu-set-new"}
        assert pretend.run(1) == 0 and pretend.checkouts() == {"cpu-set-new"}
        assert pretend.run(2) == 0 and pretend.checkouts() == set()

    def test_the_songs_are_named_as_the_baseline_did(self, pretend):
        assert pretend.submit_and_run("main", "--label", "base") == 0
        assert pretend.submit_and_run("agent/x", "--label", "a", "--baseline", "base", "--count", "1") == 0
        assert pretend.submit_and_run("agent/x", "--label", "b", "--baseline", "base", "--count", "1", "--lookup") == 0
        assert pretend.submit_and_run("agent/x", "--label", "c", "--baseline", "base", "--count", "1", "--names-from", "a") == 0
        named = [json.loads((pretend.label(name) / "song_001" / "result.json").read_text(encoding="utf-8"))["names_from"]
                 for name in "abc"]
        assert named == ["base", None, "a"]
        assert not (pretend.label("a") / "song_002").exists()  # --count
        assert float(pretend.job(3)["hours"]) >= float(pretend.job(2)["hours"])  # lookups take longer

    @pytest.mark.parametrize("argv, message", [
        (["--baseline", "base"], "no report and runs of base"),
        (["--names-from", "older"], "no runs of older"),
        (["--set", "research-set"], "no research-set sample"),
    ])
    def test_what_is_missing_ends_the_job_before_the_checkout(self, pretend, argv, message):
        assert pretend.submit_and_run("agent/x", "--label", "new", *argv) == 1
        assert message in pretend.log(1)
        assert pretend.uv() == [] and not pretend.checkouts() and not pretend.label("new").exists()

    def test_a_label_keeps_to_one_commit(self, pretend):
        assert pretend.submit_and_run("agent/x", "--label", "new", "--count", "1") == 0
        assert pretend.submit_and_run("agent/x", "--label", "new") == 0  # the same commit: the missing songs
        before = pretend.uv()
        pretend.push("agent/x", ULTRASINGER + "# another chart\n")
        assert pretend.submit_and_run("agent/x", "--label", "new") == 1
        assert "new has songs of another commit" in pretend.log(3) and pretend.uv() == before
        # a label without a song yet may be taken by another commit
        shutil.rmtree(pretend.label("new"))
        pretend.label("new").mkdir()
        assert pretend.submit_and_run("agent/x", "--label", "new") == 0

    def test_a_checkout_that_was_not_finished_is_made_again(self, pretend):
        (pretend.home / "no-network").touch()
        assert pretend.submit_and_run("agent/x", "--label", "new") == 2
        assert pretend.checkouts() == {"full-set-new"} and not list(pretend.label("new").glob("song_*"))
        (pretend.home / "no-network").unlink()
        assert pretend.submit_and_run("agent/x", "--label", "new") == 0
        assert pretend.checkouts() == set()

    def test_a_kill_while_the_checkout_is_made_or_removed(self, pretend):
        (pretend.home / "stop-during").write_text("Title 1", encoding="utf-8")
        assert pretend.submit_and_run("agent/x", "--label", "new") == 75
        checkout = pretend.bench / "checkouts" / "full-set-new"
        # git holds a worktree locked while it makes it; the folder is not there yet, or not whole
        _git(pretend.bench / "repo", "worktree", "lock", str(checkout))
        shutil.rmtree(checkout)
        assert pretend.run(1) == 0 and pretend.checkouts() == set()
        # removed in part only: the job starts again and must not take what is left for a checkout
        assert pretend.main("run", "agent/x", "--label", "new") == 0
        flock = pretend.queue / "bin" / "flock"
        flock.write_text(f'#!/bin/sh\n[ "$1" = 9 ] && exec {shutil.which("flock")} 9\n'
                         'rm -r "$HOME/bench/checkouts/full-set-new/tools"; kill -9 $PPID\n', encoding="utf-8")
        flock.chmod(0o755)
        assert pretend.run(2) not in (0, 75) and pretend.checkouts() == {"full-set-new"}
        flock.unlink()
        assert pretend.run(2) == 0 and pretend.checkouts() == set()

    def test_the_checkout_has_the_cuda_wheels(self, pretend):
        (pretend.home / "stop-during").write_text("Title 1", encoding="utf-8")
        assert pretend.submit_and_run("agent/x", "--label", "new") == 75
        checkout = pretend.bench / "checkouts" / "full-set-new"
        assert "whl/cu128" in (checkout / "pyproject.toml").read_text(encoding="utf-8")
        steps = [line.split(": ")[1] for line in pretend.uv()]
        assert steps[:2] == ["lock --quiet", "sync --quiet --extra scoring"] and "run python -c" in steps[2]

    def test_a_pc_without_the_starting_run_says_so(self, pretend):
        assert pretend.submit_and_run("agent/x", "--label", "new") == 0
        assert f"no starting run {rb.START_RUNS['full-set']} on the PC" in pretend.log(1)

    def test_the_songs_of_a_set_are_picked_once(self, pretend):
        songs = pretend.bench / "runs" / "full-set" / "songs.json"
        songs.unlink()
        assert pretend.main("sample") == 0 and pretend.run(1) == 0
        assert len(json.loads(songs.read_text(encoding="utf-8"))) == 3 and pretend.checkouts() == set()
        assert pretend.main("sample") == 0 and pretend.run(2) != 0
        assert pretend.main("sample", "--resample") == 0 and pretend.run(3) == 0

    def test_refused_before_a_job_is_made(self, pretend, capsys):
        text = (pretend.origin / "tools" / "chart_benchmark.py").read_text(encoding="utf-8")
        (pretend.origin / "tools" / "chart_benchmark.py").write_text(text.replace(rb.STOP_FILE_ENV, "X"), encoding="utf-8")
        pretend.push("agent/x", ULTRASINGER + "# of before\n")
        for argv, message in ((["agent/x"], "merge main into the branch first"),
                              (["agent/y"], "origin has no agent/y"),
                              (["main", "--label", "a", "--baseline", "a"], "a is the label of this run and of the one")):
            assert pretend.main("run", *argv) == 1
            assert message in capsys.readouterr().err
        assert pretend.main("fetch", "new", "--dest", str(ROOT / "reports")) == 1
        assert "outside the repository" in capsys.readouterr().err
        assert pretend.jobs() == 0

    def test_a_queue_that_does_not_answer(self, pretend, capfd):
        (pretend.queue / "off").touch()
        assert pretend.main("run", "main") == 1
        err = capfd.readouterr().err
        assert "the PC cannot be reached" in err and "the queue's command returned 1 (submit)" in err
        pretend.config.write_text(json.dumps({**CONFIG, "queue": "no-such-queue"}), encoding="utf-8")
        assert pretend.main("run", "main") == 1
        assert "cannot be started" in capfd.readouterr().err

    def test_a_commit_is_found_by_its_short_name(self, pretend):
        commit = _git(pretend.laptop, "rev-parse", "HEAD")
        assert rb.pushed_commit(commit[:8]) == rb.pushed_commit("main") == rb.pushed_commit(commit) == commit


@pytest.mark.parametrize("log", ["", "== start: bash -c 'echo '\"'\"'== report files'\"'\"''\nno report\n",
                                 "== report files\nAAAA\n== report files end\n", "== report files\nA\n== report files end\n"])
def test_a_log_without_whole_reports(tmp_path, log):
    with pytest.raises(rb.RemoteError, match="brought no report|came back broken"):
        rb.fetch_report(log, "full-set", tmp_path)
