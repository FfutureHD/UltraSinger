"""Lyrics in Latin letters, as a second chart next to the first.

UltraStar Deluxe shows one text per note, has no tag for a second line, and
its bundled fonts cover few scripts. A chart whose lyrics are Cyrillic, Greek,
Chinese or Korean gets a twin, "<name> [romanized].txt": the same notes and
timing, the lyrics in Latin letters (what the charters of such songs write by
hand). Text in the Latin script stays as it is.

The spelling is the English-looking one the community charts of Russian songs
use (zh, kh, ch, sh, sch, ts, yu, ya, ye; ' for the soft sign; "iy", "yy" for
the endings -ий, -ый). The letters are changed in the order of the song, a
letter after its neighbours, so a "е" after a vowel is "ye" even when a note
ends between the two.

Chinese is pinyin with tone marks (``pypinyin``, which reads a character by the
word it is in), Korean the Revised Romanization (``korean-romanizer``). A
character is one syllable; a note of several characters has them apart by a
space. Han characters of a song in Japanese or Korean are left alone.
"""

from __future__ import annotations

import os
import re
import unicodedata

import langcodes
from korean_romanizer.romanizer import Romanizer
from pypinyin import Style, pinyin

from modules.console_colors import ULTRASINGER_HEAD, blue_highlighted, gold_highlighted
from modules.Ultrastar.ultrastar_txt import FILE_ENCODING

ROMANIZED_SUFFIX = " [romanized]"
NOTE_TYPES = (":", "*", "F", "R", "G")

# Cyrillic small letters (Russian, Ukrainian, Belarusian, Bulgarian, Serbian,
# Macedonian); the capitals are made of these
_CYRILLIC = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "'", "э": "e", "ю": "yu",
    "я": "ya",
    "і": "i", "ї": "yi", "є": "ye", "ґ": "g", "ў": "u",
    "ђ": "dj", "ј": "j", "љ": "lj", "њ": "nj", "ћ": "c", "џ": "dzh", "ѓ": "gj", "ќ": "kj",
    "ѕ": "dz",
}
# The letters after which "е" is "ye": the vowels, and the signs "ь" and "ъ"
_CYRILLIC_VOWELS = set("аеёиоуыэюяіїє") | {"ь", "ъ"}
# Letters that differ by language: (language, letter) -> Latin letters
_CYRILLIC_BY_LANGUAGE = {
    ("uk", "г"): "h", ("uk", "и"): "y", ("be", "г"): "h",
    ("bg", "ъ"): "a",
}

_GREEK = {
    "α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th",
    "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p",
    "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y", "φ": "f", "χ": "ch", "ψ": "ps",
    "ω": "o",
}
# Pairs of Greek letters read as one sound: first letter + second -> Latin
_GREEK_PAIRS = {
    "αι": "e", "ει": "i", "οι": "i", "υι": "i", "ου": "ou",
    "γγ": "ng", "γκ": "g", "γξ": "nx", "γχ": "nch",
}
_GREEK_VOICED_AFTER_U = set("αβγδεζηιλμνορυω")  # "αυ", "ευ" are "av", "ev" before these, else "af", "ef"
_GREEK_VOICELESS_SOUND = {"αυ": "af", "ευ": "ef", "ηυ": "if"}
_GREEK_VOICED_SOUND = {"αυ": "av", "ευ": "ev", "ηυ": "iv"}


def _script(letter: str) -> str | None:
    """"cyrillic", "greek", "han" or "hangul" for a letter of these scripts, else None."""
    if not letter.isalpha():
        return None
    name = unicodedata.name(letter, "")
    if name.startswith("CYRILLIC"):
        return "cyrillic"
    if name.startswith("GREEK"):
        return "greek"
    if name.startswith("CJK UNIFIED IDEOGRAPH") or name.startswith("CJK COMPATIBILITY IDEOGRAPH"):
        return "han"
    if name.startswith("HANGUL SYLLABLE"):
        return "hangul"
    return None


def _strip_marks(text: str) -> str:
    """The text without accents (Greek tonos and dialytika): "ά" is "α"."""
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def _case(source: str, out: str, before: str, after: str) -> str:
    """``out`` in the case of the ``source`` letter, between the characters ``before``
    and ``after``: all capitals inside a word of capitals ("ЖУЖ" is "ZHUZH"), else only
    the first Latin letter is one ("Ж" in "Жизнь" is "Zh")."""
    if not source.isupper() or not out:
        return out
    if after.isalpha():
        shout = after.isupper()
    else:
        shout = before.isalpha() and before.isupper()
    return out.upper() if shout else out[0].upper() + out[1:]


# A letter of these scripts and the accents after it, to be made one character
_ACCENTED = re.compile("[\u0370-\u03ff\u0400-\u04ff\u1f00-\u1fff][\u0300-\u036f]+")


_KANA = re.compile("[\u3040-\u30ff]")


def _runs(flat: str, script: str) -> list[list[int]]:
    """The positions of ``flat`` in runs of letters of one script, a run ending at any other character."""
    runs: list[list[int]] = []
    for i, ch in enumerate(flat):
        if _script(ch) != script:
            continue
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    return runs


def _romanized_hangul(text: str) -> str:
    """The Revised Romanization of Hangul syllables. The library fails on a few
    sequences no word has ("않라": KeyError); the syllables are then romanized one by one,
    and one it fails on stays as it is."""
    try:
        return Romanizer(text).romanize()
    except KeyError:
        if len(text) == 1:
            return text
        return "".join(_romanized_hangul(syllable) for syllable in text)


def _hangul_pieces(run: str) -> list[str]:
    """The Revised Romanization of a run of Hangul syllables, one piece for each syllable.

    The words are romanized as a whole, so the end of a syllable follows the
    next one ("각" is "gak" alone); a syllable's piece is what the word's
    romanization grows by. Where the next syllable rewrites the end of the
    earlier ones ("있어" is "isseo", not "it" and "seo"), it takes that end back
    from them, so the pieces always make up the whole word.
    """
    pieces: list[str] = []
    done = ""
    for k in range(len(run)):
        word = _romanized_hangul(run[:k + 1])
        shared = len(os.path.commonprefix([done, word]))
        cut = len(done) - shared  # what this syllable takes back of the earlier pieces
        for n in range(len(pieces) - 1, -1, -1):
            if cut <= 0:
                break
            drop = min(cut, len(pieces[n]))
            pieces[n] = pieces[n][:len(pieces[n]) - drop]
            cut -= drop
        pieces.append(word[shared:])
        done = word
    return pieces


def _han_and_hangul(flat: str, note_of: list[int], language: str) -> dict[int, str]:
    """The Latin letters of the Chinese and Korean characters of ``flat``, by position."""
    out: dict[int, str] = {}
    # the Han characters of a song in Japanese (named, or with kana) or Korean are not Chinese
    if language not in ("ja", "ko") and not _KANA.search(flat):
        for run in _runs(flat, "han"):
            readings = pinyin("".join(flat[i] for i in run), style=Style.TONE)
            for i, syllables in zip(run, readings):
                if i - 1 in out and note_of[i - 1] == note_of[i]:
                    out[i - 1] += " "
                out[i] = syllables[0]
    for run in _runs(flat, "hangul"):
        for i, piece in zip(run, _hangul_pieces("".join(flat[i] for i in run))):
            out[i] = piece
    return out


def _language_code(language: str | None) -> str:
    """The two or three letters of a language: "ru", "uk" from "uk-UA" or "Ukrainian"."""
    language = (language or "").strip().lower()
    code = re.split(r"[-_]", language)[0]
    if len(code) > 3:
        try:
            code = langcodes.find(language).language
        except LookupError:
            pass
    return code


def romanize_notes(texts: list[str], language: str | None = None) -> list[str]:
    """The texts of the notes of a chart in Latin letters, one for each note.

    Letters are changed in the order of the song; the letters before and after
    a letter decide how it is written, also across a note's end, but two
    letters read as one sound (Greek "αι", "ου") are two notes' syllables when
    a note ends between them. A Chinese character is read by its word, a
    Korean word is romanized as a whole, also across a note's end. A letter of
    no script that is changed (Latin, digits, "~", punctuation) stays.
    """
    language = _language_code(language)
    texts = [_ACCENTED.sub(lambda m: unicodedata.normalize("NFC", m.group()), text) for text in texts]
    flat = "".join(texts)
    note_of = [n for n, text in enumerate(texts) for _ in text]  # the note of each character
    out = [""] * len(flat)  # the Latin letters of each character of ``flat``
    low = "".join(c.lower() if len(c.lower()) == 1 else c for c in flat)  # as long as ``flat``
    skip = set()
    east_asian = _han_and_hangul(flat, note_of, language)
    for i, ch in enumerate(flat):
        if i in skip:
            continue
        if i in east_asian:
            out[i] = east_asian[i]
            continue
        script = _script(ch)
        prev = low[i - 1] if i and flat[i - 1].isalpha() else ""
        following = flat[i + 1] if i + 1 < len(flat) else ""
        before = flat[i - 1] if i else ""
        if script == "cyrillic":
            small = low[i]
            latin = _CYRILLIC_BY_LANGUAGE.get((language, small), _CYRILLIC.get(small))
            if latin is None:
                out[i] = ch
                continue
            if small == "е" and (not prev or prev in _CYRILLIC_VOWELS):
                latin = "ye"
            out[i] = _case(ch, latin, before, following)
        elif script == "greek":
            plain = _strip_marks(low[i])
            if not plain:
                out[i] = ""
                continue
            same_note = i + 1 < len(flat) and note_of[i + 1] == note_of[i]
            # a mark on the first letter or a dialytika on the second makes two sounds ("τσάι")
            apart = unicodedata.normalize("NFD", low[i]) != plain or (
                same_note and "\u0308" in unicodedata.normalize("NFD", low[i + 1]))
            pair_text = plain + (_strip_marks(low[i + 1]) if same_note and not apart else "")
            latin = None
            if pair_text in _GREEK_PAIRS:
                latin = _GREEK_PAIRS[pair_text]
                skip.add(i + 1)
            elif pair_text in _GREEK_VOICELESS_SOUND:
                after = _strip_marks(low[i + 2]) if i + 2 < len(flat) else ""
                voiced = after in _GREEK_VOICED_AFTER_U
                latin = (_GREEK_VOICED_SOUND if voiced else _GREEK_VOICELESS_SOUND)[pair_text]
                skip.add(i + 1)
            elif pair_text in ("μπ", "ντ"):
                # "b" and "d" at the start of a word, "mb" and "nd" inside
                start = not prev
                latin = ("b" if start else "mb") if pair_text == "μπ" else ("d" if start else "nd")
                skip.add(i + 1)
            else:
                latin = _GREEK.get(plain, ch)
            out[i] = _case(ch, latin, before, following)
        elif unicodedata.combining(ch) and i and _script(flat[i - 1]):
            out[i] = ""  # an accent of a letter that is changed
        else:
            out[i] = ch
    result, position = [], 0
    for text in texts:
        romanized = "".join(out[position:position + len(text)])
        # a letter that is no sound ("ъ") is a note of its own: a note keeps a text
        result.append(romanized if romanized or not text else "~")
        position += len(text)
    return result


def _note_text_start(line: str) -> int | None:
    """Where the text of a note line starts ("<type> <start> <length> <pitch> <text>"),
    None for any other line."""
    parts = line.split(" ", 4)
    if len(parts) < 5 or parts[0] not in NOTE_TYPES:
        return None
    return len(line) - len(parts[4])


def romanized_chart(chart_path: str, language: str | None = None) -> str | None:
    """Writes the romanized twin of a chart and returns its path.

    Returns None, writing nothing, when no letter of the lyrics is changed
    (the chart is in Latin letters already). The twin is in the folder of the
    chart, "<name> [romanized].txt"; its #TITLE ends with the same mark, so
    both are told apart in the song list of the game.
    """
    with open(chart_path, "r", encoding=FILE_ENCODING, newline="") as file:
        lines = file.read().split("\n")
    note_lines = [(i, _note_text_start(line)) for i, line in enumerate(lines)]
    note_lines = [(i, start) for i, start in note_lines if start is not None]
    texts = [lines[i][start:].rstrip("\r") for i, start in note_lines]
    romanized = romanize_notes(texts, language)
    if romanized == texts:
        return None
    for (i, start), text in zip(note_lines, romanized):
        lines[i] = lines[i][:start] + text + ("\r" if lines[i].endswith("\r") else "")
    for i, line in enumerate(lines):
        if line.startswith("#TITLE:"):
            cr = "\r" if line.endswith("\r") else ""
            lines[i] = line.rstrip("\r") + ROMANIZED_SUFFIX + cr
    folder, name = os.path.split(chart_path)
    base, extension = os.path.splitext(name)
    output = os.path.join(folder, base + ROMANIZED_SUFFIX + extension)
    with open(output, "w", encoding=FILE_ENCODING, newline="") as file:
        file.write("\n".join(lines))
    return output


def write_romanized_chart(chart_path: str, language: str | None = None) -> str | None:
    """``romanized_chart`` with a line for the console; None when nothing was written."""
    output = romanized_chart(chart_path, language)
    if output:
        print(f"{ULTRASINGER_HEAD} Romanized chart: {blue_highlighted(output)}")
    else:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} --romanize: the lyrics have no letters "
              "to romanize (only Cyrillic, Greek, Chinese and Korean so far), no second chart")
    return output
