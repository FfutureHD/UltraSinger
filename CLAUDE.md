# UltraSinger: how code is written here

UltraSinger turns a song (audio, video or a video link) into an UltraStar
karaoke chart. `src/UltraSinger.py` holds the pipeline (`run()`); the steps
live in `src/modules/`, the desktop GUI in `src/gui/` (it runs the CLI as a
subprocess), the benchmark and training tools in `tools/`, the tests in
`pytest/`. This is a fork of MrDix/UltraSinger, itself a fork of
rakuri255/UltraSinger; MrDix's is the fork to keep in step with (its
`main` is merged in, as the remote `mrdix`).

## Environment

NixOS needs the FHS environment of `shell.nix` (a C compiler for `pyhyphen`,
the libraries the PyTorch/Qt wheels load at their ordinary paths). `uv` takes
its own Python 3.12 (downloaded on first use), as CI does. The environment
has no NVIDIA driver: it is for CPU work. Every command goes through it:

```
nix-shell --run "ultrasinger-env -c '<command>'"
```

The commands, in the folder you work in:

```
nix-shell --run "ultrasinger-env -c 'uv sync --extra scoring --extra gui'"                                  # in every new worktree (fast, from uv's cache)
nix-shell --run "ultrasinger-env -c 'QT_QPA_PLATFORM=offscreen uv run pytest --import-mode=append -q pytest/'"
nix-shell --run "ultrasinger-env -c 'uv run pytest --import-mode=append -q pytest/<the tests of your change>'"  # while working
nix-shell --run "ultrasinger-env -c 'uv run mypy'"                                                           # the files listed in pyproject.toml, [tool.mypy]
nix-shell --run "ultrasinger-env -c 'uv run pylint <the files of your change>'"
```

`nix-shell` alone opens an interactive shell in the environment, where the
commands need no wrapper. The first start builds the environment (a few
minutes); later ones are instant. `gh` is in it, and a `gh auth login` outside
it is kept. The full suite takes about 5 minutes; the skipped tests (28) are
Windows-only or manual.

`uv.lock` is in the format of uv 0.12.24, the uv of CI and the install
scripts. A change of dependencies locks with it
(`nix-shell --run "ultrasinger-env -c 'uvx uv@0.12.24 lock'"`): the
environment's own uv may be newer and write another format. This pin is raised
everywhere at once (`git grep 0.12.24`: workflows, install and start scripts,
Dockerfile, Colab notebook).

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
  has the option. Each such change, with an option or not, is also news in
  `ReleaseNotes.md`.
- **New files are type checked**: one added to `src/` or `tools/` goes into the
  files of `[tool.mypy]` in `pyproject.toml`.
- **Upstream stays portable.** Keep module and function names where you can;
  code that moves keeps its old name importable from its old place. No
  formatting-only changes of existing code.
- **No library data in the repository.** Songs, charts, audio, models,
  benchmark reports with song names, and paths of the owner's library stay out
  of the repository, its pull requests and its tests, which use invented songs
  (several tools refuse to write into it; keep that so).

## Before a merge

- `main` changes only by pull requests, with `pytest`, `mypy` and `pylint`
  green on top of the newest `main`. A branch takes in `main` by merging it,
  never by a rebase and a force push. The pull request's text says what changed
  and which tests ran.
- A pull request is squashed into one commit. One that merges `mrdix/main` gets
  a merge commit instead: git would otherwise no longer know how far this fork
  is synced. What was declined of MrDix's changes is reverted in the same pull
  request, so that a later sync does not bring it in again.
- **Chart gate.** A change that is not meant to change charts keeps them
  byte-identical (`pytest/test_chart_regression.py`). One that does needs a
  benchmark against the newest baseline (`docs/benchmark-baseline.md`, which has
  the commands) on the full set, or for a small change on the CPU set
  (`docs/benchmark-library.md` says what they are). The comparison (overall
  numbers only) goes into the pull request.
- **Dependencies** (`pyproject.toml`, `uv.lock`) are added, removed or changed
  only after a yes of the repository's owner, who first hears what it is for,
  what speaks against it, and how it would go without; the pull request names
  the yes.
