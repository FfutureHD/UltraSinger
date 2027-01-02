[![Discord](https://img.shields.io/discord/1048892118732656731?logo=discord)](https://discord.gg/rYz9wsxYYK)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/MrDix/UltraSinger/blob/main/colab/UltraSinger.ipynb)
![Status](https://img.shields.io/badge/status-development-yellow)

![GitHub Workflow Status](https://img.shields.io/github/actions/workflow/status/MrDix/UltraSinger/main.yml)
[![GitHub](https://img.shields.io/github/license/MrDix/UltraSinger)](https://github.com/MrDix/UltraSinger/blob/main/LICENSE)
[![Check Requirements](https://github.com/MrDix/UltraSinger/actions/workflows/main.yml/badge.svg)](https://github.com/MrDix/UltraSinger/actions/workflows/main.yml)
[![Tests (fork)](https://github.com/MrDix/UltraSinger/actions/workflows/tests.yml/badge.svg)](https://github.com/MrDix/UltraSinger/actions/workflows/tests.yml)

<p align="center" dir="auto">
<img src="https://repository-images.githubusercontent.com/594208922/4befe3da-a448-4cbc-b6ef-93899119071b" style="height: 300px;width: auto;" alt="UltraSinger Logo">
</p>

# UltraSinger

> ⚠️ _This project is still under development!_

UltraSinger is a tool to automatically create UltraStar.txt, midi and notes from music.
It automatically pitches UltraStar files, adding text and tapping to UltraStar files and creates separate UltraStar karaoke files.
It also can re-pitch current UltraStar files and calculates the possible in-game score.

Multiple AI models are used to extract text from the voice and to determine the pitch.

Please mention UltraSinger in your UltraStar.txt file if you use it. It helps others find this tool, and it helps this tool get improved and maintained.
You should only use it on Creative Commons licensed songs.

## ❤️ Support
There are many ways to support this project. Starring ⭐️ the repo is just one 🙏

You can also support this work on <a href="https://github.com/sponsors/rakuri255">GitHub sponsors</a> or <a href="https://patreon.com/Rakuri">Patreon</a> or <a href="https://www.buymeacoffee.com/rakuri255" target="_blank">Buy Me a Coffee</a>.

This will help me a lot to keep this project alive and improve it.

<a href="https://www.buymeacoffee.com/rakuri255" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" style="height: 60px !important;width: 217px !important;" ></a>
<a href="https://patreon.com/Rakuri"><img src="https://raw.githubusercontent.com/rakuri255/UltraSinger/main/assets/patreon.png" alt="Become a Patron" style="height: 60px !important;width: 217px !important;"/> </a>
<a href="https://github.com/sponsors/rakuri255"><img src="https://raw.githubusercontent.com/rakuri255/UltraSinger/main/assets/mona-heart-featured.webp" alt="GitHub Sponsor" style="height: 60px !important;width: auto;"/> </a>

## Table of Contents

- [❤️ Support](#️-support)
- [💻 How to use this source code](#-how-to-use-this-source-code)
  - [Installation](#installation)
  - [Run (CLI)](#run-cli)
  - [🖥️ Run (GUI)](#️-run-gui)
- [🌐 Corporate proxy / firewall](#-corporate-proxy--firewall)
- [📖 Documentation](#-documentation)

## 💻 How to use this source code

### Installation

**Prerequisites**

* [git](https://git-scm.com/downloads) — to get and update the source code.
* [ffmpeg](https://www.ffmpeg.org/download.html) — must be on your `PATH`.
* [Node.js](https://nodejs.org) 22 or newer — *recommended:* needed for full-quality video downloads (the install script builds the local PO-token provider with it; without Node.js, downloads fall back to reduced quality — you can install it later and re-run the install script).
* Python 3.12 or 3.13 ([Download](https://www.python.org/downloads/)) — *optional:* if neither is installed (e.g. you only have a newer version), the install scripts automatically download a portable, self-contained Python 3.12 via uv (into uv's per-user directory, or into an app-local `.uv-python/` folder if the global store is unusable); your system Python is never touched.
* Linux and macOS: a C compiler, because some dependencies are built from source; on Linux also the headers of the system Python 3.12/3.13, if one is used. Debian/Ubuntu: `sudo apt install build-essential python3-dev`; Fedora: `sudo dnf install gcc python3-devel`; macOS: `xcode-select --install`. The installer checks for them before it starts.
* Behind a corporate proxy? See [Corporate proxy / firewall](#-corporate-proxy--firewall) — the installer detects `HTTP(S)_PROXY` automatically.

**Install**

1. Get the source code:
   ```bash
   git clone https://github.com/MrDix/UltraSinger.git
   cd UltraSinger
   ```
2. Run the installer — `install\auto_install.bat` (Windows) or `install/auto_install.sh` (Linux/macOS). It takes care of everything:
   * detects your NVIDIA GPU via `nvidia-smi` and picks the CUDA or CPU build automatically (force with `--cuda` / `--cpu`); a GPU the CUDA build cannot run (compute capability below 7.0 on Linux or below 6.1 on Windows, or a driver without CUDA 12 support) gets the CPU build,
   * installs all dependencies including the GUI, scoring engine and PO-token plugin,
   * installs the newest `yt-dlp` release — video platforms change their internals often, so the version pinned in `uv.lock` soon fails to download; it is only used when the upgrade is not possible (e.g. offline),
   * builds the local PO-token provider when Node.js is available,
   * detects proxy environment variables and enables OS-store TLS for uv automatically,
   * and prints tailored advice when your GPU has little VRAM (< 8 GB) or none was found — including how a free cloud key can replace the slowest local step (`--remote_stt --remote_stt_provider openai-compatible`).

   An existing installation keeps working if the install fails (e.g. offline): the previous environment is only replaced once the new one is complete.

   You can also run a specific sub-script directly: `install/CUDA/…` (NVIDIA GPU, Windows/Linux) or `install/CPU/…` (no NVIDIA GPU, or macOS — Apple Silicon has no CUDA).

**Update an existing installation**

Run `install\update.bat` (Windows) or `install/update.sh` (Linux/macOS). **This is the only command you need to update** — you never have to re-run `auto_install`. It pulls the latest changes, upgrades `yt-dlp` to its newest release (keeping the pinned version if that is not possible, e.g. offline), syncs the Python packages into `.venv` (so newer dependency versions land too), refreshes the PO-token provider, and re-checks ffmpeg — and it transparently handles the CUDA case, where the installer protects `pyproject.toml`/`uv.lock` from git resets (a plain `git pull` would refuse to update those files with "Your local changes ... would be overwritten"). The CUDA variant of the PyTorch index you use (e.g. `cu126` instead of the default `cu128`) is kept; other local changes to `pyproject.toml` are replaced, and the update says where it kept a copy of your file. Local changes to `uv.lock` from the in-app **Update yt-dlp** button are replaced the same way, since the newest `yt-dlp` is locked again anyway. If the Python packages cannot be updated after the new code was pulled (e.g. no internet), the update says so: fix the cause and run it again. `auto_install` is only for the first-time install.

The GUI looks for a new version on start (in the background, with `git fetch`) and asks whether to update, listing the new changes. **Update Now** saves the settings and the queue, closes the GUI, runs `install\update.bat` in a console window of its own and starts the GUI again when the update has completed (on Linux/macOS it tells you to run `install/update.sh`). **Later** asks again on the next start, **Skip This Version** only once there is a newer version still. While a conversion runs, it asks when the queue has finished. A checkout with commits of its own (a development checkout) or without an upstream branch is never asked. Switch the check off under **Settings → Updates**.

**Keeping everything on one drive (e.g. all development on `D:`)**

By default uv stores its package cache and, when it needs one, a downloaded Python interpreter under your user profile on `C:`. These are the two directories UltraSinger causes to grow (the package cache is several GB). If you keep your projects on another drive — for example because `C:` is wiped when the machine is replaced — you can move them there too. In a normal Command Prompt (these persist to your user environment; open a **new** terminal afterwards):

```bat
setx UV_CACHE_DIR "D:\dev\uv\cache"
setx UV_PYTHON_INSTALL_DIR "D:\dev\uv\python"
```

On Linux/macOS set the same variables in your shell profile. Nothing here is "your work" — it is cache and a runtime that uv rebuilds automatically — but relocating it keeps `C:` free of development data. A side benefit: when the cache and your project are on the same drive, uv can hardlink packages into the virtual environment instead of copying them (faster syncs, no "Failed to hardlink … falling back to full copy" warning).

### Run (CLI)

* In root folder just run `run_on_windows.bat`, `run_on_linux.sh` or `run_on_mac.command` to start the app.
* Or invoke it directly: `uv run python src/UltraSinger.py [opt] [mode] [transcription] [pitcher] [extra]`. See [How to use](docs/cli-reference.md#-how-to-use-the-app) for more information.

### 🖥️ Run (GUI)

UltraSinger includes an optional graphical interface with an embedded video browser,
full settings panel, and real-time conversion log. The install scripts set up everything
it needs; start it with `run_gui_on_windows.bat`, `run_gui_on_linux.sh` or `run_gui_on_mac.command`.
Its dependencies, the desktop shortcut, the features and the full-quality video downloads
(PO token) are described in [Run the GUI](docs/gui.md#️-run-gui).
The GUI also takes a Deezer **playlist or album** link, in the **Add link** field under the queue or dropped on it: each track becomes a song of the queue, converted as its track link (the command line converts one song, a track link). When no video is certain to be the recording of a track, the song waits until you choose one: **Choose…** shows the videos that come closest, or takes a file or a link of your own ([details](docs/gui.md#the-video-of-a-deezer-song)).

> **Note:** The GUI is a native desktop application (Qt). It requires a display and cannot run inside a Docker container. Use the [CLI](#run-cli) for containerized workflows.

## 🌐 Corporate proxy / firewall

UltraSinger works behind a corporate proxy. There is nothing UltraSinger-specific to configure — it honors the same environment variables every standard tool does.

**CLI:** set `HTTP_PROXY` / `HTTPS_PROXY` (and `NO_PROXY` for exceptions, e.g. internal hosts) in the environment before running UltraSinger. Any casing works (`http_proxy` / `HTTP_PROXY`).

**GUI:** the Settings tab has a **Network Proxy** card with a `Mode` selector:
- **System / environment (default)** — uses your OS proxy settings or the `HTTP_PROXY`/`HTTPS_PROXY` environment variables, unchanged.
- **Manual** — enter a proxy URL (used for both `http://` and `https://` traffic) and optional no-proxy exceptions (comma-separated hosts/domains).
- **No proxy** — ignores any proxy configured elsewhere, even if the OS/shell has one set.

> ⚠️ **PAC files are not supported by the conversion pipeline.** Automatic proxy configuration (a `.pac` script) is only understood by the embedded browser tab (Chromium handles it natively) — yt-dlp, downloads, and LLM/remote-STT calls in the conversion pipeline cannot evaluate a PAC file. If your network uses one, switch the Network Proxy card to **Manual** and enter the proxy host directly.

**TLS-intercepting proxies** (which re-sign HTTPS traffic with an internal CA) are supported automatically: UltraSinger uses [`truststore`](https://pypi.org/project/truststore/) to read certificates from the operating system's trust store instead of Python's bundled `certifi` bundle — no extra configuration needed, as long as your IT department has installed the CA in Windows/macOS/Linux.

**Installer:** if `auto_install.sh`/`auto_install.bat` detects an `HTTP_PROXY`/`HTTPS_PROXY` environment variable and `UV_SYSTEM_CERTS` isn't already set, it automatically sets `UV_SYSTEM_CERTS=1` before running the CUDA/CPU sub-script, so `uv sync`/`uv lock` trust the OS certificate store too (opt out with `UV_SYSTEM_CERTS=0`). If the install still fails (e.g. a proxy configured only via the Windows registry, with no environment variables set), set `HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY` and `UV_SYSTEM_CERTS=1` yourself and re-run. `git`/`npm` (used by the optional PO-token provider setup) honor the same variables.

**Provider behind an HTTP proxy:** older provider releases had an axios bug (missing `proxy: false`) that made the provider send absolute-form GETs to the proxy instead of CONNECT tunnels — enterprise proxies answer those with 502 and token generation fails even though the same URLs work via `curl`. The provider release the install scripts build includes the fix; `install/update` moves an older provider to it.

**DNS/content filters (AdGuard Home, Pi-hole, filtering proxies):** the PO-token provider must reach **three** hosts to generate tokens: `jnn-pa.googleapis.com` (BotGuard API), `www.youtube.com` (challenge), and `www.google.com` (the BotGuard interpreter script under `/js/th/…` — confirmed blocked by some corporate proxies with a 502). The symptom of any of these being blocked is a *running* provider whose token requests fail with HTTP 500, and yt-dlp warning `Error fetching PO Token from "bgutil:http" provider`. Verify each with `curl -x $HTTPS_PROXY -sI https://<host>/ | grep HTTP` (any HTTP status, including 404, means reachable; 502 or no output means blocked — whitelist that host in your filter/proxy). The server's own log is written to `.potoken/provider.log`; note that this log only exists when the app itself started the server — a provider left running from an earlier session logs to wherever it was started.

**Local PO-token provider:** the loopback connection to the local PO-token provider (`http://127.0.0.1:4416`) is automatically excluded from the proxy, so a corporate proxy never breaks full-quality downloads.

## 📖 Documentation

The pages below hold the details of every option; the command line help lists them all too (`-h`).

- [Command line reference](docs/cli-reference.md#-how-to-use-the-app) — every option of the CLI, with its default.
- [Options of the pipeline](docs/options.md) — input (a file, a video link or a Deezer track link; a Deezer link can also give your own file or video its name and cover), transcriber, pitcher, separation, key, BPM, octaves, sheet music, format version, line breaks, cache folder and the settings info file.
- [Lyrics](docs/lyrics.md) — the reference-lyrics-first pipeline, your own lyrics, lyrics sources of your own, freestyle detection.
- [Experimental features](docs/experimental-features.md) — benchmark and review tools, segmentation, pitch context and chart confidence models, LLM lyric correction, remote speech-to-text, golden notes, romanized chart, duets and more.
- [Ultrastar score calculation](docs/score.md)
- [Use the GPU](docs/gpu.md) — CUDA, and what to do about low VRAM.
- [Convert on another PC](docs/remote-conversion.md) — from a laptop, on a PC with a good GPU, over SSH.
- [Containerized (Docker or Podman)](docs/container.md)
- [Run the GUI](docs/gui.md) — dependencies, shortcut, features, full-quality video downloads.
