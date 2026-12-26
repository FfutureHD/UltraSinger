"""Put the vowels heard in the audio into romanized Arabic and Hebrew, to compare.

The measure behind ``--romanize_vowels`` (modules/romanization_vowels.py).
``--romanize`` writes these scripts with their consonants only, as they are
written. This tool writes a chart both ways, "<name> [romanized].txt" (what
``--romanize`` writes) and "<name> [vowels].txt" (with the heard vowels), so
they can be read side by side. With ``--reference``, a romanized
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
from compare_ultrastar import absolute_chart_text, read_chart_text  # noqa: E402
from modules.romanization import _note_text_start, romanize_notes  # noqa: E402
from modules.romanization_vowels import (  # noqa: E402
    PhonemeAligner, espeak_voice, has_these_letters, heard_in_notes, note_times, pooled_sounds,
    vowel_texts, with_vowels)
from modules.Speech_Recognition.phoneme_word_starts import SAMPLE_RATE  # noqa: E402
from modules.Ultrastar.ultrastar_txt import FILE_ENCODING  # noqa: E402

_LATIN_VOWELS = set("aeiou")


def without_vowels(text: str) -> str:
    """A romanized text as the scripts write it: without its vowels (accented ones too)."""
    return "".join(c for c in text if unicodedata.normalize("NFD", c)[0].lower() not in _LATIN_VOWELS)


def vowels_back(texts: list[str], heard: list[list[str]]) -> list[str]:
    """Each romanized note of ``texts`` stripped of its vowels and given the heard ones.
    A note that was a vowel alone gets the first it is heard to have."""
    def lettered(text: str) -> bool:
        return any(c.isalpha() for c in text)

    heard = pooled_sounds(texts, heard, lettered)
    return [with_vowels(without_vowels(t), heard[i]) if lettered(t) else t
            for i, t in enumerate(texts)]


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
    """The lines of the chart (absolute beats), and (line, start of the text) of each of its note lines."""
    lines = absolute_chart_text(read_chart_text(path)).split("\n")  # community charts are often not UTF-8
    notes = [(i, _note_text_start(line)) for i, line in enumerate(lines)]
    return lines, [(i, start) for i, start in notes if start is not None]


def write_chart(path: Path, lines: list[str], notes: list[tuple[int, int]], texts: list[str]) -> None:
    # written as UTF-8, whatever codepage the source named
    lines = list(lines)
    for (i, start), text in zip(notes, texts):
        lines[i] = lines[i][:start] + text + ("\r" if lines[i].endswith("\r") else "")
    lines = [line for line in lines if not line.upper().startswith("#ENCODING:")]
    with open(path, "w", encoding=FILE_ENCODING, newline="") as file:
        file.write("\n".join(lines))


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
    times = note_times(lines)
    if args.from_romanized and any(has_these_letters(text) for text in texts):
        raise SystemExit("--from-romanized: the chart has Arabic or Hebrew letters")
    voice = espeak_voice(args.language)
    if voice is None:
        raise SystemExit(f"eSpeak NG has no voice for {args.language}")
    vocals = separate(args.vocals, out, args.device) if args.separate else args.vocals
    samples, _ = librosa.load(vocals, sr=SAMPLE_RATE, mono=True)
    aligner = PhonemeAligner(voice, args.device)
    wanted = {t[2] for t, text in zip(times, texts) if args.from_romanized or has_these_letters(text)}
    heard = heard_in_notes(aligner, samples, times, wanted)
    if args.from_romanized:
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
