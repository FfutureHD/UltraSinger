"""Measure what goes wrong in songs of more than one language, line by line.

A conversion takes one language for the whole song. This tool tells the lines
of the reference chart apart by their language and scores each step for the
lines in the language the conversion took, and for those in another one.

    find LIBRARY                  charts whose lines are clearly in two languages
    label WORKDIR                 the language of every reference line, to correct by hand
    score WORKDIR --labels L ...  each step's numbers by language, for the runs L

WORKDIR is a chart_benchmark work directory (its ``convert`` makes the runs)
whose ``songs.json`` is written by hand, with the codes of each song's
languages as ``"languages": ["fa", "en"]``. ``label`` writes
WORKDIR/mixed/<song>.txt, one line of the chart in each: ``en`` for a sure
language, ``en?`` for a guess, ``fa+en`` for a line that mixes both, and ``?``
for one that is not counted. Runs with ``--language`` set to each language
show what the lines gain or lose when the whole song is read in theirs.
Reports have song IDs only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace
from statistics import median
from pathlib import Path

import langcodes

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "src"))

from chart_benchmark import (  # noqa: E402
    ChartLine,
    ChartNote,
    ChartWord,
    SungPitch,
    _add_syllable,
    _check_label,
    _load_songs,
    align_words,
    chart_file_is_generated,
    find_pitch_cache,
    fit_reference_offset,
    load_lines,
    normalize_word,
    shift_lines,
)
from compare_ultrastar import read_chart_text  # noqa: E402
from modules.romanization import romanize_notes  # noqa: E402
from modules.Speech_Recognition.text_language import _FUNCTION_WORDS, _WORD_RE  # noqa: E402

# The languages of each script (the first word of a letter's Unicode name)
SCRIPT_LANGUAGES = {
    "ARABIC": {"ar", "fa", "ur", "ckb", "ps"}, "HEBREW": {"he", "yi"}, "GREEK": {"el"}, "THAI": {"th"},
    "CYRILLIC": {"ru", "uk", "bg", "sr", "be", "mk"}, "HANGUL": {"ko"}, "HIRAGANA": {"ja"}, "KATAKANA": {"ja"},
    "CJK": {"ja", "zh", "yue"}, "DEVANAGARI": {"hi", "mr", "ne"},
}
# The scripts written without spaces between the words
WITHOUT_SPACES = {"HIRAGANA", "KATAKANA", "CJK", "THAI"}
# A line of a language without a function word profile has fewer function words of the others than this
MIN_FUNCTION_SHARE = 0.25
# find: a chart counts from this many lines of its second language, each with this many function words
FIND_LINES = 5
FIND_WORDS = 3
RIGHT_MS = 250.0
FAR_OFF_MS = 1000.0
# Words are found by their letters when this share of their consonants (Persian does not write all vowels)
# stands within this many letters of the chart for each of their own
LETTERS_FOUND = 0.6
LETTER_STRETCH = 1.5
# A word still starts its note after this many letters that no other word has ("kh" for the "h" of the reference)
OTHER_SPELLING = 2
# The words of a line are measured against each other from this many known starts
LINE_STARTS = 3
_LABEL_RE = re.compile(r"^(\?|[a-z]{2,3}(?:\+[a-z]{2,3})*\??)(?:\s|$)")


# --- the language of a line

def line_script(text: str) -> str | None:
    """The script most letters of ``text`` are in ("LATIN", "ARABIC", ...), None without letters."""
    scripts = Counter(unicodedata.name(ch, "?").split()[0] for ch in text if ch.isalpha())
    return scripts.most_common(1)[0][0] if scripts else None


def text_words(text: str) -> set[str]:
    """The different words of a line, without the "~" of held notes."""
    return {w.lower() for w in _WORD_RE.findall(re.sub("[’´`]", "'", text).replace("~", ""))}


def function_words(text: str, language: str) -> int:
    """How many different function words of ``language`` the text has ("na na na" is one, of Polish)."""
    return len(text_words(text) & _FUNCTION_WORDS.get(language, frozenset()))


def line_language(text: str, languages: list[str], latin: list[str]) -> str:
    """The label of a line among the song's ``languages``: "en", "en?" for a guess, "?" for none.

    ``latin`` are those the song writes in Latin letters. They are told apart by
    their function words; the one language without a profile of them (Persian,
    say) gets the lines with few of the others'.
    """
    script = line_script(text)
    if script is None:
        return "?"
    if script != "LATIN":
        own = [code for code in languages if code in SCRIPT_LANGUAGES.get(script, set())]
        return own[0] + ("?" if len(own) > 1 else "") if own else "?"
    if len(latin) < 2:
        # Without one of its function words, it may be a line of the others in Latin letters
        sure = not latin or latin[0] not in _FUNCTION_WORDS or function_words(text, latin[0])
        return (latin[0] + ("" if sure else "?")) if latin else "?"
    words = len(text_words(text))
    hits = Counter({code: function_words(text, code) for code in latin if code in _FUNCTION_WORDS})
    ranked = hits.most_common(2)
    without = [code for code in latin if code not in _FUNCTION_WORDS]
    if without and (not ranked or ranked[0][1] < MIN_FUNCTION_SHARE * max(words, 1)):
        return without[0] + "?"
    if not ranked or not ranked[0][1]:
        return "?"
    second = ranked[1][1] if len(ranked) > 1 else 0
    if ranked[0][1] == second:
        return "?"
    # "be" and "to" are Persian words as well: beside a language without a profile it takes more to be sure
    sure = FIND_WORDS if without else 2
    return ranked[0][0] + ("" if ranked[0][1] >= max(sure, 2 * second) else "?")


def own_script(texts: Iterable[str], languages: Collection[str]) -> set[str]:
    """Those of the ``languages`` that the texts write in a script of their own, not in Latin letters."""
    scripts = {line_script(text) for text in texts}
    return {code for code in languages if any(code in SCRIPT_LANGUAGES.get(script or "", set()) for script in scripts)}


def label_lines(texts: list[str], languages: list[str]) -> list[str]:
    """``line_language`` for each line; a language that the song writes in its own script has no Latin lines."""
    native = own_script(texts, languages)
    latin = [code for code in languages if code not in native]
    return [line_language(text, languages, latin) for text in texts]


def reference_lines(txt: str | Path) -> list[ChartLine]:
    """The lines of all parts in the order they are sung; one that two parts sing together counts once."""
    lines, seen = [], set()
    for line in sorted(load_lines(txt), key=lambda x: (x.start_ms, x.voice)):
        key = (line.start_ms, line.words)
        if key not in seen:
            seen.add(key)
            lines.append(line)
    return lines


def line_text(line: ChartLine) -> str:
    return " ".join("".join(n.word for n in line.notes).split())


def labels_path(workdir: Path, song_id: str) -> Path:
    return workdir / "mixed" / f"{song_id}.txt"


def read_labels(path: Path, lines: list[ChartLine]) -> list[str]:
    """The language of each line, as the label file has it now ("" for a line that is not counted)."""
    rows = [row for row in path.read_text(encoding="utf-8").splitlines() if row.strip()]
    if len(rows) != len(lines):
        raise SystemExit(f"{path}: {len(rows)} labels for the {len(lines)} lines of the chart (label --again)")
    labels = []
    for n, row in enumerate(rows, 1):
        match = _LABEL_RE.match(row)
        if not match:
            raise SystemExit(f"{path}, line {n}: no language at its start (such as en, en?, fa+en or ?)")
        labels.append(match.group(1).rstrip("?"))
    return labels


# --- the steps, by language

# What becomes of a word of the reference; every word is counted once
FATES = ("right", "line over 1 s off", "missing", "in single letters", "inside a note", "line up to 1 s off", "word off")


@dataclass
class Tally:
    """Counts of the lines of one language, added up over songs."""
    lines: int = 0
    lines_missing: int = 0  # no word of the line is in the chart
    lines_started: int = 0  # the first word of the line starts within 0.25 s
    words: int = 0
    found: int = 0
    fates: Counter = field(default_factory=Counter)  # words by what became of them (FATES)
    heard_of: int = 0       # words of the songs whose transcription is kept
    heard: int = 0
    off_ms: list[float] = field(default_factory=list)  # start of each found word against the reference
    in_line_ms: list[float] = field(default_factory=list)  # the same without what its whole line is off
    syllables_of: int = 0
    syllables_right: int = 0
    notes: int = 0          # notes of the chart in the language's own script
    romanized_otherwise: int = 0

    def add(self, other: "Tally") -> None:
        for name, value in vars(other).items():
            setattr(self, name, getattr(self, name) + value)

    def numbers(self) -> dict[str, float | None]:
        def pct(count: float, total: int) -> float | None:
            return round(100 * count / total, 1) if total else None

        def within(off: list[float], ms: float) -> float | None:
            return pct(sum(abs(x) <= ms for x in off), len(off))

        return {
            "right %": pct(self.fates["right"], self.words),
            "heard %": pct(self.heard, self.heard_of),
            "in the chart %": pct(self.found, self.words),
            "lines missing %": pct(self.lines_missing, self.lines),
            "line start 0.25 s %": pct(self.lines_started, self.lines),
            "start 0.1 s %": within(self.off_ms, 100),
            "start 0.25 s %": within(self.off_ms, RIGHT_MS),
            "over 1 s off %": pct(sum(abs(x) > FAR_OFF_MS for x in self.off_ms), len(self.off_ms)),
            "in its line 0.1 s %": within(self.in_line_ms, 100),
            "syllables %": pct(self.syllables_right, self.syllables_of),
            "romanized otherwise %": pct(self.romanized_otherwise, self.notes),
        }


@dataclass
class SongScore:
    id: str
    language: str | None  # the one the conversion took (#LANGUAGE)
    words_by_language: dict[str, int]
    tallies: dict[str, Tally]
    ref_fit: float | None
    facts: list[str]


def words_of_lines(lines: list[ChartLine]) -> tuple[list[ChartWord], list[int], list[str]]:
    """The words of the lines, joined as ``load_words`` does, the line of each and its text as written.
    In a script without spaces, every note with text is a word."""
    words, line_of, texts = [], [], []
    for k, line in enumerate(lines):
        joined: list[list] = []
        new_word = True
        for n in line.notes:
            apart = line_script(n.word) in WITHOUT_SPACES
            new_word = _add_syllable(joined, n.word, n.start_ms, n.end_ms, new_word or apart) or apart
        for text, spans, syllables, shared in joined:
            if key := normalize_word(text):
                words.append(ChartWord(key, spans, 0 if shared else syllables))
                line_of.append(k)
                texts.append(text)
    return words, line_of, texts


@dataclass
class FoundWord:
    """A word of the reference that the chart has."""
    start_ms: float | None  # None: another word starts its note, so the chart does not say when it starts
    syllables: int          # notes with its text, 0 when it shares one with another word
    spelled: bool = False   # each of its notes is one Latin letter


def find_by_words(words: list[ChartWord], notes: list[ChartNote], new_lines: set[int]) -> dict[int, FoundWord]:
    """The ``words`` the notes have, as the games join them (``new_lines``: the notes that start a line)."""
    joined: list[list] = []
    new_word = True
    for k, n in enumerate(notes):
        new_word = _add_syllable(joined, n.word, n.start_ms, n.end_ms, new_word or k in new_lines)
    gen = [ChartWord(normalize_word(text), spans, 0 if shared else syllables)
           for text, spans, syllables, shared in joined if normalize_word(text)]
    return {i: FoundWord(gen[j].start_ms, gen[j].syllables) for i, j in align_words(words, gen)}


def latin_letters(texts: list[str], language: str | None) -> list[str]:
    """The letters of the texts, romanized as ``--romanize`` does (``language`` tells how to read Han
    characters, say); notes in a script without spaces are read as one text, whatever spaces the chart puts."""
    together = [text.strip() if line_script(text) in WITHOUT_SPACES else text for text in texts]
    return [normalize_word(text) for text in romanize_notes(together, language)]


def find_by_letters(words: list[ChartWord], notes: list[ChartNote], language: str | None) -> dict[int, FoundWord]:
    """The ``words`` (in Latin letters) the notes have, found letter by letter in the romanized notes.

    For texts that spell a language in two ways (romanized by a charter and by
    ``romanize_notes``) and for those without spaces between their words
    (Japanese, Chinese). Some letters agree in any text: a tenth to a quarter
    of the words of another song are found as well.
    """
    latin = latin_letters([n.word for n in notes], language)
    ref = [(k, place) for k, word in enumerate(words) for place in range(len(word.text))]
    gen = [(n, at) for n, text in enumerate(latin) for at in range(len(text))]
    letters: dict[int, list[tuple[int, int]]] = {}  # per word: (place in the word, letter of the notes)
    for i, j in align_words(
            [ChartWord(words[k].text[place], [(words[k].start_ms, words[k].start_ms)]) for k, place in ref],
            [ChartWord(latin[n][at], [(notes[n].start_ms, notes[n].start_ms)]) for n, at in gen]):
        letters.setdefault(ref[i][0], []).append((ref[i][1], j))
    near = {}
    for k, own in letters.items():
        text = words[k].text
        reach = LETTER_STRETCH * len(text) + 1
        most = max(([x for x in own[n:] if x[1] - own[n][1] < reach] for n in range(len(own))), key=len)
        telling = {n for n, ch in enumerate(text) if ch not in "aeiouyw"} or set(range(len(text)))
        if len(telling & {place for place, _ in most}) >= LETTERS_FOUND * len(telling):
            near[k] = most
    taken = {j for own in near.values() for _, j in own}
    found, notes_of = {}, {}
    for k, own in near.items():
        place, first = own[0]
        # Its first letters are spelled otherwise ("gh" for "q"): back to them, not into the word before
        while (place and first and first - 1 not in taken
               and not any(n.word[-1:].isspace() for n in notes[gen[first - 1][0]:gen[first][0]])):
            place, first = place - 1, first - 1
        n, at = gen[first]
        starts = at <= OTHER_SPELLING and not any(j in taken for j in range(first - at, first))
        notes_of[k] = sorted({gen[j][0] for j in range(first, own[-1][1] + 1)})
        single = all(len(latin[x]) == 1 and line_script(notes[x].word) == "LATIN" for x in notes_of[k])
        found[k] = FoundWord(notes[n].start_ms if starts else None, len(notes_of[k]),
                             spelled=single and len(notes_of[k]) > 1)
    words_on = Counter(n for own_notes in notes_of.values() for n in own_notes)
    for k, own_notes in notes_of.items():
        if any(words_on[n] > 1 for n in own_notes):
            found[k].syllables = 0
    return found


def fate(word: FoundWord | None, off_ms: float | None, line_off_ms: float, spelled: bool) -> str:
    """What became of a word (one of ``FATES``), by how far it and its line start from the reference."""
    if word is None:
        return "in single letters" if spelled else "missing"
    if off_ms is None:
        return "inside a note"
    if abs(off_ms) <= RIGHT_MS:
        return "right"
    if abs(line_off_ms) > FAR_OFF_MS:
        return "line over 1 s off"
    return "line up to 1 s off" if abs(line_off_ms) > RIGHT_MS else "word off"


def score_lines(lines: list[ChartLine], labels: list[str], chart: list[ChartLine],
                heard: list[ChartNote] | None, language: str | None) -> dict[str, Tally]:
    """Per language of the lines: which words were heard and are in the chart, when they start, how they
    are split, and how many notes ``--romanize`` writes otherwise in the chart's language than in theirs.

    A line is compared by letters when only one of the two charts has its language in Latin letters,
    and when it is in a script without spaces."""
    tallies = {label: Tally() for label in labels if label}
    languages = {code for label in tallies for code in label.split("+")}
    words, line_of, texts = words_of_lines(lines)
    notes = [n for line in chart for n in line.notes]
    in_chart = own_script([n.word for n in notes], languages)
    native = min(own_script(texts + [n.word for n in [*notes, *(heard or [])]], languages), default=None)
    latin_words = [replace(word, text=text) for word, text in
                   zip(words, latin_letters([text + " " for text in texts], native))]
    line_starts = {sum(len(line.notes) for line in chart[:k]) for k in range(len(chart))}
    by_words, by_letters = find_by_words(words, notes, line_starts), find_by_letters(latin_words, notes, native)
    heard_of = find_by_letters(latin_words, heard or [], native)

    in_line: dict[int, list[int]] = {}
    for i, k in enumerate(line_of):
        in_line.setdefault(k, []).append(i)
    for k, own in in_line.items():
        if not labels[k]:
            continue
        tally = tallies[labels[k]]
        codes = set(labels[k].split("+"))
        letters_only = (own_script([texts[i] for i in own], codes) != in_chart & codes
                        or any(line_script(texts[i]) in WITHOUT_SPACES for i in own))
        spelled = {i for i in own if i in by_letters and by_letters[i].spelled}
        found = {i: word for i in own if (word := (by_letters if letters_only else by_words).get(i))
                 and not word.spelled}
        off = {i: word.start_ms - words[i].start_ms for i, word in found.items() if word.start_ms is not None}
        line_off = median(off.values()) if off else 0.0
        tally.lines += 1
        tally.lines_missing += not found
        tally.lines_started += own[0] in off and abs(off[own[0]]) <= RIGHT_MS
        tally.words += len(own)
        tally.found += len(found)
        tally.fates.update(fate(found.get(i), off.get(i), line_off, i in spelled) for i in own)
        tally.heard_of += len(own) if heard is not None else 0
        tally.heard += sum(i in heard_of for i in own)
        tally.off_ms += off.values()
        if len(off) >= LINE_STARTS:
            tally.in_line_ms += [x - line_off for x in off.values()]
        for i, word in found.items():
            # A word that shares a note in the chart only is split wrongly
            if words[i].syllables:
                tally.syllables_of += 1
                tally.syllables_right += words[i].syllables == word.syllables
    written = [n.word for n in notes]
    for code in in_chart & tallies.keys():
        for text, a, b in zip(written, romanize_notes(written, language), romanize_notes(written, code)):
            if own_script([text], [code]):
                tallies[code].notes += 1
                tallies[code].romanized_otherwise += a != b
    return tallies


def chart_language(txt: str | Path) -> str | None:
    """The code of a chart's #LANGUAGE ("fa" for Persian), None without one that is known."""
    match = re.search(r"^\s*#LANGUAGE:[ \t]*([^\r\n,;/]+)", read_chart_text(txt), re.IGNORECASE | re.MULTILINE)
    name = match.group(1).strip() if match else ""
    if not name:
        return None
    if re.fullmatch(r"[A-Za-z]{2,3}(?:[-_].*)?", name):
        return re.split(r"[-_]", name.lower())[0]
    try:
        return langcodes.find(name).language
    except LookupError:
        return None


def heard_words(out: Path) -> list[ChartNote] | None:
    """The words of the transcription a run kept, as notes, None when it made none."""
    files = [p for p in out.rglob("*.json") if p.name.startswith(("qwen3_", "whisper_"))]
    if not files:
        return None
    data = json.loads(max(files, key=lambda p: p.stat().st_mtime).read_text(encoding="utf-8"))
    return [ChartNote(1000 * w["start"], 1000 * w["end"], 0, ":", w["word"]) for w in data["transcribed_data"]]


# What a conversion says about the steps that go by the language
_FACTS = (
    ("lines at their time", re.compile(r"Lyrics alignment: (\d+ of \d+) lines")),
    ("lines left out at the end", re.compile(r"left out (\d+) lines? at the end", re.IGNORECASE)),
    ("lyrics rejected, taken for", re.compile(r"in ([a-z]{2,3}), not in the sung language")),
    ("syllables split as", re.compile(r"Hyphenate using language code: (\S+)")),
    ("no alignment model for", re.compile(r"No wav2vec2 alignment model available for language (\S+)")),
    ("lyrics have of the transcribed words", re.compile(r"the lyrics of LRCLIB have only (\d+%)")),
)


def facts_of_log(log: str) -> list[str]:
    return [f"{name} {found[-1]}" for name, pattern in _FACTS if (found := pattern.findall(log))]


def score_song(song: dict, run_dir: Path, labels_file: Path) -> SongScore | None:
    """The song's numbers in one run; None when it has no chart there."""
    result_file = run_dir / "result.json"
    result = json.loads(result_file.read_text(encoding="utf-8")) if result_file.exists() else {}
    if not result.get("txt") or not Path(result["txt"]).exists():
        return None
    txt = Path(result["txt"])
    lines = reference_lines(song["txt"])
    labels = read_labels(labels_file, lines)
    fit = None
    pitch = find_pitch_cache(txt.parent)
    sung = SungPitch.from_pitch_json(pitch) if pitch else None
    if sung is not None and len(sung.times):
        offset, fit = fit_reference_offset([replace(n, voice=0) for line in lines for n in line.notes], sung)
        lines = shift_lines(lines, offset)
    language = chart_language(txt)
    tallies = score_lines(lines, labels, reference_lines(txt), heard_words(run_dir / "out"), language)
    log = run_dir / "log.txt"
    facts = facts_of_log(log.read_text(encoding="utf-8")) if log.exists() else []
    if language is None:
        facts.append("no #LANGUAGE: its lines count as in another one")
    return SongScore(song["id"], language, {label: t.words for label, t in tallies.items()}, tallies, fit, facts)


def pooled(scores: list[SongScore]) -> dict[str, Tally]:
    """The lines in the language each conversion took, in another one, and those that mix languages."""
    groups = {"the chart's": Tally(), "another": Tally(), "mixed lines": Tally()}
    for score in scores:
        for label, tally in score.tallies.items():
            groups["mixed lines" if "+" in label
                   else "the chart's" if label == score.language else "another"].add(tally)
    return {name: tally for name, tally in groups.items() if tally.lines}


def format_report(runs: dict[str, list[SongScore]]) -> str:
    """The pooled numbers, then those of every song and what its conversions said."""
    columns = list(Tally().numbers())

    def row(cells: list[str], tally: Tally) -> str:
        values = ["-" if v is None else f"{v:.1f}" for v in tally.numbers().values()]
        return "| " + " | ".join([*cells, str(tally.lines), str(tally.words), *values]) + " |"

    def head(names: list[str]) -> list[str]:
        return ["| " + " | ".join(names) + " |", "|---" * len(names) + "|"]

    out = head(["run", "songs", "lines in", "lines", "words", *columns])
    groups = {run: pooled(scores) for run, scores in runs.items()}
    for run, scores in runs.items():
        out += [row([run, str(len(scores)), name], tally) for name, tally in groups[run].items()]
    out += ["", *head(["run", "lines in", "words", *FATES])]
    for run, tallies in groups.items():
        everything = Tally()
        for tally in tallies.values():
            everything.add(tally)
        for name, tally in [*tallies.items(), ("all", everything)]:
            out.append("| " + " | ".join([run, name, str(tally.words), *(str(tally.fates[x]) for x in FATES)]) + " |")
    out += ["", *head(["song", "run", "#LANGUAGE", "lines in", "lines", "words", *columns])]
    by_song = sorted(((s, run) for run, scores in runs.items() for s in scores), key=lambda x: x[0].id)
    for score, run in by_song:
        out += [row([score.id, run, score.language or "-", label], tally)
                for label, tally in sorted(score.tallies.items()) if tally.lines]
    out.append("")
    for score, run in by_song:
        total = sum(score.words_by_language.values())
        shares = ", ".join(f"{label} {100 * n / total:.0f} %" for label, n in
                           sorted(score.words_by_language.items(), key=lambda x: -x[1])) if total else "no words"
        fit = "not aligned" if score.ref_fit is None else f"reference fit {100 * score.ref_fit:.0f} %"
        out.append(f"- {score.id}, {run}: {'; '.join([shares, fit, *score.facts])}")
    return "\n".join(out)


# --- commands

def two_languages(texts: list[str], tag: str | None = None) -> tuple[str, str, int] | None:
    """The two languages a chart's lines are clearly in, and the lines of the second; None for one language.

    A script counts as a language of its own; a Latin line counts when it has
    ``FIND_WORDS`` function words of one language and at most half as many of any other.
    The other Latin lines are in ``tag``, the chart's #LANGUAGE, when that has no function
    word profile (romanized Korean or Persian).
    """
    counts: Counter = Counter()
    for text in texts:
        script = line_script(text)
        if script is None:
            continue
        if script != "LATIN":
            own = SCRIPT_LANGUAGES.get(script)
            counts["ja/zh" if own and own & {"ja", "zh"} else script.lower()] += 1
            continue
        (best, hits), (_, second) = Counter({c: function_words(text, c) for c in _FUNCTION_WORDS}).most_common(2)
        if hits >= FIND_WORDS and hits >= 2 * second:
            counts[best] += 1
        elif tag and tag not in _FUNCTION_WORDS and not hits:
            counts[tag] += 1
    ranked = counts.most_common(2)
    if len(ranked) < 2 or ranked[1][1] < FIND_LINES:
        return None
    return ranked[0][0], ranked[1][0], ranked[1][1]


def cmd_find(args) -> int:
    found = 0
    for txt in sorted(Path(args.library).rglob("*.txt")):
        try:
            if chart_file_is_generated(txt) is not False:
                continue
            texts = [line_text(line) for line in reference_lines(txt)]
        except (OSError, ValueError):  # not a chart
            continue
        if pair := two_languages(texts, chart_language(txt)):
            found += 1
            print(f"{pair[0]} + {pair[1]} ({pair[2]} of {len(texts)} lines): {txt}")
    print(f"{found} charts with lines in two languages")
    return 0


def cmd_label(args) -> int:
    workdir = Path(args.workdir)
    for song in _load_songs(workdir):
        languages = song.get("languages") or []
        if len(languages) < 2:
            raise SystemExit(f"{song['id']}: songs.json needs its \"languages\", such as [\"fa\", \"en\"]")
        path = labels_path(workdir, song["id"])
        if path.exists() and not args.again:
            print(f"{song['id']}: kept {path}")
            continue
        texts = [line_text(line) for line in reference_lines(song["txt"])]
        labels = label_lines(texts, languages)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{label:<6} {text}\n" for label, text in zip(labels, texts)), encoding="utf-8")
        unsure = sum(label.endswith("?") for label in labels)
        print(f"{song['id']}: {len(labels)} lines, {unsure} to check in {path}")
    return 0


def cmd_score(args) -> int:
    workdir = Path(args.workdir)
    songs = _load_songs(workdir)
    runs: dict[str, list[SongScore]] = {}
    for label in map(_check_label, args.labels):
        runs[label] = []
        for song in songs:
            labels_file = labels_path(workdir, song["id"])
            if not labels_file.exists():
                raise SystemExit(f"{labels_file} not found - run 'label' first")
            score = score_song(song, workdir / "runs" / label / song["id"], labels_file)
            if score is None:
                print(f"  {song['id']}: no chart of {label}", file=sys.stderr)
            else:
                runs[label].append(score)
    report = format_report(runs)
    print(report)
    (workdir / "mixed" / "report.md").write_text(report + "\n", encoding="utf-8")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("find", help="list the charts of a library whose lines are in two languages")
    f.add_argument("library")
    f.set_defaults(func=cmd_find)
    la = sub.add_parser("label", help="write the language of every reference line, to correct by hand")
    la.add_argument("workdir")
    la.add_argument("--again", action="store_true", help="write the files anew (corrections are lost)")
    la.set_defaults(func=cmd_label)
    s = sub.add_parser("score", help="the numbers of each step by the language of the lines")
    s.add_argument("workdir")
    s.add_argument("--labels", nargs="+", default=["auto"], metavar="LABEL", help="runs to score (default: auto)")
    s.set_defaults(func=cmd_score)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
