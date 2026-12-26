"""Tests for tools/remote_benchmark.py — nothing connects to a PC: SSH is a fake."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import remote_benchmark as rb  # noqa: E402

CONFIG = {"ssh": "ssh -o BatchMode=yes me@10.0.0.1", "work_folder": "~/UltraSinger-bench"}
ROOT = Path(__file__).resolve().parents[2]


class FakeSsh:
    """Records every script; answers by the first matching marker in the script."""

    def __init__(self, answers: dict[str, str] | None = None, returncode: int = 0):
        self.calls: list[tuple[list[str], str]] = []
        self.answers = answers or {}
        self.returncode = returncode

    def __call__(self, cmd, input, text, capture_output):
        self.calls.append((cmd, input))
        out = next((v for k, v in self.answers.items() if k in input), "")
        return subprocess.CompletedProcess(cmd, self.returncode, out, "boom")


def ssh_only(fake: FakeSsh):
    """A ``subprocess.run`` that fakes the scripts sent over ssh and lets git run for real."""
    real_run = subprocess.run

    def run(cmd, *a, **kw):
        return fake(cmd, kw["input"], kw["text"], kw["capture_output"]) if "input" in kw else real_run(cmd, *a, **kw)

    return run


def pc(fake: FakeSsh) -> rb.Pc:
    return rb.Pc(CONFIG, run=fake)


def test_script_goes_over_ssh_on_stdin_with_set_e():
    fake = FakeSsh()
    pc(fake).script("echo hi")
    cmd, body = fake.calls[0]
    assert cmd == ["ssh", "-o", "BatchMode=yes", "me@10.0.0.1", "bash", "-s"]
    assert body.startswith("set -euo pipefail\n") and body.endswith("echo hi")


def test_failing_script_raises_with_stderr_when_captured():
    with pytest.raises(rb.RemoteError, match="boom"):
        pc(FakeSsh(returncode=3)).script("x", capture=True)


def test_remote_paths_use_home_not_tilde():
    assert pc(FakeSsh()).path("runs", "full-set") == "$HOME/UltraSinger-bench/runs/full-set"
    assert rb.remote_path("/data/bench/", "repo") == "/data/bench/repo"


@pytest.mark.parametrize("out, pct", [("15400, 16303\n", 94.46), ("100, 1000\n2000, 4000\n", 50.0)])
def test_gpu_used_pct(out, pct):
    assert rb.gpu_used_pct(out) == pytest.approx(pct, abs=0.01)


def test_gpu_used_pct_without_gpu():
    with pytest.raises(rb.RemoteError):
        rb.gpu_used_pct("")


def test_busy_gpu_is_refused_and_free_gpu_passes():
    busy = FakeSsh({"nvidia-smi": "15400, 16303\n"})
    with pytest.raises(rb.RemoteError, match="everyday GPU"):
        rb.require_free_gpu(pc(busy), 50)
    free = FakeSsh({"nvidia-smi": "1200, 16303\n"})
    assert rb.require_free_gpu(pc(free), 50) == pytest.approx(7.36, abs=0.01)


def test_sync_script_fetches_resets_and_switches_to_cuda_wheels():
    script = rb.sync_script(pc(FakeSsh()), "https://example.org/u.git", "agent/s2-x")
    assert 'git clone --quiet https://example.org/u.git "$HOME/UltraSinger-bench/repo"' in script
    assert "git fetch --quiet origin agent/s2-x" in script
    assert script.index("git reset --hard") < script.index("sed -i 's|whl/cpu|whl/cu128|'")
    assert script.index("uv lock") < script.index("uv sync --quiet --extra scoring")
    assert "torch.cuda.is_available()" in script


@pytest.mark.parametrize("ref", ["-x", "a b", "a;rm", "$(x)", ""])
def test_bad_branch_names_are_refused(ref):
    with pytest.raises(rb.RemoteError):
        rb.check_ref(ref)


def test_labels():
    assert rb.check_label("my-step_1.0") == "my-step_1.0"
    with pytest.raises(rb.RemoteError):
        rb.check_label("a/b")
    assert rb.label_for("agent/s2-benchmarks") == "agent-s2-benchmarks"


def test_run_script_converts_and_evaluates_the_songs():
    script = rb.run_script(pc(FakeSsh()), "cpu-set", "new", ["song_001", "song_002"], "--chart_style score")
    assert script.startswith('export HF_HOME="$HOME/UltraSinger-bench/cache/huggingface" '
                             "HF_HUB_DOWNLOAD_TIMEOUT=60 HF_HUB_DISABLE_XET=1")
    lines = script.splitlines()[1:]
    assert "chart_benchmark.py convert" in lines[0] and "--only song_001 song_002" in lines[0]
    assert "--args='--chart_style score'" in lines[0]
    assert "evaluate" in lines[1] and "--label new" in lines[1]
    assert len(lines) == 2


def test_compare_script_compares_the_labels_and_the_baseline_is_checked_apart():
    assert "compare" in rb.compare_script(pc(FakeSsh()), "cpu-set", "base", "new")
    check = rb.baseline_check_script(pc(FakeSsh()), "cpu-set", "base")
    assert "reports/base.json" in check and "exit 1" in check


def test_sample_replaces_an_earlier_pick_only_when_asked():
    assert "--force" not in rb.sample_script(pc(FakeSsh()), "full-set")
    assert "--force" in rb.sample_script(pc(FakeSsh()), "full-set", resample=True)


@pytest.mark.parametrize("value", ["0", "-3"])
def test_count_must_be_positive(value):
    with pytest.raises(SystemExit):
        rb.build_parser().parse_args(["run", "main", "--count", value])


@pytest.mark.parametrize("command", ["sample", "run main"])
def test_the_research_set_is_a_set(command):
    args = rb.build_parser().parse_args(command.split() + ["--set", "research-set"])
    assert args.set == "research-set"


@pytest.mark.parametrize("label", [".", "..", "a/b"])
def test_dot_and_path_labels_are_refused(label):
    with pytest.raises(rb.RemoteError):
        rb.check_label(label)


def test_gpu_memory_that_is_not_a_number_is_a_remote_error():
    with pytest.raises(rb.RemoteError, match="did not report"):
        rb.gpu_used_pct("[N/A], 16303\n")


def test_comparison_is_saved_outside_the_repository(tmp_path):
    out = rb.save_comparison("table\n", "full-set", "base", "new", tmp_path)
    assert out.name == "full-set-base-vs-new.txt" and out.read_text(encoding="utf-8") == "table\n"
    with pytest.raises(rb.RemoteError, match="outside the repository"):
        rb.save_comparison("table\n", "full-set", "base", "new", ROOT / "reports")


def test_song_ids_script_limits_to_count():
    assert "[:3]" in rb.song_ids_script(pc(FakeSsh()), "full-set", 3)
    assert "[:" not in rb.song_ids_script(pc(FakeSsh()), "full-set", None)


def test_fetch_report_writes_both_files_outside_the_repo(tmp_path):
    fake = FakeSsh({"x.md": "# numbers\n"})
    written = rb.fetch_report(pc(fake), "full-set", "x", tmp_path)
    assert [p.name for p in written] == ["full-set-x.md", "full-set-x.json"]
    assert written[0].read_text(encoding="utf-8") == "# numbers\n"


def test_fetch_report_refuses_a_folder_inside_the_repository():
    with pytest.raises(rb.RemoteError, match="outside the repository"):
        rb.fetch_report(pc(FakeSsh()), "full-set", "x", ROOT / "reports")


def test_load_config_needs_ssh_and_work_folder(tmp_path):
    path = tmp_path / "gpu.json"
    with pytest.raises(rb.RemoteError, match="not found"):
        rb.load_config(path)
    path.write_text(json.dumps({"ssh": "ssh x"}), encoding="utf-8")
    with pytest.raises(rb.RemoteError, match="work_folder"):
        rb.load_config(path)
    path.write_text(json.dumps(CONFIG), encoding="utf-8")
    assert rb.load_config(path)["ssh"] == CONFIG["ssh"]


def test_run_stops_before_syncing_when_the_gpu_is_busy(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "gpu.json"
    cfg.write_text(json.dumps(CONFIG), encoding="utf-8")
    fake = FakeSsh({"nvidia-smi": "15400, 16303\n"})
    monkeypatch.setattr(rb.subprocess, "run", ssh_only(fake))
    assert rb.main(["--config", str(cfg), "run", "main", "--dest", str(tmp_path / "out")]) == 1
    assert "everyday GPU" in capsys.readouterr().err
    assert len(fake.calls) == 1 and "git fetch" not in fake.calls[0][1]


def test_run_end_to_end_with_a_fake_pc(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "gpu.json"
    cfg.write_text(json.dumps(CONFIG), encoding="utf-8")
    fake = FakeSsh({"nvidia-smi": "1000, 16303\n", "json.load": "song_001 song_002\n", "cat ": "text"})
    monkeypatch.setattr(rb.subprocess, "run", ssh_only(fake))
    monkeypatch.setattr(rb, "origin_url", lambda: "https://example.org/u.git")
    fake.answers["reports/base.json"] = ""
    assert rb.main(["--config", str(cfg), "run", "agent/x", "--count", "2", "--baseline", "base",
                    "--dest", str(tmp_path / "out")]) == 0
    scripts = [body for _, body in fake.calls]
    assert any("git fetch" in s for s in scripts) and any("compare" in s for s in scripts)
    assert (tmp_path / "out" / "full-set-agent-x.md").exists()
    assert (tmp_path / "out" / "full-set-base-vs-agent-x.txt").exists()


def test_run_script_passes_the_choice_by_free_memory_on():
    assert "--choose-by-free-memory" in rb.run_script(pc(FakeSsh()), "cpu-set", "new", ["song_001"], "",
                                                      choose_by_free_memory=True)
    assert "--choose-by-free-memory" not in rb.run_script(pc(FakeSsh()), "cpu-set", "new", ["song_001"], "")


def test_run_script_passes_the_jobs_on():
    script = rb.run_script(pc(FakeSsh()), "cpu-set", "new", ["song_001"], "", jobs=3)
    assert "--jobs 3" in script
    assert "--jobs" not in rb.run_script(pc(FakeSsh()), "cpu-set", "new", ["song_001"], "")


def test_run_script_names_the_songs_from_a_label():
    script = rb.run_script(pc(FakeSsh()), "cpu-set", "new", ["song_001"], "", names_from="base")
    assert "--names-from base" in script.splitlines()[1]
    assert "--names-from" not in rb.run_script(pc(FakeSsh()), "cpu-set", "new", ["song_001"], "")
    check = rb.names_check_script(pc(FakeSsh()), "cpu-set", "base")
    assert "cpu-set/runs/base" in check and "exit 1" in check


def _run_with(tmp_path, monkeypatch, *argv):
    cfg = tmp_path / "gpu.json"
    cfg.write_text(json.dumps(CONFIG), encoding="utf-8")
    fake = FakeSsh({"nvidia-smi": "1000, 16303\n", "json.load": "song_001\n", "cat ": "text"})
    monkeypatch.setattr(rb.subprocess, "run", ssh_only(fake))
    monkeypatch.setattr(rb, "origin_url", lambda: "https://example.org/u.git")
    assert rb.main(["--config", str(cfg), "run", "agent/x", *argv, "--dest", str(tmp_path / "out")]) == 0
    return [body for _, body in fake.calls]


def test_lookup_and_names_from_are_not_given_together(tmp_path, capsys):
    with pytest.raises(SystemExit):
        rb.main(["run", "agent/x", "--names-from", "older", "--lookup"])
    assert "not allowed with argument" in capsys.readouterr().err


@pytest.mark.parametrize("argv, names", [
    (["--baseline", "base"], "base"),
    (["--names-from", "older"], "older"),  # a new baseline: the names of the one before
    (["--baseline", "base", "--names-from", "older"], "older"),
    (["--baseline", "base", "--lookup"], None),
    ([], None),
])
def test_run_names_the_songs_as_the_baseline_did(tmp_path, monkeypatch, argv, names):
    scripts = _run_with(tmp_path, monkeypatch, *argv)
    convert = next(s for s in scripts if "chart_benchmark.py convert" in s)
    if names:
        assert f"--names-from {names}" in convert
        check = next(i for i, s in enumerate(scripts) if f"runs/{names}\"" in s and "exit 1" in s)
        assert check < next(i for i, s in enumerate(scripts) if "git fetch" in s)  # before any GPU time
    else:
        assert "--names-from" not in convert


def test_run_measures_against_the_pitch_tracks_of_the_baseline(tmp_path, monkeypatch):
    def evaluate(*argv):
        script = next(s for s in _run_with(tmp_path, monkeypatch, *argv) if "chart_benchmark.py evaluate" in s and "--label" in s)
        return next(line for line in script.splitlines() if "chart_benchmark.py evaluate" in line)
    assert "--pitch-from base" in evaluate("--baseline", "base", "--names-from", "older")
    assert "--pitch-from" not in evaluate("--names-from", "older")  # a new baseline: its own tracks
    # an older branch, whose evaluate has no such option, is told before the conversions
    scripts = _run_with(tmp_path, monkeypatch, "--baseline", "base")
    check = next(i for i, s in enumerate(scripts) if "evaluate --help" in s and "exit 1" in s)
    assert check < next(i for i, s in enumerate(scripts) if "chart_benchmark.py convert" in s)


def test_cuda_install_script_picks_the_cu128_wheels_of_torch_2_8():
    """The RTX 50 series needs CUDA 12.8 builds; the benchmark's sync switches the index the same way."""
    install = (ROOT / "install" / "CUDA" / "linux_cuda_gpu.sh").read_text(encoding="utf-8")
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f"s|whl/cpu|whl/{rb.CUDA_INDEX}|" in install and rb.CUDA_INDEX == "cu128"
    assert '"torch==2.8.0"' in pyproject and "https://download.pytorch.org/whl/cpu" in pyproject
