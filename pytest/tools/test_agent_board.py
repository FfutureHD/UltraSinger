"""Tests for tools/agent_board.py — the board of the agents that work on this project."""

import subprocess
import sys
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# The tool is a standalone script in tools/ — import its internals directly
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import agent_board  # noqa: E402
from agent_board import (  # noqa: E402
    Board,
    BoardError,
    areas_overlap,
    check_steps,
    main,
    parse_steps,
)

REPOSITORY = Path(__file__).resolve().parents[2]

STEPS = textwrap.dedent("""\
    # Steps

    ### A1 · The first step

    - **Status:** done
    - **Depends on:** —
    - **Areas:** `src/first.py`
    - **Changes charts:** no
    - **Needs the owner:** —

    ### A2 · The second step

    - **Status:** todo
    - **Depends on:** A1
    - **Areas:** `src/UltraSinger.py`, `src/modules/placement.py`
    - **Changes charts:** no
    - **Needs the owner:** —

    ### A3 · A step in the same file

    - **Status:** todo
    - **Depends on:** A1
    - **Areas:** `src/UltraSinger.py`
    - **Changes charts:** yes — the notes move
    - **Needs the owner:** a benchmark library

    ### B1 · A step that waits

    - **Status:** todo
    - **Depends on:** A2, A3
    - **Areas:** `docs`
    - **Changes charts:** no
    - **Needs the owner:** —

    ### B2 · A step elsewhere

    - **Status:** todo
    - **Depends on:** —
    - **Areas:** `docs/page.md`
    - **Changes charts:** no
    - **Needs the owner:** —

    ### B3 · A step for Opus

    - **Status:** todo
    - **Depends on:** —
    - **Areas:** `tools/fork.py`
    - **Changes charts:** no
    - **Needs the owner:** —
    - **Model:** Opus — code of another fork
    """)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=test@example.com", "-c", "user.name=Test", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path) -> Path:
    """A repository whose main has the steps above, in a folder of its own
    (the worktrees of the steps go next to it)."""
    path = tmp_path / "project"
    path.mkdir()
    _git(path, "init", "-q", "-b", "main")
    (path / "steps.md").write_text(STEPS, encoding="utf-8")
    _git(path, "add", "steps.md")
    _git(path, "commit", "-q", "-m", "Steps")
    return path


@pytest.fixture
def board(repo) -> Board:
    return Board(cwd=repo)


@pytest.fixture
def steps(board):
    return board.load_steps(fetch=False)[0]


# ── steps.md ─────────────────────────────────────────────────────────────────

def test_parse_steps_reads_every_field():
    steps = parse_steps(STEPS)
    assert [step.id for step in steps] == ["A1", "A2", "A3", "B1", "B2", "B3"]
    a3 = steps[2]
    assert a3.title == "A step in the same file"
    assert a3.status == "todo"
    assert a3.depends_on == ["A1"]
    assert a3.areas == ["src/UltraSinger.py"]
    assert a3.changes_charts.startswith("yes")
    assert a3.needs_owner == "a benchmark library"
    assert a3.model == ""
    assert steps[0].depends_on == [] and steps[0].needs_owner == ""
    assert steps[-1].model == "Opus"
    assert parse_steps("### A1 · Step\n- **Model:** `Opus`\n")[0].model == "Opus"


def test_fields_after_a_heading_of_another_kind_belong_to_no_step():
    steps = parse_steps("### A1 · Step\n- **Status:** todo\n## Next part\n- **Status:** done\n")
    assert steps[0].status == "todo"


def test_check_steps_finds_what_is_wrong():
    text = textwrap.dedent("""\
        ### A1 · One
        - **Status:** todo
        - **Depends on:** A2, Z9
        - **Areas:** `a`
        ### A2 · Two
        - **Status:** started
        - **Depends on:** A1
        - **Areas:** `b`
        ### A2 · Again
        - **Status:** todo
        """)
    problems = check_steps(parse_steps(text))
    assert "A2 is used twice" in problems
    assert any("'started'" in problem for problem in problems)
    assert "A1 depends on Z9, which is no step" in problems
    assert any("circle: A1 -> A2 -> A1" in problem for problem in problems)
    assert "A2 has no areas" in problems


def test_the_steps_of_this_repository_have_no_problems():
    steps = parse_steps((REPOSITORY / "steps.md").read_text(encoding="utf-8"))
    assert steps
    assert check_steps(steps) == []


@pytest.mark.parametrize("a, b, overlap", [
    ("src/UltraSinger.py", "src/UltraSinger.py", True),
    ("src/modules", "src/modules/Audio/bpm.py", True),
    ("docs/", "docs/page.md", True),
    ("src/modules", "src/modules_old", False),
    ("README.md", "docs", False),
])
def test_areas_overlap(a, b, overlap):
    assert areas_overlap(a, b) is overlap
    assert areas_overlap(b, a) is overlap


def test_steps_come_from_main_not_from_the_worktree(repo, board):
    (repo / "steps.md").write_text(STEPS.replace("### B2 · A step elsewhere", "### B2 · Changed here"),
                                   encoding="utf-8")
    steps, source = board.load_steps(fetch=False)
    assert source == "main:steps.md"
    assert steps[4].title == "A step elsewhere"


# ── claims ───────────────────────────────────────────────────────────────────

def test_ready_steps_have_their_dependencies_done_and_no_claim(board, steps):
    assert [step.id for step in board.ready(steps)] == ["A2", "A3", "B2", "B3"]
    board.claim("A2", "ada", steps)
    assert [step.id for step in board.ready(steps)] == ["A3", "B2", "B3"]


def test_a_step_that_waits_is_not_claimed(board, steps):
    with pytest.raises(BoardError, match="waits for A2, A3"):
        board.claim("B1", "ada", steps)
    assert board.claim("B1", "ada", steps, force=True)["agent"] == "ada"


def test_a_done_or_unknown_step_is_not_claimed(board, steps):
    with pytest.raises(BoardError, match="A1 is done"):
        board.claim("A1", "ada", steps)
    with pytest.raises(BoardError, match="no step Z1"):
        board.claim("Z1", "ada", steps)


def test_a_step_is_claimed_once(board, steps):
    board.claim("A2", "ada", steps)
    with pytest.raises(BoardError, match="claimed by ada"):
        board.claim("A2", "bob", steps)


def test_a_step_in_the_files_of_a_claimed_one_needs_talking_first(board, steps):
    board.claim("A2", "ada", steps)
    with pytest.raises(BoardError, match=r"A2 \(ada\)"):
        board.claim("A3", "bob", steps)
    board.claim("A3", "bob", steps, overlap_ok=True)
    assert set(board.claims()) == {"A2", "A3"}
    assert "shares files with A2" in board.messages()[-1]["text"]


def test_state_and_release_are_for_the_agent_of_the_claim(board, steps):
    board.claim("A2", "ada", steps)
    with pytest.raises(BoardError, match="not by bob"):
        board.set_state("A2", "bob", "review")
    with pytest.raises(BoardError, match="what blocks"):
        board.set_state("A2", "ada", "blocked")
    board.set_state("A2", "ada", "blocked", note="waits for the owner")
    assert board.claims()["A2"]["state"] == "blocked"
    assert board.messages()[-1]["kind"] == "blocked"
    with pytest.raises(BoardError, match="not by bob"):
        board.release("A2", "bob")
    board.release("A2", "bob", "the session ended", force=True)
    assert board.claims() == {}


def test_claim_with_a_worktree_makes_branch_worktree_and_identity(repo, board, steps):
    record = board.claim("A2", "ada", steps, worktree=True)
    worktree = repo.parent / "UltraSinger-worktrees" / "A2"
    assert record["worktree"] == str(worktree)
    assert record["branch"] == "agent/a2-the-second-step"
    assert (worktree / "steps.md").is_file()
    assert _git(worktree, "branch", "--show-current") == "agent/a2-the-second-step"
    # The board of the worktree is the same board, and knows who works there
    in_worktree = Board(cwd=worktree)
    assert in_worktree.root == board.root
    assert in_worktree.whoami() == "ada"


def test_a_step_given_back_is_continued_from_its_branch(repo, board, steps):
    board.claim("A2", "ada", steps, worktree=True)
    worktree = repo.parent / "UltraSinger-worktrees" / "A2"
    (worktree / "half.py").write_text("# how far ada got\n", encoding="utf-8")
    _git(worktree, "add", "half.py")
    _git(worktree, "commit", "-q", "-m", "Half of A2")
    board.release("A2", "ada", "half done, see half.py")
    _git(repo, "worktree", "remove", str(worktree))
    record = board.claim("A2", "bob", steps, worktree=True)
    assert record["continued"] is True
    assert (worktree / "half.py").is_file()
    assert Board(cwd=worktree).whoami() == "bob"


def test_an_unreadable_claim_still_counts_and_can_be_released(board, steps):
    board.claims_folder.mkdir(parents=True)
    (board.claims_folder / "A2.json").write_text("", encoding="utf-8")
    assert "A2" not in [step.id for step in board.ready(steps)]
    with pytest.raises(BoardError, match="claimed by"):
        board.claim("A2", "bob", steps)
    board.release("A2", "owner", force=True)
    assert board.claim("A2", "bob", steps)["agent"] == "bob"


def test_a_claim_without_a_worktree_names_the_branch_checked_out(board, steps):
    assert board.claim("A2", "ada", steps)["branch"] == "main"


def test_steps_come_from_the_remote_main_first(tmp_path, repo):
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "origin", "main")
    (repo / "steps.md").write_text(STEPS.replace("A step elsewhere", "Only on the local main"), encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "Local change")
    steps, source = Board(cwd=repo).load_steps(fetch=False)
    assert source == "origin/main:steps.md"
    assert steps[4].title == "A step elsewhere"


def test_a_failed_worktree_gives_the_claim_back(repo, board, steps):
    (repo.parent / "UltraSinger-worktrees" / "A2").mkdir(parents=True)
    with pytest.raises(BoardError, match="exists already"):
        board.claim("A2", "ada", steps, worktree=True)
    assert board.claims() == {}


# ── messages ─────────────────────────────────────────────────────────────────

def test_the_inbox_has_what_concerns_the_agent(board, steps):
    board.claim("A2", "ada", steps)
    board.post("bob", "to everyone")
    board.post("bob", "to ada", to="ada")
    board.post("bob", "to carl", to="carl")
    board.post("bob", "about the same file", to="carl", step="A3")
    board.post("bob", "about other files", to="carl", step="B2")
    board.post("ada", "from ada herself")
    texts = [message["text"] for message in board.inbox("ada", steps)]
    assert "to everyone" in texts and "to ada" in texts and "about the same file" in texts
    assert "to carl" not in texts and "about other files" not in texts
    assert "from ada herself" not in texts
    # Read once, the messages are not new any more
    assert board.inbox("ada", steps) == []


def test_peeking_leaves_the_messages_new(board, steps):
    board.post("bob", "hello")
    assert len(board.inbox("ada", steps, peek=True)) == 1
    assert len(board.inbox("ada", steps)) == 1


def test_messages_are_numbered_and_checked(board):
    first = board.post("ada", "one")
    second = board.post("bob", "two", kind="question")
    assert (first["id"], second["id"]) == (1, 2)
    with pytest.raises(BoardError, match="kind"):
        board.post("ada", "x", kind="shout")
    with pytest.raises(BoardError, match="empty"):
        board.post("ada", "  ")


def test_a_broken_line_in_the_messages_is_skipped(board):
    board.post("ada", "one")
    with open(board.messages_file, "a", encoding="utf-8") as file:
        file.write("not json\n")
    assert board.post("bob", "two")["id"] == 2
    assert [message["text"] for message in board.messages()] == ["one", "two"]


# ── the command line ─────────────────────────────────────────────────────────

def test_the_command_line(repo, capsys):
    assert main(["register", "--name", "ada", "--session", "ada-1", "--model", "opus"], cwd=repo) == 0
    assert main(["--as", "ada", "--no-fetch", "claim", "A3"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "ada claimed A3" in output and "needs a benchmark" in output
    assert main(["--as", "ada", "--no-fetch", "status"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "A3 · A step in the same file - ada, working" in output
    assert "ada (session ada-1, opus)" in output
    assert main(["--as", "bob", "--no-fetch", "claim", "A2"], cwd=repo) == 1
    assert "Write to them first" in capsys.readouterr().err
    assert main(["--as", "ada", "--no-fetch", "finish", "A3", "done and merged"], cwd=repo) == 0
    assert main(["--no-fetch", "log", "-n", "1"], cwd=repo) == 0
    assert "handover: released A3: done and merged" in capsys.readouterr().out


def test_the_main_checkout_needs_the_agents_name(repo, capsys):
    # Several agents share the main checkout: none of them is "the" agent there
    assert main(["register", "--name", "ada", "--model", "opus"], cwd=repo) == 0
    assert main(["register", "--name", "bob", "--model", "sonnet"], cwd=repo) == 0
    assert main(["--no-fetch", "inbox"], cwd=repo) == 1
    assert "--as <name>" in capsys.readouterr().err
    assert main(["--as", "ada", "--no-fetch", "post", "from ada"], cwd=repo) == 0
    assert Board(cwd=repo).messages()[-1]["from"] == "ada"


def test_a_name_is_registered_once(repo, capsys):
    assert main(["register", "--name", "ada", "--model", "sonnet"], cwd=repo) == 0
    assert main(["register", "--name", "ada", "--model", "sonnet"], cwd=repo) == 1
    assert "registered already" in capsys.readouterr().err
    assert main(["register", "--name", "ada", "--again", "--session", "ada-2", "--model", "Opus"], cwd=repo) == 0
    # A new session of the agent may run on another model
    assert Board(cwd=repo).model_of("ada") == "Opus"


def test_a_name_is_checked(repo, capsys):
    assert main(["register", "--name", "all", "--model", "opus"], cwd=repo) == 1
    assert main(["register", "--name", "board", "--model", "opus"], cwd=repo) == 1
    assert main(["register", "--name", "a b", "--model", "opus"], cwd=repo) == 1
    assert main(["--as", "../x", "--no-fetch", "inbox"], cwd=repo) == 1


def test_register_needs_the_model(repo, board, capsys):
    with pytest.raises(SystemExit):
        main(["register", "--name", "ada"], cwd=repo)
    assert "--model" in capsys.readouterr().err
    with pytest.raises(BoardError, match="model of this session"):
        board.register("ada", model=" ")
    assert board.agents() == []


def test_check_reads_the_steps_of_this_worktree(repo, capsys):
    assert main(["--no-fetch", "check"], cwd=repo) == 0
    capsys.readouterr()
    (repo / "steps.md").write_text(STEPS.replace("**Status:** done", "**Status:** finished"), encoding="utf-8")
    assert main(["--no-fetch", "check"], cwd=repo) == 1
    assert "'finished'" in capsys.readouterr().out


# ── models ───────────────────────────────────────────────────────────────────

def test_a_step_for_a_model_is_claimed_only_by_an_agent_of_that_model(board, steps):
    with pytest.raises(BoardError, match="registered without a model"):
        board.claim("B3", "ada", steps)
    board.register("bob", model="sonnet")
    with pytest.raises(BoardError, match="step for Opus sessions.*model sonnet"):
        board.claim("B3", "bob", steps)
    # --force is for dependencies, not for the model
    with pytest.raises(BoardError, match="model sonnet"):
        board.claim("B3", "bob", steps, force=True)
    assert board.claim("B2", "bob", steps)["agent"] == "bob"
    board.register("carl", model="OPUS")
    assert board.claim("B3", "carl", steps)["agent"] == "carl"


def test_status_marks_the_steps_of_a_model(repo, capsys):
    text = STEPS.replace("### B3 · A step for Opus\n\n- **Status:** todo\n- **Depends on:** —",
                         "### B3 · A step for Opus\n\n- **Status:** todo\n- **Depends on:** A2")
    (repo / "steps.md").write_text(text, encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "B3 waits")
    assert main(["register", "--name", "ada", "--model", "sonnet"], cwd=repo) == 0
    assert main(["--as", "ada", "--no-fetch", "status"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "B3 · A step for Opus  [Opus] (for A2)" in output
    assert "B2 · A step elsewhere\n" in output
    assert "ada (sonnet)" in output


# ── the forks ────────────────────────────────────────────────────────────────

def _commit(cwd: Path, subject: str) -> str:
    _git(cwd, "commit", "-q", "--allow-empty", "-m", subject)
    return _git(cwd, "rev-parse", "HEAD")


class FakeGitHub:
    """GitHub's answer to the board, or offline while it has none."""

    def __init__(self):
        self.data = None
        self.asked = 0

    def __call__(self, board, variables):
        self.asked += 1
        if self.data is None:
            raise agent_board._FetchError("offline")
        return self.data


def _offer(number=240, head="offer/chart-test", owner="ours", state="OPEN", comments=(), reviews=(), commits=(),
           merged=None, closed=()):
    """A pull request in MrDix's repository as GitHub's answer has it."""
    return {"number": number, "title": "Chart test", "url": f"https://github.com/MrDix/UltraSinger/pull/{number}",
            "state": state, "headRefName": head, "headRepositoryOwner": {"login": owner},
            "mergedAt": merged[1] if merged else None, "mergedBy": {"login": merged[0]} if merged else None,
            "comments": {"nodes": [{"author": {"login": by}, "createdAt": time} for by, time in comments]},
            "reviews": {"nodes": [{"author": {"login": by}, "submittedAt": time} for by, time in reviews]},
            "commits": {"nodes": [{"commit": {"oid": oid, "committedDate": time, "author": {
                "email": email, "user": {"login": login} if login else None}}} for login, email, time, oid in commits]},
            "timelineItems": {"nodes": [{"actor": {"login": by}, "createdAt": time} for by, time in closed]}}


def _answer(*offered, mrdix_open=(), rakuri255_open=0, rakuri255_merged=()):
    return {"offered": {"nodes": list(offered)},
            "mrdix": {"pullRequests": {"nodes": [{"number": number, "title": title, "author": {"login": "MrDix"}}
                                                 for number, title in mrdix_open]}},
            "rakuri255": {"open": {"totalCount": rakuri255_open},
                          "merged": {"nodes": [{"number": number, "mergeCommit": {"oid": oid}}
                                               for number, oid in rakuri255_merged]}}}


@pytest.fixture
def forks(repo, board, tmp_path, monkeypatch):
    """MrDix's fork (the remote mrdix, a clone of main) and rakuri255's (a
    history of its own) in local folders, checked at their heads; GitHub is
    offline until a test gives it an answer; origin is "ours" on GitHub
    (never fetched by the tests); ada is an Opus agent."""
    mrdix = tmp_path / "mrdix"
    _git(tmp_path, "clone", "-q", str(repo), str(mrdix))
    _git(repo, "remote", "add", "mrdix", str(mrdix))
    _git(repo, "remote", "add", "origin", "https://github.com/ours/UltraSinger")
    _git(repo, "config", "user.email", "we@example.com")
    rakuri255 = tmp_path / "rakuri255"
    rakuri255.mkdir()
    _git(rakuri255, "init", "-q", "-b", "main")
    monkeypatch.setitem(agent_board.FIRST_CHECKED, "mrdix", _git(repo, "rev-parse", "main"))
    monkeypatch.setitem(agent_board.FIRST_CHECKED, "rakuri255", _commit(rakuri255, "The original"))
    monkeypatch.setattr(agent_board, "RAKURI255_URL", str(rakuri255))
    board.rakuri255_url = str(rakuri255)
    github = FakeGitHub()
    monkeypatch.setattr(Board, "_ask_github", lambda self, variables: github(self, variables))
    board.register("ada", model="opus")
    return {"mrdix": mrdix, "rakuri255": rakuri255, "github": github}


def _look_and_check(board, agent="ada", summary="nothing to take"):
    board.show_forks(agent, board.forks())
    return board.check_forks(agent, summary)


def test_mrdix_counts_the_commits_main_lacks_and_those_since_the_last_check(repo, board, forks):
    for number in (1, 2, 3):
        _commit(forks["mrdix"], f"Feature {number} (#{number})")
    board.fetch_forks(now=True)
    report = board.forks()
    assert [subject for _, subject, _ in report.mrdix_commits] == ["Feature 3 (#3)", "Feature 2 (#2)", "Feature 1 (#1)"]
    assert (len(report.mrdix_commits), report.mrdix_new, report.due) == (3, 3, [])
    _look_and_check(board)
    for number in range(4, 14):
        _commit(forks["mrdix"], f"Feature {number} (#{number})")
    board.fetch_forks(now=True)
    report = board.forks()
    assert (len(report.mrdix_commits), report.mrdix_new) == (13, 10)
    assert report.due == ["MrDix: 10 commits since the last check"]
    # A sync merges MrDix's main: nothing is left that main lacks
    _git(repo, "merge", "-q", "mrdix/main")
    assert board.forks().mrdix_commits == [] and board.forks().due == []


def test_rakuri255_counts_merged_pull_requests_once_and_the_other_commits(board, forks):
    rakuri255 = forks["rakuri255"]
    _git(rakuri255, "checkout", "-q", "-b", "feature")
    _commit(rakuri255, "Work")
    _commit(rakuri255, "More work")
    _git(rakuri255, "checkout", "-q", "main")
    _git(rakuri255, "merge", "-q", "--no-ff", "-m", "Merge pull request #5 from someone/feature", "feature")
    _commit(rakuri255, "Fix the key (#7)")
    _commit(rakuri255, "Bump version")
    board.fetch_forks(now=True)
    report = board.forks()
    assert [(subject, pull) for _, subject, pull in report.rakuri255_commits] == [
        ("Bump version", ""), ("Fix the key (#7)", "7"), ("Merge pull request #5 from someone/feature", "5")]
    assert report.due == ["rakuri255: 2 merged pull requests since the last check"]
    _look_and_check(board)
    assert board.forks().rakuri255_commits == [] and board.forks().due == []
    # Commits pushed to main without a pull request are shown, but do not make a check due
    _commit(rakuri255, "Update dependencies")
    board.fetch_forks(now=True)
    assert len(board.forks().rakuri255_commits) == 1 and board.forks().due == []


def test_a_rewritten_history_of_rakuri255_is_a_check_due(board, forks):
    rakuri255 = forks["rakuri255"]
    _git(rakuri255, "checkout", "-q", "--orphan", "rewritten")
    _commit(rakuri255, "The original, rewritten")
    _git(rakuri255, "branch", "-q", "-f", "main", "rewritten")
    board.fetch_forks(now=True)
    report = board.forks()
    assert report.rakuri255_rewritten
    assert report.due == [f"rakuri255: the checked head {agent_board.FIRST_CHECKED['rakuri255'][:7]} "
                          "is no longer in its history"]
    _look_and_check(board)
    assert board.forks().due == []


def test_news_on_the_offered_pull_requests_is_what_others_did_since_the_last_check(board, forks):
    before = "2026-01-01T00:00:00Z"
    forks["github"].data = _answer(
        _offer(comments=[("ours", before), ("MrDix", before)], reviews=[("coderabbitai", before)],
               commits=[("ours", "", before, "c1"), (None, "we@example.com", before, "c2"),
                        (None, "mrdix@example.com", before, "c3")]),
        # (not offered: a pull request of MrDix, one of another fork's offer/ branch)
        _offer(number=233, head="feat/line-splitting", owner="MrDix", comments=[("MrDix", before)]),
        _offer(number=241, owner="someone", comments=[("MrDix", before)]),
        mrdix_open=[(233, "Line splitting")], rakuri255_open=3)
    board.fetch_forks(now=True)
    report = board.forks()
    assert [pull["number"] for pull in report.offered] == [240]
    assert [(item["kind"], item["by"]) for item in report.offered[0]["news"]] == [
        ("comment", "MrDix"), ("review", "coderabbitai"), ("commit", "mrdix@example.com")]
    assert report.due == ["news on #240 offered to MrDix"]
    assert (report.mrdix_open, report.rakuri255_open) == ([{"number": 233, "title": "Line splitting"}], 3)
    _look_and_check(board)
    assert board.forks().offered[0]["news"] == [] and board.forks().due == []
    # A merge by MrDix after the check is news
    forks["github"].data = _answer(_offer(state="MERGED", comments=[("MrDix", before)],
                                          merged=("MrDix", "2099-01-01T00:00:00Z")))
    board.fetch_forks(now=True)
    assert [(item["kind"], item["by"]) for item in board.forks().offered[0]["news"]] == [("merged", "MrDix")]


def test_an_offer_closed_by_us_is_no_news_and_one_closed_by_mrdix_is(board, forks):
    later = "2099-01-01T00:00:00Z"
    forks["github"].data = _answer(_offer(state="CLOSED", closed=[("ours", later)]),
                                   _offer(number=242, state="CLOSED", closed=[("MrDix", later)]))
    board.fetch_forks(now=True)
    assert [(pull["number"], len(pull["news"])) for pull in board.forks().offered] == [(240, 0), (242, 1)]


def test_the_forks_are_fetched_once_a_day_and_after_a_failure_an_hour_later(board, forks):
    github = forks["github"]
    github.data = _answer()
    board.fetch_forks()
    board.fetch_forks()
    assert github.asked == 1

    def ago(hours: int) -> str:
        return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")

    with board._forks_changed() as state:
        state["sources"]["github"]["fetched"] = ago(25)
    github.data = None
    board.fetch_forks()
    assert github.asked == 2
    assert board.forks().sources["github"]["error"] == "offline"
    # The last answer is kept while GitHub cannot be asked
    assert board.forks().github_time
    board.fetch_forks()
    assert github.asked == 2
    with board._forks_changed() as state:
        state["sources"]["github"]["tried"] = ago(2)
    github.data = _answer()
    board.fetch_forks()
    assert github.asked == 3 and board.forks().sources["github"]["error"] == ""


def test_offline_status_shows_the_last_counts(repo, board, forks, capsys):
    _commit(forks["mrdix"], "Feature (#1)")
    board.fetch_forks(now=True)
    board.rakuri255_url = str(repo.parent / "gone")
    board.fetch_forks(now=True)
    assert main(["--as", "ada", "--no-fetch", "status"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "rakuri255 failed just now:" in output and "GitHub failed just now: offline" in output
    assert "  MrDix: 1 commit not in main (1 since the last check)" in output
    assert "  rakuri255: 0 merged pull requests and 0 other commits since the last check" in output
    assert "  Offered to MrDix: not asked yet" in output


def test_status_shows_the_forks_first_and_tells_a_due_check_once(repo, board, forks, capsys):
    _commit(forks["rakuri255"], "Fix the key (#7)")
    forks["github"].data = _answer(rakuri255_open=2)
    board.fetch_forks(now=True)
    assert main(["--as", "ada", "--no-fetch", "status"], cwd=repo) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[2].startswith("Forks (fetched just now; no check yet): a check is due, for the next free Opus agent")
    assert lines[3] == "  MrDix: 0 commits not in main (0 since the last check); 0 open pull requests"
    assert lines[4] == ("  rakuri255: 1 merged pull request and 0 other commits since the last check; "
                        "2 open pull requests")
    assert lines[5] == "  Offered to MrDix: none"
    assert lines[6] == "" and lines[7].startswith("Ready")
    board.forks_status(fetch=False)
    told = [message for message in board.messages() if message["from"] == "board"]
    assert len(told) == 1 and "rakuri255: 1 merged pull request since the last check" in told[0]["text"]
    # Checked, and due again: told again
    _look_and_check(board)
    _commit(forks["rakuri255"], "Fix the tempo (#8)")
    board.fetch_forks(now=True)
    board.forks_status(fetch=False)
    assert len([message for message in board.messages() if message["from"] == "board"]) == 2


def test_an_opus_agent_takes_a_due_check_before_a_step(board, steps, forks):
    board.register("bob", model="sonnet")
    _commit(forks["rakuri255"], "Fix the key (#7)")
    board.fetch_forks(now=True)
    with pytest.raises(BoardError, match="check of the forks is due"):
        board.claim("A2", "ada", steps)
    assert board.claim("B2", "bob", steps)["agent"] == "bob"
    board.take_forks("ada")
    assert board.claim("A2", "ada", steps)["agent"] == "ada"


def test_the_check_is_taken_by_one_agent_and_marks_what_it_was_shown(board, forks):
    board.register("bob", model="opus")
    _commit(forks["rakuri255"], "Fix the key (#7)")
    board.fetch_forks(now=True)
    with pytest.raises(BoardError, match="nobody has taken"):
        board.release_forks("ada")
    board.take_forks("ada")
    with pytest.raises(BoardError, match="taken by ada"):
        board.take_forks("bob")
    with pytest.raises(BoardError, match="taken by ada, not by bob"):
        board.check_forks("bob", "done")
    with pytest.raises(BoardError, match="look first"):
        board.check_forks("ada", "done")
    with pytest.raises(BoardError, match="say what the check found"):
        board.check_forks("ada", " ")
    board.show_forks("ada", board.forks())
    shown = _git(forks["rakuri255"], "rev-parse", "HEAD")
    # A pull request merged after the agent looked is not marked by its check
    _commit(forks["rakuri255"], "Fix the tempo (#8)")
    board.fetch_forks(now=True)
    checked = board.check_forks("ada", "#7 declined")
    assert checked["rakuri255"] == shown and checked["by"] == "ada"
    report = board.forks()
    assert report.take is None
    assert report.due == ["rakuri255: 1 merged pull request since the last check"]
    assert board.messages()[-1]["kind"] == "decision" and board.messages()[-1]["text"].endswith(": #7 declined")


def test_the_forks_command(repo, board, forks, capsys):
    _commit(forks["mrdix"], "Feature (#1)")
    _commit(forks["rakuri255"], "Fix the key (#7)")
    _commit(forks["rakuri255"], "Bump version")
    forks["github"].data = _answer(_offer(reviews=[("coderabbitai", "2026-01-01T10:30:00Z")]),
                                   mrdix_open=[(233, "Line splitting")])
    board.fetch_forks(now=True)
    assert main(["--as", "ada", "--no-fetch", "forks", "--take"], cwd=repo) == 0
    assert main(["--as", "ada", "--no-fetch", "forks"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "a check is due, taken by ada (just now)" in output
    assert "  new " in output and "Feature (#1)" in output
    assert "  open: #233 Line splitting" in output
    assert "  PR #7   " in output and "  commit   " in output
    assert "  #240 Chart test (open) https://github.com/MrDix/UltraSinger/pull/240" in output
    assert "    new 2026-01-01 10:30 review by coderabbitai" in output
    assert ("A check is due: rakuri255: 1 merged pull request since the last check; "
            "news on #240 offered to MrDix.") in output
    assert main(["--as", "ada", "--no-fetch", "forks", "--checked", "#1 and #7 declined"], cwd=repo) == 0
    assert main(["--as", "ada", "--no-fetch", "forks"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "No check is due." in output and "(1 earlier, checked before)" in output
    assert main(["--as", "ada", "--no-fetch", "forks", "--take"], cwd=repo) == 0
    assert main(["--as", "ada", "--no-fetch", "forks", "--release", "the owner is away"], cwd=repo) == 0
    assert board.messages()[-1]["text"] == "released the check of the forks: the owner is away"


def test_rakuri255_pull_requests_behind_a_git_pull_are_counted(board, forks):
    rakuri255 = forks["rakuri255"]
    checked = _git(rakuri255, "rev-parse", "HEAD")
    # On GitHub: a pull request merged; on rakuri255's machine: a commit of his own, then a git pull
    _git(rakuri255, "checkout", "-q", "-b", "feature")
    _commit(rakuri255, "Work")
    _git(rakuri255, "checkout", "-q", "-b", "github", checked)
    _git(rakuri255, "merge", "-q", "--no-ff", "-m", "Merge pull request #5 from someone/feature", "feature")
    _git(rakuri255, "checkout", "-q", "main")
    _commit(rakuri255, "bump")
    _git(rakuri255, "merge", "-q", "--no-ff", "-m", "Merge branch 'main' of https://github.com/rakuri255/UltraSinger",
         "github")
    board.fetch_forks(now=True)
    assert [(subject, pull) for _, subject, pull in board.forks().rakuri255_commits] == [
        ("bump", ""), ("Merge pull request #5 from someone/feature", "5")]
    assert board.forks().due == ["rakuri255: 1 merged pull request since the last check"]


def test_rakuri255_pull_requests_are_not_hidden_by_a_contributor_who_merged_main_into_his_fork(board, forks):
    rakuri255 = forks["rakuri255"]
    checked = _git(rakuri255, "rev-parse", "HEAD")
    # A contributor's fork, made before the check
    _git(rakuri255, "checkout", "-q", "-b", "fork", checked)
    _git(rakuri255, "checkout", "-q", "main")
    _git(rakuri255, "checkout", "-q", "-b", "feature")
    _commit(rakuri255, "Work")
    _git(rakuri255, "checkout", "-q", "main")
    _git(rakuri255, "merge", "-q", "--no-ff", "-m", "Merge pull request #10 from someone/feature", "feature")
    _commit(rakuri255, "Bump torch")
    # The contributor takes rakuri255's main through a pull request of his fork, then offers his work
    _git(rakuri255, "checkout", "-q", "fork")
    _git(rakuri255, "merge", "-q", "--no-ff", "-m", "Merge pull request #1 from rakuri255/main", "main")
    _commit(rakuri255, "His work")
    _git(rakuri255, "checkout", "-q", "main")
    _git(rakuri255, "merge", "-q", "--no-ff", "-m", "Merge pull request #11 from contributor/fork", "fork")
    board.fetch_forks(now=True)
    assert [(subject, pull) for _, subject, pull in board.forks().rakuri255_commits] == [
        ("Merge pull request #11 from contributor/fork", "11"), ("Bump torch", ""),
        ("Merge pull request #10 from someone/feature", "10")]


def test_a_pull_request_of_rakuri255_merged_by_a_rebase_is_counted_by_githubs_answer(board, forks):
    rebased = _commit(forks["rakuri255"], "Faster key detection")
    forks["github"].data = _answer(rakuri255_merged=[(9, rebased), (3, "not-in-this-history")])
    board.fetch_forks(now=True)
    assert [pull for _, _, pull in board.forks().rakuri255_commits] == ["9"]


def test_a_rewritten_rakuri255_lists_its_new_history(board, forks):
    rakuri255 = forks["rakuri255"]
    _commit(rakuri255, "Checked")
    board.fetch_forks(now=True)
    _look_and_check(board)
    _git(rakuri255, "reset", "-q", "--hard", "HEAD~1")
    _commit(rakuri255, "Checked, rewritten")
    _commit(rakuri255, "Fix the key (#7)")
    board.fetch_forks(now=True)
    report = board.forks()
    assert report.rakuri255_rewritten
    assert [subject for _, subject, _ in report.rakuri255_commits] == ["Fix the key (#7)", "Checked, rewritten"]
    assert "1 merged pull request and 1 other commit in its new history" in agent_board._rakuri255_text(report)


def test_a_rewritten_mrdix_counts_all_his_commits_as_new(repo, board, forks):
    mrdix = forks["mrdix"]
    _commit(mrdix, "Feature (#1)")
    board.fetch_forks(now=True)
    _look_and_check(board)
    assert board.forks().mrdix_new == 0
    _git(mrdix, "commit", "-q", "--amend", "--allow-empty", "-m", "Feature, amended (#1)")
    board.fetch_forks(now=True)
    assert board.forks().mrdix_new == 1


def test_a_due_check_that_went_away_is_told_again_when_it_comes_back(repo, board, forks):
    for number in range(10):
        _commit(forks["mrdix"], f"Feature (#{number})")
    board.fetch_forks(now=True)
    board.forks_status(fetch=False)
    # A sync before anyone checked: nothing is due
    _git(repo, "merge", "-q", "mrdix/main")
    board.forks_status(fetch=False)
    for number in range(10, 20):
        _commit(forks["mrdix"], f"Feature (#{number})")
    board.fetch_forks(now=True)
    board.forks_status(fetch=False)
    assert len([message for message in board.messages() if message["from"] == "board"]) == 2


def test_a_look_older_than_the_last_check_is_not_marked(board, forks):
    board.register("bob", model="opus")
    _commit(forks["rakuri255"], "Fix the key (#7)")
    board.fetch_forks(now=True)
    board.show_forks("ada", board.forks())
    with board._forks_changed() as state:
        state["shown"]["ada"]["time"] = "2026-01-01T00:00:00+00:00"
    _look_and_check(board, agent="bob")
    with pytest.raises(BoardError, match="checked after you looked"):
        board.check_forks("ada", "#7 declined")


def test_a_commit_pushed_to_an_offer_after_a_check_is_news_whenever_it_was_made(board, forks):
    old = "2026-01-01T00:00:00Z"
    forks["github"].data = _answer(_offer(commits=[(None, "mrdix@example.com", old, "c1")]))
    board.fetch_forks(now=True)
    _look_and_check(board)
    forks["github"].data = _answer(_offer(commits=[(None, "mrdix@example.com", old, "c1"),
                                                   ("MrDix", "", old, "c2")]))
    board.fetch_forks(now=True)
    assert [(item["by"], item["oid"]) for item in board.forks().offered[0]["news"]] == [("MrDix", "c2")]


@pytest.mark.parametrize("model, name, of_model", [
    ("opus", "Opus", True), ("Opus 5.5", "Opus — code of another fork", True), ("claude-opus-5-5", "opus", True),
    ("sonnet", "Opus", False), ("opusish", "Opus", False), ("", "Opus", False), ("opus", "", False),
])
def test_the_model_is_compared_by_its_name_whatever_the_version(model, name, of_model):
    assert agent_board._of_model(model, name) is of_model


def test_an_opus_agent_of_any_version_waits_for_a_due_check(board, steps, forks):
    board.register("bob", model="claude-opus-5-5")
    assert board.claim("B3", "bob", steps)["agent"] == "bob"
    _commit(forks["rakuri255"], "Fix the key (#7)")
    board.fetch_forks(now=True)
    # An Opus agent, whatever its version: it waits for the due check
    with pytest.raises(BoardError, match="check of the forks is due"):
        board.claim("A2", "bob", steps)
    # --force skips the due check (the owner said so), not the model
    assert board.claim("A2", "bob", steps, force=True)["agent"] == "bob"


def test_only_an_opus_agent_takes_and_marks_the_check(board, forks):
    board.register("carl", model="sonnet")
    with pytest.raises(BoardError, match="done by an Opus session, and carl is registered with the model sonnet"):
        board.take_forks("carl")
    board.show_forks("carl", board.forks())
    with pytest.raises(BoardError, match="done by an Opus session"):
        board.check_forks("carl", "nothing")
    with pytest.raises(BoardError, match="registered without a model"):
        board.take_forks("dora")


def test_a_rewritten_rakuri255_without_the_checked_history_lists_its_last_20_commits_on_main(board, forks):
    rakuri255 = forks["rakuri255"]
    _git(rakuri255, "checkout", "-q", "--orphan", "rewritten")
    _commit(rakuri255, "Fresh start")
    for number in range(30):
        # (each with a branch of two commits: they take places in the last commits, not in the list)
        _git(rakuri255, "checkout", "-q", "-b", f"feature-{number}")
        _commit(rakuri255, "Work")
        _commit(rakuri255, "More work")
        _git(rakuri255, "checkout", "-q", "rewritten")
        _git(rakuri255, "merge", "-q", "--no-ff", "-m", f"Merge pull request #{number} from someone/feature",
             f"feature-{number}")
    _git(rakuri255, "branch", "-q", "-f", "main", "rewritten")
    board.fetch_forks(now=True)
    commits = board.forks().rakuri255_commits
    assert [pull for _, _, pull in commits] == [str(number) for number in range(29, 9, -1)]


def test_a_subject_with_a_tab_is_kept(board, forks):
    _commit(forks["rakuri255"], "Fix\tthe key (#7)")
    board.fetch_forks(now=True)
    assert [(subject, pull) for _, subject, pull in board.forks().rakuri255_commits] == [("Fix\tthe key (#7)", "7")]


def test_a_fetch_never_prompts_but_keeps_an_ssh_of_the_users_own(repo, board, forks, monkeypatch):
    given = []
    run = subprocess.run

    def remembering(command, *args, **kwargs):
        if command[:2] == ["git", "fetch"]:
            given.append(kwargs["env"].get("GIT_SSH_COMMAND"))
        return run(command, *args, **kwargs)

    monkeypatch.setattr(agent_board.subprocess, "run", remembering)
    # (an ssh of the user's own git config would be kept: only the repository's counts here)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    board.fetch_forks(now=True)
    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh -i ~/.ssh/other")
    board.fetch_forks(now=True)
    monkeypatch.delenv("GIT_SSH_COMMAND")
    _git(repo, "config", "core.sshCommand", "ssh -i ~/.ssh/other")
    board.fetch_forks(now=True)
    assert given == ["ssh -o BatchMode=yes"] * 2 + ["ssh -i ~/.ssh/other"] * 2 + [None] * 2


def test_the_owner_takes_over_or_releases_a_check_of_another_agent(board, forks):
    board.register("bob", model="opus")
    board.take_forks("ada")
    with pytest.raises(BoardError, match="not by bob"):
        board.release_forks("bob")
    assert board.take_forks("bob", force=True)["agent"] == "bob"
    board.release_forks("ada", "the session ended", force=True)
    assert board.forks().take is None


def test_a_fetch_that_failed_is_tried_again_after_an_hour_even_after_a_recent_one(board, forks):
    def ago(hours: float) -> str:
        return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")

    assert agent_board._fetch_due({"fetched": ago(3), "tried": ago(2), "error": "offline"})
    assert not agent_board._fetch_due({"fetched": ago(3), "tried": ago(0.5), "error": "offline"})
    assert not agent_board._fetch_due({"fetched": ago(3), "tried": ago(3), "error": ""})
    assert agent_board._fetch_due({"fetched": ago(25), "tried": ago(25), "error": ""})
    assert agent_board._fetch_due({})


def test_an_origin_not_on_github_offers_nothing(repo, board, forks):
    _git(repo, "remote", "set-url", "origin", str(repo.parent / "elsewhere.git"))
    forks["github"].data = _answer()
    board.fetch_forks(now=True)
    assert "origin is not a repository on GitHub" in board.forks().sources["github"]["error"]
    assert forks["github"].asked == 0


@pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a shell script")
@pytest.mark.parametrize("out, err, code, problem", [
    ("", "error connecting to api.github.com\ncheck your internet connection", 1,
     "gh: error connecting to api.github.com"),
    ("not json", "", 0, "gh: the answer is no JSON"),
    ('{"errors": [{"message": "Could not resolve"}], "data": null}', "", 0, "GitHub: Could not resolve"),
    (None, "", 0, "gh is not installed"),
])
def test_githubs_answer_through_gh_and_its_failures(board, tmp_path, monkeypatch, out, err, code, problem):
    folder = tmp_path / "bin"
    folder.mkdir()
    if out is not None:
        gh = folder / "gh"
        gh.write_text("#!/bin/sh\nprintf '%s' \"$FAKE_GH_OUT\"\nprintf '%s' \"$FAKE_GH_ERR\" >&2\n"
                      "exit \"$FAKE_GH_CODE\"\n", encoding="utf-8")
        gh.chmod(0o755)
        monkeypatch.setenv("FAKE_GH_OUT", out)
        monkeypatch.setenv("FAKE_GH_ERR", err)
        monkeypatch.setenv("FAKE_GH_CODE", str(code))
    monkeypatch.setenv("PATH", str(folder))
    with pytest.raises(agent_board._FetchError) as failure:
        board._ask_github({"offered": "x"})
    assert str(failure.value) == problem


@pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a shell script")
def test_githubs_answer_through_gh(board, tmp_path, monkeypatch):
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\necho '{\"data\": {\"offered\": {\"nodes\": []}}}'\n", encoding="utf-8")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert board._ask_github({"offered": "x"}) == {"offered": {"nodes": []}}
