"""Tests for tools/agent_board.py — the board of the agents that work on this project."""

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

# The tool is a standalone script in tools/ — import its internals directly
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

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
    assert [step.id for step in steps] == ["A1", "A2", "A3", "B1", "B2"]
    a3 = steps[2]
    assert a3.title == "A step in the same file"
    assert a3.status == "todo"
    assert a3.depends_on == ["A1"]
    assert a3.areas == ["src/UltraSinger.py"]
    assert a3.changes_charts.startswith("yes")
    assert a3.needs_owner == "a benchmark library"
    assert steps[0].depends_on == [] and steps[0].needs_owner == ""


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
    assert steps[-1].title == "A step elsewhere"


# ── claims ───────────────────────────────────────────────────────────────────

def test_ready_steps_have_their_dependencies_done_and_no_claim(board, steps):
    assert [step.id for step in board.ready(steps)] == ["A2", "A3", "B2"]
    board.claim("A2", "ada", steps)
    assert [step.id for step in board.ready(steps)] == ["A3", "B2"]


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
    assert steps[-1].title == "A step elsewhere"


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
    assert main(["register", "--name", "ada", "--session", "ada-1"], cwd=repo) == 0
    assert main(["--as", "ada", "--no-fetch", "claim", "A3"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "ada claimed A3" in output and "needs a benchmark" in output
    assert main(["--as", "ada", "--no-fetch", "status"], cwd=repo) == 0
    output = capsys.readouterr().out
    assert "A3 · A step in the same file - ada, working" in output
    assert "ada (session ada-1)" in output
    assert main(["--as", "bob", "--no-fetch", "claim", "A2"], cwd=repo) == 1
    assert "Write to them first" in capsys.readouterr().err
    assert main(["--as", "ada", "--no-fetch", "finish", "A3", "done and merged"], cwd=repo) == 0
    assert main(["--no-fetch", "log", "-n", "1"], cwd=repo) == 0
    assert "handover: released A3: done and merged" in capsys.readouterr().out


def test_the_main_checkout_needs_the_agents_name(repo, capsys):
    # Several agents share the main checkout: none of them is "the" agent there
    assert main(["register", "--name", "ada"], cwd=repo) == 0
    assert main(["register", "--name", "bob"], cwd=repo) == 0
    assert main(["--no-fetch", "inbox"], cwd=repo) == 1
    assert "--as <name>" in capsys.readouterr().err
    assert main(["--as", "ada", "--no-fetch", "post", "from ada"], cwd=repo) == 0
    assert Board(cwd=repo).messages()[-1]["from"] == "ada"


def test_a_name_is_registered_once(repo, capsys):
    assert main(["register", "--name", "ada"], cwd=repo) == 0
    assert main(["register", "--name", "ada"], cwd=repo) == 1
    assert "registered already" in capsys.readouterr().err
    assert main(["register", "--name", "ada", "--again", "--session", "ada-2"], cwd=repo) == 0


def test_a_name_is_checked(repo, capsys):
    assert main(["register", "--name", "all"], cwd=repo) == 1
    assert main(["register", "--name", "a b"], cwd=repo) == 1
    assert main(["--as", "../x", "--no-fetch", "inbox"], cwd=repo) == 1


def test_check_reads_the_steps_of_this_worktree(repo, capsys):
    assert main(["--no-fetch", "check"], cwd=repo) == 0
    capsys.readouterr()
    (repo / "steps.md").write_text(STEPS.replace("**Status:** done", "**Status:** finished"), encoding="utf-8")
    assert main(["--no-fetch", "check"], cwd=repo) == 1
    assert "'finished'" in capsys.readouterr().out
