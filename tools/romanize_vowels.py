"""Put the vowels heard in the audio into romanized Arabic and Hebrew, to compare.

``--romanize`` writes these scripts with their consonants only, as they are
written. This tool writes a chart both ways, "<name> [romanized].txt" (what
UltraSinger writes) and "<name> [vowels].txt" (with the vowels the phoneme
recognizer of modules/Speech_Recognition/phoneme_word_starts.py hears in each
note), so they can be read side by side. With ``--reference``, a romanized
chart made by hand, it also prints how far each is from it.

    romanize_vowels.py CHART VOCALS OUT --language ar|fa|he [--reference CHART]

The charts such songs have are often in Latin letters already. With
``--from-romanized`` the chart's own vowels are taken out first ("[romanized]"
then has its consonants only), and both twins are compared with the chart as it
was: how much of what was taken out the audio gives back.

VOCALS is the sung audio, best the vocal stem (a full mix is separated first
with ``--separate``). OUT is a folder outside the repository.
"""

from __future__ import annotations

import argparse
import os
import sys
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "src"))

from chart_benchmark import _require_outside_repo  # noqa: E402
from compare_ultrastar import parse_ultrastar  # noqa: E402
from modules.romanization import _is_other_letter, _note_text_start, romanize_notes  # noqa: E402
from modules.Speech_Recognition.phoneme_word_starts import (  # noqa: E402
    LINE_PAD_S, SAMPLE_RATE, PhonemeAligner, espeak_voice)
from modules.Ultrastar.ultrastar_txt import FILE_ENCODING  # noqa: E402

NOTE_TYPES = (":", "*", "F", "R", "G")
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


def vowel_of(phoneme: str) -> str | None:
    """The Latin letters of a vowel phoneme, None for a consonant."""
    letters = [_VOWELS[c] for c in phoneme if c in _VOWELS]
    if not phoneme or phoneme[0] not in _VOWELS:
        return None
    return "".join(dict.fromkeys(letters))


def units(text: str) -> list[str]:
    """``text`` in sounds: a digraph ("sh", "kh") is one."""
    out, i = [], 0
    while i < len(text):
        size = 2 if text[i:i + 2].lower() in _DIGRAPHS else 1
        out.append(text[i:i + size])
        i += size
    return out


def _fit(unit: str, phoneme: str) -> int:
    """How well a written sound and a heard one go together."""
    letter = unit[0].lower()
    vowel = vowel_of(phoneme)
    if vowel is not None:
        return 2 if letter in vowel else 1 if letter in _LATIN_VOWELS else -2
    return 2 if letter in _CONSONANTS.get(phoneme[0], "") else -1


def with_vowels(written: str, heard: list[str]) -> str:
    """``written`` (romanized consonants of a note) with the vowels of ``heard``
    (the phonemes of the note) where they fall between its letters.

    The written letters all stay, in their order; the heard consonants only say
    where a vowel goes. No vowel is put next to a written one."""
    core = written.strip()
    if core and not any(c.isalpha() for c in core):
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
            score[i][j] = max(score[i - 1][j - 1] + _fit(letters[i - 1], heard[j - 1]),
                              score[i - 1][j] - 1, score[i][j - 1] - 1)
    # Back along the best path: the heard sounds no letter stands for, by the place they fall
    between: list[list[str]] = [[] for _ in range(n + 1)]
    i, j = n, m
    while j:
        if i and score[i][j] == score[i - 1][j - 1] + _fit(letters[i - 1], heard[j - 1]):
            i, j = i - 1, j - 1
        elif i and score[i][j] == score[i - 1][j] - 1:
            i -= 1
        else:
            vowel = vowel_of(heard[j - 1])
            if vowel:
                between[i].insert(0, vowel)
            j -= 1
    out = ""
    for place in range(n + 1):
        before = letters[place - 1][-1].lower() if place else ""
        after = letters[place][0].lower() if place < n else ""
        if between[place] and before not in _LATIN_VOWELS and after not in _LATIN_VOWELS:
            out += between[place][0]
        if place < n:
            out += letters[place]
    return lead + out + trail


def without_vowels(text: str) -> str:
    """A romanized text as the scripts write it: without its vowels (accented ones too)."""
    return "".join(c for c in text if unicodedata.normalize("NFD", c)[0].lower() not in _LATIN_VOWELS)


def vowels_back(texts: list[str], heard: list[list[str]]) -> list[str]:
    """Each romanized note of ``texts`` stripped of its vowels and given the heard ones.
    A note that was a vowel alone gets the first it is heard to have."""
    return [with_vowels(without_vowels(t), heard[i]) if any(c.isalpha() for c in t) else t
            for i, t in enumerate(texts)]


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


def vowel_texts(texts: list[str], romanized: list[str], heard: list[list[str]]) -> list[str]:
    """The romanized texts of the notes, those of Arabic or Hebrew letters with their
    vowels. A note without letters ("~") holds the sound of the note before it."""
    pooled = [list(h) for h in heard]
    owner = None
    for i, text in enumerate(texts):
        if any(_is_other_letter(c) for c in text):
            owner = i
        elif owner is not None and not any(c.isalpha() for c in text):
            pooled[owner] += pooled[i]
        else:
            owner = None
    return [with_vowels(r, pooled[i]) if any(_is_other_letter(c) for c in texts[i]) else r
            for i, r in enumerate(romanized)]


def distance(a: str, b: str) -> int:
    """Edit distance (Levenshtein)."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def letters_of(texts: list[str]) -> str:
    """The Latin letters of the texts, without case, accents or anything else."""
    plain = unicodedata.normalize("NFD", "".join(texts).lower())
    return "".join(c for c in plain if "a" <= c <= "z")


def reference_distance(texts: list[str], reference: list[str]) -> float:
    """The share of the reference's letters that ``texts`` get wrong (percent)."""
    want = letters_of(reference)
    return 100.0 * distance(letters_of(texts), want) / max(len(want), 1)


def chart_texts(path: str) -> tuple[list[str], list[tuple[int, int]]]:
    """The lines of the chart, and (line, start of the text) of each of its note lines."""
    with open(path, "r", encoding=FILE_ENCODING, newline="") as file:
        lines = file.read().split("\n")
    notes = [(i, _note_text_start(line)) for i, line in enumerate(lines)]
    return lines, [(i, start) for i, start in notes if start is not None]


def write_chart(path: Path, lines: list[str], notes: list[tuple[int, int]], texts: list[str]) -> None:
    lines = list(lines)
    for (i, start), text in zip(notes, texts):
        lines[i] = lines[i][:start] + text + ("\r" if lines[i].endswith("\r") else "")
    with open(path, "w", encoding=FILE_ENCODING, newline="") as file:
        file.write("\n".join(lines))


def sounds_of(aligner, samples, spans: list[tuple[float, float]]) -> list[tuple[float, str]]:
    """The phonemes of the audio where notes are, with their times."""
    stretches: list[list[float]] = []
    for start, end in sorted(spans):
        if stretches and start - LINE_PAD_S <= stretches[-1][1]:
            stretches[-1][1] = max(stretches[-1][1], end + LINE_PAD_S)
        else:
            stretches.append([max(start - LINE_PAD_S, 0.0), end + LINE_PAD_S])
    out = []
    for lo, hi in stretches:
        chunk = samples[int(lo * SAMPLE_RATE):int(hi * SAMPLE_RATE)]
        if len(chunk) < SAMPLE_RATE // 10:
            continue
        log_probs = aligner.log_probs(chunk)
        frame_s = len(chunk) / SAMPLE_RATE / len(log_probs)
        out += [(lo + frame * frame_s, phoneme) for frame, phoneme in decode(log_probs, aligner.vocab)]
    return out


def separate(audio: str, out: Path, device: str) -> str:
    from modules.Audio.separation import separate_vocal_from_audio
    stems = separate_vocal_from_audio(str(out), audio, True, False, device, force_cpu=device == "cpu")
    return str(Path(stems) / "vocals.wav")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("chart")
    p.add_argument("vocals")
    p.add_argument("out")
    p.add_argument("--language", required=True, choices=("ar", "fa", "he"))
    p.add_argument("--reference", help="a romanized chart of the same song, made by hand")
    p.add_argument("--from-romanized", action="store_true",
                   help="CHART is in Latin letters: take its vowels out, put the heard ones in, compare with it")
    p.add_argument("--separate", action="store_true", help="VOCALS is a full mix: separate its vocals first")
    p.add_argument("--device", default="cpu", choices=("cpu", "cuda"))
    args = p.parse_args(argv)
    import librosa

    out = _require_outside_repo(Path(args.out))
    out.mkdir(parents=True, exist_ok=True)
    lines, notes = chart_texts(args.chart)
    texts = [lines[i][start:].rstrip("\r") for i, start in notes]
    parsed = parse_ultrastar(args.chart).notes
    if len(parsed) != len(notes):
        raise SystemExit(f"{len(notes)} note lines but {len(parsed)} notes read: the chart cannot be matched")
    spans = [(n.start_ms / 1000, n.end_ms / 1000) for n in parsed]
    voice = espeak_voice(args.language)
    if voice is None:
        raise SystemExit(f"eSpeak NG has no voice for {args.language}")
    vocals = separate(args.vocals, out, args.device) if args.separate else args.vocals
    samples, _ = librosa.load(vocals, sr=SAMPLE_RATE, mono=True)
    aligner = PhonemeAligner(voice, args.device)
    heard = heard_by_note(spans, sounds_of(aligner, samples, spans))
    if args.from_romanized:
        if any(_is_other_letter(c) for text in texts for c in text):
            raise SystemExit("--from-romanized: the chart has letters of another script")
        romanized = [without_vowels(t) for t in texts]
        vowels = vowels_back(texts, heard)
    else:
        romanized = romanize_notes(texts, args.language)
        vowels = vowel_texts(texts, romanized, heard)
    name = os.path.splitext(os.path.basename(args.chart))[0]
    write_chart(out / f"{name} [romanized].txt", lines, notes, romanized)
    write_chart(out / f"{name} [vowels].txt", lines, notes, vowels)
    changed = sum(a != b for a, b in zip(romanized, vowels))
    print(f"vowels put into {changed} of {len(notes)} notes")
    reference = texts if args.from_romanized else None
    if args.reference:
        ref_lines, ref_notes = chart_texts(args.reference)
        reference = [ref_lines[i][start:].rstrip("\r") for i, start in ref_notes]
    if reference is not None:
        print(f"letters wrong against the reference: {reference_distance(romanized, reference):.1f}% "
              f"consonants only, {reference_distance(vowels, reference):.1f}% with vowels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
