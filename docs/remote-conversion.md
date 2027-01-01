# Convert on another PC

A laptop without a capable GPU can leave the whole conversion to a PC that has one. The PC does all the work;
only the finished song folder comes back, into the output folder of the laptop.

```bash
uv run python src/UltraSinger.py -i "Artist - Title.mp3" -o ~/songs --remote_host me@my-pc
```

| Option | |
|---|---|
| `--remote_host` | The PC, as `ssh` takes it: `user@host`, or a name of your `~/.ssh/config` (where a port or a key can be set) |
| `--remote_folder` | The folder of UltraSinger on the PC, `~/UltraSinger` when not given. Put it in quotes (`"~/apps/UltraSinger"`): a shell takes a bare `~` for the home folder of the laptop |
| `--remote_ignore_gpu_use` | Convert also while more than half of the memory of its GPU is in use (with `--force_cpu` it is not asked) |

The other options work as they do without it, except `--interactive`, which is refused, and `--cache_folder`,
`--ffmpeg` and `--musescore_path`, which are not used ([see below](#what-goes-where)). It is not the
[remote speech-to-text](experimental-features.md#remote-speech-to-text---remote_stt), which sends the audio to a
service on the internet and gets only the lyrics back.

The GUI converts there too, see [In the GUI](#in-the-gui).

## Set up the PC

The PC has to run Linux; the laptop can run Windows, macOS or Linux.

1. Install UltraSinger on the PC with its install script, in the same version as on the laptop, and convert a song
   there once: the models are downloaded the first time.
2. Let the PC accept SSH connections (`sudo systemctl enable --now sshd`, on Debian and Ubuntu `ssh`). At home the
   name or the address of the PC is enough; from elsewhere a VPN such as Tailscale or WireGuard is safer than an SSH
   port that is open to the internet.
3. On the laptop, make a key if you have none (`ssh-keygen`) and hand it to the PC (`ssh-copy-id me@my-pc`; on Windows
   add the content of `.ssh\id_ed25519.pub` to `~/.ssh/authorized_keys` on the PC). A key with a passphrase has to
   be loaded into the SSH agent.
4. Connect once with `ssh me@my-pc` and confirm the host key. From then on it has to work without a question.

A PC that goes to sleep cannot be reached, and may also fall asleep during a conversion: SSH alone does not keep it
awake.

## In the GUI

Set the PC up as above, then type it under **Settings → Convert on Another PC** (**PC** and **UltraSinger folder
there**, as the two options take them). **Test Connection** asks whether it is reachable, has the same version and a free
graphics card, without converting anything.

With a PC there, two buttons appear above **Start All**: **This computer** and the PC. The chosen one converts the
whole queue and stays chosen; it is no setting of a single song, and a queue file never sets it. Chosen while the queue
runs, it counts from the next song on: a conversion that runs is finished where it is. Only a song that still waits for
the PC is converted here at once with **This computer**, and one whose sound is still being downloaded for the PC (see
the end of this section) as soon as the download ends. Another PC or folder saved in the settings meanwhile counts for
such songs too. The line below shows what the PC answered last, and when; the tooltip of a finished song in the queue
names the PC that converted it.

The PC is asked only when it is needed: before each song of the queue, with a click on its button while the queue does not
run, and with **Test Connection**. When it cannot convert (it is off, its card is in use, it has another version, ...):

- A window says why and offers **Convert Here**, **Try Again**, **Cancel** (the queue stops, its songs go on
  waiting) and, when its graphics card is in use, **Use the PC Anyway** (until the queue ends or another PC is
  saved). Without an answer in 60 seconds, the song is converted on this computer.
- The window comes once while the queue runs (**Try Again** brings it back when the PC still cannot; it may also come
  again when it named something to set up and the PC or its folder was changed in the settings since). After it, the PC
  is still asked before each song, and the queue goes back to it as soon as it is ready; the songs until then are
  converted on this computer.
- When the connection is lost in the middle of a song, the PC is asked again for 10 minutes (from the first loss of that
  song on), and the song starts from its beginning when it is back. After that, or when something has to be set up on the PC first, it goes on as above. A song that
  fails by itself is not started again.
- The next **Start All** begins with the PC again.

**Cancel All** ends the wait for the PC, and a conversion there, at once.

A video whose sound the embedded browser has caught is downloaded on this computer, and the sound is sent: such a song has
a background video only when the browser caught it together with the sound (in 360p). The PC downloads all other links.
The PO-token provider that the GUI starts helps only the downloads of this computer.

## What goes where

- **To the PC:** the input file, with the lyrics file next to it (`Song.lrc`, `Song.txt`), or an UltraStar `.txt` with
  the files it names that lie in its folder; the files and folders of `--lyrics_file`, `--lyrics_sources_dir` (also
  [your lyrics sources](lyrics.md) in `~/.ultrasinger/lyrics_sources`), `--cookiefile`, `--segmentation_model`,
  `--pitch_context_model`, `--chart_confidence_model` and `--whisper_align_model`; the names of the folders in the
  output folder; your API keys, never on a command line. Lyrics sources are programs, which then run on the PC; when
  the laptop has none, those of the PC are asked.
- **Links** are downloaded by the PC, over its internet connection. For full quality a PO-token provider has to run
  there (see [Run the GUI](gui.md)), or give `--yt_po_token`.
- **Addresses** in the options (`--llm_api_base_url`, `--remote_stt_api_base_url`) are called by the PC: `localhost` is
  then the PC, not the laptop.
- **Of the PC itself:** FFmpeg and MuseScore (`--ffmpeg` and `--musescore_path` are not used) and its cache of models.
  The intermediate files lie in the job's folder there, so `--cache_folder` is not used either.
  The programs have to be found by a command that SSH runs: check with `ssh me@my-pc ffmpeg -version`,
  and for links also `deno`, the JavaScript runtime of yt-dlp (`ssh me@my-pc deno --version`).
- **Back:** the song folder. When the output folder has one of that name, the new one is called `Artist - Title (1)`,
  as always. Of a conversion that fails, nothing is kept; the console says why it failed.
  A finished song that cannot be moved into place stays in a `.ultrasinger-…` folder of the output folder, which
  the message names.

Everything of a job lies in a folder of its own on the PC (`~/.cache/ultrasinger/remote`) and is removed at its end.
When you cancel (in a terminal: Ctrl+C), or the connection is gone for a minute, the PC stops the conversion and
removes the folder. Such a song has to be started again.

## When it does not work

| Message | What to do |
|---|---|
| cannot be reached | Is the PC on, awake and on the network, and does its SSH server run? |
| refused the login | The key is not set up (step 3); try `ssh me@my-pc` |
| the host key is not known | Connect once with `ssh me@my-pc` (step 4) |
| the host key is not the one this computer knows | Expected after the PC was set up anew: `ssh-keygen -R my-pc`, then step 4. Otherwise find out what answers in its place |
| there is no UltraSinger in … | Give its folder with `--remote_folder` |
| has UltraSinger x, this computer y | Update the older one |
| the GPU is in use | Something else runs on it, e.g. a game; wait, or `--remote_ignore_gpu_use` |

For scripts, the exit code tells these errors from a song that failed: 101 when the PC cannot be reached, 102 when its
GPU is in use, 103 when something has to be set up first (login, host key, folder, version), and 104 when the connection
ended in the middle of the song. A conversion that failed on the PC keeps its own exit code.

With `--write_settings_info`, the paths in the info file are those of the PC.
