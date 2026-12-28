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

## What goes where

- **To the PC:** the input file, with the lyrics file next to it (`Song.lrc`, `Song.txt`), or an UltraStar `.txt` with
  the files it names that lie in its folder; the files and folders of `--lyrics_file`, `--lyrics_sources_dir` (also
  [your lyrics sources](lyrics.md) in `~/.ultrasinger/lyrics_sources`), `--cookiefile`, `--segmentation_model`,
  `--pitch_context_model`, `--chart_confidence_model` and `--whisper_align_model`; the names of the folders in the
  output folder; your API keys, never on a command line. Lyrics sources are programs, which then run on the PC; when
  the laptop has none, those of the PC are asked.
- **Links** are downloaded by the PC, over its internet connection. For full quality a PO-token provider has to run
  there (see [Run the GUI](gui.md)), or give `--yt_po_token`.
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

With `--write_settings_info`, the paths in the info file are those of the PC.
