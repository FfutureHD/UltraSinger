"""Run the chart benchmark on the GPU PC and bring the numbers back.

The PC is reached over SSH; how (address, user, work folder) is read from
``.git/agents/gpu.json``, which is never committed. Everything on the PC lives
in its work folder: ``repo/`` (a checkout of this repository), ``library/``
(the sets, see docs/benchmark-library.md) and ``runs/<set>/`` (one
chart_benchmark work directory per set). Nothing else is touched.

Commands:
    sync BRANCH            fetch the branch into repo/ and set up its environment (CUDA wheels)
    sample SET             pick the songs of library/SET into runs/SET (once per set)
    run BRANCH --label L   sync, check the GPU is free, convert + evaluate, compare, fetch
    fetch LABEL            copy a label's overall numbers back

Examples:
    python tools/remote_benchmark.py run main --label baseline --set full-set --count 3
    python tools/remote_benchmark.py run agent/my-step --label my-step --baseline baseline --count 3

Only the overall report comes back (medians and anonymous song IDs, no song
names, no audio), into a folder outside the repository. Every SSH session is
the owner's to agree to (CLAUDE.md): this tool does not ask, the agent running
it does.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

CONFIG_NAME = "gpu.json"
DEFAULT_SET = "full-set"
# The GPU is the owner's everyday GPU: do not start when more of its memory than this is in use.
DEFAULT_MAX_GPU_USED_PCT = 50.0
# the PyTorch index of install/CUDA/linux_cuda_gpu.sh; torch 2.8 needs it for the RTX 50 series
CUDA_INDEX = "cu128"
SETS = ("cpu-set", "full-set", "research-set")


class RemoteError(Exception):
    """A step on the PC failed or must not start; the message says why."""


# ---------------------------------------------------------------------------
def config_path(repo: Path = REPO) -> Path:
    """gpu.json in the shared git folder, the same for every worktree."""
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         cwd=repo, capture_output=True, text=True)
    if out.returncode != 0:
        raise RemoteError("not inside a git checkout: pass --config")
    return Path(out.stdout.strip()) / "agents" / CONFIG_NAME


def load_config(path: Path) -> dict:
    if not path.exists():
        raise RemoteError(f"{path} not found: it says how to reach the GPU PC")
    config = json.loads(path.read_text(encoding="utf-8"))
    for key in ("ssh", "work_folder"):
        if not config.get(key):
            raise RemoteError(f"{path} has no {key!r}")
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
    """The GPU PC: scripts run over SSH with ``bash -s`` (the script goes in on stdin: one layer of quoting)."""

    def __init__(self, config: dict, run=None):
        self.ssh = shlex.split(config["ssh"])
        self.work = config["work_folder"]
        self._run = run or (lambda *a, **kw: subprocess.run(*a, **kw))

    def path(self, *parts: str) -> str:
        return remote_path(self.work, *parts)

    def script(self, text: str, capture: bool = False):
        """Run a bash script on the PC; a failing line ends it (``set -e``). Output streams unless captured."""
        body = "set -euo pipefail\n" + text
        res = self._run(self.ssh + ["bash", "-s"], input=body, text=True, capture_output=capture)
        if res.returncode != 0:
            detail = f":\n{res.stderr.strip()}" if capture and res.stderr else ""
            raise RemoteError(f"the PC returned {res.returncode}{detail}")
        return res.stdout if capture else ""


# ---------------------------------------------------------------------------
def gpu_used_pct(nvidia_smi_output: str) -> float:
    """Percent of the GPU memory in use, from ``nvidia-smi --query-gpu=memory.used,memory.total``
    (MiB; several GPUs: the fullest one counts)."""
    shares = []
    for line in nvidia_smi_output.strip().splitlines():
        try:
            used, total = (float(v) for v in line.split(","))
        except ValueError:
            raise RemoteError(f"nvidia-smi did not report the GPU memory: {line!r}") from None
        shares.append(100 * used / total)
    if not shares:
        raise RemoteError("nvidia-smi listed no GPU")
    return max(shares)


def require_free_gpu(pc: Pc, max_used_pct: float) -> float:
    out = pc.script("nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader,nounits",
                    capture=True)
    used = gpu_used_pct(out)
    if used > max_used_pct:
        raise RemoteError(f"the GPU is in use ({used:.0f}% of its memory, limit {max_used_pct:.0f}%): "
                          "it is the owner's everyday GPU, not started; --max-gpu-used to change the limit")
    return used


def sync_script(pc: Pc, url: str, ref: str) -> str:
    """Fetch ``ref`` into repo/ (cloned on first use) and build its environment with the CUDA wheels.

    The checkout belongs to the benchmark: it is reset to the fetched commit, then the PyTorch index
    is switched to CUDA like install/CUDA/linux_cuda_gpu.sh does (pyproject.toml and uv.lock stay changed
    until the next sync resets them)."""
    repo = pc.path("repo")
    return f"""\
mkdir -p "{pc.path()}"
[ -d "{repo}/.git" ] || git clone --quiet {shlex.quote(url)} "{repo}"
cd "{repo}"
export UV_HTTP_TIMEOUT=300 UV_HTTP_RETRIES=10  # the CUDA wheels are over 1 GB: a reset connection is retried
git fetch --quiet origin {shlex.quote(ref)}
git reset --hard --quiet FETCH_HEAD
sed -i 's|whl/cpu|whl/{CUDA_INDEX}|' pyproject.toml
uv lock --quiet
uv sync --quiet --extra scoring
echo "commit $(git rev-parse --short HEAD)"
uv run python -c "import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda, \\
torch.cuda.get_device_name(0)); assert torch.cuda.is_available() and torch.version.cuda"
"""


def origin_url(repo: Path = REPO) -> str:
    out = subprocess.run(["git", "remote", "get-url", "origin"], cwd=repo, capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        raise RemoteError("this checkout has no origin remote")
    return out.stdout.strip()


def tool(pc: Pc, *args: str) -> str:
    """A ``uv run python tools/chart_benchmark.py`` command line on the PC, in repo/. The script comes in on
    stdin, so the command gets none: it would read the lines after it."""
    return f'cd "{pc.path("repo")}" && uv run python tools/chart_benchmark.py ' + " ".join(args) + " < /dev/null"


def sample_script(pc: Pc, set_name: str, resample: bool = False) -> str:
    """Pick the songs of the set once; a second pick (``--force``) may differ, so it is asked for."""
    library = pc.path("library", set_name)
    options = ["--count 1000"] + (["--force"] if resample else [])
    return tool(pc, "sample", f'"{library}"', f'"{pc.path("runs", set_name)}"', *options) + "\n"


def song_ids_script(pc: Pc, set_name: str, count: int | None) -> str:
    songs = pc.path("runs", set_name, "songs.json")
    limit = f"[:{int(count)}]" if count else ""
    missing = f"no {set_name} sample on the PC: run the sample command first"
    return (f'[ -f "{songs}" ] || {{ echo "{missing}" >&2; exit 1; }}\n'
            f"python3 -c \"import json,sys; print(' '.join(s['id'] for s in json.load(open(sys.argv[1])){limit}))\" "
            f'"{songs}"\n')


def run_script(pc: Pc, set_name: str, label: str, ids: list[str], convert_args: str,
               names_from: str | None = None, jobs: int = 1, choose_by_free_memory: bool = False,
               pitch_from: str | None = None) -> str:
    """Convert + evaluate the songs under ``label``, named as the run of ``names_from`` named them,
    ``jobs`` songs at once (the choices by the GPU memory by the memory free at the moment, when
    ``choose_by_free_memory``), measured against the pitch tracks of ``pitch_from``."""
    workdir = f'"{pc.path("runs", set_name)}"'
    convert = ["convert", workdir, "--label", label, "--only", *ids]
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
    return "\n".join([env, tool(pc, *convert), tool(pc, *evaluate)]) + "\n"


def baseline_check_script(pc: Pc, set_name: str, baseline: str) -> str:
    report = pc.path("runs", set_name, "reports", f"{baseline}.json")
    missing = f"no report {baseline} on the PC: run the baseline first"
    return f'[ -f "{report}" ] || {{ echo "{missing}" >&2; exit 1; }}\n'


def pitch_from_check_script(pc: Pc) -> str:
    """The branch's own ``evaluate`` runs on the PC: one from before ``--pitch-from`` would fail after the
    conversions."""
    missing = "the branch has no evaluate --pitch-from: rebase it on main first"
    return tool(pc, "evaluate", "--help") + f" | grep -e --pitch-from > /dev/null || {{ echo \"{missing}\" >&2; exit 1; }}\n"


def names_check_script(pc: Pc, set_name: str, names_from: str) -> str:
    runs = pc.path("runs", set_name, "runs", names_from)
    missing = f"no runs of {names_from} on the PC to take the song names from (--lookup looks the songs up)"
    return f'[ -d "{runs}" ] || {{ echo "{missing}" >&2; exit 1; }}\n'


def compare_script(pc: Pc, set_name: str, baseline: str, label: str) -> str:
    """``compare`` of two labels of the set (the baseline's report is on the PC: checked before the run)."""
    return tool(pc, "compare", f'"{pc.path("runs", set_name)}"', baseline, label) + "\n"


def _report_folder(dest: Path) -> Path:
    """``dest``, made; never inside a checkout of the repository (the main one or a worktree)."""
    dest = dest.resolve()
    for checkout in (REPO, config_path().parents[2]):
        if dest.is_relative_to(checkout.resolve()):
            raise RemoteError("the reports go outside the repository (--dest)")
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def save_comparison(text: str, set_name: str, baseline: str, label: str, dest: Path) -> Path:
    out = _report_folder(dest) / f"{set_name}-{baseline}-vs-{label}.txt"
    out.write_text(text, encoding="utf-8")
    return out


def fetch_report(pc: Pc, set_name: str, label: str, dest: Path) -> list[Path]:
    """Copy ``reports/<label>.md`` and ``.json`` of the set to ``dest`` (outside the repository)."""
    dest = _report_folder(dest)
    written = []
    for ext in ("md", "json"):
        text = pc.script(f'cat "{pc.path("runs", set_name, "reports", f"{label}.{ext}")}"', capture=True)
        out = dest / f"{set_name}-{label}.{ext}"
        out.write_text(text, encoding="utf-8")
        written.append(out)
    return written


# ---------------------------------------------------------------------------
def default_dest() -> Path:
    """Next to the folder that holds the repository and its worktrees: one place for every checkout."""
    try:
        return config_path().parents[2].parent / "UltraSinger-benchmark-reports"
    except RemoteError:
        return REPO.parent / "UltraSinger-benchmark-reports"


def _pc(args) -> Pc:
    return Pc(load_config(Path(args.config) if args.config else config_path()))


def cmd_sync(args) -> int:
    pc = _pc(args)
    pc.script(sync_script(pc, origin_url(), check_ref(args.branch)))
    return 0


def cmd_sample(args) -> int:
    pc = _pc(args)
    pc.script(sample_script(pc, args.set, args.resample))
    return 0


def cmd_run(args) -> int:
    pc = _pc(args)
    ref = check_ref(args.branch)
    label = check_label(args.label or label_for(ref))
    baseline = check_label(args.baseline) if args.baseline else None
    # the songs are named as the baseline's run named them, so no song database is asked (T8)
    names_from = None if args.lookup else args.names_from or baseline
    names_from = check_label(names_from) if names_from else None
    if baseline:  # before any GPU time is spent
        pc.script(baseline_check_script(pc, args.set, baseline))
    if names_from:
        pc.script(names_check_script(pc, args.set, names_from))
    used = require_free_gpu(pc, args.max_gpu_used)
    print(f"GPU memory in use: {used:.0f}%", flush=True)
    pc.script(sync_script(pc, origin_url(), ref))
    if baseline:
        pc.script(pitch_from_check_script(pc))
    ids = pc.script(song_ids_script(pc, args.set, args.count), capture=True).split()
    if not ids or not all(re.fullmatch(r"song_[0-9]+", i) for i in ids):
        raise RemoteError(f"the {args.set} sample on the PC lists no usable song IDs: {ids[:3]}")
    print(f"{len(ids)} songs, label {label}", flush=True)
    if names_from:
        print(f"song names from {names_from}", flush=True)
    pc.script(run_script(pc, args.set, label, ids, args.args, names_from, args.jobs, args.choose_by_free_memory,
                         pitch_from=baseline))
    paths = fetch_report(pc, args.set, label, Path(args.dest))
    if baseline:
        text = pc.script(compare_script(pc, args.set, baseline, label), capture=True)
        print(text)
        paths.append(save_comparison(text, args.set, baseline, label, Path(args.dest)))
    for path in paths:
        print(f"report: {path}")
    return 0


def cmd_fetch(args) -> int:
    pc = _pc(args)
    for path in fetch_report(pc, args.set, check_label(args.label), Path(args.dest)):
        print(f"report: {path}")
    return 0


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--config", help=f"the PC's {CONFIG_NAME} (default: .git/agents/{CONFIG_NAME})")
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

    s = sub.add_parser("run", help="benchmark a branch on the PC and fetch the report")
    s.add_argument("branch")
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
    dest_arg(s)
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("fetch", help="copy the report of a label back")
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
