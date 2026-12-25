# UltraSinger — working on it as one of several agents

UltraSinger turns a song (audio, video or a video link) into an UltraStar
karaoke chart. `src/UltraSinger.py` holds the pipeline (`run()`); the steps
live in `src/modules/`, the desktop GUI in `src/gui/` (it runs the CLI as a
subprocess), the benchmark and training tools in `tools/`, the tests in
`pytest/`. This is a fork of MrDix/UltraSinger, itself a fork of
rakuri255/UltraSinger; MrDix's is the fork to keep in step with (its
`main` is merged in, as the remote `mrdix`).

The plan is [steps.md](steps.md). Several agents work on it at the same time,
each in a worktree of its own, and coordinate on the board
(`tools/agent_board.py`).

## Environment

NixOS needs the FHS environment of `shell.nix` (a C compiler for `pyhyphen`,
the libraries the PyTorch/Qt wheels load at their ordinary paths). `uv` takes
its own Python 3.12 (downloaded on first use), as CI does. The environment
has no NVIDIA driver: it is for CPU work; GPU runs are on the GPU PC. Every command goes through it:

```
nix-shell --run "ultrasinger-env -c '<command>'"
```

The commands, in the worktree of your step:

```
nix-shell --run "ultrasinger-env -c 'uv sync --extra scoring --extra gui'"                                  # in every new worktree (fast, from uv's cache)
nix-shell --run "ultrasinger-env -c 'QT_QPA_PLATFORM=offscreen uv run pytest --import-mode=append -q pytest/'"
nix-shell --run "ultrasinger-env -c 'uv run pytest --import-mode=append -q pytest/<the tests of your step>'"  # while working
```

`nix-shell` alone opens an interactive shell in the environment, where the
commands need no wrapper. The first start builds the environment (a few
minutes); later ones are instant. `gh` is in it, and a `gh auth login` outside
it is kept. The full suite takes about 5 minutes; the skipped tests (28) are
Windows-only or manual.

`uv.lock` is in the format of uv 0.12.24, the uv of CI and the install
scripts. A change of dependencies locks with it
(`nix-shell --run "ultrasinger-env -c 'uvx uv@0.12.24 lock'"`): the
environment's own uv may be newer and write another format. Raise this pin
together with the one in the workflows and the install scripts.

`tools/agent_board.py` needs only Python 3: it works without the environment.

## The workflow of a step

1. **Register** once per session: `python3 tools/agent_board.py register --name <name> --session <your name in ListAgents> --model <the model of your session: opus, sonnet, …>`.
   Pick a short name that no other agent on the board has (the board refuses
   a name it has; `--again` is for your own name in a new session, which
   may run on another model).
2. **Read** `python3 tools/agent_board.py --as <name> status` and `--as <name> inbox`.
   In the main checkout, which several agents share, every command names
   you with `--as <name>`; in your step's worktree the board knows you.
   When status says at its top that a check of the forks is due and nobody
   has taken it, an Opus session takes it before picking a step (below,
   "Checking the forks").
3. **Pick** the first ready step (the order of `steps.md` is the priority)
   that does not share files with a claimed step. If every ready step shares
   files, write to the agent of the other step before claiming (below).
   A step with `Model: Opus` (it merges, ports or compares the code of another
   fork; status marks it `[Opus]`) is taken only by an Opus session, never a
   Sonnet one: a session of another model takes the first ready step it may
   take. The board refuses such a step to an agent registered with another
   model or none (whatever the version: `Opus 5.5` and `claude-opus-5-5`
   are opus), `--force` or not.
   A step that needs the owner's decision (status shows it as `[needs the
   owner: …]`) is an ordinary ready step: it is picked in the order of
   `steps.md` like any other, and the marker alone is no reason to skip or
   demote it. Name the decision when presenting the pick, and ask the owner
   when it comes up (below, "Asking the owner").
4. **Claim** it: `python3 tools/agent_board.py --as <name> claim <step> --worktree`.
   This makes the branch `agent/<step>-…` from `origin/main` and the worktree
   `../UltraSinger-worktrees/<step>`; a step that was given back undone
   continues the branch it was left on. Work only there; never edit the main
   checkout or another agent's worktree.
5. **Work** in small commits. Read the inbox before every commit and before
   pushing.
6. **Keep the board current**: `state <step> review` when the pull request is
   open, `state <step> blocked --note "<what blocks it>"` when you wait.
7. **Finish**: in the same pull request, set the step's **Status** in
   `steps.md` to `done` (`python3 tools/agent_board.py check` checks this
   worktree's `steps.md`). After the merge,
   `python3 tools/agent_board.py finish <step> "<handover: what changed, what the next steps should know>"`,
   then remove the worktree (`git worktree remove <path>` from the main checkout).

Give a step back undone with `release <step> "<why, and how far it got>"`.
Steps you find on the way that are not in the plan: post them on the board
(`--kind decision`) and ask the owner before adding them to `steps.md`.

## Checking the forks

`status` shows at its top how far the other forks have moved since the last
check: MrDix's commits that `main` lacks (`origin/main..mrdix/main`, which a
sync sets back to 0), rakuri255's merged pull requests (each once, by its
merge, squashed or rebased commit) and the other commits pushed to its
`main`, and the news on the pull requests offered to MrDix (U7's
`offer/` branches): a comment, a review, commits pushed, a merge or a close
by anyone but this repository's owner, bots included. It fetches them at
most once a day (a failed fetch again after an hour; offline it shows the
last counts). A check is due at 10 commits of MrDix since the last check,
any merged pull request of rakuri255, a rewritten history of rakuri255, or
any news on an offered pull request; the board then posts it once to
everyone. While a due check is not taken, the board refuses an Opus agent's
claim (`--force` skips this, only when the owner says so).

The check is done by an Opus session (the board refuses `--take` and
`--checked` to an agent of another model or none):

1. `forks --take`, then `forks`: it fetches now and lists every commit,
   pull request and news counted.
2. For each: what it does, what this fork already has (a pull request of
   MrDix reverted in a sync was declined, it is not new), and whether it is
   worth taking.
3. Ask the owner in a question dialogue, with your recommendation; record
   the answers on the board (`--kind decision`).
4. `forks --checked "<what was found and decided>"`: marks what `forks`
   showed you as checked (not what a later fetch brought) and posts it as a
   decision. A look older than the last check is refused: look again.
5. Steps for the yeses, in a pull request that changes only `steps.md`. A
   sync merges all of `mrdix/main` and reverts in the same pull request what
   the owner declined (as U1 and U7); an answer of MrDix to an offered pull
   request that asks for work becomes a step of its own; a step for the code
   of another repository gets `Model: Opus` (the owner may drop it for one
   step when saying yes).

While you wait for the owner you may work on a step. A check you cannot
finish goes back with `forks --release "<why>"`.

## Talking to the other agents

- **The board is the record.** Everything that another agent may need goes
  there: `post "<text>" [--to <name>] [--step <step>] [--kind question|answer|decision|blocked|handover|note]`.
  Post when you change something others use: a function's name or signature,
  a setting, a CLI option, a test fixture, a section of the README.
- **The inbox** shows messages to you, to everyone, and about steps that
  change the files your steps change, so related conversations reach you
  without being addressed to you.
- **Live questions** go with `SendMessage` to the agent's session (the board's
  `status` lists the sessions), *and* on the board, so the answer is kept.
  Answer a question on the board with `--kind answer` and the same `--step`.
- **Shared files.** Before claiming a step whose files another claimed step
  changes, write to that agent: which functions or parts each of you will
  change and in which order you will merge. Then claim with `--overlap-ok`.
  The one who merges second rebases and resolves the conflicts (a sync
  branch merges `origin/main` instead, see "Review and merge").

## Writing code here

- **House style.** Commit and pull request titles in plain English, saying
  what the change does for the user, like the history
  ("Notes without a pitch as rap notes, as an option"). Comments and
  docstrings as dense and as worded as the code around them; names and idioms
  of the surrounding code.
- **Every change has tests**, in the folder of `pytest/` that mirrors the
  code. Tests never touch the user's settings (`conftest.py` makes sure of it;
  keep it so).
- **Every user-visible change is documented**: the option in the README or its
  `docs/` page and in the command line reference (`docs/cli-reference.md`), in
  the CLI help (the option table, `src/modules/options.py`; `-i`, `-o` and the
  modes in `common_print.py`), in the GUI settings with a tooltip when the GUI
  has the option.
- **Upstream stays portable.** Keep module and function names where you can;
  code that moves keeps its old name importable from its old place. No
  formatting-only changes of existing code.
- **No library data in the repository.** Songs, charts, audio, models,
  benchmark reports with song names, and paths of the owner's library stay out
  of the repository (several tools refuse to write into it; keep that so).

## Gates before merging

- **Chart gate.** A step with **Changes charts: yes** (and any change that
  turns out to change charts) needs a benchmark: the branch against the
  newest baseline (`docs/benchmark-baseline.md`, which has the commands), on
  the full set on the GPU PC, or for a small change on the CPU set, which also
  runs on the GPU PC, in CPU mode (a CPU run here needs about 7 GB of memory
  per song). The comparison (overall numbers only) goes into the pull request.
  A step marked **no** must keep the charts byte-identical
  (`pytest/test_chart_regression.py`).
- **Dependencies.** Adding, removing or changing a dependency
  (`pyproject.toml`, `uv.lock`) is allowed, but ask the owner first in a
  question dialogue: what the change is, why it is wanted, its pros and cons,
  and the alternative without it. Only after a yes.
- **Benchmarks are asked for, every time.** Before a CPU benchmark on this
  machine, and before every SSH session to the GPU PC (Arch Linux, RTX 5070 Ti,
  over Tailscale SSH), ask the owner: what will run, about how long, in which
  folder. How to reach the PC (its Tailscale address, user, work folder
  `~/UltraSinger-bench`) is in `.git/agents/gpu.json`, outside the
  repository. Nothing is installed there and no other folder is used without
  asking. Its GPU is also the owner's everyday GPU: check the free memory
  before a run (`nvidia-smi`) and do not start when most of it is in use.

## Asking the owner

When a step needs a decision of the owner, or you are blocked: ask in a
question dialogue (AskUserQuestion) with concrete options and your
recommendation, and post the question on the board (`--kind question`) with
`state <step> blocked`, so the other agents see it. Record the answer on the
board (`--kind decision`). While you wait, you may work on another ready step.
A step that says it needs the owner is no reason to wait before starting it:
start it, work as far as the decision allows, and ask at the point where the
decision is needed (for a dependency, before it is added, as above), with
the question dialogue and the board entries described here.

## Review and merge

1. Rebase on `origin/main`, run the full test suite, push the branch and open
   the pull request with `gh pr create`. A sync branch (one that merges
   `mrdix/main`) takes a newer `origin/main` with `git merge origin/main`
   instead: a rebase would flatten the merge of `mrdix/main`, and git would
   no longer know how far this fork is synced. The pull request's
   description: the step, what changed, the tests run, the benchmark
   comparison (chart gate), and the owner's yes for dependency changes.
2. **Reviewer agents**, started fresh (not forks of yourself, so they do
   not share your assumptions), each given the pull request. Reviewers use
   much of the usage limit that all agents share, so a pull request gets as
   few as its kind allows, on the model its kind needs (the owner's
   decision):
   - A plan pull request (only `steps.md`, or only `CLAUDE.md`), on any
     step, Opus or not: one reviewer on the Sonnet model, for its facts, the
     owner's decisions it records, and that it fits the rest of the plan.
   - Any other pull request: two reviewers on the Sonnet model, both on the
     Opus model on a step with `Model: Opus` (syncs, ports, offers to
     MrDix):
     - one for correctness: bugs, edge cases, silent failures (as
       `/code-review` does);
     - one for this file's rules: house style, tests, documentation,
       upstream portability, the gates (`pr-review-toolkit:code-reviewer`).
3. Fix what they find and push. They review again only after a blocking
   finding was fixed; non-blocking fixes are listed in the pull request
   without another round. After three rounds with blocking findings left,
   ask the owner.
4. Merge yourself when no reviewer has a blocking finding left and every
   check of `gh pr checks` passes: `gh pr merge <number> --squash --delete-branch`;
   a sync pull request with `--merge` instead of `--squash`, for the same reason.
   Never push to `main` directly, never force-push a branch that is not yours.
5. `finish` the step on the board (see the workflow).

## The board's files

The board keeps its state in `.git/agents/` (claims, agents, `messages.jsonl`,
read marks, `forks.json` with the fetch times, GitHub's last answer and the
checks of the forks), and rakuri255's `main` in the ref
`refs/agents/rakuri255/main`. It is shared by all worktrees and never
committed. Do not edit these files by hand; only the
owner releases a claim of another agent (`release <step> --force`), e.g. one
left behind by a session that ended, or a check of the forks
(`forks --release --force`).
