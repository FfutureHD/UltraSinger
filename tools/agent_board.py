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

Only the standard library is used: the board works before the project's
environment does.

Usage (in the main checkout, with --as; in a step's worktree, without):
    python3 tools/agent_board.py register --name ada --session "ada"
    python3 tools/agent_board.py --as ada status
    python3 tools/agent_board.py --as ada claim C2 --worktree
    python3 tools/agent_board.py inbox
    python3 tools/agent_board.py post "run() now calls _word_steps()" --step C2
    python3 tools/agent_board.py post "May I move _align_plain_lyrics?" --to bob --kind question
    python3 tools/agent_board.py state C2 review
    python3 tools/agent_board.py finish C2 "Merged as #231; the helpers are in ..."
    python3 tools/agent_board.py check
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
from datetime import datetime, timezone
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


def _check_name(name: str) -> str:
    if not _NAME.match(name) or name == EVERYONE:
        raise BoardError(f"{name!r} is no name for an agent: letters, digits, - and _, up to 32")
    return name


class Board:
    def __init__(self, cwd: Path | None = None, root: Path | None = None):
        self.cwd = Path(cwd or Path.cwd())
        self.common = Path(_git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=self.cwd))
        self.root = Path(root) if root else self.common / BOARD_FOLDER
        self.claims_folder = self.root / "claims"
        self.agents_folder = self.root / "agents"
        self.read_folder = self.root / "read"
        self.messages_file = self.root / "messages.jsonl"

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

    def register(self, name: str, session: str | None = None, again: bool = False) -> dict:
        _check_name(name)
        file = self.agents_folder / f"{name}.json"
        if file.exists() and not again:
            raise BoardError(f"{name} is registered already: pick another name, or --again when it is you "
                             f"in a new session")
        self.agents_folder.mkdir(parents=True, exist_ok=True)
        agent = {"name": name, "session": session, "registered": _now()}
        _write_json(file, agent)
        identity = self._identity_file()
        if identity is not None:
            identity.write_text(name + "\n", encoding="utf-8")
        return agent

    def agents(self) -> list[dict]:
        return list(self._records(self.agents_folder).values())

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
        waiting = self.waiting_for(step, steps)
        if waiting and not force:
            raise BoardError(f"{step.id} waits for {', '.join(waiting)} (--force claims it anyway, "
                             f"only when the owner said so)")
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
            base = next((ref for ref in ("origin/main", "main")
                         if _git("rev-parse", "--verify", "--quiet", ref, cwd=self.cwd, check=False)), "HEAD")
            _git("worktree", "add", "-b", branch, str(path), base, cwd=self.cwd)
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


# -- output ---------------------------------------------------------------

def format_message(message: dict) -> str:
    about = f" [{message['step']}]" if message.get("step") else ""
    to = "" if message.get("to") == EVERYONE else f" -> {message.get('to')}"
    return (f"#{message['id']} {_age(message.get('time', ''))} {message.get('from')}{to}{about} "
            f"{message.get('kind')}: {message.get('text')}")


def format_status(board: Board, steps: list[Step], source: str, agent: str | None) -> str:
    claims = board.claims()
    lines = [f"Steps from {source}", ""]
    ready = board.ready(steps)
    lines.append("Ready (take the first one that fits):")
    for step in ready:
        owner = f"  [needs the owner: {step.needs_owner}]" if step.needs_owner else ""
        shared = board.overlapping_claims(step)
        shares = f"  [shares files with {', '.join(shared)}]" if shared else ""
        lines.append(f"  {step.id} · {step.title}{owner}{shares}")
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
    lines.extend(f"  {step.id} · {step.title} (for {', '.join(board.waiting_for(step, steps))})"
                 for step in waiting)
    if not waiting:
        lines.append("  -")
    done = [step.id for step in steps if step.status == "done"]
    lines.append("Done: " + (", ".join(done) if done else "-"))
    agents = board.agents()
    lines.append("Agents: " + (", ".join(
        record["name"] + (f" (session {record['session']})" if record.get("session") else "")
        for record in agents) if agents else "-"))
    if agent:
        unread = len(board.inbox(agent, steps, peek=True))
        lines.append(f"Unread for {agent}: {unread}" + (" (python3 tools/agent_board.py inbox)" if unread else ""))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Board of the agents that work on this project.")
    parser.add_argument("--as", dest="agent", help="the agent's name (default: the one registered in this worktree)")
    parser.add_argument("--steps", help=f"read the steps from this file instead of {STEPS_FILE} of main")
    parser.add_argument("--no-fetch", action="store_true", help="do not fetch main from the remote first")
    parser.add_argument("--board", help=argparse.SUPPRESS)  # another board folder (for the tests)
    commands = parser.add_subparsers(dest="command", required=True)

    register = commands.add_parser("register", help="name the agent that works in this worktree")
    register.add_argument("--name", required=True)
    register.add_argument("--session", help="its name for SendMessage (as ListAgents shows it)")
    register.add_argument("--again", action="store_true", help="register a name already on the board (yours, in a new session)")

    commands.add_parser("status", help="ready, claimed, waiting and done steps; the agents")
    commands.add_parser("check", help=f"check the {STEPS_FILE} of this worktree")

    claim = commands.add_parser("claim", help="claim a step")
    claim.add_argument("step")
    claim.add_argument("--worktree", action="store_true",
                       help=f"make a worktree and branch for it in ../{WORKTREES_FOLDER}/<step>")
    claim.add_argument("--overlap-ok", action="store_true",
                       help="claim although a claimed step changes the same files (after writing to its agent)")
    claim.add_argument("--force", action="store_true", help="claim although dependencies are not done")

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
    return parser


def main(argv: list[str] | None = None, cwd: Path | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        board = Board(cwd=cwd, root=Path(args.board) if args.board else None)
        if args.command == "register":
            board.register(args.name, args.session, again=args.again)
            print(f"Registered {args.name} for {board.cwd}")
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
            print(format_status(board, steps, source, agent))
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
        return 0
    except BoardError as e:
        print(f"board: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
