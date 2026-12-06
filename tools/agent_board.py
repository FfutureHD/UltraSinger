"""Board of the agents that work on this project at the same time.

Each agent works in a git worktree of its own, on one step of ``steps.md`` at
a time. The board is what they share while they work: who works on which
step, and the messages they leave each other. It is kept in the shared git
folder of the repository (``.git/agents/``), which every worktree sees at
once and which is never committed. ``steps.md``, which is committed, holds
the plan and marks the steps that are done.

Several agents may run in the main checkout, so there every command names
its agent (``--as <name>``). A step's worktree knows the agent that claimed
the step, and the commands run there need no name.

A step is claimed before work on it starts. A claim is refused while a step
it depends on is not done, and while another claimed step changes the same
files (its areas), until the agent has written to the agent of that step
and claims with ``--overlap-ok``. The inbox of an agent has the messages to
it, to all agents, and those about steps that change the files its own
steps change.

An agent registers with the model of its session; a step marked with a model
(``- **Model:** Opus``) is claimed only by an agent of that model.

The board also follows the forks: how far MrDix's fork (the remote
``mrdix``) and rakuri255's original have moved since the last check, and the
news on the pull requests offered to MrDix (this repository's ``offer/``
branches). It fetches them at most once a day. When a check is due, the next
free Opus agent takes it before a step (``forks --take``), looks at what is
new (``forks``) and, once the owner has decided, marks it checked
(``forks --checked``).

Only the standard library is used: the board works before the project's
environment does.

Usage (in the main checkout, with --as; in a step's worktree, without):
    python3 tools/agent_board.py register --name ada --session "ada" --model opus
    python3 tools/agent_board.py --as ada status
    python3 tools/agent_board.py --as ada claim C2 --worktree
    python3 tools/agent_board.py inbox
    python3 tools/agent_board.py post "run() now calls _word_steps()" --step C2
    python3 tools/agent_board.py post "May I move _align_plain_lyrics?" --to bob --kind question
    python3 tools/agent_board.py state C2 review
    python3 tools/agent_board.py finish C2 "Merged as #231; the helpers are in ..."
    python3 tools/agent_board.py check
    python3 tools/agent_board.py forks --take
    python3 tools/agent_board.py forks
    python3 tools/agent_board.py forks --checked "MrDix #232 taken (step U8), nothing else"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: no locks, so two messages posted at once can get the same number
    fcntl = None

STEPS_FILE = "steps.md"
BOARD_FOLDER = "agents"
# Next to the main checkout: the worktrees of the steps, outside the repository
WORKTREES_FOLDER = "UltraSinger-worktrees"
STATUSES = ("todo", "done", "dropped")
CLAIM_STATES = ("working", "review", "blocked")
MESSAGE_KINDS = ("note", "question", "answer", "decision", "blocked", "handover")
EVERYONE = "all"
# The sender of the board's own messages
BOARD_AGENT = "board"

# The forks this one follows (CLAUDE.md, "Checking the forks")
MRDIX_REMOTE = "mrdix"
MRDIX_REPOSITORY = "MrDix/UltraSinger"
RAKURI255_URL = "https://github.com/rakuri255/UltraSinger"
RAKURI255_REPOSITORY = "rakuri255/UltraSinger"
# rakuri255's history no longer meets main's: it is fetched into a ref of the board's own, not a remote
RAKURI255_REF = "refs/agents/rakuri255/main"
# The heads checked before the board kept checks: MrDix's main merged by U1, rakuri255's main of 2026-12-06
FIRST_CHECKED = {"mrdix": "6729071d639e5f1c67ecef62b30f2c7e79a4f7c1",
                 "rakuri255": "0f3617dc786adc53b6b5828b39ce75bfc87d28ef"}
MRDIX_DUE = 10  # commits of MrDix since the last check that make a check due
OFFER_BRANCHES = "offer/"
FORKS_FILE = "forks.json"
FETCH_EVERY = timedelta(days=1)
RETRY_AFTER = timedelta(hours=1)
FETCH_TIMEOUT = 30  # seconds, for each fetch and for GitHub's answer
# The model of the agents that check the forks
CHECK_MODEL = "opus"

_STEP_HEADING = re.compile(r"^###\s+([A-Z]\d+[a-z]?)\s+·\s+(.+?)\s*$")
_FIELD = re.compile(r"^-\s+\*\*(.+?):\*\*\s*(.*?)\s*$")
_STEP_ID = re.compile(r"\b[A-Z]\d+[a-z]?\b")
_AREA = re.compile(r"`([^`]+)`")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")


class BoardError(Exception):
    """A request the board refuses, with the reason for the agent."""


@dataclass
class Step:
    id: str
    title: str
    status: str = ""
    depends_on: list[str] = field(default_factory=list)
    areas: list[str] = field(default_factory=list)
    changes_charts: str = ""
    needs_owner: str = ""
    model: str = ""


def parse_steps(text: str) -> list[Step]:
    """The steps of a ``steps.md``: a ``### <id> · <title>`` heading each,
    with its fields as ``- **Name:** value`` lines below it."""
    steps: list[Step] = []
    step = None
    for line in text.splitlines():
        heading = _STEP_HEADING.match(line)
        if heading:
            step = Step(heading.group(1), heading.group(2))
            steps.append(step)
            continue
        if line.startswith("#"):
            step = None
            continue
        found = _FIELD.match(line) if step else None
        if not found:
            continue
        name, value = found.group(1).lower(), found.group(2)
        if name == "status":
            step.status = value.split()[0].lower() if value else ""
        elif name == "depends on":
            step.depends_on = _STEP_ID.findall(value)
        elif name == "areas":
            step.areas = [area.strip().rstrip("/") for area in _AREA.findall(value)]
        elif name == "changes charts":
            step.changes_charts = value
        elif name == "needs the owner":
            step.needs_owner = "" if value in ("", "-", "—") else value
        elif name == "model":
            # "Opus — code of another fork": the model is the first word
            step.model = "" if value in ("", "-", "—") else value.split()[0].strip("`")
    return steps


def check_steps(steps: list[Step]) -> list[str]:
    """What is wrong with the steps: twice used ids, unknown statuses and
    dependencies, steps that depend on each other in a circle."""
    problems = []
    ids = {step.id for step in steps}
    by_id: dict[str, Step] = {}
    for step in steps:
        if step.id in by_id:
            problems.append(f"{step.id} is used twice")
        # (the first step of an id is the one the others depend on)
        by_id.setdefault(step.id, step)
        if step.status not in STATUSES:
            problems.append(f"{step.id} has the status {step.status!r}, not one of {', '.join(STATUSES)}")
        for dependency in step.depends_on:
            if dependency not in ids:
                problems.append(f"{step.id} depends on {dependency}, which is no step")
        if not step.areas:
            problems.append(f"{step.id} has no areas")
    # (a step reached again on the path that leads to it closes a circle)
    seen: set[str] = set()

    def visit(step_id: str, path: list[str]) -> None:
        if step_id in path:
            circle = path[path.index(step_id):] + [step_id]
            problems.append("the steps depend on each other in a circle: " + " -> ".join(circle))
            return
        if step_id in seen or step_id not in by_id:
            return
        seen.add(step_id)
        for dependency in by_id[step_id].depends_on:
            visit(dependency, path + [step_id])

    for step in steps:
        visit(step.id, [])
    return problems


def areas_overlap(a: str, b: str) -> bool:
    """Whether two areas are the same file or folder, or one is in the other."""
    a, b = a.strip("/"), b.strip("/")
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def _any_overlap(areas: list[str], others: list[str]) -> bool:
    return any(areas_overlap(a, b) for a in areas for b in others)


def _git(*args: str, cwd: Path, check: bool = True) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise BoardError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip() if result.returncode == 0 else ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _when(time_text: str) -> datetime | None:
    """A time of the board or of GitHub (which ends in Z); None for no time."""
    try:
        return datetime.fromisoformat(time_text.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return None


def _after(time_text: str, since: str) -> bool:
    """Whether a time is after ``since`` (any time is after no time)."""
    when, since_when = _when(time_text), _when(since)
    return since_when is None or (when is not None and when > since_when)


def _counted(count: int, thing: str) -> str:
    return f"{count} {thing}" + ("" if count == 1 else "s")


def _of_model(model: str, name: str) -> bool:
    """Whether an agent's model is the model ``name`` (a step's, as "Opus"), whatever the case and the version:
    "Opus 5.5" and "claude-opus-5-5" are opus."""
    name = name.split()[0].casefold() if name.split() else ""
    return bool(name) and name in re.findall(r"[a-z]+", (model or "").casefold())


def _age(time_text: str) -> str:
    try:
        seconds = (datetime.now(timezone.utc) - datetime.fromisoformat(time_text)).total_seconds()
    except (TypeError, ValueError):
        return "?"
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= size:
            return f"{int(seconds // size)}{unit} ago"
    return "just now"


def _slug(title: str) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:40].rstrip("-") or "step"


def _write_text(path: Path, text: str) -> None:
    """Written whole or not at all: another agent never reads half a file."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _write_json(path: Path, data: dict) -> None:
    _write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


@contextmanager
def _locked(path: Path):
    """Only one agent at a time between the check of the claims and the new claim."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as file:
        if fcntl:
            fcntl.flock(file, fcntl.LOCK_EX)
        yield


@contextmanager
def _locked_or_busy(path: Path, wait: bool = False):
    """Whether this agent got the lock: unless ``wait``, an agent that holds it is not waited for."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as file:
        got = True
        if fcntl:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError:
                got = False
        yield got


def _check_name(name: str) -> str:
    if not _NAME.match(name) or name in (EVERYONE, BOARD_AGENT):
        raise BoardError(f"{name!r} is no name for an agent: letters, digits, - and _, up to 32")
    return name


# -- the forks ----------------------------------------------------------------

class _FetchError(Exception):
    """A fetch that failed: offline, too slow, refused; the board keeps the last counts."""


@dataclass
class Forks:
    """How far the forks have moved since the last check, from the refs as
    last fetched and from GitHub's last answer."""
    mrdix_remote: bool = True
    mrdix_head: str = ""
    # MrDix's commits that main lacks, newest first: (commit, subject, new since the last check)
    mrdix_commits: list[tuple[str, str, bool]] = field(default_factory=list)
    mrdix_open: list[dict] = field(default_factory=list)
    rakuri255_head: str = ""
    rakuri255_checked: str = ""
    rakuri255_rewritten: bool = False
    # rakuri255's commits on main since the last check, newest first: (commit, subject, pull request number or "")
    rakuri255_commits: list[tuple[str, str, str]] = field(default_factory=list)
    rakuri255_open: int | None = None
    # The pull requests offered to MrDix, each with its "items" (what others did) and the "news" among them
    offered: list[dict] = field(default_factory=list)
    github_time: str = ""
    sources: dict = field(default_factory=dict)
    checked: dict = field(default_factory=dict)
    take: dict | None = None
    due: list[str] = field(default_factory=list)

    @property
    def mrdix_new(self) -> int:
        return sum(1 for *_, new in self.mrdix_commits if new)

    @property
    def rakuri255_pulls(self) -> int:
        return sum(1 for *_, pull in self.rakuri255_commits if pull)


_PULL_REQUEST = re.compile(r"^Merge pull request #(\d+)\b|\(#(\d+)\)\s*$")

_GITHUB_QUERY = """
query($offered: String!, $mrdixOwner: String!, $mrdixName: String!, $rakuri255Owner: String!,
      $rakuri255Name: String!) {
  offered: search(query: $offered, type: ISSUE, first: 50) {
    nodes { ... on PullRequest {
      number title url state headRefName headRepositoryOwner { login } mergedAt mergedBy { login }
      comments(last: 100) { nodes { author { login } createdAt } }
      reviews(last: 100) { nodes { author { login } submittedAt } }
      commits(last: 100) { nodes { commit { oid committedDate author { email user { login } } } } }
      timelineItems(itemTypes: [CLOSED_EVENT], last: 20) { nodes { ... on ClosedEvent { actor { login } createdAt } } }
    } }
  }
  mrdix: repository(owner: $mrdixOwner, name: $mrdixName) {
    pullRequests(states: OPEN, first: 20, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes { number title author { login } }
    }
  }
  rakuri255: repository(owner: $rakuri255Owner, name: $rakuri255Name) {
    open: pullRequests(states: OPEN) { totalCount }
    merged: pullRequests(states: MERGED, last: 30, orderBy: {field: UPDATED_AT, direction: ASC}) {
      nodes { number mergeCommit { oid } }
    }
  }
}
"""


def _pull_request(subject: str) -> str:
    """The number of the pull request a commit of main merged, by its subject
    (a merge commit's or a squashed one's); "" for a commit pushed to main."""
    found = _PULL_REQUEST.search(subject)
    return (found.group(1) or found.group(2)) if found else ""


def _nodes(record: dict | None, name: str) -> list[dict]:
    return [node for node in (((record or {}).get(name) or {}).get("nodes") or []) if node]


def _login(actor: dict | None) -> str:
    # A deleted account has no actor: GitHub shows it as "ghost"
    return (actor or {}).get("login") or "ghost"


def _github_answer(data: dict, ours: str, email: str, time: str) -> dict:
    """What the board keeps of GitHub's answer: the pull requests offered to
    MrDix from this repository's ``offer/`` branches with what others did on
    them (comments, reviews, commits, a merge or a close; bots count as
    others), MrDix's own open pull requests, the number of rakuri255's and
    the commits that merged its last ones.
    ``ours`` is the owner of this repository on GitHub, ``email`` the one of
    its commits."""
    ours, email = ours.casefold(), email.casefold()
    offered = []
    for pull in _nodes(data, "offered"):
        if (not str(pull.get("headRefName", "")).startswith(OFFER_BRANCHES)
                or _login(pull.get("headRepositoryOwner")).casefold() != ours):
            continue
        items = [{"kind": "comment", "by": _login(comment.get("author")), "time": comment.get("createdAt")}
                 for comment in _nodes(pull, "comments")]
        items += [{"kind": "review", "by": _login(review.get("author")), "time": review.get("submittedAt")}
                  for review in _nodes(pull, "reviews")]
        for node in _nodes(pull, "commits"):
            commit = node.get("commit") or {}
            author = commit.get("author") or {}
            # (a commit's author has a login only when GitHub knows the email)
            login = (author.get("user") or {}).get("login") or ""
            if login.casefold() == ours or (author.get("email") or "").casefold() == email:
                continue
            # (the hash: a commit pushed after a check may have been made before it)
            items.append({"kind": "commit", "by": login or author.get("email") or "?",
                          "time": commit.get("committedDate"), "oid": commit.get("oid", "")})
        if pull.get("mergedAt"):
            items.append({"kind": "merged", "by": _login(pull.get("mergedBy")), "time": pull["mergedAt"]})
        else:
            items += [{"kind": "closed", "by": _login(event.get("actor")), "time": event.get("createdAt")}
                      for event in _nodes(pull, "timelineItems")]
        offered.append({"number": pull.get("number"), "title": pull.get("title", ""), "url": pull.get("url", ""),
                        "state": str(pull.get("state", "")).lower(),
                        "items": sorted((item for item in items if item["time"] and item["by"].casefold() != ours),
                                        key=lambda item: _when(item["time"]) or datetime.min.replace(tzinfo=timezone.utc))})
    mrdix_open = [{"number": pull.get("number"), "title": pull.get("title", "")}
                  for pull in _nodes((data.get("mrdix") or {}), "pullRequests")
                  if _login(pull.get("author")).casefold() != ours]
    rakuri255 = data.get("rakuri255") or {}
    # The commits that merged rakuri255's last pull requests: a pull request merged by a rebase has no mark of its own
    rakuri255_merged = {pull["mergeCommit"]["oid"]: str(pull.get("number"))
                        for pull in _nodes(rakuri255, "merged") if (pull.get("mergeCommit") or {}).get("oid")}
    return {"time": time, "offered": offered, "mrdix_open": mrdix_open,
            "rakuri255_open": (rakuri255.get("open") or {}).get("totalCount"), "rakuri255_merged": rakuri255_merged}


def _fetch_due(record: dict) -> bool:
    """Whether a source is fetched again: a day after it was, an hour after a try that failed."""
    now = datetime.now(timezone.utc)
    tried, fetched = _when(record.get("tried", "")), _when(record.get("fetched", ""))
    if record.get("error"):
        return tried is None or now - tried >= RETRY_AFTER
    return fetched is None or now - fetched >= FETCH_EVERY


class Board:
    def __init__(self, cwd: Path | None = None, root: Path | None = None):
        self.cwd = Path(cwd or Path.cwd())
        self.common = Path(_git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=self.cwd))
        self.root = Path(root) if root else self.common / BOARD_FOLDER
        self.claims_folder = self.root / "claims"
        self.agents_folder = self.root / "agents"
        self.read_folder = self.root / "read"
        self.messages_file = self.root / "messages.jsonl"
        self.forks_file = self.root / FORKS_FILE
        self.rakuri255_url = RAKURI255_URL

    # -- who is asking ------------------------------------------------------

    def _git_dir(self, cwd: Path | None = None) -> Path:
        return Path(_git("rev-parse", "--path-format=absolute", "--git-dir", cwd=cwd or self.cwd))

    def _identity_file(self, cwd: Path | None = None) -> Path | None:
        """Where a step's worktree keeps the name of its agent; none in the
        main checkout, which several agents share."""
        git_dir = self._git_dir(cwd)
        return None if git_dir == self.common else git_dir / "agent-name"

    def whoami(self, name: str | None = None) -> str:
        if name:
            return _check_name(name)
        file = self._identity_file()
        if file is not None and file.is_file():
            return file.read_text(encoding="utf-8").strip()
        if file is None:
            raise BoardError("say which agent you are: --as <name> (always in the main checkout, which "
                             "several agents share; register the name first)")
        raise BoardError("this worktree has no agent: --as <name>")

    def register(self, name: str, session: str | None = None, again: bool = False, model: str | None = None) -> dict:
        _check_name(name)
        if not (model or "").strip():
            raise BoardError("say the model of this session (--model, e.g. opus or sonnet): a step marked with a "
                             "model is claimed only by an agent of that model")
        file = self.agents_folder / f"{name}.json"
        if file.exists() and not again:
            raise BoardError(f"{name} is registered already: pick another name, or --again when it is you "
                             f"in a new session")
        self.agents_folder.mkdir(parents=True, exist_ok=True)
        agent = {"name": name, "session": session, "model": model.strip(), "registered": _now()}
        _write_json(file, agent)
        identity = self._identity_file()
        if identity is not None:
            identity.write_text(name + "\n", encoding="utf-8")
        return agent

    def agents(self) -> list[dict]:
        return list(self._records(self.agents_folder).values())

    def model_of(self, agent: str) -> str:
        """The model the agent registered with; "" for none (or an agent not registered)."""
        return str(self._records(self.agents_folder).get(agent, {}).get("model") or "")

    # -- steps --------------------------------------------------------------

    def worktree_steps_file(self) -> str:
        """The steps.md of this worktree, as the agent edits it."""
        return str(Path(_git("rev-parse", "--show-toplevel", cwd=self.cwd)) / STEPS_FILE)

    def load_steps(self, steps_file: str | None = None, fetch: bool = True) -> tuple[list[Step], str]:
        """The steps of main as the remote has it (where the merged pull
        requests mark their steps done), else of the local main, else of
        the file in this worktree (before steps.md is committed)."""
        if steps_file:
            return parse_steps(Path(steps_file).read_text(encoding="utf-8")), steps_file
        if fetch:
            try:
                subprocess.run(["git", "fetch", "--quiet", "origin", "main"], cwd=self.cwd,
                               capture_output=True, timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                pass
        for ref in ("origin/main", "main"):
            text = _git("show", f"{ref}:{STEPS_FILE}", cwd=self.cwd, check=False)
            if text:
                return parse_steps(text), f"{ref}:{STEPS_FILE}"
        file = Path(_git("rev-parse", "--show-toplevel", cwd=self.cwd)) / STEPS_FILE
        if file.is_file():
            return parse_steps(file.read_text(encoding="utf-8")), str(file)
        raise BoardError(f"there is no {STEPS_FILE}, neither on main nor in this worktree")

    @staticmethod
    def _step(steps: list[Step], step_id: str) -> Step:
        for step in steps:
            if step.id == step_id:
                return step
        raise BoardError(f"there is no step {step_id} in {STEPS_FILE}")

    @staticmethod
    def waiting_for(step: Step, steps: list[Step]) -> list[str]:
        done = {s.id for s in steps if s.status == "done"}
        return [dependency for dependency in step.depends_on if dependency not in done]

    def ready(self, steps: list[Step]) -> list[Step]:
        """Steps to be done whose dependencies are done and that nobody claimed, in the order of the plan."""
        claims = self.claims()
        return [step for step in steps
                if step.status == "todo" and step.id not in claims and not self.waiting_for(step, steps)]

    # -- claims -------------------------------------------------------------

    @staticmethod
    def _records(folder: Path) -> dict[str, dict]:
        records = {}
        if folder.is_dir():
            for file in sorted(folder.glob("*.json")):
                try:
                    records[file.stem] = json.loads(file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
        return records

    def claims(self) -> dict[str, dict]:
        """The claims; one that cannot be read (left half-written) is still a
        claim, which ``release --force`` removes."""
        claims = {}
        if self.claims_folder.is_dir():
            for file in sorted(self.claims_folder.glob("*.json")):
                try:
                    claim = json.loads(file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    claim = None
                if not isinstance(claim, dict):
                    claim = {"step": file.stem, "agent": "?", "state": "unreadable", "areas": [],
                             "note": f"cannot be read: release {file.stem} --force"}
                claims[file.stem] = claim
        return claims

    def overlapping_claims(self, step: Step) -> dict[str, dict]:
        return {step_id: claim for step_id, claim in self.claims().items()
                if step_id != step.id and _any_overlap(step.areas, claim.get("areas", []))}

    def claim(self, step_id: str, agent: str, steps: list[Step], overlap_ok: bool = False,
              force: bool = False, worktree: bool = False) -> dict:
        step = self._step(steps, step_id)
        if step.status != "todo":
            raise BoardError(f"{step.id} is {step.status}")
        # Not skipped by --force: the owner drops the field of the step instead
        model = self.model_of(agent)
        if step.model and not _of_model(model, step.model):
            registered = f"with the model {model}" if model else "without a model"
            raise BoardError(f"{step.id} is a step for {step.model} sessions (its Model in {STEPS_FILE}), and {agent} "
                             f"is registered {registered} (register --again --model ... when that is wrong)")
        waiting = self.waiting_for(step, steps)
        if waiting and not force:
            raise BoardError(f"{step.id} waits for {', '.join(waiting)} (--force claims it anyway, "
                             f"only when the owner said so)")
        if not force and _of_model(model, CHECK_MODEL):
            try:
                forks = self.forks()
            except BoardError:
                forks = None  # (forks that cannot be counted do not hold up the steps)
            if forks and forks.due and not forks.take:
                raise BoardError("a check of the forks is due (" + "; ".join(forks.due) + "): take it before a step "
                                 "(forks --take; CLAUDE.md, \"Checking the forks\")")
        path = self._worktree_path(step) if worktree else None
        # Without a worktree of its own, the step is worked on in the branch checked out here
        branch = (f"agent/{step.id.lower()}-{_slug(step.title)}" if path
                  else _git("branch", "--show-current", cwd=self.cwd, check=False) or "HEAD")
        claim_file = self.claims_folder / f"{step.id}.json"
        with _locked(self.claims_folder / ".lock"):
            claims = self.claims()
            if step.id in claims:
                raise BoardError(f"{step.id} is claimed by {claims[step.id].get('agent')}")
            overlapping = self.overlapping_claims(step)
            if overlapping and not overlap_ok:
                others = ", ".join(f"{step_id} ({claim.get('agent')})" for step_id, claim in overlapping.items())
                raise BoardError(f"{step.id} changes files that {others} change too. Write to them first "
                                 f"(post --to <name> --step {step.id} --kind question ...), agree who changes "
                                 f"what, then claim with --overlap-ok")
            record = {"step": step.id, "title": step.title, "agent": agent, "branch": branch,
                      "worktree": str(path) if path else str(self.cwd), "areas": step.areas,
                      "state": "working", "claimed": _now(), "updated": _now()}
            # Published whole in one step (a link fails when the file exists), so
            # no agent ever sees a claim without its record
            temporary = claim_file.with_name(f".{claim_file.name}.{os.getpid()}")
            temporary.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            try:
                os.link(temporary, claim_file)
            except FileExistsError:
                raise BoardError(f"{step.id} was claimed by another agent a moment ago") from None
            finally:
                temporary.unlink(missing_ok=True)
        continued = False
        if path:
            try:
                continued = self._add_worktree(path, branch, agent)
            except (BoardError, OSError):
                claim_file.unlink(missing_ok=True)
                raise
        note = f"claimed {step.id} · {step.title}"
        if continued:
            note += f" (continues {branch})"
        if overlapping:
            note += " (shares files with " + ", ".join(overlapping) + ")"
        self.post(agent, note, step=step.id)
        record["continued"] = continued
        return record

    def _worktree_path(self, step: Step) -> Path:
        # The first worktree of the list is the main checkout
        first = _git("worktree", "list", "--porcelain", cwd=self.cwd).splitlines()[0]
        return Path(first.split(" ", 1)[1]).parent / WORKTREES_FOLDER / step.id

    def _add_worktree(self, path: Path, branch: str, agent: str) -> bool:
        """A worktree for the step at ``path``; whether it continues the
        branch of an earlier claim (one that was given back undone)."""
        if path.exists():
            raise BoardError(f"{path} exists already: remove it (git worktree remove) or work in it")
        path.parent.mkdir(parents=True, exist_ok=True)
        continued = bool(_git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=self.cwd, check=False))
        if continued:
            _git("worktree", "add", str(path), branch, cwd=self.cwd)
        else:
            _git("worktree", "add", "-b", branch, str(path), self._main(), cwd=self.cwd)
        # The new worktree knows who works in it
        try:
            self._identity_file(path).write_text(agent + "\n", encoding="utf-8")
        except OSError as e:
            _git("worktree", "remove", "--force", str(path), cwd=self.cwd, check=False)
            raise BoardError(f"could not name the agent of the worktree {path}: {e}") from None
        return continued

    def _own_claim(self, step_id: str, agent: str, force: bool) -> tuple[Path, dict]:
        file = self.claims_folder / f"{step_id}.json"
        claims = self.claims()
        if step_id not in claims:
            raise BoardError(f"{step_id} is not claimed")
        claim = claims[step_id]
        if claim.get("agent") != agent and not force:
            raise BoardError(f"{step_id} is claimed by {claim.get('agent')}, not by {agent}")
        return file, claim

    def set_state(self, step_id: str, agent: str, state: str, note: str = "", force: bool = False) -> dict:
        if state not in CLAIM_STATES:
            raise BoardError(f"the state is one of {', '.join(CLAIM_STATES)}")
        file, claim = self._own_claim(step_id, agent, force)
        if state == "blocked" and not note:
            raise BoardError("say what blocks the step (--note)")
        claim.update(state=state, updated=_now(), note=note)
        _write_json(file, claim)
        self.post(agent, f"{step_id} is {state}" + (f": {note}" if note else ""), step=step_id,
                  kind="blocked" if state == "blocked" else "note")
        return claim

    def release(self, step_id: str, agent: str, text: str = "", kind: str = "note", force: bool = False) -> None:
        file, _ = self._own_claim(step_id, agent, force)
        file.unlink(missing_ok=True)
        self.post(agent, f"released {step_id}" + (f": {text}" if text else ""), step=step_id, kind=kind)

    # -- messages -----------------------------------------------------------

    def post(self, agent: str, text: str, to: str = EVERYONE, step: str | None = None, kind: str = "note") -> dict:
        if kind not in MESSAGE_KINDS:
            raise BoardError(f"the kind of a message is one of {', '.join(MESSAGE_KINDS)}")
        if not text.strip():
            raise BoardError("the message is empty")
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.messages_file, "a+", encoding="utf-8") as file:
            if fcntl:
                fcntl.flock(file, fcntl.LOCK_EX)
            file.seek(0)
            last = max((message["id"] for message in self._parse_messages(file.read())), default=0)
            message = {"id": last + 1, "time": _now(), "from": agent, "to": to, "step": step,
                       "kind": kind, "text": text.strip()}
            file.seek(0, os.SEEK_END)
            file.write(json.dumps(message, ensure_ascii=False) + "\n")
            file.flush()
        return message

    @staticmethod
    def _parse_messages(text: str) -> list[dict]:
        messages = []
        for line in text.splitlines():
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and isinstance(message.get("id"), int):
                messages.append(message)
        return messages

    def messages(self) -> list[dict]:
        if not self.messages_file.is_file():
            return []
        return self._parse_messages(self.messages_file.read_text(encoding="utf-8"))

    def inbox(self, agent: str, steps: list[Step], peek: bool = False) -> list[dict]:
        """The new messages for ``agent``: to it, to all, and about its steps
        or steps that change the files its steps change."""
        cursor_file = self.read_folder / agent
        try:
            cursor = int(cursor_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            cursor = 0
        claims = self.claims()
        mine = {step_id for step_id, claim in claims.items() if claim.get("agent") == agent}
        my_areas = [area for step_id in mine for area in claims[step_id].get("areas", [])]
        areas_of = {step.id: step.areas for step in steps}

        def for_me(message: dict) -> bool:
            if message.get("from") == agent:
                return False
            if message.get("to") in (agent, EVERYONE) or message.get("step") in mine:
                return True
            return _any_overlap(areas_of.get(message.get("step"), []), my_areas)

        messages = self.messages()
        new = [message for message in messages if message["id"] > cursor and for_me(message)]
        if not peek and messages:
            self.read_folder.mkdir(parents=True, exist_ok=True)
            _write_text(cursor_file, str(max(message["id"] for message in messages)))
        return new

    # -- the forks ----------------------------------------------------------

    def _main(self) -> str:
        return next((ref for ref in ("origin/main", "main")
                     if _git("rev-parse", "--verify", "--quiet", ref, cwd=self.cwd, check=False)), "HEAD")

    def _commit(self, ref: str) -> str:
        """The commit of a ref; "" when there is none."""
        return _git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=self.cwd, check=False)

    def _is_ancestor(self, commit: str, of: str) -> bool:
        # (a commit this repository does not have is in no history)
        return subprocess.run(["git", "merge-base", "--is-ancestor", commit, of], cwd=self.cwd,
                              capture_output=True).returncode == 0

    def _log(self, *args: str) -> list[tuple[str, str]]:
        lines = _git("log", "--format=%H%x09%s", *args, cwd=self.cwd).splitlines()
        return [(line.split("\t", 1)[0], line.split("\t", 1)[1]) for line in lines if "\t" in line]

    def _rakuri255_commits(self, head: str, *revisions: str, merged: dict[str, str]) -> list[tuple[str, str, str]]:
        """rakuri255's commits of ``revisions`` on his main up to ``head``,
        newest first, each with the number of the pull request it merged (""
        for one pushed to main). A pull request counts once: its merge commit,
        its squashed commit or the commit GitHub merged it with (``merged``,
        for one merged by a rebase), not the commits of its branch; a merge of
        main into itself (a git pull with commits of one's own) counts as
        nothing."""
        rows = [line.split("\t", 2) for line in _git("log", "--format=%H%x09%P%x09%s", *revisions, cwd=self.cwd).splitlines()]
        found = {row[0]: (row[1].split(), row[2]) for row in rows if len(row) == 3}
        # Main itself, from the head: the first parents, and both sides of a git pull (which puts the pull requests
        # merged on GitHub on its second parent), never into a pull request's branch (where a contributor's own
        # "Merge pull request #1 from rakuri255/main" holds all of main)
        on_main, todo = set(), [head]
        while todo:
            commit = todo.pop()
            if commit in on_main or commit not in found:
                continue
            parents, subject = found[commit]
            pull = merged.get(commit) or _pull_request(subject)
            on_main.add(commit)
            todo += parents[:1] if pull or len(parents) < 2 else parents
        return [(commit, subject, merged.get(commit) or _pull_request(subject))
                for commit, (parents, subject) in found.items()
                if commit in on_main and (len(parents) < 2 or merged.get(commit) or _pull_request(subject))]

    def _forks_state(self) -> dict:
        try:
            state = json.loads(self.forks_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return state if isinstance(state, dict) else {}

    @contextmanager
    def _forks_changed(self):
        """The state of the forks, written back when the block changed it and ended without an error; one agent
        at a time."""
        with _locked(self.root / ".forks.lock"):
            state = self._forks_state()
            before = json.dumps(state, sort_keys=True)
            yield state
            if json.dumps(state, sort_keys=True) != before:
                _write_json(self.forks_file, state)

    def _fetch(self, *args: str) -> None:
        # No prompt for a password or a passphrase: a fetch that needs one fails (an ssh of the user's own stays)
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        if not (env.get("GIT_SSH_COMMAND") or env.get("GIT_SSH")
                or _git("config", "core.sshCommand", cwd=self.cwd, check=False)):
            env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
        try:
            result = subprocess.run(["git", "fetch", "--quiet", "--no-tags", *args], cwd=self.cwd, capture_output=True,
                                    text=True, timeout=FETCH_TIMEOUT, env=env, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise _FetchError(f"git fetch took more than {FETCH_TIMEOUT} s") from None
        except OSError as e:
            raise _FetchError(f"git fetch: {e}") from None
        if result.returncode != 0:
            raise _FetchError((result.stderr.strip().splitlines() or ["git fetch failed"])[0])

    def _fetch_mrdix(self) -> None:
        if MRDIX_REMOTE not in _git("remote", cwd=self.cwd, check=False).split():
            raise _FetchError(f"there is no remote {MRDIX_REMOTE} "
                              f"(git remote add {MRDIX_REMOTE} https://github.com/{MRDIX_REPOSITORY})")
        self._fetch(MRDIX_REMOTE, f"+refs/heads/main:refs/remotes/{MRDIX_REMOTE}/main")

    def _fetch_rakuri255(self) -> None:
        # (+: a rewritten history replaces the one fetched before)
        self._fetch(self.rakuri255_url, f"+refs/heads/main:{RAKURI255_REF}")

    def _ask_github(self, variables: dict) -> dict:
        """GitHub's answer to the board's query, through gh and its login."""
        command = ["gh", "api", "graphql", "-f", f"query={_GITHUB_QUERY}"]
        for name, value in variables.items():
            command += ["-f", f"{name}={value}"]
        try:
            result = subprocess.run(command, cwd=self.cwd, capture_output=True, text=True, timeout=FETCH_TIMEOUT,
                                    env={**os.environ, "GH_PROMPT_DISABLED": "1"}, stdin=subprocess.DEVNULL)
        except FileNotFoundError:
            raise _FetchError("gh is not installed") from None
        except subprocess.TimeoutExpired:
            raise _FetchError(f"GitHub did not answer in {FETCH_TIMEOUT} s") from None
        except OSError as e:
            raise _FetchError(f"gh: {e}") from None
        if result.returncode != 0:
            raise _FetchError("gh: " + (result.stderr.strip().splitlines() or ["failed"])[0])
        try:
            answer = json.loads(result.stdout)
        except ValueError:
            raise _FetchError("gh: the answer is no JSON") from None
        if not isinstance(answer, dict) or answer.get("errors") or not isinstance(answer.get("data"), dict):
            errors = answer.get("errors") if isinstance(answer, dict) else None
            messages = [str(error.get("message", error)) if isinstance(error, dict) else str(error)
                        for error in (errors if isinstance(errors, list) else [])]
            raise _FetchError("GitHub: " + ("; ".join(messages) or "no data"))
        return answer["data"]

    def _fetch_github(self) -> dict:
        found = re.search(r"github\.com[:/]+([^/]+)/", _git("remote", "get-url", "origin", cwd=self.cwd, check=False))
        if not found:
            raise _FetchError("origin is not a repository on GitHub, so nothing was offered to MrDix from it")
        ours = found.group(1)
        # Before the question: what happens while GitHub answers is news at the next fetch
        time = _now()
        mrdix_owner, mrdix_name = MRDIX_REPOSITORY.split("/")
        rakuri255_owner, rakuri255_name = RAKURI255_REPOSITORY.split("/")
        # (the 50 offers with the latest news: an older one has none)
        data = self._ask_github({"offered": f"repo:{MRDIX_REPOSITORY} is:pr author:{ours} sort:updated-desc",
                                 "mrdixOwner": mrdix_owner, "mrdixName": mrdix_name,
                                 "rakuri255Owner": rakuri255_owner, "rakuri255Name": rakuri255_name})
        return _github_answer(data, ours, _git("config", "user.email", cwd=self.cwd, check=False), time)

    def fetch_forks(self, now: bool = False) -> None:
        """Fetches MrDix's main, rakuri255's main and GitHub's answer about
        the pull requests: each at most once a day and, after a try that
        failed, again after an hour; ``now`` fetches them all now. While
        another agent fetches, this one does not wait for it, unless it
        fetches now. (origin's main is fetched by every command already.)"""
        with _locked_or_busy(self.root / ".forks-fetch.lock", wait=now) as got:
            if not got:
                return
            sources = self._forks_state().get("sources", {})
            fetched, github = {}, None
            for source, fetch in (("mrdix", self._fetch_mrdix), ("rakuri255", self._fetch_rakuri255),
                                  ("github", self._fetch_github)):
                record = sources.get(source, {})
                if not now and not _fetch_due(record):
                    continue
                tried = _now()
                try:
                    answer = fetch()
                except _FetchError as e:
                    fetched[source] = {**record, "tried": tried, "error": str(e)}
                    continue
                fetched[source] = {"fetched": tried, "tried": tried, "error": ""}
                if source == "github":
                    github = answer
            if not fetched:
                return
            with self._forks_changed() as state:
                state.setdefault("sources", {}).update(fetched)
                if github is not None:
                    state["github"] = github

    def forks(self) -> Forks:
        """How far the forks have moved since the last check, and whether a
        check is due; from the refs as last fetched and GitHub's last answer
        (nothing is fetched here)."""
        state = self._forks_state()
        checked = {**FIRST_CHECKED, **state.get("checked", {})}
        github = state.get("github") or {}
        forks = Forks(sources=state.get("sources", {}), take=state.get("take"),
                      checked={key: state.get("checked", {}).get(key) for key in ("by", "time")},
                      rakuri255_checked=checked["rakuri255"], github_time=github.get("time", ""),
                      mrdix_open=github.get("mrdix_open") or [], rakuri255_open=github.get("rakuri255_open"))
        main = self._main()
        forks.mrdix_remote = MRDIX_REMOTE in _git("remote", cwd=self.cwd, check=False).split()
        forks.mrdix_head = self._commit(f"refs/remotes/{MRDIX_REMOTE}/main")
        if forks.mrdix_head:
            # (when MrDix's history lost the checked head, all his commits that main lacks are new)
            known = [f"^{checked['mrdix']}"] if self._is_ancestor(checked["mrdix"], forks.mrdix_head) else []
            new = set(_git("rev-list", forks.mrdix_head, f"^{main}", *known, cwd=self.cwd).splitlines())
            forks.mrdix_commits = [(commit, subject, commit in new)
                                   for commit, subject in self._log(f"{main}..{forks.mrdix_head}")]
        forks.rakuri255_head = self._commit(RAKURI255_REF)
        if forks.rakuri255_head:
            base = checked["rakuri255"]
            if not self._is_ancestor(base, forks.rakuri255_head):
                # Rewritten: the new history since it meets the checked one, else its last commits
                forks.rakuri255_rewritten = True
                base = _git("merge-base", base, forks.rakuri255_head, cwd=self.cwd, check=False)
            # (the last commits: 20 of main, out of the last 200, which have those of the pull requests' branches too)
            revisions = [f"{base}..{forks.rakuri255_head}"] if base else ["-n", "200", forks.rakuri255_head]
            forks.rakuri255_commits = self._rakuri255_commits(forks.rakuri255_head, *revisions,
                                                              merged=github.get("rakuri255_merged") or {})
            if not base:
                forks.rakuri255_commits = forks.rakuri255_commits[:20]
        since, seen = checked.get("github", ""), set(checked.get("commits") or [])

        def new(item: dict) -> bool:
            # A commit is news until a check has seen it, whenever it was made
            return item.get("oid") not in seen if item.get("oid") else _after(item.get("time", ""), since)

        forks.offered = [{**pull, "news": [item for item in pull.get("items", []) if new(item)]}
                         for pull in github.get("offered") or []]
        if forks.mrdix_new >= MRDIX_DUE:
            forks.due.append(f"MrDix: {_counted(forks.mrdix_new, 'commit')} since the last check")
        if forks.rakuri255_rewritten:
            forks.due.append(f"rakuri255: the checked head {forks.rakuri255_checked[:7]} is no longer in its history")
        elif forks.rakuri255_pulls:
            forks.due.append(f"rakuri255: {_counted(forks.rakuri255_pulls, 'merged pull request')} since the last check")
        forks.due += [f"news on #{pull['number']} offered to MrDix" for pull in forks.offered if pull["news"]]
        return forks

    def forks_status(self, fetch: bool = True) -> Forks:
        """The forks as status shows them: fetched when it is time, and a check
        that became due told to all agents once while nobody has taken it
        (and again when it comes back after it was checked or synced away)."""
        if fetch:
            self.fetch_forks()
        with self._forks_changed() as state:
            # Counted under the lock: a check or a take of another agent meanwhile is seen
            forks = self.forks()
            tell = bool(forks.due) and not forks.take and not state.get("due_posted")
            if tell:
                state["due_posted"] = True
            elif not forks.due and state.get("due_posted"):
                state["due_posted"] = False
        if tell:
            self.post(BOARD_AGENT, "A check of the forks is due (" + "; ".join(forks.due) + "): the next free Opus "
                      "agent takes it before a step (forks --take; CLAUDE.md, \"Checking the forks\")")
        return forks

    def show_forks(self, agent: str, forks: Forks) -> None:
        """Remembers what ``forks`` showed the agent: ``forks --checked`` marks that, not what came later."""
        commits = [item["oid"] for pull in forks.offered for item in pull.get("items", []) if item.get("oid")]
        with self._forks_changed() as state:
            state.setdefault("shown", {})[agent] = {"mrdix": forks.mrdix_head, "rakuri255": forks.rakuri255_head,
                                                     "github": forks.github_time, "commits": commits, "time": _now()}

    def _check_model(self, agent: str) -> None:
        model = self.model_of(agent)
        if not _of_model(model, CHECK_MODEL):
            registered = f"with the model {model}" if model else "without a model"
            raise BoardError(f"the check of the forks is done by an Opus session, and {agent} is registered "
                             f"{registered} (CLAUDE.md, \"Checking the forks\")")

    def take_forks(self, agent: str, force: bool = False) -> dict:
        self._check_model(agent)
        with self._forks_changed() as state:
            take = state.get("take")
            if take and take.get("agent") != agent and not force:
                raise BoardError(f"the check of the forks is taken by {take.get('agent')} ({_age(take.get('time', ''))})")
            state["take"] = {"agent": agent, "time": _now()}
        self.post(agent, "took the check of the forks")
        return state["take"]

    def release_forks(self, agent: str, text: str = "", force: bool = False) -> None:
        with self._forks_changed() as state:
            take = state.get("take")
            if not take:
                raise BoardError("nobody has taken the check of the forks")
            if take.get("agent") != agent and not force:
                raise BoardError(f"the check of the forks is taken by {take.get('agent')}, not by {agent}")
            state["take"] = None
        self.post(agent, "released the check of the forks" + (f": {text}" if text else ""))

    def check_forks(self, agent: str, summary: str, force: bool = False) -> dict:
        """Marks as checked what ``forks`` last showed the agent (MrDix's and
        rakuri255's heads, GitHub's answer), ends the take and posts the
        summary as a decision."""
        if not summary.strip():
            raise BoardError("say what the check found and what the owner decided (posted as a decision)")
        self._check_model(agent)
        with self._forks_changed() as state:
            take = state.get("take")
            if take and take.get("agent") != agent and not force:
                raise BoardError(f"the check of the forks is taken by {take.get('agent')}, not by {agent}")
            shown = state.get("shown", {}).pop(agent, None)
            if not shown:
                raise BoardError("look first (forks): --checked marks what it showed you")
            last = _when(state.get("checked", {}).get("time", ""))
            if last and (_when(shown.get("time", "")) or last) < last:
                # (marking it would take the checked heads back to what was checked before)
                raise BoardError("the forks were checked after you looked: look again (forks)")
            checked = {key: value for key, value in state.get("checked", {}).items()
                       if key in ("mrdix", "rakuri255", "github", "commits")}
            # (what could not be shown, as a fork never fetched, stays as it was checked before)
            checked.update({key: shown[key] for key in ("mrdix", "rakuri255", "github") if shown.get(key)})
            if shown.get("github"):
                checked["commits"] = shown.get("commits") or []
            checked.update(by=agent, time=_now())
            state.update(checked=checked, take=None, due_posted=False)
        marked = {**FIRST_CHECKED, **checked}
        self.post(agent, f"Checked the forks (MrDix {marked['mrdix'][:7]}, rakuri255 {marked['rakuri255'][:7]}, "
                         f"GitHub as of {marked.get('github') or '-'}): {summary.strip()}", kind="decision")
        return checked


# -- output ---------------------------------------------------------------

def format_message(message: dict) -> str:
    about = f" [{message['step']}]" if message.get("step") else ""
    to = "" if message.get("to") == EVERYONE else f" -> {message.get('to')}"
    return (f"#{message['id']} {_age(message.get('time', ''))} {message.get('from')}{to}{about} "
            f"{message.get('kind')}: {message.get('text')}")


_SOURCES = {"mrdix": "MrDix", "rakuri255": "rakuri255", "github": "GitHub"}


def _fetched(sources: dict) -> str:
    """When the forks were fetched (the oldest of them), and the fetches that failed."""
    times = [_when(record.get("fetched", "")) for record in sources.values()]
    times = [time for time in times if time]
    parts = [f"fetched {_age(min(times).isoformat())}" if times else "not fetched yet"]
    parts += [f"{_SOURCES.get(source, source)} failed {_age(record.get('tried', ''))}: {record['error']}"
              for source, record in sources.items() if record.get("error")]
    return "; ".join(parts)


def _item_text(item: dict) -> str:
    return f"{item.get('kind')} by {item.get('by')}"


def _forks_head(forks: Forks) -> str:
    checked = (f"last checked {_age(forks.checked['time'])} by {forks.checked.get('by')}"
               if forks.checked.get("time") else "no check yet")
    head = f"Forks ({_fetched(forks.sources)}; {checked}):"
    taken = f"{forks.take.get('agent')} ({_age(forks.take.get('time', ''))})" if forks.take else ""
    if forks.due:
        return head + (f" a check is due, taken by {taken}" if taken else
                       " a check is due, for the next free Opus agent before it takes a step "
                       "(forks --take; CLAUDE.md, \"Checking the forks\")")
    return head + (f" a check is taken by {taken}" if taken else "")


def _mrdix_text(forks: Forks) -> str:
    if not forks.mrdix_remote:
        text = f"no remote {MRDIX_REMOTE} (git remote add {MRDIX_REMOTE} https://github.com/{MRDIX_REPOSITORY})"
    elif not forks.mrdix_head:
        text = "not fetched yet"
    else:
        text = f"{_counted(len(forks.mrdix_commits), 'commit')} not in main ({forks.mrdix_new} since the last check)"
    if forks.github_time:
        numbers = ", ".join(f"#{pull['number']}" for pull in forks.mrdix_open)
        text += "; " + _counted(len(forks.mrdix_open), "open pull request") + (f" ({numbers})" if numbers else "")
    return text


def _rakuri255_text(forks: Forks) -> str:
    if not forks.rakuri255_head:
        text = "not fetched yet"
    else:
        others = len(forks.rakuri255_commits) - forks.rakuri255_pulls
        text = (f"{_counted(forks.rakuri255_pulls, 'merged pull request')} and {_counted(others, 'other commit')} "
                + (f"in its new history: the checked head {forks.rakuri255_checked[:7]} is no longer in it (rewritten)"
                   if forks.rakuri255_rewritten else "since the last check"))
    if forks.rakuri255_open is not None:
        text += f"; {_counted(forks.rakuri255_open, 'open pull request')}"
    return text


def format_forks(forks: Forks) -> list[str]:
    """The block of status about the forks: a line about the check, one for each fork, one for the offers."""
    offers = []
    for pull in forks.offered:
        news = pull["news"]
        new = ("; new: " + ", ".join(_item_text(item) for item in news[:3]) + (", ..." if len(news) > 3 else "")
               if news else "")
        offers.append(f"#{pull['number']} ({pull['state']}{new})")
    offered = ", ".join(offers) if offers else ("none" if forks.github_time else "not asked yet")
    return [_forks_head(forks), f"  MrDix: {_mrdix_text(forks)}", f"  rakuri255: {_rakuri255_text(forks)}",
            f"  Offered to MrDix: {offered}"]


def format_forks_details(forks: Forks) -> str:
    """What ``forks`` shows the agent that checks them: every commit, pull request and news counted."""
    lines = [_forks_head(forks)]
    mrdix_head = f" ({MRDIX_REMOTE}/main {forks.mrdix_head[:7]})" if forks.mrdix_head else ""
    lines.append(f"MrDix{mrdix_head}: {_mrdix_text(forks)}")
    lines += [f"  {'new' if new else '   '} {commit[:7]} {subject}" for commit, subject, new in forks.mrdix_commits]
    lines += [f"  open: #{pull['number']} {pull['title']}" for pull in forks.mrdix_open]
    rakuri255_head = (f" ({forks.rakuri255_head[:7]}, checked {forks.rakuri255_checked[:7]})"
                      if forks.rakuri255_head else "")
    lines.append(f"rakuri255{rakuri255_head}: {_rakuri255_text(forks)}")
    lines += [f"  {('PR #' + pull) if pull else 'commit':8} {commit[:7]} {subject}"
              for commit, subject, pull in forks.rakuri255_commits]
    lines.append("Offered to MrDix:" + ("" if forks.offered else (" none" if forks.github_time else " not asked yet")))
    for pull in forks.offered:
        lines.append(f"  #{pull['number']} {pull['title']} ({pull['state']}) {pull['url']}")
        earlier = len(pull.get("items", [])) - len(pull["news"])
        if earlier:
            lines.append(f"    ({earlier} earlier, checked before)")
        for item in pull["news"]:
            when = _when(item.get("time", ""))
            lines.append(f"    new {when.strftime('%Y-%m-%d %H:%M') if when else '?'} {_item_text(item)}")
    if forks.due:
        lines.append("A check is due: " + "; ".join(forks.due) + ".")
    else:
        lines.append("No check is due.")
    lines.append("Once the owner has decided: forks --checked \"<summary>\" marks what is shown here as checked.")
    return "\n".join(lines)


def format_status(board: Board, steps: list[Step], source: str, agent: str | None,
                  forks: Forks | None = None) -> str:
    claims = board.claims()
    lines = [f"Steps from {source}", ""]
    if forks:
        lines += format_forks(forks) + [""]
    ready = board.ready(steps)
    lines.append("Ready (take the first one that fits):")
    for step in ready:
        model = f"  [{step.model}]" if step.model else ""
        owner = f"  [needs the owner: {step.needs_owner}]" if step.needs_owner else ""
        shared = board.overlapping_claims(step)
        shares = f"  [shares files with {', '.join(shared)}]" if shared else ""
        lines.append(f"  {step.id} · {step.title}{model}{owner}{shares}")
    if not ready:
        lines.append("  -")
    lines.append("In progress:")
    for step_id, claim in claims.items():
        note = f" - {claim['note']}" if claim.get("note") else ""
        lines.append(f"  {step_id} · {claim.get('title')} - {claim.get('agent')}, {claim.get('state')} "
                     f"({_age(claim.get('updated', ''))}){note}")
    if not claims:
        lines.append("  -")
    waiting = [step for step in steps if step.status == "todo" and step.id not in claims
               and board.waiting_for(step, steps)]
    lines.append("Waiting:")
    lines.extend(f"  {step.id} · {step.title}{f'  [{step.model}]' if step.model else ''} "
                 f"(for {', '.join(board.waiting_for(step, steps))})"
                 for step in waiting)
    if not waiting:
        lines.append("  -")
    done = [step.id for step in steps if step.status == "done"]
    lines.append("Done: " + (", ".join(done) if done else "-"))
    agents = board.agents()

    def about(record: dict) -> str:
        parts = ([f"session {record['session']}"] if record.get("session") else []) + (
            [record["model"]] if record.get("model") else [])
        return f" ({', '.join(parts)})" if parts else ""

    lines.append("Agents: " + (", ".join(record["name"] + about(record) for record in agents) if agents else "-"))
    if agent:
        unread = len(board.inbox(agent, steps, peek=True))
        lines.append(f"Unread for {agent}: {unread}" + (" (python3 tools/agent_board.py inbox)" if unread else ""))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Board of the agents that work on this project.")
    parser.add_argument("--as", dest="agent", help="the agent's name (default: the one registered in this worktree)")
    parser.add_argument("--steps", help=f"read the steps from this file instead of {STEPS_FILE} of main")
    parser.add_argument("--no-fetch", action="store_true", help="do not fetch main and the forks first")
    parser.add_argument("--board", help=argparse.SUPPRESS)  # another board folder (for the tests)
    commands = parser.add_subparsers(dest="command", required=True)

    register = commands.add_parser("register", help="name the agent that works in this worktree")
    register.add_argument("--name", required=True)
    register.add_argument("--session", help="its name for SendMessage (as ListAgents shows it)")
    register.add_argument("--again", action="store_true", help="register a name already on the board (yours, in a new session)")
    register.add_argument("--model", required=True,
                          help="the model of the session (opus, sonnet, ...): a step marked with a model "
                               "is claimed only by an agent of that model")

    commands.add_parser("status", help="the forks; ready, claimed, waiting and done steps; the agents")
    commands.add_parser("check", help=f"check the {STEPS_FILE} of this worktree")

    claim = commands.add_parser("claim", help="claim a step")
    claim.add_argument("step")
    claim.add_argument("--worktree", action="store_true",
                       help=f"make a worktree and branch for it in ../{WORKTREES_FOLDER}/<step>")
    claim.add_argument("--overlap-ok", action="store_true",
                       help="claim although a claimed step changes the same files (after writing to its agent)")
    claim.add_argument("--force", action="store_true",
                       help="claim although dependencies are not done or a check of the forks is due")

    state = commands.add_parser("state", help="set the state of a claimed step")
    state.add_argument("step")
    state.add_argument("state", choices=CLAIM_STATES)
    state.add_argument("--note", default="")
    state.add_argument("--force", action="store_true", help="for a step of another agent (the owner only)")

    for name, help_text in (("release", "give a step back undone"),
                            ("finish", "give a step back done, with a handover note")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("step")
        command.add_argument("text", nargs="?" if name == "release" else None, default="")
        command.add_argument("--force", action="store_true", help="for a step of another agent (the owner only)")

    post = commands.add_parser("post", help="write a message")
    post.add_argument("text")
    post.add_argument("--to", default=EVERYONE, help="an agent's name (default: all)")
    post.add_argument("--step")
    post.add_argument("--kind", default="note", choices=MESSAGE_KINDS)

    inbox = commands.add_parser("inbox", help="the new messages for this agent")
    inbox.add_argument("--peek", action="store_true", help="show them without marking them read")

    log = commands.add_parser("log", help="the last messages")
    log.add_argument("-n", type=int, default=20)
    log.add_argument("--step")

    forks = commands.add_parser("forks", help="what is new in MrDix's fork, in rakuri255's and on the pull requests "
                                              "offered to MrDix (fetched now); the check of them")
    check = forks.add_mutually_exclusive_group()
    check.add_argument("--take", action="store_true", help="take the check (CLAUDE.md, \"Checking the forks\")")
    check.add_argument("--checked", metavar="SUMMARY",
                       help="mark what forks showed you last as checked, once the owner has decided; "
                            "the summary is posted as a decision")
    check.add_argument("--release", metavar="WHY", nargs="?", const="", help="give the check back unfinished")
    forks.add_argument("--force", action="store_true", help="for a check taken by another agent (the owner only)")
    return parser


def main(argv: list[str] | None = None, cwd: Path | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        board = Board(cwd=cwd, root=Path(args.board) if args.board else None)
        if args.command == "register":
            board.register(args.name, args.session, again=args.again, model=args.model)
            print(f"Registered {args.name} ({args.model.strip()}) for {board.cwd}")
            return 0
        # check: the steps as this worktree has them (an edit is checked before it is committed)
        steps_file = args.steps or (board.worktree_steps_file() if args.command == "check" else None)
        steps, source = board.load_steps(steps_file, fetch=not args.no_fetch)
        if args.command == "check":
            problems = check_steps(steps)
            for problem in problems:
                print(problem)
            print(f"{len(steps)} steps in {source}, " + (f"{len(problems)} problems" if problems else "no problems"))
            return 1 if problems else 0
        if args.command == "status":
            agent = None
            try:
                agent = board.whoami(args.agent)
            except BoardError:
                pass
            forks = None
            try:
                forks = board.forks_status(fetch=not args.no_fetch)
            except (BoardError, OSError) as e:
                print(f"board: the forks could not be counted: {e}", file=sys.stderr)
            print(format_status(board, steps, source, agent, forks))
            return 0
        if args.command == "log":
            messages = [m for m in board.messages() if not args.step or m.get("step") == args.step]
            for message in messages[-args.n:]:
                print(format_message(message))
            return 0
        agent = board.whoami(args.agent)
        if args.command == "claim":
            record = board.claim(args.step, agent, steps, overlap_ok=args.overlap_ok, force=args.force,
                                 worktree=args.worktree)
            print(f"{agent} claimed {args.step}. Branch {record['branch']}"
                  + (" (continues the work of an earlier claim)" if record["continued"] else "")
                  + f", worktree {record['worktree']}")
            step = Board._step(steps, args.step)
            if step.changes_charts.lower().startswith("yes"):
                print("This step changes charts: it needs a benchmark before merging (CLAUDE.md, Chart gate).")
            if step.needs_owner:
                print(f"Needs the owner: {step.needs_owner}")
        elif args.command == "state":
            board.set_state(args.step, agent, args.state, args.note, force=args.force)
            print(f"{args.step} is {args.state}")
        elif args.command == "release":
            board.release(args.step, agent, args.text, force=args.force)
            print(f"Released {args.step}")
        elif args.command == "finish":
            board.release(args.step, agent, args.text, kind="handover", force=args.force)
            print(f"Finished {args.step}")
        elif args.command == "post":
            message = board.post(agent, args.text, to=args.to, step=args.step, kind=args.kind)
            print(format_message(message))
        elif args.command == "inbox":
            messages = board.inbox(agent, steps, peek=args.peek)
            for message in messages:
                print(format_message(message))
            if not messages:
                print("No new messages")
        elif args.command == "forks":
            if args.take:
                board.take_forks(agent, force=args.force)
                print(f"{agent} took the check of the forks: forks shows what is new")
            elif args.checked is not None:
                board.check_forks(agent, args.checked, force=args.force)
                print("The forks are checked; the summary is on the board")
            elif args.release is not None:
                board.release_forks(agent, args.release, force=args.force)
                print("Released the check of the forks")
            else:
                if not args.no_fetch:
                    board.fetch_forks(now=True)
                forks = board.forks_status(fetch=False)
                board.show_forks(agent, forks)
                print(format_forks_details(forks))
        return 0
    except BoardError as e:
        print(f"board: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
