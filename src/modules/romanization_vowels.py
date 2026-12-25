"""The vowels of Arabic and Hebrew, from the audio, for the romanized chart.

The scripts leave most vowels out, and so does ``uroman`` (``שלום`` is
``shlvm``). The phoneme recognizer of
``Speech_Recognition/phoneme_word_starts.py`` hears them: in each line of the
chart it listens to the vocal, gives each sound to the note it falls in, and
puts the heard vowels between the written letters of the note
(``--romanize_vowels``, experimental). A ``v``, ``w`` or ``y`` of these
scripts that is heard as a vowel is written as that vowel (``shalom``).

Measured by taking the vowels out of two Latin-letter charts (Persian and
Hebrew) and putting the heard ones back: the letters wrong against the chart's
own spelling fell from 45.5 to 22.0 % and from 47.8 to 28.0 %; on ten Persian
lines written in the Persian script, from 31.7 to 18.3 %.
"""

from __future__ import annotations

import unicodedata

from modules.Speech_Recognition.phoneme_word_starts import (
    LINE_PAD_S, SAMPLE_RATE, PhonemeAligner, _free_cuda, espeak_voice)

# The scripts whose vowels are added, by the first word of a letter's Unicode name
SCRIPTS = {"ARABIC", "HEBREW"}
# A sound heard this close before or after a note is still the note's (s)
NEAR_NOTE_S = 0.15
# The Latin vowel of the first letter of a vowel phoneme; a diphthong is two
_VOWELS = {"a": "a", "ɑ": "a", "æ": "a", "ʌ": "a", "ɐ": "a", "ə": "a", "ɜ": "a", "ɚ": "a",
           "e": "e", "ɛ": "e", "i": "i", "ɪ": "i", "ᵻ": "i", "y": "i",
           "o": "o", "ɔ": "o", "ɒ": "o", "ø": "o", "œ": "o", "u": "u", "ʊ": "u", "ʉ": "u", "ɯ": "u"}
# The letters uroman may write for a consonant phoneme (its first character)
_CONSONANTS = {"p": "pf", "b": "bv", "t": "t", "d": "d", "k": "kcq", "q": "qk", "g": "gj", "ɡ": "gj",
               "ʔ": "'a", "ʕ": "'a`", "m": "m", "n": "n", "ŋ": "n", "f": "fp", "v": "vwb",
               "θ": "ts", "ð": "dz", "s": "sc", "z": "z", "ʃ": "s", "ʒ": "jz", "x": "khx",
               "χ": "khx", "h": "h", "ħ": "h", "ɣ": "gr", "r": "r", "ɹ": "r", "ɾ": "r", "ʁ": "rg",
               "l": "l", "j": "y", "w": "wvu"}
_DIGRAPHS = ("sh", "kh", "gh", "th", "dh", "ts", "zh", "ch")
_LATIN_VOWELS = set("aeiou")
# The letters that also write a vowel, and the vowels they write
_SEMIVOWELS = {"v": "ou", "w": "ou", "y": "ie"}


def has_these_letters(text: str) -> bool:
    """Whether ``text`` has a letter of a script whose vowels are added."""
    # (the tatweel only stretches a word: no letter)
    return any(c.isalpha() and c != "\u0640" and unicodedata.name(c, "").split(" ")[0] in SCRIPTS for c in text)


def vowel_of(phoneme: str) -> str | None:
    """The Latin letters of a vowel phoneme, None for a consonant."""
    if not phoneme or phoneme[0] not in _VOWELS:
        return None
    return "".join(dict.fromkeys(_VOWELS[c] for c in phoneme if c in _VOWELS))


def units(text: str) -> list[str]:
    """``text`` in sounds: a digraph ("sh", "kh") is one."""
    out, i = [], 0
    while i < len(text):
        size = 2 if text[i:i + 2].lower() in _DIGRAPHS else 1
        out.append(text[i:i + size])
        i += size
    return out


def _fit(unit: str, phoneme: str, semivowels: bool) -> int:
    """How well a written sound and a heard one go together."""
    letter = unit[0].lower()
    vowel = vowel_of(phoneme)
    if vowel is not None:
        if letter in vowel:
            return 2
        if semivowels and vowel[0] in _SEMIVOWELS.get(letter, ""):
            return 1
        # worse than leaving both unmatched (two gaps), or the vowel would be dropped
        return 1 if letter in _LATIN_VOWELS else -3
    return 2 if letter in _CONSONANTS.get(phoneme[0], "") else -1


def with_vowels(written: str, heard: list[str], semivowels: bool = False) -> str:
    """``written`` (the romanized letters of a note) with the vowels of ``heard``
    (the phonemes of the note) where they fall between its letters.

    The written letters stay, in their order; the heard consonants only say where
    a vowel goes. No vowel is put next to a written one. With ``semivowels``
    (letters romanized from Arabic or Hebrew) a ``v``, ``w`` or ``y`` heard as a
    vowel it writes is that vowel, and a note written as a mark only (alef and
    ayin are "'") gets one too. A note with nothing written gets the first vowel
    heard."""
    core = written.strip()
    mark = semivowels and set(core) <= {"'", "`"}  # alef, ayin
    if core and not mark and not any(c.isalpha() for c in core):
        return written
    lead = written[:len(written) - len(written.lstrip())]
    trail = written[len(lead) + len(core):]
    letters = units(core)
    n, m = len(letters), len(heard)
    score = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        score[i][0] = -i
    for j in range(1, m + 1):
        score[0][j] = -j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            score[i][j] = max(score[i - 1][j - 1] + _fit(letters[i - 1], heard[j - 1], semivowels),
                              score[i - 1][j] - 1, score[i][j - 1] - 1)
    # Back along the best path: the heard sounds no letter stands for, by the place they fall
    between: list[list[str]] = [[] for _ in range(n + 1)]
    i, j = n, m
    while j:
        if i and score[i][j] == score[i - 1][j - 1] + _fit(letters[i - 1], heard[j - 1], semivowels):
            vowel = vowel_of(heard[j - 1])
            if semivowels and vowel and vowel[0] in _SEMIVOWELS.get(letters[i - 1].lower(), ""):
                letters[i - 1] = vowel[0]
            i, j = i - 1, j - 1
        elif i and score[i][j] == score[i - 1][j] - 1 and not (i == 1 and score[i][j] == score[i][j - 1] - 1):
            # (with one letter left, a vowel heard alone comes after it: "na", not "an")
            i -= 1
        else:
            vowel = vowel_of(heard[j - 1])
            if vowel:
                between[i].insert(0, vowel)
            j -= 1
    out = ""
    for place in range(n + 1):
        before = out[-1:].lower()
        after = letters[place][0].lower() if place < n else ""
        if between[place] and before not in _LATIN_VOWELS and after not in _LATIN_VOWELS:
            out += between[place][0]
        if place < n:
            out += letters[place]
    return lead + out + trail


def decode(log_probs, vocab: dict[str, int]) -> list[tuple[int, str]]:
    """The phonemes of the most likely label of each frame (CTC: repeats and blanks
    dropped), each with its first frame."""
    name = {i: t for t, i in vocab.items()}
    out, previous = [], None
    for frame, label in enumerate(log_probs.argmax(axis=1)):
        token = name.get(int(label), "")
        if label != previous and token and not token.startswith("<"):
            out.append((frame, token))
        previous = label
    return out


def heard_by_note(spans: list[tuple[float, float]], sounds: list[tuple[float, str]]) -> list[list[str]]:
    """Each heard sound (time, phoneme) given to the note it is in, or the nearest one
    within ``NEAR_NOTE_S``."""
    out: list[list[str]] = [[] for _ in spans]
    for time, phoneme in sounds:
        def distance(k: int) -> float:
            return max(spans[k][0] - time, time - spans[k][1], 0.0)
        nearest = min(range(len(spans)), key=distance, default=None)
        if nearest is not None and distance(nearest) <= NEAR_NOTE_S:
            out[nearest].append(phoneme)
    return out


def note_times(lines: list[str]) -> list[tuple[float, float, int]]:
    """(start s, end s, line of the song) of each note of a chart with absolute beats."""
    header = {}
    out = []
    line_of_song = 0
    for text in lines:
        if text.startswith("#"):
            key, _, value = text[1:].partition(":")
            header[key.strip().upper()] = value.strip()
        elif text.startswith(("-", "P")):
            line_of_song += 1
        else:
            parts = text.split(" ", 4)
            if len(parts) == 5 and parts[0] in (":", "*", "F", "R", "G"):
                beat = 60.0 / (float(header["BPM"].replace(",", ".")) * 4)
                start = float((header.get("GAP") or "0").replace(",", ".")) / 1000 + int(parts[1]) * beat
                out.append((start, start + int(parts[2]) * beat, line_of_song))
    return out


def heard_in_notes(aligner, samples, times: list[tuple[float, float, int]],
                   wanted: set[int]) -> list[list[str]]:
    """The phonemes heard in each note, listening to one line of the song at a time;
    only the lines ``wanted`` are listened to."""
    heard: list[list[str]] = [[] for _ in times]
    for line in sorted(wanted):
        notes = [i for i, t in enumerate(times) if t[2] == line]
        lo = max(min(times[i][0] for i in notes) - LINE_PAD_S, 0.0)
        hi = max(times[i][1] for i in notes) + LINE_PAD_S
        chunk = samples[int(lo * SAMPLE_RATE):int(hi * SAMPLE_RATE)]
        if len(chunk) < SAMPLE_RATE // 10:
            continue
        log_probs = aligner.log_probs(chunk)
        frame_s = len(chunk) / SAMPLE_RATE / len(log_probs)
        sounds = [(lo + frame * frame_s, phoneme) for frame, phoneme in decode(log_probs, aligner.vocab)]
        for i, phonemes in zip(notes, heard_by_note([times[i][:2] for i in notes], sounds)):
            heard[i] = phonemes
    return heard


def pooled_sounds(texts: list[str], heard: list[list[str]], lettered) -> list[list[str]]:
    """``heard`` with the sounds of a note without letters ("~") given to the
    ``lettered`` note before it, which it holds."""
    pooled = [list(h) for h in heard]
    owner = None
    for i, text in enumerate(texts):
        if lettered(text):
            owner = i
        elif owner is not None and not any(c.isalpha() for c in text):
            pooled[owner] += pooled[i]
        else:
            owner = None
    return pooled


def vowel_texts(texts: list[str], romanized: list[str], heard: list[list[str]]) -> list[str]:
    """The romanized texts of the notes, those of Arabic or Hebrew letters with their
    vowels. A note without letters ("~") holds the sound of the note before it."""
    pooled = pooled_sounds(texts, heard, has_these_letters)
    return [with_vowels(r, pooled[i], semivowels=True) if has_these_letters(texts[i]) else r
            for i, r in enumerate(romanized)]


def add_vowels(lines: list[str], texts: list[str], romanized: list[str], vocals_path: str,
               language: str | None, device: str = "cpu") -> tuple[list[str], int | None]:
    """``romanized`` (the note texts of the chart ``lines``) with the vowels heard in
    ``vocals_path``, and the number of notes changed; None, with no model loaded,
    when the chart has no Arabic or Hebrew letters."""
    times = note_times(lines)
    if len(times) != len(texts):
        raise ValueError(f"{len(texts)} note texts but {len(times)} notes in the chart")
    wanted = {t[2] for t, text in zip(times, texts) if has_these_letters(text)}
    if not wanted:
        return romanized, None
    import librosa

    samples, _ = librosa.load(vocals_path, sr=SAMPLE_RATE, mono=True)
    # The recognizer hears every language alike; eSpeak NG's voice only has to exist
    aligner = PhonemeAligner(espeak_voice(language) or "en-us", device)
    try:
        heard = heard_in_notes(aligner, samples, times, wanted)
    finally:
        del aligner
        _free_cuda(device)
    out = vowel_texts(texts, romanized, heard)
    return out, sum(a != b for a, b in zip(romanized, out))
