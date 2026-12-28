"""Lightweight language identification for lyrics text.

Used to reject lyrics that are clearly in another language than the one
being sung (e.g. a lyrics service returning the English version of a song
that is sung in German). Song lyrics are full of function words, so counting
them is reliable enough for this purpose and needs no extra dependency.
Non-Latin scripts are recognised by their characters.

Also the languages of the single lines of a song in more than one language
(``language_shares``), and what follows from them.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from typing import NamedTuple

import langcodes

# Frequent function words; words shared by several languages are fine, the
# decision needs a clear margin between the best and the second language.
_FUNCTION_WORDS: dict[str, frozenset[str]] = {
    "en": frozenset("the and you i to a it me my of in is that on your we be for this all love don't i'm what so "
                    "with but can no just like when oh know it's are not will now they got never".split()),
    "de": frozenset("der die das und ich du nicht ist ein eine mit mich dich mir dir sie wir es zu auf in den "
                    "dem im noch nur so wie was mein dein auch kein keine wenn doch ja nein bin bist hab "
                    "habe sein immer alles uns".split()),
    "fr": frozenset("le la les et je tu il elle de des un une est pas que qui dans pour sur mon ma mes ton ta "
                    "tes ce cette avec moi toi nous vous on plus mais oui non c'est j'ai".split()),
    "es": frozenset("el la los las y que de en un una no es por con para mi tu te me se lo como pero yo más "
                    "mas si ya muy porque cuando todo esta este eres soy".split()),
    "pt": frozenset("o os as e que de do da em um uma não nao é eu você voce meu minha com para se mas por "
                    "seu sua nos isso muito quando tudo está sou".split()),
    "it": frozenset("il la le i e che di un una non è per con mi ti si lo gli del della sono come ma io tu "
                    "più piu anche ho hai questo quando tutto sei".split()),
    "nl": frozenset("de het een en ik je jij niet is van dat in op met mijn zijn wat maar voor ook als nog "
                    "wel ze we er dan naar geen".split()),
    "sv": frozenset("och jag du det att en ett är inte på för med mig dig som vi har till kan men så om nu "
                    "min din av vad".split()),
    "da": frozenset("og jeg du det at en et er ikke på for med mig dig som vi har til kan men så om nu min "
                    "din af hvad".split()),
    "no": frozenset("og jeg du det at en et er ikke på for med meg deg som vi har til kan men så om nå min "
                    "din av hva".split()),
    "pl": frozenset("i w nie na się to że z do jak ja ty mi mnie cię jest co ale tak po by za już moja "
                    "mój".split()),
    "tr": frozenset("ve bir bu ben sen ne de da mi için gibi çok var yok o beni seni ama daha her".split()),
}

# Languages that share too many function words to be told apart reliably;
# a mismatch between members of one group is never reported.
_GROUPS = [frozenset({"es", "pt"}), frozenset({"sv", "da", "no"}), frozenset({"zh", "yue"})]

# Languages we can judge: a function-word profile or a recognisable script.
_KNOWN_LANGUAGES = frozenset(_FUNCTION_WORDS) | {"ja", "zh", "ko", "ru", "uk", "bg", "sr", "be"}

_MIN_WORDS = 30
_MIN_SHARE = 0.15     # share of all words that are function words of the winner
_MIN_MARGIN = 2.0     # winner must have at least this many times the hits of the runner-up

_WORD_RE = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)
_LRC_TAG_RE = re.compile(r"\[[^\]]*\]")


def _script_language(text: str) -> str | None:
    """Language guess from the writing system for non-Latin scripts."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return None
    kana = sum(1 for ch in letters if "぀" <= ch <= "ヿ")
    han = sum(1 for ch in letters if "一" <= ch <= "鿿")
    cyr = sum(1 for ch in letters if "Ѐ" <= ch <= "ӿ")
    hangul = sum(1 for ch in letters if "가" <= ch <= "힯")
    n = len(letters)
    if (kana + han) / n > 0.5:
        return "ja" if kana / n > 0.05 else "zh"
    if hangul / n > 0.5:
        return "ko"
    if cyr / n > 0.5:
        return "ru"  # Cyrillic; see _same_language for uk/ru/bg
    return None


def detect_text_language(text: str) -> str | None:
    """Most likely language of ``text`` or ``None`` when it is not clear."""
    text = _LRC_TAG_RE.sub(" ", text or "")
    script = _script_language(text)
    if script:
        return script
    words = [w.lower() for w in _WORD_RE.findall(text)]
    if len(words) < _MIN_WORDS:
        return None
    hits = Counter()
    for lang, vocab in _FUNCTION_WORDS.items():
        hits[lang] = sum(1 for w in words if w in vocab)
    (best, best_hits), *rest = hits.most_common()
    second_hits = rest[0][1] if rest else 0
    if best_hits / len(words) < _MIN_SHARE:
        return None
    if second_hits and best_hits < _MIN_MARGIN * second_hits:
        # ambiguous - unless the runner-up is a sibling language of the winner
        runner_up = rest[0][0]
        if not _same_language(best, runner_up):
            return None
    return best


def words_override_tag(from_words: str | None, tag: str | None) -> bool:
    """Whether the language ``detect_text_language`` read from a text should
    replace ``tag``, the language a transcriber tagged it with.

    Not when the two are the same or too close to be told apart from their
    words (all Cyrillic ones, es/pt, sv/da/no, zh/yue): the tag is the finer
    guess. A script tells its language from any other, but function words
    only judge a tagged language that has a profile of its own: Vietnamese
    lyrics are full of "em", a Portuguese function word, and Japanese in
    Latin letters has "no" and "to".
    """
    if from_words is None:
        return False
    if tag is None:
        return True
    if _same_language(from_words, tag):
        return False
    if from_words == "zh" and tag == "ja":
        # Japanese written mostly in kanji reads as Chinese
        return False
    # A language known by its script (Japanese, Russian, ...) may be sung in Latin letters
    return from_words not in _FUNCTION_WORDS or tag in _FUNCTION_WORDS


def _same_language(a: str, b: str) -> bool:
    if a == b:
        return True
    cyrillic = {"ru", "uk", "bg", "sr", "be", "mk"}
    if a in cyrillic and b in cyrillic:
        return True
    return any(a in g and b in g for g in _GROUPS)


def lyrics_language_mismatch(lyrics: str, sung_language: str | None) -> str | None:
    """Language of ``lyrics`` if it is clearly NOT ``sung_language``, else ``None``.

    Only reports a mismatch when both languages are known and the lyrics
    language is unambiguous; anything uncertain is treated as matching.
    """
    if not sung_language:
        return None
    sung = sung_language.lower()[:2]
    if sung not in _KNOWN_LANGUAGES:
        return None  # no profile for the sung language: cannot judge
    detected = detect_text_language(lyrics)
    if detected is None or _same_language(detected, sung):
        return None
    return detected


# Whisper tiny language probability from which the sung language is trusted
# more than the language of found lyrics.
CONFIDENT_AUDIO_LANGUAGE = 0.8


def check_lyrics_language(lyrics: str, language: str | None,
                          language_is_confident: bool) -> tuple[bool, str | None]:
    """Decide whether found lyrics may be used for a song sung in ``language``.

    Returns ``(use_lyrics, other_language)``:

    * lyrics language unclear, or the same as ``language`` -> ``(True, None)``
    * it differs and ``language`` is trusted (set by the user, from a full
      transcription or a confident detection) -> ``(False, lyrics language)``:
      the lyrics belong to another language version of the song
    * the same, but at least ``SUNG_SHARE`` of their words are in lines of
      ``language`` -> ``(True, None)``: the song is in both languages
    * it differs but ``language`` is only a weak guess -> ``(True, lyrics
      language)``: either side may be wrong, so the lyrics are kept; the
      caller can point out the disagreement
    """
    detected = lyrics_language_mismatch(lyrics, language)
    if detected is None:
        return True, None
    if language_is_confident and language and _share_of(language, _lyric_lines(lyrics)) >= SUNG_SHARE:
        return True, None
    return (not language_is_confident), detected


# --- The languages of the lines of a song in more than one: of its found lyrics, and of its chart.
# (detect_text_language and what goes by it know fewer scripts, and stay so: they also judge
# transcriptions and lyrics in one language, whose charts must not change)

# Lyrics that seem to be in another language than the sung one stay when this share of their words is in lines
# of the sung one: the song is in both. With the charts of 56 converted songs, each taken for the lyrics of a song
# in another language, only the three that do have lines in a second one had any words in it (16 to 23 %).
SUNG_SHARE = 0.2
# A chart names the language that is not English from this share of its words on
NAMED_SHARE = 0.25

# The languages of each script (the first word of a letter's Unicode name)
SCRIPT_LANGUAGES = {
    "ARABIC": {"ar", "fa", "ur", "ckb", "ps", "sd", "ug"}, "HEBREW": {"he", "yi"}, "GREEK": {"el"}, "THAI": {"th"},
    "CYRILLIC": {"ru", "uk", "bg", "sr", "be", "mk", "kk", "ky", "mn", "tg", "tt", "ba"},
    "HANGUL": {"ko"}, "HIRAGANA": {"ja"}, "KATAKANA": {"ja"}, "CJK": {"ja", "zh", "yue"},
    "DEVANAGARI": {"hi", "mr", "ne", "sa"},
}
# The scripts written without spaces between the words
WITHOUT_SPACES = {"HIRAGANA", "KATAKANA", "CJK", "THAI"}
# What lines in a script are taken for in a song that is not written in it: the first language with a letter
# of its own in them, or the only one ("" stands in any line). Letters of several of the languages come late.
_TOLD_BY = {
    "HANGUL": (("ko", ""),), "GREEK": (("el", ""),), "THAI": (("th", ""),), "HEBREW": (("he", ""),),
    "CYRILLIC": (("be", "ў"), ("uk", "іїєґ"), ("mk", "ѓќѕ"), ("sr", "ђјљњћџ"), ("ru", "ыэё"), ("bg", "ъ")),
    "ARABIC": (("ur", "ٹڈڑںے"), ("fa", "پچژگ"), ("ar", "ةىإ")),
}
_UNSPACED_RE = re.compile(r"[\u0e00-\u0e7f\u3040-\u30ff\u4e00-\u9fff]")
# Lines are in a language only when they have this many different function words of it, of three letters or more,
# that no other language of the text has. Short ones are words of many languages ("me" and "on" are Finnish too,
# "ho" is Italian). Lines taken for a wrong language had fewer in 73 of 75 invented texts and in 54 charts made by
# hand, the second languages of ten mixed songs had this many and more.
_LONG_WORD = 3
_DIFFERENT_WORDS = 2
# Such function words of others that are ordinary words of a language too: "die" and "was" are in the German list
# only, but Dutch is full of them
_ALSO_WORDS = {language: frozenset(words.split()) for language, words in {
    "en": "die was den bin pour plus come per van met men till til dig din her ben ale",
    "de": "all will des plus ton sei per als van dat wat her",
    "fr": "nos ben",
    "es": "den das sur mes del dan van ama",
    "pt": "das mais sono come sei som ama",
    "it": "dir qui est sua ben ama",
    "nl": "die was wie den der alles noch doch immer les pas mes plus des per kan men min ben her",
    "sv": "den dem der all alles del per tak",
    "da": "den dem der mit alles del per tak her",
    "no": "den dem der ein all alles les del per tak her",
    "pl": "wie ich mit para nos sen plus pas ton",
    "tr": "der bin dem para kan din can",
}.items()}
# Sounds tell no language: a line of nothing else ("la la la"), and "oh" in any line
_SOUNDS = frozenset("oh ooh oooh uh uhh ah aah aha ha hey ey eh ay ayy yeah yea ya la na da doo du mm mmm hmm "
                    "woah whoa wow".split())


class _Line(NamedTuple):
    """A line of a song."""
    words: float             # how many words it counts for
    script: str | None       # "LATIN", "HANGUL", ...; "CJK" for Japanese too
    language: str | None     # None: unclear


def _scripts(text: str) -> Counter[str]:
    return Counter(unicodedata.name(ch, "?").split()[0] for ch in text if ch.isalpha())


def line_script(text: str) -> str | None:
    """The script most letters of ``text`` are in ("LATIN", "ARABIC", ...), None without letters."""
    scripts = _scripts(text)
    return scripts.most_common(1)[0][0] if scripts else None


def _script_of(line: str) -> str | None:
    """``line_script``, with the letters of Japanese as one script ("CJK")."""
    scripts: Counter[str] = Counter()
    for script, letters in _scripts(line).items():
        scripts["CJK" if script.startswith(("HIRAGANA", "KATAKANA")) else script] += letters
    return scripts.most_common(1)[0][0] if scripts else None


def _code(language: str) -> str:
    """The language without its region ("pt" of "pt-BR", as a video platform names it), by its newer code; both
    written forms of Norwegian are "no"."""
    code = re.split(r"[-_]", language.lower())[0]
    return {"iw": "he", "nb": "no", "nn": "no"}.get(code, code)


def _word_count(line: str) -> float:
    """The words of a line; two letters of a script without spaces count as one."""
    unspaced = sum(1 for ch in _UNSPACED_RE.findall(line) if ch.isalpha())
    return len(_WORD_RE.findall(_UNSPACED_RE.sub(" ", line))) + unspaced / 2


def _function_word_hits(line: str) -> dict[str, int]:
    """How many of the words of a line are function words of each language."""
    words = [w.lower() for w in _WORD_RE.findall(line)]
    if all(w in _SOUNDS for w in words):
        words = []
    return {language: sum(1 for w in words if w in vocab and w != "oh") for language, vocab in _FUNCTION_WORDS.items()}


def _drop_siblings(hits_of_lines: list[dict[str, int]], song: str | None) -> None:
    """Leave one language of those that share most of their function words (``_GROUPS``): ``song``, else the one
    with the most hits in all the lines. Danish lines would else have as many Norwegian ones, and be unclear."""
    for group in _GROUPS:
        siblings = sorted(group & _FUNCTION_WORDS.keys())
        if siblings:
            kept = song if song in siblings else max(siblings, key=lambda x: sum(hits[x] for hits in hits_of_lines))
            for hits in hits_of_lines:
                for language in siblings:
                    if language != kept:
                        del hits[language]


def _own_words(language: str, lines: Iterable[str], others: Iterable[str]) -> set[str]:
    """The different function words of ``language`` in ``lines``, of three letters or more, that are no words of
    the ``others``."""
    own = _FUNCTION_WORDS[language].difference(*(_FUNCTION_WORDS[x] | _ALSO_WORDS[x] for x in others))
    return {w for line in lines for w in map(str.lower, _WORD_RE.findall(line)) if len(w) >= _LONG_WORD and w in own}


def _most(hits: dict[str, int]) -> str | None:
    """The language with the most hits; None when there are none, or as many for another one."""
    most = max(hits.values(), default=0)
    best = [language for language, n in hits.items() if n == most]
    return best[0] if most and len(best) == 1 else None


def _of_script(script: str, lines: list[str], song: str | None) -> list[str | None]:
    """The languages of ``lines`` in one script that is not Latin: ``song`` when it is written in it, else the
    one its letters tell, None when they tell none."""
    if script == "CJK":
        # Kana tell Japanese, but a few of them in a Chinese song do not
        def japanese(text: str) -> bool:
            letters = [ch for ch in text if ch.isalpha() and _UNSPACED_RE.match(ch)]
            return sum("\u3040" <= ch <= "\u30ff" for ch in letters) > 0.05 * len(letters)

        if song != "ja" and japanese("".join(lines)):
            chinese = song if song in ("zh", "yue") else None
            return [chinese if chinese and not japanese(line) else "ja" for line in lines]
        return [song if song in SCRIPT_LANGUAGES[script] else "zh"] * len(lines)
    if song is not None and (song in SCRIPT_LANGUAGES.get(script, ()) or not
                             (script in SCRIPT_LANGUAGES or can_be_told(song))):
        # (a script that is not known here is taken for the one of a song in a language that is not either)
        return [song] * len(lines)
    text = "".join(lines).lower()
    return [next((language for language, letters in _TOLD_BY.get(script, ())
                  if not letters or any(ch in text for ch in letters)), None)] * len(lines)


def _tell_lines(texts: Iterable[str], song: str | None, song_is_sure: bool = True,
                guess: str | None = None) -> list[_Line]:
    """The lines with words of a song in the language ``song``, each with its language.

    A line is in the language of its script, else in the one it has the most
    function words of; without any, or with as many of two, it is unclear. It
    takes more for another language than ``song`` to count by its function
    words: all its lines together must have different ones of its own
    (``_DIFFERENT_WORDS``) and be clearly in it (``detect_text_language``).
    ``song`` needs the different ones too when ``song_is_sure`` is False
    (lyrics that may be of another version). Beside a language that has no function words here (``song``, or
    ``guess``, which the lines may be in as well), only English and the other
    of the two count by them: Croatian would read as Polish, Catalan as
    Spanish. Where the lines of that language may be in Latin letters as well,
    an English line needs two function words that are a quarter of it, and
    unclear ones are in the language of the song, unless it has a script of
    its own.
    """
    song, guess = _code(song) if song else None, _code(guess) if guess else None
    lines = [(text, words) for text in texts if (words := _word_count(text))]
    scripts = [_script_of(text) for text, _ in lines]
    languages: list[str | None] = [None] * len(lines)
    for script in dict.fromkeys(scripts):
        own = [k for k, s in enumerate(scripts) if s == script]
        if script is not None and script != "LATIN":
            for k, language in zip(own, _of_script(script, [lines[k][0] for k in own], song)):
                languages[k] = language

    latin = {k: _function_word_hits(lines[k][0]) for k, script in enumerate(scripts) if script == "LATIN"}
    _drop_siblings(list(latin.values()), song)
    unknown = [language for language in (song, guess) if language and language not in _FUNCTION_WORDS]
    # The Latin lines may be in one of these
    beside_own = any(language not in languages for language in unknown)

    def told(k: int, hits: dict[str, int]) -> str | None:
        language = _most(hits)
        sure = not (beside_own and language == "en") or hits["en"] >= max(2.0, 0.25 * lines[k][1])
        return language if sure else None

    lines_of: dict[str, list[str]] = {}  # the lines that have the most function words of a language
    for k, hits in latin.items():
        if language := told(k, hits):
            lines_of.setdefault(language, []).append(lines[k][0])
    sure = {song} & _FUNCTION_WORDS.keys() if song_is_sure else set()
    candidates = list(sure)
    for language, own_lines in lines_of.items():
        if language in sure or unknown and language not in ("en", song, guess):
            continue
        text = "\n".join(own_lines)
        # The other languages of the text, by the same measure ("die" and "was" do not make a Dutch one German)
        others = [other for other in next(iter(latin.values())) if other != language and (
            other in sure or
            len(_own_words(other, (lines[k][0] for k in latin), {language} | sure)) >= _DIFFERENT_WORDS)]
        clear = detect_text_language(text)
        if len(_own_words(language, own_lines, others)) >= _DIFFERENT_WORDS and (
                language == song or clear and _same_language(clear, language)):
            candidates.append(language)
    unclear = song if beside_own and not can_be_told(song) else None
    for k, hits in latin.items():
        languages[k] = told(k, {language: hits[language] for language in candidates}) or unclear
    return [_Line(words, script, language) for (_, words), script, language in zip(lines, scripts, languages)]


def _shares(lines: list[_Line]) -> dict[str | None, float]:
    words: Counter[str | None] = Counter()
    for line in lines:
        words[line.language] += line.words
    total = sum(words.values())
    return {language: n / total for language, n in words.most_common()}


def _share_of(language: str, lyrics: list[str], guess: str | None = None) -> float:
    """The share of the words of found ``lyrics`` in lines of ``language``, which they may have none of (they may
    be in the language ``guess`` instead)."""
    return _shares(_tell_lines(lyrics, language, song_is_sure=False, guess=guess)).get(_code(language), 0.0)


def _lyric_lines(lyrics: str) -> list[str]:
    return _LRC_TAG_RE.sub(" ", lyrics or "").splitlines()


def can_be_told(language: str | None) -> bool:
    """Whether the lines of a song can be told to be in ``language``: by its script or its function words."""
    code = _code(language) if language else None
    return code in _FUNCTION_WORDS or any(code in languages for languages in SCRIPT_LANGUAGES.values())


def language_shares(lines: Iterable[str], song: str | None) -> dict[str | None, float]:
    """The share of the words that is in lines of each language (None: unclear), the largest first, of a song in
    the language ``song`` (see ``_tell_lines``)."""
    return _shares(_tell_lines(lines, song))


def guess_gives_way(lyrics: str, guess: str, heard: str) -> bool:
    """Whether an unsure ``guess`` of a song's language gives way to ``heard``, the one its transcription is in.

    Not when the found ``lyrics`` speak against that: when they are in the
    language of the guess, with ``SUNG_SHARE`` of their words in its lines
    (also in one too close to the other to go by it, as Ukrainian to
    Russian: a transcriber may not know it), or when the other language can
    be told and has less than that.
    """
    if _code(guess) == _code(heard):
        return True  # one language by two names: the transcription tells better which
    lines = _lyric_lines(lyrics)
    text = "\n".join(lines)
    script = _script_of(text)
    if script is None or script == "LATIN":
        lyrics_language = detect_text_language(text)
    else:
        lyrics_language = _of_script(script, [line for line in lines if _script_of(line) == script] or lines, None)[0]
    if lyrics_language == _code(guess) and _share_of(guess, lines, heard) >= SUNG_SHARE:
        return False
    return not can_be_told(heard) or _share_of(heard, lines, guess) >= SUNG_SHARE


def language_of_larger_part(lyrics: str, sung: str) -> str | None:
    """The language to align ``lyrics`` in two languages in when it is not ``sung``: that of their larger part,
    when it is in letters that a model of the sung language does not read (a Korean song that is mostly
    English, say). None when they are not in both languages, or the one of that part cannot be told."""
    lines = _tell_lines(_lyric_lines(lyrics), sung, song_is_sure=False)
    if _shares(lines).get(_code(sung), 0.0) < SUNG_SHARE:
        return None

    def largest(keys: Iterable[tuple[str | None, float]]) -> tuple[str | None, float]:
        words: Counter[str | None] = Counter()
        for key, n in keys:
            words[key] += n
        return words.most_common(1)[0]

    script, words = largest((line.script, line.words) for line in lines)
    sung_script, _ = largest((line.script, line.words) for line in lines if line.language == _code(sung))
    if script == sung_script or 2 * words <= sum(line.words for line in lines):
        return None
    told = [(line.language, line.words) for line in lines if line.script == script and line.language is not None]
    return largest(told)[0] if told else None


def language_to_name(shares: dict[str | None, float], language: str) -> str:
    """The language that ``#LANGUAGE`` names, as hand-made charts do: the one that is not English from
    ``NAMED_SHARE`` of the words on (the larger of two), else the one with the most words.

    ``shares`` are those of the chart, ``language`` is the one its words are
    aligned in. That one stays when it could not be told if they were in it:
    without function words of its own here, or with none of its letters in
    the chart (Japanese in Latin letters reads as English)."""
    own = _code(language)
    told = {code: share for code, share in shares.items() if code is not None}
    if own not in _FUNCTION_WORDS and (own not in told or not can_be_told(own)):
        told = {code: share for code, share in told.items() if code not in ("en", own)}
        told[own] = 1.0 - sum(told.values())
    named = {code: share for code, share in told.items() if code != "en" and share >= NAMED_SHARE} or told
    most = max(named, key=lambda code: named[code], default=own)
    return language if _same_language(most, own) else most


def describe_languages(shares: dict[str | None, float], language: str, named: str) -> str | None:
    """What the log and the settings info file say of a song in more than one language: the ``shares`` of its
    chart, the ``language`` its words are aligned in and the one that #LANGUAGE has ("English 57%, Korean 29%
    (14% unclear), aligned as English, #LANGUAGE Korean"). None for a song in one, unless #LANGUAGE has
    another than the words are aligned in.

    ``tools/mixed_language_benchmark.py`` reads the language after "aligned as"."""
    def name(code: str) -> str:
        return langcodes.Language.make(language=_code(code)).display_name()

    told = [f"{name(code)} {share:.0%}" for code, share in shares.items() if code is not None]
    if len(told) < 2 and _code(named) == _code(language):
        return None
    unclear = f" ({shares[None]:.0%} unclear)" if None in shares else ""
    return f"{', '.join(told)}{unclear}, aligned as {name(language)}, #LANGUAGE {name(named)}"
