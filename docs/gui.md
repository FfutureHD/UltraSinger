# 🖥️ Run (GUI)

UltraSinger includes an optional graphical interface with an embedded video browser,
full settings panel, and real-time conversion log.

## GUI dependencies

The install scripts already set up everything the GUI needs ([PySide6](https://doc.qt.io/qtforpython-6/) / Qt 6 including WebEngine for the embedded browser) — no extra step required.

> Only if you installed manually and need to (re-)sync yourself, always include **all** extras — `uv sync` is exact and would *remove* extras you leave out (breaking scoring and full-quality downloads):
> ```bash
> uv sync --extra gui --extra scoring --extra potoken
> ```

## Start the GUI

```bash
uv run python src/gui_main.py
```

Or use the platform-specific launcher scripts:

- **Windows:** `run_gui_on_windows.bat`
- **Linux:** `./run_gui_on_linux.sh`
- **macOS:** `./run_gui_on_mac.command`

The launchers start the GUI with the Python of the virtual environment (`.venv`) that the install
script created, and the GUI runs conversions and trainings with the same Python. uv is not started
for this, so security software that holds or reports the uv executable does not get in the way.
Before that they check that the environment's Python starts and can load Qt with WebEngine.
uv is only used when there is no such `.venv` yet (it then creates or completes it), when `UV_PROJECT_ENVIRONMENT` names another environment, by the install and update
scripts, which keep the environment up to date, and by the *Update yt-dlp* button. After pulling a new version by hand, run the update script (or
`uv sync` with all extras, see above) before starting the GUI.

## Desktop shortcut (Windows)

The installer offers to create Desktop and Start Menu shortcuts for the GUI
(with the UltraSinger icon). You can also create them any time by running:

```bat
install\create_desktop_shortcut.bat
```

The shortcuts are taskbar-pinnable: right-click the shortcut — or the running
UltraSinger taskbar icon — and choose *Pin to taskbar*. The running window
groups onto the pinned icon.

## Features

- **Video Browser** — Browse video platforms and send videos directly to conversion. Downloads work without an account; mainly age-restricted or members-only videos need one.
  - **Signing in is off by default:** the platform can restrict or lock accounts that are used for automated downloads. The browser then does not open the sign-in pages, it deletes the account cookies (anonymous ones stay; of the provider's country domains only your locale's one is covered), and no cookies go to yt-dlp; an exported cookie file is deleted.
  - **Settings → Video Platform Sign-in → Allow signing in to the video platform** turns it on after a warning. Then you can sign in, and the browser's cookies are exported and passed to every download. If you do, use at most a throwaway account, never your main account.
  - A **quality badge** next to the Queue button shows the best available download resolution, audio codec, duration, and LRCLIB lyrics availability — so you can evaluate video quality even when the embedded browser cannot play certain codecs. When a conversion downloads a lower resolution, mostly for the download limits (as last saved), the badge names it, e.g. "2160p AV1 (downloads 1080p)". When you save other limits, the badge of the video shown changes with them.
- **Settings Panel** — All CLI parameters available as form controls: Whisper model, language, post-processing options, experimental features, LLM lyric correction, and more. The **Output** card also holds the limits of a video download: **Download Rate Limit**, **Max Video Resolution** and **Max Video Frame Rate** (see [below](#full-quality-video-downloads-po-token)).
- **Conversion Queue** — Real-time color-coded log output with stage detection (Separating Vocals → Transcribing → Pitching → …), elapsed timer, and cancel support. After conversion, each song shows an **info line** with:
  - **Language badge** — detected language code with color-coded background: green = synced lyrics (best quality), orange = plain lyrics or fallback, red = transcribed only
  - **Lyrics source** — "Synced lyrics", "Plain lyrics", or "Transcribed"
  - **⚠ N** — steps that failed while the conversion went on; hover for each step, its error and what was used instead. An audio 10 seconds or more longer or shorter than the Deezer track that names its song counts too
  - **Info button** — view the settings used for this conversion
  - **Folder button** — open the output folder in your system file manager (hover to see the path)
  - **Re-queue button** — re-queue the song with its own per-song settings (typed name, title note, own lyrics, …) and open them, so that you change only what was wrong, e.g. a wrongly detected language. What you changed in the general settings since then applies; **Restore Defaults** in the dialog clears the settings of the song
- **Language of one song** — Once you choose the language mode or the language in the settings of a song, both stay as shown, also when the general settings show the same one at that time or change later. To choose what is shown already, click it (or pick it again in the list) and save. **Restore Defaults** lets the song follow the general settings again, together with its other settings
- **Artist and title typed** — When a file or a video has the wrong name, open the settings of its song (**⚙** on its row in the queue) and type the right **Artist** and **Title** under **This Song**: they stay exactly as typed, and the song is looked up by them for its year, genres and cover ([details](options.md#artist-and-title-as-given)). One of the two is enough, and empty means as usual. The queue list shows the typed name; hover over the song for the old one.
- **A file or a video named by a Deezer track** — Paste the link of the track into **Deezer Link** under **This Song** in the settings of a song: artist, title and cover are then the track's, and the audio stays that of the file or the video ([details](options.md#a-file-or-a-video-named-by-a-deezer-link)). For a file or a video that is in the queue already; a song added by its Deezer link has [a window for this](#the-video-of-a-deezer-song). When the audio is 10 seconds or more longer or shorter than the track, the **⚠** on the row of the song says so.
- **Deezer links** — The **Add link** field under the queue (or a link dropped on the queue) takes the link of a Deezer track, playlist or album: a track is one song, a public playlist or album one song per track, each converted as its [track link](options.md#deezer-track-link) from the matching video on YouTube Music or YouTube. The tracks are read in the background, page by page, within Deezer's rate limit; a track without a sure video [waits until you choose one](#the-video-of-a-deezer-song) and the others go on. A private or deleted playlist gives a message in the console and no songs. The command line takes only a track link.
- **Retry** — A failed or cancelled song stays in the list: **↻** lets it wait again, in its place and with its per-song settings, and **Start All** converts it (a running queue converts it too). To do this for all failed and cancelled songs at once, e.g. after **Cancel All**, use **Retry Failed and Cancelled** in the menu button (**☰**) next to **Clear**.
- **Warnings & errors only** — The switch below the log shows only its warnings and errors (the red and orange lines), also those printed before it was switched on, and each Python traceback whole, with the message of its exception. Switched off, the log shows all lines again, also those printed in the meantime.
  - A log that follows the newest lines goes on following them.
  - In a log scrolled up, the line at the top stays at the top (switched on: the first warning or error after it), so that a warning you scrolled to is shown among the lines around it when you switch off.
  - Switched back without scrolling, the log is where it was.
- **Queue kept between sessions** — The queue is saved while you work and comes back the next time you start the GUI, also after an update. It never starts by itself: press **Start All**.
  - Waiting songs, the song that was running and songs stopped with **Cancel All** come back as waiting songs. Failed songs come back marked as failed: **↻** lets one wait again, and **×** removes it from the list. Finished songs are left out.
  - The menu button (**☰**) next to **Clear** also has **Export Queue…**, which saves the songs that are not finished to a file, and **Import Queue…**, which adds the songs of such a file as waiting songs. A song that already waits in the queue with the same settings (and the same video or file, when you chose one for a Deezer song) is skipped. Both open in the folder of the last export or import.
  - The video of a Deezer song is kept, found or chosen, also in an exported file, and so is the mark of a song that has no sure one. A file of your own is kept as its path.
  - Per-song settings are kept, API keys and tokens never. An imported file may come from someone else, so it does not set per-song settings that name a program, folder, web address or model or belong to an online service, and takes the other settings only with values the per-song settings dialog offers. Such a file can switch some steps off, but not on: remote speech-to-text and the LLM correction (they send data to an online service with your API key and can cost money) and the online lyrics lookup. Your own settings apply to everything that is not taken.
  - The queue is stored in `~/.ultrasinger/queue.json`. A queue file is read up to its 1000th song. If the GUI cannot read the file, or has to leave songs or settings in it out, it first keeps a copy as `queue.json.<date>-<time>.bak`; a file it cannot read starts an empty queue. If even the copy fails, the GUI tells you and saves the queue only once the copy works: it tries again with every change and when it closes.
- **Preferences** — Default output folder, LLM/Groq API configuration, the video platform sign-in switch and cookie management.
- **Model training** — **Train...** next to the Segmentation Model setting trains a [segmentation model](experimental-features.md#model-based-note-segmentation---segmentation_model) on your own song library: pick the library, a work folder and the model file and follow the progress; the finished model is set for your conversions automatically. **Train...** next to the Pitch Context Model setting opens a window of its own that trains a [pitch context model](experimental-features.md#note-pitches-from-their-musical-context---pitch_context) from the data the segmentation training extracted to the work folder and sets it as Pitch Context Model. One training runs at a time. **Train...** next to the Chart Confidence Model only explains how that model is trained (the app cannot make its training data; see [docs/chart-confidence.md](chart-confidence.md)). Both models learn only from hand-made charts: charts that UltraSinger made are skipped, and a library with too few usable songs is refused (see [Which songs to train on](experimental-features.md#which-songs-to-train-on)).

> **Note:** The GUI is a native desktop application (Qt). It requires a display and cannot run inside a Docker container. Use the [CLI](../README.md#run-cli) for containerized workflows.

### The video of a Deezer song

Deezer only names a song; its audio comes from a video (see [Deezer track link](options.md#deezer-track-link)). The GUI searches the videos in the background, one song after the other with a pause in between, without cookies or an account: when you add Deezer links, and at the start for the songs of the last session that were not searched yet.

- **A sure video** has the title and the artist of the track, is no live take and is at most 3 seconds longer or shorter. It is kept with the song, and the conversion takes it. The button **🎬** in the row of the song shows which one it is (hover), and lets you look at it or take another one; only while a song is converted, it has no such button. A failed or cancelled song that gets another one waits again.
- **A finished song** has the button too, and its window marks the video it was converted from (**Taken**). Another video, a file or a link adds the song to the queue once more: as a waiting song with the same per-song settings, which a running queue converts too. The finished one stays as it is, with its folder. Looking changes nothing.
- **No sure video** marks the song orange. **Choose…** opens a window with the videos that come closest: title, channel, length and its difference from the track's. If a sure one turns up while it searches them, the song takes that one.
  - **Watch** plays a video in the **Video** tab. The window stays open and blocks nothing.
  - **Take this one** keeps the video with the song and shows the next orange song, if there is one. **Next song** goes on without a choice.
  - **Own file…** takes an audio or video file of yours, **Other link…** the link of any other video. Whatever you take, the song keeps the artist, title and cover of the track.
- **Start All** skips the orange songs: they go on waiting, and the console says at the end how many still need a video. Nothing is guessed. A song you choose a video for while the queue runs is converted in the same run.
- A song whose search is not done yet is searched by its conversion. If that finds no sure video, the song turns orange too instead of failing. When a video that was found earlier is gone or its download fails, the song starts once more and takes a sure one that is there. If none is left, it turns orange; if the download fails again, the song fails. A video that you chose yourself is never replaced.
- **A video that needs an account** (age-restricted, members only) cannot be looked at by this search. Normally such a video does not count. While [signing in is allowed](#features) and the browser has cookies of the platform, a song with such a video of its title is not marked orange: its conversion searches again with these cookies, and the song turns orange only when that finds no sure video either. The window then lists these videos too ("needs an account"). A song that is orange already stays so: choose its video in the window.
- A search that fails (no connection, or the video platform refuses more requests, e.g. asks to confirm that this is not a bot) marks no song orange. The console says so, and the search is made again by itself: 2 hours after the platform refused, 10 minutes after any other failure. A song whose search fails three times for another reason than a refusal is left to its conversion.

## Full-quality video downloads (PO token)

The video platform now delivers its player streams via **SABR**, where the media data and the required *Proof-of-Origin* (PO) token are sent in binary POST bodies that an embedded browser cannot read. Without a PO token, `yt-dlp` is limited to a reduced format set (typically 360p) or blocked with HTTP 403.

To restore full-quality downloads UltraSinger uses the maintained [`bgutil-ytdlp-pot-provider`](https://github.com/Brainicism/bgutil-ytdlp-pot-provider) yt-dlp plugin (installed by the install scripts via the `potoken` extra). The plugin fetches PO tokens from a small local **provider server**.

- **Node.js (default, no Docker):** if [Node.js](https://nodejs.org) 22 or newer is installed, the install scripts build the provider automatically into `.potoken/` and the **GUI starts it on launch and stops it on exit** — nothing else to do. If Node.js was missing during install, install it and re-run the install script. The console tab reports the provider status (`[PO-Token] …`). The provider is always built from one fixed release (the one that matches the plugin version in `uv.lock`, checked by its commit, with the exact dependency versions of its lockfile); `install/update` moves an existing provider to it. The plugin only works with a provider of its own major version, so the GUI never starts an outdated build (it tries to rebuild it, else the console tab says what to do) and reports a provider of another version that is already running.
- **Docker (fallback):** if no Node.js provider is set up but Docker is available, the GUI auto-starts the container `brainicism/bgutil-ytdlp-pot-provider` on port 4416 instead. It uses the version of the installed plugin and is reachable only from this computer. You can also run it yourself. Replace `<version>` with the plugin's version (`uv pip show bgutil-ytdlp-pot-provider`): the plugin refuses a provider of another major version.
  ```bash
  docker run -d --rm -p 127.0.0.1:4416:4416 brainicism/bgutil-ytdlp-pot-provider:<version>
  ```

Once a provider responds on `http://127.0.0.1:4416`, `yt-dlp` uses it transparently for every download (GUI and CLI). If no provider is available the app still works, but video downloads fall back to the limited formats.

A download that breaks off is retried up to 10 times, with pauses of 1, 2, 4 … 30 s in between (about 3 minutes in all); the console shows each retry and pause. The platform's servers sometimes refuse one format of a video for hours while its player still plays the video. When a format (or one fragment of a fragmented format) still does not come after the retries, the download starts again with the next best format (another video or another audio format, up to 3 times) instead of leaving a gap in the video; it never falls back to the audio alone. When the format came over IPv6, which some networks (often Wi-Fi) carry worse than IPv4, the same format is first tried once more over IPv4, from where it stopped, and the next formats come over IPv4 as well. An error of this computer, such as a file that cannot be written, ends the download at once.

Downloads are kept gentle by default: the video platform can slow down or block a connection that downloads a lot, and then also for watching videos on the other devices of the network. So a video comes at up to 2000 KiB/s (about 16 Mbit/s), in up to 1080p and 60 fps; the 4K video of a song can be over 100 MB. 1080p is up to 1920x1080, also for a wide video, or 1080x1920 for a portrait one. Resolution and frame rate are soft limits, so that no video fails for them: the best format at or below them is taken, else the smallest one above, and the frame rate picks among the formats of the resolution. Change them with `--download_rate_limit`, `--max_video_resolution` and `--max_video_fps` (0 for no limit), in the GUI with **Download Rate Limit**, **Max Video Resolution** and **Max Video Frame Rate** in the **Output** card of the settings.

Provider behaviour can be tuned in the GUI config (`~/.ultrasinger`): `potoken_auto_start` (check on launch), `potoken_auto_start_node` / `potoken_auto_start_docker` (allow the respective auto-launch), `potoken_base_url` (custom server URL). Save `config.json` as UTF-8. If the GUI cannot read it, it starts with the default settings and keeps a copy of the file as `config.json.<date>-<time>.bak`; a single setting with a wrong value falls back to its default (see the log).
