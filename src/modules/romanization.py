"""Lyrics in Latin letters, as a second chart next to the first.

UltraStar Deluxe shows one text per note, has no tag for a second line, and
its bundled fonts cover few scripts. A chart whose lyrics are Cyrillic, Greek,
Chinese, Japanese or Korean gets a twin, "<name> [romanized].txt": the same notes and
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
space. Han characters of a song in Korean are left alone.

Every other script (Thai, Arabic, Hebrew, the Indic scripts, Armenian,
Georgian, Ethiopic ...) is romanized by ``uroman``, a note at a time: the
spelling is a generic one, not the charters', and Arabic and Hebrew come
without their vowels, which the writing leaves out, unless they are taken from
the audio (romanization_vowels, ``--romanize_vowels``).

Japanese is Hepburn without macrons ("ou", "aa": how the charters write it).
Kana read as they are; ``pykakasi`` gives the reading of the kanji (of a word,
not of each character), which is shared out over the characters, and the
particles "は" and "へ" are read "wa" and "e" ("を" stays "wo", as the charters write it).
"""

from __future__ import annotations

import functools
import os
import re
import unicodedata
from collections.abc import Callable

import langcodes
import pykakasi
import uroman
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

_SMALL_KANA = "ゃゅょぁぃぅぇぉゎ"
# Sounds of loan words that pykakasi writes by the letters ("ティ" is "tei")
_LOAN_MORAE = {
    "てぃ": "ti", "でぃ": "di", "とぅ": "tu", "どぅ": "du", "うぃ": "wi", "うぇ": "we",
    "うぉ": "wo", "しぇ": "she", "じぇ": "je", "ゔぁ": "va", "ゔぃ": "vi", "ゔぇ": "ve", "ゔぉ": "vo", "ゔ": "vu",
}
_PARTICLE_SOUND = {"は": "わ", "へ": "え"}
# Words that pykakasi reads as prose and songs sing otherwise, by the word as pykakasi gives it
# (a lone ``日`` is ``hi`` in ``夏の日``, not ``nichi``)
_LYRIC_READINGS = {
    "明日": "あした", "私": "わたし", "君": "きみ", "貴方": "あなた", "故郷": "ふるさと", "愛し": "あいし",
    "今日は": "きょうは", "日": "ひ", "人": "ひと",
}


def _runs(flat: str, script: str) -> list[list[int]]:
    """The positions of ``flat`` in runs of letters of one script, a run ending at any other character."""
    return _runs_where(flat, lambda ch: _script(ch) == script)


def _runs_where(flat: str, belongs: Callable[[str], bool]) -> list[list[int]]:
    """The positions of ``flat`` in runs of characters that ``belongs``, a run ending at any other character."""
    runs: list[list[int]] = []
    for i, ch in enumerate(flat):
        if not belongs(ch):
            continue
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    return runs


@functools.lru_cache(maxsize=1)
def _kakasi() -> pykakasi.kakasi:
    return pykakasi.kakasi()


def _is_kana(ch: str) -> bool:
    """A hiragana or katakana letter or the long-vowel mark ("・" and the like are no letters)."""
    return "\u3041" <= ch <= "\u3096" or "\u30a1" <= ch <= "\u30fa" or ch == "\u30fc"


def _is_japanese(ch: str) -> bool:
    return _is_kana(ch) or ch == "々" or _script(ch) == "han"


def _hiragana(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "\u30a1" <= c <= "\u30f6" else c for c in text)


def _morae(text: str, positions: list[int]) -> list[tuple[list[int], str]]:
    """The morae of hiragana ``text`` (whose characters are at ``positions``), each with the
    positions of its characters: a small kana belongs to the one before it."""
    morae: list[tuple[list[int], str]] = []
    for ch, position in zip(text, positions):
        if ch in _SMALL_KANA and morae and morae[-1][1][-1] not in "っー":
            morae[-1][0].append(position)
            morae[-1] = (morae[-1][0], morae[-1][1] + ch)
        else:
            morae.append(([position], ch))
    return morae


def _kanji_shares(reading: list[str], chars: list[str], same_note: bool) -> list[int]:
    """How many of the morae of a kanji word's ``reading`` go to each of its characters:
    all to the first when they share a note, else by the length of each one's own reading,
    one at least to each, and "ん" and "ー" with the mora before them."""
    count = len(reading)
    if same_note or len(chars) == 1:
        return [count] + [0] * (len(chars) - 1)
    own: list[int] = []
    for c in chars:  # "々" repeats the character before it
        own.append(own[-1] if c == "々" and own else max(1, len(_kakasi().convert(c)[0]["hira"])))
    wanted = [size * count / sum(own) for size in own]
    shares = [max(1, int(w)) if count >= len(chars) else int(w) for w in wanted]
    order = sorted(range(len(chars)), key=lambda n: wanted[n] - int(wanted[n]), reverse=True)
    while sum(shares) < count:  # the rest goes where the share was cut most
        shares[order[(count - sum(shares) - 1) % len(order)]] += 1
    while sum(shares) > count:
        shares[max(range(len(shares)), key=lambda n: shares[n])] -= 1
    for n in range(1, len(shares)):
        start = sum(shares[:n])
        if shares[n] > 1 and reading[start] in ("ん", "ー"):
            shares[n] -= 1
            shares[n - 1] += 1
    return shares


def _segment_morae(orig: str, hira: str, positions: list[int], note_of: list[int],
                   particle: bool) -> list[tuple[list[int], str]]:
    """The morae of one word of the text, ``orig`` read as ``hira`` by pykakasi."""
    morae = _word_morae(orig, hira, positions, note_of)
    if particle and morae and orig[-1] in _PARTICLE_SOUND and morae[-1][1] == orig[-1]:
        morae[-1] = (morae[-1][0], _PARTICLE_SOUND[orig[-1]])
    return morae


def _word_morae(orig: str, hira: str, positions: list[int],
                note_of: list[int]) -> list[tuple[list[int], str]]:
    """The morae of a word before the particle sounds: kana as they are, the reading of the
    kanji between its kana, or all of the reading on the first character when it does not fit."""
    if all(_is_kana(c) for c in orig):
        return _morae(_hiragana(orig), positions)
    # the kana of the word stand as they are, the kanji between them take the rest of the reading
    blocks: list[tuple[bool, list[int]]] = []
    for n, c in enumerate(orig):
        if blocks and blocks[-1][0] == _is_kana(c):
            blocks[-1][1].append(n)
        else:
            blocks.append((_is_kana(c), [n]))
    morae: list[tuple[list[int], str]] = []
    at = 0
    for b, (kana, indexes) in enumerate(blocks):
        if kana:
            text = _hiragana("".join(orig[n] for n in indexes))
            if not hira.startswith(text, at):
                break
            at += len(text)
            morae += _morae(text, [positions[n] for n in indexes])
            continue
        nxt = blocks[b + 1] if b + 1 < len(blocks) else None
        # the kanji end where the kana after them start in the reading (the last kana of the
        # word at its end, an inner one at its first match), taking at least one mora
        if nxt:
            text = _hiragana("".join(orig[n] for n in nxt[1]))
            end = hira.find(text, at + 1) if b + 2 < len(blocks) else (
                len(hira) - len(text) if hira.endswith(text) and len(hira) - len(text) > at else -1)
        else:
            end = len(hira)
        if end <= at:
            break
        reading = _morae(hira[at:end], [0] * (end - at))
        chars = [orig[n] for n in indexes]
        same_note = len({note_of[positions[n]] for n in indexes}) == 1
        left = 0
        for n, share in zip(indexes, _kanji_shares([m[1] for m in reading], chars, same_note)):
            morae += [([positions[n]], m[1]) for m in reading[left:left + share]]
            if not share:
                morae.append(([positions[n]], ""))
            left += share
        at = end
    else:
        return morae
    # the reading does not fit the word: all of it to the first character, the kana as they are
    return [([positions[0]], m[1]) for m in _morae(hira, [0] * len(hira))] + [([p], "") for p in positions[1:]]


def _romaji(morae: list[tuple[list[int], str]]) -> dict[int, str]:
    """Hepburn letters of the morae of a run of Japanese, by position."""
    out: dict[int, str] = {position: "" for positions, _ in morae for position in positions}
    sounds: list[str] = []
    for _, kana in morae:
        if kana in ("", "っ", "ー", "ん"):
            sounds.append("")
        elif kana in _LOAN_MORAE:
            sounds.append(_LOAN_MORAE[kana])
        else:
            hepburn = _kakasi().convert(kana)[0]["hepburn"]
            sounds.append(hepburn if hepburn.isascii() and hepburn.isalpha() else kana)
    previous = ""
    for j, ((positions, kana), sound) in enumerate(zip(morae, sounds)):
        if kana == "ん":
            sound = "n"
        elif kana == "ー":
            sound = previous[-1] if previous and previous[-1] in "aiueo" else ""
        elif kana == "っ":
            following = next((s for s in sounds[j + 1:j + 2] if s), "")
            sound = "t" if not following or following[0] in "aiueo" else following[0]
            if following.startswith("ch"):
                sound = "c"  # "cchi", as the charters write it
        if len(set(positions)) == 1 or len(sound) < 2:
            out[positions[0]] += sound
        else:  # a kana and its small one in two notes
            out[positions[0]] += sound[:-1]
            out[positions[1]] += sound[-1]
        previous = sound or previous
    return out


def _particles_apart(words: list[dict]) -> list[dict]:
    """The words of pykakasi, with a ``は`` or ``へ`` that it joined to the kana after it
    (``明日は|きっと`` comes as ``明日`` ``はきっと``) set apart as a word of its own after a kanji word.
    A word that really starts with ``は`` after a kanji (``夜はなれて``) is split too: the particle is the common case."""
    out: list[dict] = []
    for word in words:
        orig, hira = word["orig"], word["hira"]
        if (out and len(orig) > 1 and orig[0] in _PARTICLE_SOUND and all(_is_kana(c) for c in orig)
                and hira.startswith(orig[0]) and not _is_kana(out[-1]["orig"][-1])):
            out += [{**word, "orig": orig[0], "hira": hira[0]}, {**word, "orig": orig[1:], "hira": hira[1:]}]
        else:
            out.append(word)
    return out


def _lyric_readings(words: list[dict]) -> list[dict]:
    """The words of pykakasi, with the reading of a song for those in ``_LYRIC_READINGS``."""
    return [{**word, "hira": _LYRIC_READINGS[word["orig"]]} if word["orig"] in _LYRIC_READINGS else word
            for word in words]


def _japanese(flat: str, note_of: list[int]) -> dict[int, str]:
    """The Latin letters of the kana and kanji of ``flat``, by position."""
    out: dict[int, str] = {}
    for run in _runs_where(flat, _is_japanese):
        text = "".join(flat[i] for i in run)
        words = _kakasi().convert(text)
        if sum(len(word["orig"]) for word in words) != len(text):
            continue  # a character pykakasi counts otherwise (outside the BMP): the run stays as it is
        words = _particles_apart(_lyric_readings(words))
        morae: list[tuple[list[int], str]] = []
        at = 0
        for word in words:
            orig = word["orig"]
            positions = run[at:at + len(orig)]
            particle = at > 0 or len(orig) > 1
            morae += _segment_morae(orig, word["hira"], positions, note_of, particle)
            at += len(orig)
        out.update(_romaji(morae))
    return out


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
    """The Latin letters of the Chinese, Japanese and Korean characters of ``flat``, by position."""
    out: dict[int, str] = {}
    # the Han characters of a song in Japanese (named, or with kana) or Korean are not Chinese
    if language == "ja" or (language != "ko" and _KANA.search(flat)):
        out.update(_japanese(flat, note_of))
    elif language != "ko":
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


# First words of the Unicode names of the letters that have a romanization of their own above
_OWN_SCRIPTS = {"LATIN", "CYRILLIC", "GREEK", "CJK", "IDEOGRAPHIC", "HANGUL", "HIRAGANA", "KATAKANA"}


@functools.lru_cache(maxsize=1)
def _uroman() -> uroman.Uroman:
    """The romanizer of ``uroman``, loaded once (it reads its tables at the start)."""
    return uroman.Uroman()


def _is_other_letter(ch: str) -> bool:
    """A letter of a script none of the romanizations above reads (Thai, Arabic, Hebrew, Indic ...)."""
    if not ch.isalpha():
        return False
    return re.split(r"[ -]", unicodedata.name(ch, ""))[0] not in _OWN_SCRIPTS


def _other_scripts(flat: str, note_of: list[int], language: str) -> dict[int, str]:
    """The Latin letters of the letters of other scripts of ``flat`` (with the marks after
    them), by position: a run inside one note is romanized as a whole and stands at its first
    character."""
    try:
        lcode = langcodes.Language.get(language).to_alpha3() if language else None
    except (LookupError, ValueError):
        lcode = None
    out: dict[int, str] = {}
    run: list[int] = []

    def flush() -> None:
        if run:
            letters = _uroman().romanize_string("".join(flat[i] for i in run), lcode=lcode)
            out[run[0]] = letters.replace("\u200c", "").replace("\u200d", "")
            out.update({i: "" for i in run[1:]})
            run.clear()

    for i, ch in enumerate(flat):
        letter = _is_other_letter(ch)
        # a mark, or a joiner (Persian, Indic), after a letter of the run
        mark = bool(run) and (unicodedata.category(ch).startswith("M") or ch in "\u200c\u200d")
        if (letter or mark) and run and note_of[run[-1]] != note_of[i]:
            flush()
        if letter or mark:
            run.append(i)
        else:
            flush()
    flush()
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
    Korean word is romanized as a whole, also across a note's end. A letter of any other
    script is romanized by ``uroman``, a note at a time. A letter of
    no script that is changed (Latin, digits, "~", punctuation) stays.
    """
    language = _language_code(language)
    texts = [_ACCENTED.sub(lambda m: unicodedata.normalize("NFC", m.group()), text) for text in texts]
    flat = "".join(texts)
    note_of = [n for n, text in enumerate(texts) for _ in text]  # the note of each character
    out = [""] * len(flat)  # the Latin letters of each character of ``flat``
    low = "".join(c.lower() if len(c.lower()) == 1 else c for c in flat)  # as long as ``flat``
    skip = set()
    by_script = _han_and_hangul(flat, note_of, language)
    by_script.update(_other_scripts(flat, note_of, language))
    for i, ch in enumerate(flat):
        if i in skip:
            continue
        if i in by_script:
            out[i] = by_script[i]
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


def romanized_chart(chart_path: str, language: str | None = None,
                    vowels: Callable[[list[str], list[str], list[str]], list[str]] | None = None) -> str | None:
    """Writes the romanized twin of a chart and returns its path.

    Returns None, writing nothing, when no letter of the lyrics is changed
    (the chart is in Latin letters already). The twin is in the folder of the
    chart, "<name> [romanized].txt"; its #TITLE ends with the same mark, so
    both are told apart in the song list of the game. ``vowels`` (the lines of
    the chart, its note texts, the romanized ones) may change the romanized
    texts, see romanization_vowels.
    """
    with open(chart_path, "r", encoding=FILE_ENCODING, newline="") as file:
        lines = file.read().split("\n")
    note_lines = [(i, _note_text_start(line)) for i, line in enumerate(lines)]
    note_lines = [(i, start) for i, start in note_lines if start is not None]
    texts = [lines[i][start:].rstrip("\r") for i, start in note_lines]
    romanized = romanize_notes(texts, language)
    if romanized == texts:
        return None
    if vowels:
        romanized = vowels(lines, texts, romanized)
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


def write_romanized_chart(chart_path: str, language: str | None = None,
                          vowels: Callable[[list[str], list[str], list[str]], list[str]] | None = None) -> str | None:
    """``romanized_chart`` with a line for the console; None when nothing was written."""
    output = romanized_chart(chart_path, language, vowels)
    if output:
        print(f"{ULTRASINGER_HEAD} Romanized chart: {blue_highlighted(output)}")
    else:
        print(f"{ULTRASINGER_HEAD} {gold_highlighted('Note:')} --romanize: the lyrics have no letters "
              "to romanize (they are in Latin letters already), no second chart")
    return output
