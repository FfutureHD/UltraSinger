# Options of the pipeline

## 🎶 Input

### Mode
default (Full Automatic Mode) - Creates all, depending on command line options
--interactive - Interactive Mode. All options are asked at runtime for easier configuration
```commandline
--interactive
```
### Audio / Video (full automatic)

#### Local file

```commandline
-i "input/music.mp3"
```

The song is looked up in the song database ([MusicBrainz](https://musicbrainz.org/)) by the artist and title tags of the file (ID3, or the tags of FLAC, Ogg, M4A and the other formats). The file name is looked up when the file does not have both tags, or when nothing is found by them and the name is `Artist - Title` (for a file with tags also `Artist – Title`, with a long dash): a title alone could find any song. The lookup names the song folder and the chart (artist, title, year, genres), gives the cover, and the lyrics are searched by its name. When there is no cover from the song database, the picture in the file is taken (ID3, FLAC, Ogg, MP4; the front cover before other pictures). With `--video_url`, a file without a readable picture gets the video's thumbnail, which comes first for a live recording or a cover.

When nothing is found at all, a file named `Artist - Title` keeps this name and only takes the year and genre of its tags: tags of a song that the song database does not know often name the channel that uploaded the song, or the file that it was taken from. Any other file is named by each tag it has (artist, title, year, genre): one without an artist in its name (`some_file.mp3`, `03 - Title.mp3`, `Title - Live.mp3`), and one whose name only repeats the artist and the title of the tags in another form (`03. Artist - Title.mp3`, `Artist - Album - 03 Title.mp3`, `Title - Artist.mp3`). The title that a CD ripper gives a track it does not know (`Track 13`, `Titel 4`) counts as no title, and a title tag that says the artist again (`Artist - Title`) goes without it, unless only a release is left (`Artist - 2015 Remaster`, `Artist - Live at Some Place`): that is a song called like its artist.

`--metadata_source` changes this (GUI: Settings → Post-Processing → "Song Name From"):

- `auto` (default): as above.
- `tags`: the tags name the song, the file name what they lack; no lookup, and so no cover from it (the picture in the file is still taken).
- `musicbrainz`: the tags and the picture in the file are ignored and the file name is looked up, for badly tagged files.

With `--video_url` the video names the song (the file as above, when the video's details cannot be read), and the tags are not read. An artist or a title [as given](#artist-and-title-as-given) comes before all of these, then a [Deezer link that names the song](#a-file-or-a-video-named-by-a-deezer-link). Control characters and line breaks in tags are left out. Of a tag with several values (two artists) the first is taken. Live and cover marks are checked against the file name and the title tag both (`Artist - Song (Live).mp3` tagged `Song` stays `Song (Live)`); a song that keeps the file name because nothing is found has only the marks of that name.

#### Video URL

```commandline
-i https://www.youtube.com/watch?v=YwNs1Z0qRY0
```

Note that if you run into a yt-dlp error such as `Sign in to confirm you’re not a bot. This helps protect our community` ([yt-dlp issue](https://github.com/yt-dlp/yt-dlp/issues/10128)): the platform usually asks this after many downloads from one connection. Wait a while (some hours) before you download more, or use another network. Downloads do not need an account.

`--cookiefile` passes the cookies of a signed-in browser to yt-dlp, for experts:

* generate a cookies.txt file with [yt-dlp](https://github.com/yt-dlp/yt-dlp/wiki/Installation) `yt-dlp --cookies cookies.txt --cookies-from-browser firefox`
* then pass the cookies.txt to UltraSinger `--cookiefile cookies.txt`

Downloads with an account's cookies can get that account restricted or locked by the platform: use at most a throwaway account, never your main account.

#### Deezer track link

```commandline
-i https://www.deezer.com/track/3135556
```

The link names the song: artist, title, length, ISRC and cover come from Deezer's public API (no account or key), the year and genres from MusicBrainz by the ISRC (a busy song database is waited for 1 minute at most per lookup, two lookups in all, since the song has its name already). No audio comes from Deezer, and nothing is decrypted: the audio of a streaming service is protected, and taking it from there breaks its terms and the law against circumventing copy protection. The audio is the video of the same recording on YouTube Music, then YouTube, taken when its title and artist match, it is no live take and its length is within 3 seconds of the track's (`--cookiefile` and the PO token work as for a video link). A video that cannot be downloaded (blocked in your country, age-restricted, members only) gives way to the next. The run says which video it took; when none matches, it ends with an error (in the GUI, the song waits until you [choose a video](gui.md#the-video-of-a-deezer-song)): give the audio as a file or a video link of your own instead, and the track link with [`--streaming_url`](#a-file-or-a-video-named-by-a-deezer-link). Other errors say that the matching video cannot be downloaded, or that the videos cannot be searched now (no connection, or the platform refuses more requests): there may be a matching video all the same, so try again later.

Links with or without `www.` and a language (`deezer.com/en/track/<id>`) and short links (`link.deezer.com/s/…`) work; the old `deezer.page.link` links do not, and artist, podcast, album and playlist links are not tracks: the command line ends with an error for an album or playlist, which the GUI queues track by track (**Add link** under the queue).

#### A file or a video named by a Deezer link

```commandline
-i "03 track.mp3" --streaming_url https://www.deezer.com/track/3135556
-i https://www.youtube.com/watch?v=YwNs1Z0qRY0 --streaming_url https://www.deezer.com/track/3135556
```

For a Deezer track without a matching video, for a video that you want to choose yourself, and for a file whose tags and name are wrong: `-i` gives the audio, a local audio/video file or a video link, and `--streaming_url` the link of the Deezer track that names the song.

- **Artist, title and cover are those of the track**, not of the tags, the file name or the video (also with `--video_url`). A video or a file that is marked as live or as a cover does not change them. An artist or a title [as given](#artist-and-title-as-given) comes before the track's name; the cover stays the track's. When Deezer has no cover, the song gets the picture in the file (not with `--metadata_source musicbrainz`), then the thumbnail of its video.
- **The year and the genres** are found as for a [track link](#deezer-track-link): from MusicBrainz by the ISRC, then by the name, the year from Deezer when there is none. With `--metadata_source tags`, MusicBrainz is not asked for a local file: the song has the year of the track's album on Deezer and no genres. A link and a file with `--video_url` are looked up all the same.
- **The audio is that of the input**; none comes from Deezer. When it is 10 seconds or more longer or shorter than the track, the song is converted all the same, and a warning says so at once and at the end of the console: it may be another version of the song.
- A link that names no track (a playlist, another website) and a Deezer that does not answer end the conversion with an error. So does the option with an UltraStar txt, which keeps the name of its chart, and with a Deezer link as `-i`, which names the song itself.

**In the GUI:** a song added by its Deezer link gets a file or a video of your own in the window [Choose the Video](gui.md#the-video-of-a-deezer-song). For a file or a video that is in the queue already, the settings of a song have the field **Deezer Link** under **Artist** and **Title**. It belongs to that song only; a saved queue keeps it, an imported queue file never sets it. It is switched off for an UltraStar txt and for a song that is a Deezer link: they have their name. The warning about the length is on the row of the song (**⚠**, hover for its text). The queue list goes on showing the name of the file or the video. The settings info file has the link (`Streaming link:`) and the warning (`Length warning:`).

#### Artist and title as given

```commandline
-i "03 track.mp3" --song_artist "Some Artist" --song_title "Some Title"
```

When the tags and the file name are both wrong (swapped, a channel as the artist), or a video names its song in its own way, give the right artist and title. They work for a local file, a video link, a Deezer track link and a file with `--video_url`, also with a [Deezer link that names the song](#a-file-or-a-video-named-by-a-deezer-link).

- **They stay exactly as given**, a typing mistake too: in the chart (`#ARTIST` and `#TITLE`), and the lyrics are searched by them. The song folder and the file names have them as far as a file name can hold them (`AC/DX` becomes `AC-DX`, and a long name is shortened). No `(Live)` and no cover mark is added to a title that is given; a [title note](#title-note) still is.
- **The song is looked up by them** in the song database, for the year, the genres and the cover. When nothing is found, a local file has the year and genre of its tags and the picture in it (with `--video_url` only the picture, with `--metadata_source musicbrainz` neither). For a live recording or a cover, by the title of its video, the video's thumbnail still comes first. A Deezer link keeps the cover of its track and the video that matches it; its year and genres are those of the recording (by its ISRC), and only what is missing there is looked up by the name given.
- **One of the two is enough:** the other one is found as usual, by a lookup with the one given and what the tags, the file name or the video have for the other. When they have the two the wrong way round (`Title - Artist`), the one given puts that right, and it tells at which of several dashes a name is split (`Artist – Title - Lyrics`). For a song called like its artist, give both when its tags name a channel as the artist: they look the same as swapped ones.
- **With one given, look at the name in the queue list, and give both when it is wrong:** the other one is read from free text, which does not always work (`Title - Artist Live` with the artist given, a guest without `feat.` after an artist like `Jay-Q`). The list knows the title of the video or the file name only: when the tags of a file name a channel as the artist, it cannot show what they give, so give both there.
- `--song_year` and `--song_genre` are taken instead of the year and the genres found; `""` says that the song has none. They need an artist or a title given.
- With `--metadata_source tags` there is no lookup at all for a local file. It says where the name of a file comes from: a link, and a file with `--video_url`, are looked up all the same (the file is not when the video's details cannot be read, since it then names the song itself).
- An UltraStar txt keeps the name of its chart: with one as the input, these options end the conversion with an error.

**In the GUI:** the settings of a song in the queue (the gear on its row) have the fields **Artist** and **Title** at the top; empty means as usual. The queue list shows the typed name at once, and the old one when you hover over the song. The two belong to that song only, and a saved queue file keeps them. For an UltraStar txt they are switched off. The settings info file has the lines `Artist as given:` and `Title as given:`.

### UltraStar (re-pitch)

This re-pitches the notes of an UltraStar txt file from its audio and writes the chart with the new pitches into a new song folder, as `Artist - Title.txt`. Normal and golden notes get new pitches; freestyle and rap notes keep theirs. Like a converted song, the new chart gets a [game score](score.md#-ultrastar-score-calculation). The cover, background and video files the chart names are copied along; when the cover is missing, a cover found online is saved and written into the new chart.

Older hand-made charts are read as well: in CP1252 or in the encoding their `#ENCODING` tag names, and with relative beats (`#RELATIVE:YES`). The new file is always written in UTF-8 and with absolute beats.

```commandline
-i "input/ultrastar.txt"
```

### Song folder

Each song gets a folder of its own in the output folder, named `Artist - Title` (`Artist - Title (1)` ... if that folder exists), and its files are named alike. When the download of a song from the video platform fails, its new folder is removed again, so that the next try does not leave `(1)`, `(2)` ... folders of partial downloads behind; a folder that holds other files stays. A name longer than 60 characters is shortened and ends with a short code made from the full name, so the paths of the song's files and of its cache folder stay within the Windows path length limit.

## 🗣 Transcriber

By default (`--transcriber auto`) the lyrics are transcribed by **Qwen3-ASR** when a GPU with enough free memory is available and the song is in one of its languages, otherwise by **Whisper**. `--transcriber qwen3` asks for Qwen3-ASR (with a note when Whisper has to take over), `--transcriber whisper` or a Whisper model (`--whisper large-v2`) for Whisper.

A word of the transcription that holds nothing to sing is no note, as in lyrics (see *Reading the lines* under [Reference-Lyrics-First Pipeline](lyrics.md#-reference-lyrics-first-pipeline)): Whisper writes a music note (`♪`) for an instrumental part, which is left out, as are dashes; closing punctuation that stands alone, like the `?` after a space in French, joins the word before it. This also holds for a transcription reused from the cache.

### Qwen3-ASR

Qwen3-ASR 1.7B is an audio language model that is trained on singing as well. On 100 separated vocal tracks with hand-made charts it made 26.9 % word errors with the song's language given (27.7 % when it found the language itself), against 30.0 % for Whisper large-v2, mostly because it invents fewer words.

- It needs a GPU with at least 5 GB of free memory; with less, without a GPU, or with `--force_whisper_cpu`, Whisper transcribes. The variants that would fit less memory were less accurate than Whisper on the same tracks (the 0.6B model 31.9 %, the 1.7B model quantized to 4 bit 33.4 %), so they are not used.
- The vocal track is transcribed in pieces of about half a minute, cut at quiet points (given a whole song at once, the model leaves out repeated parts). The language comes from `--language`, else from a quick detection when that is sure, else the model finds it; the word timings come from the same forced alignment as Whisper's text.
- It knows 30 languages, among them English, German, French, Spanish, Italian, Portuguese, Dutch, Swedish, Danish, Finnish, Polish, Czech, Russian, Chinese, Japanese and Korean; for a song in another language (for example Norwegian or Ukrainian), Whisper transcribes.
- When Qwen3-ASR fails (for example when the first download of the model fails), Whisper transcribes, with a note.
- The model (about 4.4 GB) is downloaded on the first use.

```commandline
-i XYZ --transcriber qwen3
```

### Whisper

Keep in mind that while a larger model is more accurate, it also takes longer to transcribe.

For the first test run, use the `tiny`, to be accurate use the `large-v2` model.

```commandline
-i XYZ --whisper large-v2
```

#### Whisper languages

Currently provided default language models are `en, fr, de, es, it, ja, zh, nl, uk, pt`.
If the language is not in this list, you need to find a phoneme-based ASR model from
[🤗 huggingface model hub](https://huggingface.co). It will download automatically.

Example for romanian:
```commandline
-i XYZ --whisper_align_model "gigant/romanian-wav2vec2"
```

Without `--language`, Whisper finds the language of the song before it transcribes, in the first 30 s of the vocal track. An instrumental intro is near silence there, and for that Whisper may name a rare language (Norwegian Nynorsk for three songs in English, on a benchmark of 100 vocal tracks). So when the language found is not one of the languages listed above, it is detected again in the first 30 s of singing, and the song is transcribed in the language found there; on the benchmark, this gave English for the three songs and changed no other song.

### ✍️ Hyphenation

Is on by default. Can also be deactivated if hyphenation does not produce
anything useful. Note that the word is simply split,
without paying attention to whether the separated word really
starts at the place or is heard. With a
[segmentation model](experimental-features.md#model-based-note-segmentation---segmentation_model), the syllables are placed
on the notes the model hears, and a word on several notes shows the syllables it is spoken with.
To disable (all words stay whole, with or without a model):

```commandline
-i XYZ --disable_hyphenation
```

## 👂 Pitcher

UltraSinger supports two pitch detection backends:

- **SwiftF0** (default): ONNX-based, CPU-only, fast and lightweight.
  Detects pitch frequencies between 46.875 Hz (G1) and 2093.75 Hz (C7). Only those a voice sings, from C2 to C6,
  make the notes of words: above, it mostly hears harmonics of screamed, distorted or breathy singing. A note
  without any pitch in this range gets the pitch of the note before it (the first note of a song a C4). (The notes of a
  [segmentation model](experimental-features.md#model-based-note-segmentation---segmentation_model) take their
  pitches from the full range, which the model was trained on.)

- **FCPE** (`--pitcher fcpe`): GPU-accelerated via [torchfcpe](https://github.com/CNChTu/FCPE).
  Produces more stable pitch contours with fewer outlier jumps (40-50% fewer pitch jumps >5 ST in benchmarks).
  Better for difficult vocals (metal, screamo, harsh vocals).
  Best performance on CUDA, falls back to CPU if unavailable.

```commandline
-i XYZ --pitcher fcpe
```

## 👄 Separation

The vocals are separated from the audio before they are passed to the models. If problems occur with this,
you have the option to disable this function; in which case the original audio file is used instead.

```commandline
-i XYZ --disable_separation
```

## 🎵 Key Quantization

By default, UltraSinger quantizes all detected notes to the detected musical key of the song. This helps to:
* Remove pitch slides and vocal transitions between notes
* Correct out-of-key notes from pitch detection errors

If you want to keep the raw pitch detection without quantization:

```commandline
-i XYZ --disable_quantization
```

For most songs, quantization produces better results.

## 🥁 BPM Override

UltraSinger automatically detects the BPM of the song. If the auto-detection gives an incorrect result, you can manually override it with the `--bpm` option. The value must be a positive number.

```commandline
-i XYZ --bpm 120
```

This skips the automatic BPM detection and uses the provided value instead. Decimal values are also supported. You can find the correct BPM for most songs on sites like [songbpm.com](https://songbpm.com/) or in the song's metadata.

## 🎵 Octave Shift

UltraSinger includes automatic octave correction, but in rare cases the pitch detector may consistently detect the wrong octave for an entire song. If all notes sound correct in relative pitch but are shifted by one or more octaves, use the `--octave` option to manually correct them.

```commandline
-i XYZ --octave 1
```

The value is an integer: positive values shift up, negative values shift down. For example, `--octave 1` shifts all notes up by one octave, `--octave -1` shifts down. The shift is applied after automatic octave correction, so it acts as a final override.

### Isolated octave-spike snap (`--octave_snap`, GUI: Settings → Post-Processing → "Octave Spike Snap")

Separately from a whole-song shift, the pitch tracker occasionally lifts or drops a *single* note by an octave while its neighbours stay put — a lone note that jumps up and back down, jarring to sing and read. `--octave_snap` folds only those clear, isolated spikes back onto the melody: it acts on a note that sticks out above or below both of its immediate neighbours, sits in a stable local context, and is about an octave away. Genuine leaps, gradual movement and legitimately wide-range songs are left untouched, and because octave is scoring-irrelevant (the game folds octaves) it never changes the game score. It is a display/singability polish and does **not** fix a whole passage that is consistently an octave off (that is a separate, harder pitch-tracking problem). Disabled by default.

### Octave consistency (`--octave_consistency` / `--disable_octave_consistency`, GUI: Settings → Post-Processing → "Octave Consistency")

The stronger octave repair: pitch trackers scatter individual notes *and short runs* into the wrong octave — measured against professional reference charts, generated charts contained about **10× as many jarring octave-size jumps** between adjacent notes (507 vs 47 across 8 songs), which makes passages extremely confusing to sing. `--octave_consistency` keeps every note's pitch class and re-chooses only its octave via dynamic programming over the whole song, balancing melodic smoothness against fidelity to what the tracker detected. The balance is self-limiting: short wrong-octave scatter (roughly 1–3 notes) is folded onto the melody line, while a genuine octave passage of about five notes or more is cheaper to keep — so real octave jumps and wide-range songs survive (validated on the same 8 reference songs: jumps dropped to professional-chart level while octave-sensitive pitch agreement with the references stayed within 1 percentage point). The game score is unaffected because scoring folds octaves. The octave outlier pass before it moves whole phrases (notes joined by small steps) instead of every single note that is an octave or more away from the middle of the song — which pulled a correctly sung run into the low or high end of a wide-range song, or a head-voice note of a singer who sings mostly low, an octave up or down — and only a phrase whose move turns the jump into or out of it into a small step. A single note needs a jump of at least 10 semitones there, so a high note reached by a sixth and left again keeps its octave. A word-based note far from its neighbours goes to the octave nearest the middle of the song, unless that octave is more than 7 semitones from the neighbours: then to the one nearest them, so a note read two octaves too high in a high phrase goes down one octave, not two. By default `--octave_consistency` is applied to the notes of a [segmentation model](experimental-features.md#model-based-note-segmentation---segmentation_model) only: for them the outlier pass also compares a note only with the notes up to the next rest, so a part sung an octave higher or lower after a rest keeps its octave; this pass then removes the scattered wrong-octave notes. Measured on 99 benchmark songs: jumps of 10+ semitones that the reference chart does not have went down from 1.16 to 0.36 per 100 notes, while the share of notes in the same octave as the reference stayed within 0.2 points. `--octave_consistency` (GUI: "All notes") applies the pass to word-based notes as well, and `--disable_octave_consistency` (GUI: "Off") to no notes at all — it can flatten a sung leap of a note or two. A note of the segmentation model whose pitch two tracks agree on (the pitch track of the stem its pitch comes from held confident pitch in most of it, and the second stem measured it within a semitone, in the same octave) keeps its octave where the singing says so: the outlier pass does not move it, a phrase of mostly such notes is not moved toward the middle of the song, and the consistency pass moves it only for a much smoother melody. On 100 benchmark songs the notes in the octave of the reference rose from 93.9 % to 94.8 % (53 songs up, 15 down; the worst by 5.2 points, a phrase both tracks hear an octave from where the reference writes it), and jumps of 10 semitones or more went from 0.7 % to 1.4 % of the neighbouring notes (the reference charts: 1.1 %). The notes of a held tone keep one octave: notes that follow each other without a rest and were measured at most 2 semitones apart (one tone, or a step within it) all get the same move from where they were measured. The passes choose the octave note by note and phrase by phrase, and sometimes left a long note an octave below the short notes that carry its tone on. On the same 100 songs, 36 such pairs of notes in 21 songs were an octave apart and none is now; the notes in the octave of the reference went from 94.88 % to 94.93 % (10 songs up, 4 down). Keeping every note less than two octaves from where it was measured was tried as well and is not done: it cost 0.16 points of them (9 songs up, 20 down).

## Sheet Music

For Sheet Music generation you need to have `MuseScore` installed on your system.
Or provide the path to the `MuseScore` executable.

```commandline
-i XYZ --musescore_path "C:/Program Files/MuseScore 4/bin/MuseScore4.exe"
```

## Format Version

This defines the format version of the UltraStar.txt file. For more info see [Official UltraStar format specification](https://usdx.eu/format/).

You can choose between different format versions. The default is `1.2.0`.
* `0.3.0` is the first format version. Use this if you have an old UltraStar program and problems with the newer format.
* `1.0.0` should be supported by the most UltraStar programs. Use this if you have problems with the newest format version
* `1.1.0` is the current format version.
* `1.2.0` is the upcoming format version. It is not finished yet.
* `2.0.0` is the next format version. It is not finished yet.

```commandline
-i XYZ --format_version 1.2.0
```

## Line Break Timing

`--linebreak_timing` (GUI: **Line Break Timing**) sets when the view changes from a line to the next one. Which words make up a line does not change.

- `yass` (default), as the YASS editor does it: in a pause of 2 s or more, the sung line stays 1 s after its last note (2 s from a pause of 4 s on), so you can still see how well you hit its notes. In shorter pauses the next line appears 2 to 4 beats before it starts, or 10 beats after the line when the pause is longer than 16 beats.
- `usdx`, as the UltraStar Deluxe editor does it: 2 beats after the line (1 beat in a pause of 2 beats, at the next line's start in shorter pauses).
- `after_last_note`: right after the line's last note, so the next line is shown as early as possible.

Whatever the timing, a line of one or two words that would be on screen for less than a second (a short call like "Oh" between two lines) joins the neighbouring line it is sung closer to, or the other one when the joined line would get longer than 45 characters. Professional charts have short lines too, but at the places where such a line is joined, they mostly have no line break at all.

```commandline
-i XYZ --linebreak_timing after_last_note
```

## Line Splitting

Lines of found lyrics (and of the text of remote speech-to-text) are lines of a lyrics sheet: hand-made charts split them further, mostly where the singer takes a breath. On 100 songs with hand-made reference charts, a line of the references was about 1.6 s long, one of the lyrics about 2.5 s, and the charts had three lines for every four of the references. So the lines are split, by default:

- after a word followed by a pause of 0.25 s or more (a word boundary with a pause of 0.3 to 0.5 s starts a line of the references in about 70 % of the cases, one without a pause in about 25 %);
- a line longer than 3 s at its best place: the longest pause, a pause counting less the further it is off the middle of the line.

No piece is shorter than 0.4 s, a piece of one or two words is on screen for at least a second (shorter ones would be joined again, see above; a pause a line was split at is never joined again, also when a line longer than 45 characters is cut further), and each piece is split again the same way. Lines with the same words (a repeated chorus line of at least three words) are then split alike, as most of them were, so they look the same each time (a piece of such a line may then be 0.2 s short, and a pause may stay unsplit when most of the repeats are not split there); without this, about one in three of them was split differently somewhere. The lines that the pauses make when no lyrics were found are split the same way.

On the 100 songs, the share of the line starts of the references with a line start of the chart within 0.25 s rose from 59 % to 74 % with found lyrics (within 0.5 s: from 64 % to 82 %; of the line starts of the chart, 78 % instead of 88 % are within 0.5 s of one of the references), and the charts had about as many lines as the references; without lyrics, from 65 % to 70 %. The notes do not change. Turn it off with `--disable_line_splitting` (GUI: Settings → "Line Splitting").

## Cache Folder

While a song is converted, its intermediate files (separated vocals and instrumental, denoised and mono audio, transcription and pitch data; several hundred MB) are kept in a cache folder of their own, outside the song folder. A song folder in a folder that a file-sync client watches thus does not get these files uploaded while the conversion still uses them.

- The cache folders are made in `%LOCALAPPDATA%\UltraSinger\cache` on Windows and in `~/.cache/ultrasinger/cache` on Linux and macOS. The log names the folder of each conversion.
- When the conversion is done, its cache folder is deleted. With `--keep_cache` (GUI: **Keep Cache**) it is moved into the song folder as `cache` instead (`cache (1)` ... if the song folder has one already).
- `--cache_folder <folder>` (GUI: **Cache Folder**) makes the cache folders somewhere else, for example on a drive with more free space. Choose a local folder that no file-sync client watches.
- A conversion that is cancelled or crashes leaves its cache folder behind. Such folders are removed by a later conversion once nothing in them has changed for a day. Only folders that UltraSinger made are removed: their name ends with `.ultrasinger` and they contain a `.ultrasinger-cache` marker file (a kept cache has none).

```commandline
-i XYZ --cache_folder D:\UltraSinger\cache
```

## Title Note

To convert the same song several times with different settings and tell the charts apart in the game's song selection, or to note details of a live performance, add a **title note**: a short text that is put after the title, with one space between.

```commandline
-i "Artist - Title.mp3" --title_note "[confidence on]"
```

makes the folder `Artist - Title [confidence on]` with the files `Artist - Title [confidence on].txt`, `.mp3`, ` [CO].jpg` and so on, and the chart's header `#TITLE:Title [confidence on]` (also for a link). The re-pitch of an UltraStar txt puts the note into the folder name, the name of the new txt and its `#TITLE`; the audio and the other files keep the names the chart refers to. For an UltraStar txt input the chart's title is kept as it is and gets the note once ("Song (Live)" with the note "(Live)" becomes "Song (Live) (Live)"); when converting an earlier output again, clear or change the note, or it is added a second time. A long name is shortened before the note, so the note stays whole; a note takes at most 30 characters of the folder and file names (the folder name has at most 60), a longer one is cut there; `#TITLE` keeps the whole note. Nothing else changes: the song database and cover lookup, the lyrics lookups and your lyrics sources, the second lyrics database and the LLM correction all get the title without the note (remote speech-to-text gets no title), and so do the metadata tags written into the audio files and the sheet music. Line breaks in the note are removed. The settings info file has a line `Title note:`.

- **In the GUI:** the settings of a song in the queue (the gear on its row) have the field **Title Note** at the top, below **Artist** and **Title**. It belongs to that song only (a note in the global settings is never used), and a saved queue file keeps it.

## Settings Info File

When enabled, UltraSinger writes a `ultrasinger_parameter.info` file to the output directory containing all conversion settings and a detailed pipeline trace. The `[Pipeline]` section shows exactly how the song was processed:

- Which pipeline was used (Reference-Lyrics-First vs standard transcription)
- How the language was determined (manual / video platform metadata / Whisper fast-detect / full transcription)
- Whether the transcriber received an explicit language hint or used auto-detect
- Language correction history (if fast-detect was wrong and the full transcription corrected it)
- Whether the reference pipeline (synced or plain lyrics, or the remote text) was recovered after language correction
- LRCLIB lyrics availability (synced / plain / none)
- LLM correction results and score breakdown
- Whether a segmentation model was set and actually applied (`--segmentation_model`)
- Whether the pitch context step ran and how many note pitches it moved (`--pitch_context`)
- A `[Failures]` section when a step failed and the conversion went on (step, error, what was used instead). The console lists them as its last lines, and the GUI queue shows their number (⚠) next to the result. The exit code stays 0.

```commandline
-i XYZ --write_settings_info
```
