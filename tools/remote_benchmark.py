"""Run the chart benchmark on the GPU PC, through its job queue, and bring the numbers back.

The PC is used through the command of a job queue only: a run is one job, which the
queue starts when the PC is free and may stop between two songs and start again. The
command and the work folder on the PC are read from ``.git/benchmark-pc.json``, which
is never committed (docs/chart-benchmark.md says what is in it). Everything on the PC
lives in the work folder: ``library/`` (the sets, see docs/benchmark-library.md),
``runs/<set>/`` (one chart_benchmark work directory per set), ``repo/`` (a clone of this
repository) and ``checkouts/<set>-<label>/`` (the checkout of a run, of ``repo/``, gone
when the run is done). Nothing else is touched.

Commands:
    sync BRANCH            fetch the branch into repo/ and set up its environment (CUDA wheels)
    sample SET             pick the songs of library/SET into runs/SET (once per set)
    run BRANCH --label L   submit a run: its checkout, convert + evaluate, compare
    fetch LABEL            copy the overall numbers of a run that is done back

Examples:
    python tools/remote_benchmark.py run main --label baseline --set full-set --count 3
    python tools/remote_benchmark.py run agent/my-step --label my-step --baseline baseline --count 3
    python tools/remote_benchmark.py fetch my-step

Only the overall reports come back (medians and anonymous song IDs, no song
names, no audio), into a folder outside the repository.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

CONFIG_NAME = "benchmark-pc.json"
OLD_CONFIG = "agents/gpu.json"  # its place before the runs went through a queue
DEFAULT_SET = "full-set"
# The GPU is the owner's everyday GPU: do not start when more of its memory than this is in use.
DEFAULT_MAX_GPU_USED_PCT = 50.0
# the PyTorch index of install/CUDA/linux_cuda_gpu.sh; torch 2.8 needs it for the RTX 50 series
CUDA_INDEX = "cu128"
# The sets and their songs (docs/benchmark-baseline.md), for the hours a run is announced with
SET_SONGS = {"cpu-set": 13, "full-set": 99, "research-set": 14}
SETS = tuple(SET_SONGS)
# The run that stays the same when newer baselines come (docs/benchmark-baseline.md): every run of
# its set is compared with it too. Another one is the owner's decision.
START_RUNS = {"full-set": "main-b3d2742"}
# What a run is announced with: the memory (RAM) of one song at a time, the minutes a song takes
# (on the GPU half of it with two at once) and what comes before and after the songs
GPU_JOB_GB, CPU_JOB_GB = 5, 7
SONG_MINUTES, LOOKUP_SONG_MINUTES, CPU_SONG_MINUTES = 2.2, 6.0, 12.0
AROUND_HOURS = 0.2
# Minutes until the songs in progress have ended, when the queue asks a run to stop
GRACE_MINUTES, CPU_GRACE_MINUTES = 15, 30
# What the tool of an older branch does not know (chart_benchmark.STOP_FILE_ENV)
STOP_FILE_ENV = "GPU_QUEUE_STOP_FILE"
REPORTS_BEGIN, REPORTS_END = "== report files", "== report files end"


class RemoteError(Exception):
    """A step on the PC failed or must not start; the message says why."""


# ---------------------------------------------------------------------------
def _git(*args: str, repo: Path = REPO) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, encoding="utf-8", errors="replace")


def git_folder(repo: Path = REPO) -> Path:
    """The shared git folder, the same for every worktree."""
    out = _git("rev-parse", "--path-format=absolute", "--git-common-dir", repo=repo)
    if out.returncode != 0:
        raise RemoteError("not inside a git checkout: pass --config")
    return Path(out.stdout.strip())


def config_path(repo: Path = REPO) -> Path:
    """benchmark-pc.json in the shared git folder; where there is none, the file of before."""
    folder = git_folder(repo)
    path, old = folder / CONFIG_NAME, folder / OLD_CONFIG
    return old if old.exists() and not path.exists() else path


def load_config(path: Path) -> dict:
    if not path.exists():
        raise RemoteError(f"{path} not found: it names the queue of the GPU PC (docs/chart-benchmark.md)")
    config = json.loads(path.read_text(encoding="utf-8"))
    for key in ("queue", "work_folder"):
        if not config.get(key):
            raise RemoteError(f"{path} has no {key!r} (docs/chart-benchmark.md)")
    return config


def remote_path(work_folder: str, *parts: str) -> str:
    """A path on the PC for a shell script: ``~`` becomes ``$HOME`` (double-quoted, not expanded by ``~``)."""
    path = "/".join([work_folder.rstrip("/"), *parts])
    if path.startswith("~/"):
        path = "$HOME/" + path[2:]
    return path


def _check_name(value: str, what: str, pattern: str) -> str:
    if not re.fullmatch(pattern, value):
        raise RemoteError(f"invalid {what} {value!r}")
    return value


def check_label(label: str) -> str:
    if not label.strip("."):
        raise RemoteError(f"invalid label {label!r}")
    return _check_name(label, "label", r"[A-Za-z0-9._-]+")


def check_ref(ref: str) -> str:
    """A branch name or commit: no option, no shell syntax."""
    if ref.startswith("-"):
        raise RemoteError(f"invalid branch {ref!r}")
    return _check_name(ref, "branch", r"[A-Za-z0-9._/-]+")


def label_for(ref: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", ref).strip("-")


class Pc:
    """The GPU PC, reached by the command of its job queue only: what runs there is a bash script, as a job."""

    def __init__(self, config: dict):
        self.queue = [os.path.expanduser(part) for part in shlex.split(config["queue"])]
        self.submit_options = shlex.split(config.get("submit_options") or "")
        self.work = config["work_folder"]

    def path(self, *parts: str) -> str:
        return remote_path(self.work, *parts)

    def _queue(self, *args: str) -> str:
        """What the queue's command prints; its errors go to the terminal as they are."""
        try:
            out = subprocess.run([*self.queue, *args], stdout=subprocess.PIPE, encoding="utf-8", errors="replace")
        except OSError as exc:
            raise RemoteError(f"the queue's command cannot be started: {exc}") from None
        if out.returncode != 0:
            raise RemoteError(f"the queue's command returned {out.returncode} ({args[0]})")
        return out.stdout

    def submit(self, name: str, script: str, mem_gb: float, hours: float, *options: str) -> int:
        """Put a bash script in line, a failing line of which ends it (``set -e``); the number of its job."""
        out = self._queue("submit", *self.submit_options, "--name", name, "--mem", f"{mem_gb:g}", "--hours",
                          f"{hours:.1f}", *options, "--cwd", self.work, "--sh", "set -euo pipefail\n" + script)
        number = re.search(r"\d+", out)
        if not number:
            raise RemoteError(f"the queue's command gave no job number: {out.strip()!r}")
        return int(number.group())

    def wait(self, job: int) -> str:
        """Wait until a job has ended, done or not; its log."""
        self._queue("wait", str(job))
        return self._queue("log", str(job))


# ---------------------------------------------------------------------------
def pushed_commit(ref: str, repo: Path = REPO) -> str:
    """The full commit of a pushed branch (or of a commit), fetched into this checkout too. A run gets
    the commit, not the branch: that may move while the run waits in line or between two of its pieces."""
    if re.fullmatch(r"[0-9a-f]{7,40}", ref):  # a remote gives commits by their full name only
        ref = _git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", repo=repo).stdout.strip() or ref
    out = _git("fetch", "--quiet", "origin", ref, repo=repo)
    if out.returncode != 0:
        raise RemoteError(f"origin has no {ref}, push it first:\n{out.stderr.strip()}")
    return _git("rev-parse", "FETCH_HEAD", repo=repo).stdout.strip()


def require_stop_file(commit: str, repo: Path = REPO) -> None:
    """The commit's own ``convert`` runs on the PC: one that does not look for the queue's stop file
    would lose the songs in progress whenever the queue needs the PC."""
    tool_text = _git("show", f"{commit}:tools/chart_benchmark.py", repo=repo).stdout
    if STOP_FILE_ENV not in tool_text:
        raise RemoteError(f"the chart_benchmark.py of {commit[:7]} does not know the queue's stop file: "
                          "merge main into the branch first")


def environment_script(gpu: bool) -> str:
    """Build the environment of the checkout in the current folder, with the CUDA wheels: the PyTorch
    index is switched to CUDA like install/CUDA/linux_cuda_gpu.sh does (in pyproject.toml and uv.lock)."""
    script = f"""\
export UV_HTTP_TIMEOUT=300 UV_HTTP_RETRIES=10  # the CUDA wheels are over 1 GB: a reset connection is retried
sed -i 's|whl/cpu|whl/{CUDA_INDEX}|' pyproject.toml
uv lock --quiet
uv sync --quiet --extra scoring
"""
    if gpu:  # (a job without the GPU leaves it alone)
        script += """\
uv run python -c "import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda, \\
torch.cuda.get_device_name(0)); assert torch.cuda.is_available() and torch.version.cuda"
"""
    return script


def sync_script(pc: Pc, url: str, commit: str) -> str:
    """Bring repo/ (cloned on first use) to ``commit`` and build its environment."""
    repo = pc.path("repo")
    return f"""\
[ -d "{repo}/.git" ] || git clone --quiet {shlex.quote(url)} "{repo}"
cd "{repo}"
git fetch --quiet origin {commit}
git reset --hard --quiet {commit}
""" + environment_script(gpu=False)


def checkout_script(pc: Pc, url: str, commit: str, name: str, gpu: bool) -> str:
    """Go into ``checkouts/<name>``, a checkout of ``commit`` with an environment of its own (quick, from
    uv's cache). A job that goes on after a stop finds it ready, and needs no network for it."""
    repo, checkout, lock = pc.path("repo"), pc.path("checkouts", name), pc.path("checkouts", "lock")
    return f"""\
if [ "$(cat "{checkout}/.venv/benchmark-ready" 2> /dev/null || true)" != {commit} ]; then
mkdir -p "{pc.path("checkouts")}"
(
flock 9  # two jobs may share repo/
[ -d "{repo}/.git" ] || git clone --quiet {shlex.quote(url)} "{repo}"
git -C "{repo}" fetch --quiet origin {commit}
rm -rf "{checkout}"
git -C "{repo}" worktree prune
git -C "{repo}" worktree add --quiet --detach "{checkout}" {commit}
) 9> "{lock}"
cd "{checkout}"
{environment_script(gpu)}\
echo {commit} > .venv/benchmark-ready
fi
cd "{checkout}"
echo "commit $(git rev-parse --short HEAD)"
"""


def remove_checkout_script(pc: Pc, name: str) -> str:
    """Remove the checkout of a job that is done; one that stopped or failed keeps it, for the next start."""
    return f"""\
cd "{pc.path()}"
flock "{pc.path("checkouts", "lock")}" git -C "{pc.path("repo")}" worktree remove --force "{pc.path("checkouts", name)}" \
|| echo "the checkout was not removed: {pc.path("checkouts", name)}"
"""


def origin_url(repo: Path = REPO) -> str:
    out = _git("remote", "get-url", "origin", repo=repo)
    if out.returncode != 0 or not out.stdout.strip():
        raise RemoteError("this checkout has no origin remote")
    return out.stdout.strip()


def tool(*args: str) -> str:
    """A ``uv run python tools/chart_benchmark.py`` command line, in the checkout that the job is in."""
    return "uv run python tools/chart_benchmark.py " + " ".join(args)


def free_gpu_script(pc: Pc, name: str, max_used_pct: float) -> str:
    """End the job when more of the GPU's memory is in use (several GPUs: the fullest one counts), but not
    one that goes on after a stop: it would be over for good."""
    busy = f"the GPU is in use (limit {max_used_pct:.0f}% of its memory), not started; --max-gpu-used to change the limit"
    return (f'[ -f "{pc.path("checkouts", name)}/.venv/benchmark-ready" ] || '
            "nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits "
            f"| awk -F, '100 * $1 / $2 > {max_used_pct:g} {{ busy = 1 }} END {{ exit busy }}' "
            f'|| {{ echo "{busy}" >&2; exit 1; }}\n')


def sample_script(pc: Pc, set_name: str, resample: bool = False) -> str:
    """Pick the songs of the set once; a second pick (``--force``) may differ, so it is asked for."""
    library = pc.path("library", set_name)
    options = ["--count 1000"] + (["--force"] if resample else [])
    return tool("sample", f'"{library}"', f'"{pc.path("runs", set_name)}"', *options) + "\n"


def song_ids_script(pc: Pc, set_name: str, count: int | None) -> str:
    """Put the IDs of the set's songs (the first ``count``) into ``$ids``."""
    songs = pc.path("runs", set_name, "songs.json")
    limit = f"[:{int(count)}]" if count else ""
    missing = f"no {set_name} sample on the PC: run the sample command first"
    return (f'[ -f "{songs}" ] || {{ echo "{missing}" >&2; exit 1; }}\n'
            f"ids=$(python3 -c \"import json,sys; print(' '.join(s['id'] for s in json.load(open(sys.argv[1])){limit}))\" "
            f'"{songs}")\n'
            f"[[ $ids =~ ^song_[0-9]+(\\ song_[0-9]+)*$ ]] || {{ echo \"the {set_name} sample lists no usable song IDs\" >&2; exit 1; }}\n")


def baseline_check_script(pc: Pc, set_name: str, baseline: str) -> str:
    report = pc.path("runs", set_name, "reports", f"{baseline}.json")
    runs = pc.path("runs", set_name, "runs", baseline)
    missing = f"no report and runs of {baseline} on the PC: run the baseline first"
    return f'[ -f "{report}" ] && [ -d "{runs}" ] || {{ echo "{missing}" >&2; exit 1; }}\n'


def names_check_script(pc: Pc, set_name: str, names_from: str) -> str:
    runs = pc.path("runs", set_name, "runs", names_from)
    missing = f"no runs of {names_from} on the PC to take the song names from (--lookup looks the songs up)"
    return f'[ -d "{runs}" ] || {{ echo "{missing}" >&2; exit 1; }}\n'


def label_commit_script(pc: Pc, set_name: str, label: str, commit: str) -> str:
    """Note the commit in the label's folder: ``convert`` skips the songs that are there, so a label
    that has songs of another commit would mix the two."""
    runs = pc.path("runs", set_name, "runs", label)
    return f"""\
if compgen -G "{runs}/song_*" > /dev/null && [ "$(cat "{runs}/commit.txt" 2> /dev/null || true)" != {commit} ]; then
echo "{label} has songs of another commit ($(cat "{runs}/commit.txt" 2> /dev/null || echo unknown)): take a new label" >&2
exit 1
fi
mkdir -p "{runs}"
echo {commit} > "{runs}/commit.txt"
"""


def run_script(pc: Pc, set_name: str, label: str, convert_args: str,
               names_from: str | None = None, jobs: int = 1, choose_by_free_memory: bool = False,
               pitch_from: str | None = None) -> str:
    """Convert + evaluate the songs ``$ids`` under ``label``, named as the run of ``names_from`` named them,
    ``jobs`` songs at once (the choices by the GPU memory by the memory free at the moment, when
    ``choose_by_free_memory``), measured against the pitch tracks of ``pitch_from``. When the queue asks
    ``convert`` to stop, its exit code (75) ends the job, which goes on here the next time."""
    workdir = f'"{pc.path("runs", set_name)}"'
    convert = ["convert", workdir, "--label", label, "--only", "$ids"]
    if names_from:
        convert += ["--names-from", names_from]
    if jobs > 1:
        convert += ["--jobs", str(jobs)]
    if choose_by_free_memory:
        convert += ["--choose-by-free-memory"]
    if convert_args:
        convert += [f"--args={shlex.quote(convert_args)}"]
    # model downloads go into the work folder: the owner's own cache is not ours to fill (or to fix);
    # a download that stalls ends with an error after a minute (and a rerun resumes it) instead of hanging,
    # and not over xet, whose transfers stalled for good
    env = f'export HF_HOME="{pc.path("cache", "huggingface")}" HF_HUB_DOWNLOAD_TIMEOUT=60 HF_HUB_DISABLE_XET=1'
    evaluate = ["evaluate", workdir, "--label", label]
    if pitch_from:
        evaluate += ["--pitch-from", pitch_from]
    return "\n".join([env, tool(*convert), tool(*evaluate)]) + "\n"


def compare_script(pc: Pc, set_name: str, baseline: str, label: str, reports: str = "reports") -> str:
    """``compare`` of two labels of the set, printed and kept beside the reports for ``fetch``."""
    kept = pc.path("runs", set_name, "reports", f"{baseline}-vs-{label}.txt")
    options = [] if reports == "reports" else ["--reports-dir", f'"{pc.path("runs", set_name, reports)}"']
    return tool("compare", f'"{pc.path("runs", set_name)}"', baseline, label, *options) + f' | tee "{kept}"\n'


def start_run_script(pc: Pc, set_name: str, start_run: str, label: str) -> str:
    """Compare with the starting run as well, on its pitch tracks: in a folder of reports of its own, beside
    a copy of the starting run's."""
    reports = f"reports-on-{start_run}"
    report = pc.path("runs", set_name, "reports", f"{start_run}.json")
    folder = pc.path("runs", set_name, reports)
    return f"""\
if [ -f "{report}" ] && [ -d "{pc.path("runs", set_name, "runs", start_run)}" ]; then
echo "against the starting run {start_run}, on its pitch tracks"
mkdir -p "{folder}"
cp "{report}" "{folder}/"
{tool("evaluate", f'"{pc.path("runs", set_name)}"', "--label", label, "--pitch-from", start_run,
      "--reports-dir", f'"{folder}"')} > /dev/null
{compare_script(pc, set_name, start_run, label, reports)}\
else
echo "no starting run {start_run} on the PC: not compared with it"
fi
"""


def report_files_script(pc: Pc, set_name: str, label: str) -> str:
    """Print the report of a label and its comparisons into the log, packed, between two lines of their own."""
    return f"""\
cd "{pc.path("runs", set_name, "reports")}" 2> /dev/null && [ -f {label}.json ] \
|| {{ echo "no report of {label} on the {set_name}: its run has not ended, or failed" >&2; exit 1; }}
shopt -s nullglob
echo '{REPORTS_BEGIN}'
tar -cJf - -- {label}.md {label}.json *-vs-{label}.txt | base64
echo '{REPORTS_END}'
"""


def _report_folder(dest: Path) -> Path:
    """``dest``, made; never inside a checkout of the repository (the main one or a worktree)."""
    dest = dest.resolve()
    for checkout in (REPO, git_folder().parent):
        if dest.is_relative_to(checkout.resolve()):
            raise RemoteError("the reports go outside the repository (--dest)")
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def fetch_report(log: str, set_name: str, dest: Path) -> list[Path]:
    """Write the files that ``report_files_script`` printed into the log to ``dest`` (outside the repository)."""
    packed = re.search(rf"^{REPORTS_BEGIN}\n(.*?)^{REPORTS_END}$", log, re.M | re.S)
    if not packed:
        raise RemoteError("the job brought no report:\n" + "\n".join(log.strip().splitlines()[-5:]))
    dest = _report_folder(dest)
    written = []
    try:
        with tarfile.open(fileobj=io.BytesIO(base64.b64decode(packed.group(1))), mode="r:xz") as tar:
            for member in tar.getmembers():
                content = tar.extractfile(member)
                if content is not None and re.fullmatch(r"[A-Za-z0-9._-]+", member.name):
                    out = dest / f"{set_name}-{member.name}"
                    out.write_bytes(content.read())
                    written.append(out)
    except (tarfile.TarError, binascii.Error, EOFError) as exc:
        raise RemoteError(f"the reports came back broken, fetch them again: {exc}") from None
    return written


# ---------------------------------------------------------------------------
def default_dest() -> Path:
    """Next to the folder that holds the repository and its worktrees: one place for every checkout."""
    try:
        return git_folder().parents[1] / "UltraSinger-benchmark-reports"
    except RemoteError:
        return REPO.parent / "UltraSinger-benchmark-reports"


def _pc(args) -> Pc:
    return Pc(load_config(Path(args.config) if args.config else config_path()))


def cmd_sync(args) -> int:
    pc = _pc(args)
    commit = pushed_commit(check_ref(args.branch))
    job = pc.submit("sync", sync_script(pc, origin_url(), commit), 3, 0.2)
    print(f"job {job}: repo/ at {commit[:7]}")
    return 0


def cmd_sample(args) -> int:
    pc = _pc(args)
    name = f"sample-{args.set}"
    script = (checkout_script(pc, origin_url(), pushed_commit("main"), name, gpu=False)
              + sample_script(pc, args.set, args.resample) + remove_checkout_script(pc, name))
    print(f"job {pc.submit(name, script, 3, 0.2)}: the songs of the {args.set}")
    return 0


def run_hours(songs: int, jobs: int, lookup: bool, cpu: bool) -> float:
    """About how long a run takes, for the queue."""
    if cpu:
        return AROUND_HOURS + songs * CPU_SONG_MINUTES / jobs / 60
    return AROUND_HOURS + songs * (LOOKUP_SONG_MINUTES if lookup else SONG_MINUTES) / min(jobs, 2) / 60


def cmd_run(args) -> int:
    pc = _pc(args)
    ref = check_ref(args.branch)
    label = check_label(args.label or label_for(ref))
    baseline = check_label(args.baseline) if args.baseline else None
    # the songs are named as the baseline's run named them, so no song database is asked (T8)
    names_from = None if args.lookup else args.names_from or baseline
    names_from = check_label(names_from) if names_from else None
    if label in (baseline, names_from):
        raise RemoteError(f"{label} is the label of this run and of the one it is compared with or named after")
    commit = pushed_commit(ref)
    require_stop_file(commit)
    cpu = "--force_cpu" in args.args.split()
    checkout = f"{args.set}-{label}"
    script = [f'echo "{label} on the {args.set}, commit {commit}"\n']
    if baseline:  # before any GPU time is spent
        script.append(baseline_check_script(pc, args.set, baseline))
    if names_from:
        script.append(names_check_script(pc, args.set, names_from))
    script += [song_ids_script(pc, args.set, args.count), label_commit_script(pc, args.set, label, commit)]
    if not cpu:
        script.append(free_gpu_script(pc, checkout, args.max_gpu_used))
    script += [checkout_script(pc, origin_url(), commit, checkout, gpu=not cpu),
               run_script(pc, args.set, label, args.args, names_from, args.jobs, args.choose_by_free_memory,
                          pitch_from=baseline)]
    if baseline:
        script.append(compare_script(pc, args.set, baseline, label))
    start_run = START_RUNS.get(args.set)
    if start_run and start_run not in (label, baseline):
        script.append(start_run_script(pc, args.set, start_run, label))
    script.append(remove_checkout_script(pc, checkout))
    songs = min(args.count or SET_SONGS[args.set], SET_SONGS[args.set])
    job = pc.submit(checkout, "".join(script), args.jobs * (CPU_JOB_GB if cpu else GPU_JOB_GB),
                    run_hours(songs, args.jobs, not names_from, cpu), *([] if cpu else ["--gpu"]),
                    "--resumable", "--knows-stop-file", "--grace", str(CPU_GRACE_MINUTES if cpu else GRACE_MINUTES))
    print(f"job {job}: {label} on the {args.set}, commit {commit[:7]}"
          + (f", song names from {names_from}" if names_from else ""))
    print(f"when it is done: python tools/remote_benchmark.py fetch {label} --set {args.set}")
    return 0


def cmd_fetch(args) -> int:
    pc = _pc(args)
    label = check_label(args.label)
    _report_folder(Path(args.dest))  # refused before a job is made
    job = pc.submit(f"fetch-{args.set}-{label}", report_files_script(pc, args.set, label), 1, 0.1)
    print(f"job {job} brings the report", flush=True)
    paths = fetch_report(pc.wait(job), args.set, Path(args.dest))
    for path in paths:
        if path.suffix == ".txt":
            print(f"\n{path.stem}\n{path.read_text(encoding='utf-8')}")
    for path in paths:
        print(f"report: {path}")
    return 0


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--config", help=f"the PC's {CONFIG_NAME} (default: .git/{CONFIG_NAME})")
    sub = p.add_subparsers(dest="command", required=True)

    def set_arg(s):
        s.add_argument("--set", default=DEFAULT_SET, choices=SETS, help=f"song set (default {DEFAULT_SET})")

    def dest_arg(s):
        s.add_argument("--dest", default=str(default_dest()), help="folder for the reports, outside the repository")

    s = sub.add_parser("sync", help="fetch a branch onto the PC and set up its environment")
    s.add_argument("branch")
    s.set_defaults(func=cmd_sync)

    s = sub.add_parser("sample", help="pick the songs of a set on the PC (once per set)")
    set_arg(s)
    s.add_argument("--resample", action="store_true",
                   help="pick again, replacing the earlier pick (a new baseline is due)")
    s.set_defaults(func=cmd_sample)

    s = sub.add_parser("run", help="submit the benchmark of a branch to the PC's queue")
    s.add_argument("branch", help="a pushed branch, or a commit of one")
    s.add_argument("--label", help="name of the run (default: the branch name)")
    s.add_argument("--baseline", help="label of an earlier run on the PC to compare with; "
                                      "its charts name the songs, unless --names-from or --lookup, "
                                      "and its pitch tracks are what both are measured against")
    names = s.add_mutually_exclusive_group()
    names.add_argument("--names-from", metavar="LABEL",
                       help="name the songs as the run of LABEL did, without a lookup in the song database "
                            "(for a new baseline: the baseline before it)")
    names.add_argument("--lookup", action="store_true",
                       help="look the songs up in the song database, whatever --baseline says")
    s.add_argument("--count", type=_positive, help="only the first N songs of the set")
    s.add_argument("--args", default="", help="extra UltraSinger arguments, as for chart_benchmark convert")
    s.add_argument("--jobs", type=_positive, default=1,
                   help="convert up to N songs at once, as for chart_benchmark convert (default 1)")
    s.add_argument("--choose-by-free-memory", action="store_true",
                   help="as for chart_benchmark convert: the choices by the GPU memory free at the moment, "
                        "not by the whole GPU")
    s.add_argument("--max-gpu-used", type=float, default=DEFAULT_MAX_GPU_USED_PCT,
                   help="do not start when more of the GPU memory is in use "
                        f"(percent, default {DEFAULT_MAX_GPU_USED_PCT:g})")
    set_arg(s)
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("fetch", help="copy the report and the comparisons of a run that is done back")
    s.add_argument("label")
    set_arg(s)
    dest_arg(s)
    s.set_defaults(func=cmd_fetch)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except RemoteError as exc:
        print(f"remote_benchmark: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
