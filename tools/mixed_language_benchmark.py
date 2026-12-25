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
show what the lines gain when they are read in their own. Reports have song
IDs only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

import langcodes

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "src"))

from chart_benchmark import (  # noqa: E402
    ChartLine,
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
    load_words,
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
# A line of a language without a function word profile has fewer function words of the others than this
MIN_FUNCTION_SHARE = 0.25
# find: a chart counts from this many lines of its second language, each with this many function words
FIND_LINES = 5
FIND_WORDS = 3
FAR_OFF_MS = 1000.0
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
        return latin[0] if latin else "?"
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


def label_lines(texts: list[str], languages: list[str]) -> list[str]:
    """``line_language`` for each line; a language that the song writes in its own script has no Latin lines."""
    scripts = {line_script(text) for text in texts}
    native = {code for script in scripts for code in SCRIPT_LANGUAGES.get(script or "", set())}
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

@dataclass
class Tally:
    """Counts of the lines of one language, added up over songs."""
    lines: int = 0
    lines_missing: int = 0  # no word of the line is in the chart
    words: int = 0
    found: int = 0
    heard_of: int = 0       # words of the songs whose transcription is kept
    heard: int = 0
    off_ms: list[float] = field(default_factory=list)  # start of each found word against the reference
    syllables_of: int = 0
    syllables_right: int = 0
    notes: int = 0
    romanized_otherwise: int = 0

    def add(self, other: "Tally") -> None:
        for name, value in vars(other).items():
            setattr(self, name, getattr(self, name) + value)

    def numbers(self) -> dict[str, float | None]:
        def pct(count: float, total: int) -> float | None:
            return round(100 * count / total, 1) if total else None

        within = [sum(abs(x) <= ms for x in self.off_ms) for ms in (100, 250, FAR_OFF_MS)]
        return {
            "heard %": pct(self.heard, self.heard_of),
            "in the chart %": pct(self.found, self.words),
            "lines missing %": pct(self.lines_missing, self.lines),
            "start 0.1 s %": pct(within[0], len(self.off_ms)),
            "start 0.25 s %": pct(within[1], len(self.off_ms)),
            "over 1 s off %": pct(len(self.off_ms) - within[2], len(self.off_ms)),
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


def words_of_lines(lines: list[ChartLine]) -> tuple[list[ChartWord], list[int]]:
    """The words of the lines, joined as ``load_words`` does, and the line of each."""
    words, line_of = [], []
    for k, line in enumerate(lines):
        joined: list[list] = []
        new_word = True
        for n in line.notes:
            new_word = _add_syllable(joined, n.word, n.start_ms, n.end_ms, new_word)
        for text, spans, syllables, shared in joined:
            if key := normalize_word(text):
                words.append(ChartWord(key, spans, 0 if shared else syllables))
                line_of.append(k)
    return words, line_of


def score_lines(lines: list[ChartLine], labels: list[str], gen: list[ChartWord],
                heard: list[ChartWord] | None, language: str | None) -> dict[str, Tally]:
    """Per language of the lines: which words were heard and are in the chart, when they start,
    how they are split, and how many notes ``--romanize`` writes otherwise than in the line's language."""
    tallies = {label: Tally() for label in labels if label}
    words, line_of = words_of_lines(lines)
    pairs = align_words(words, gen)
    lines_found = {line_of[i] for i, _ in pairs}
    with_words = set(line_of)
    for k, label in enumerate(labels):
        if not label or k not in with_words:
            continue
        tally = tallies[label]
        tally.lines += 1
        tally.lines_missing += k not in lines_found
        texts = [n.word for n in lines[k].notes]
        if "+" not in label:
            tally.notes += len(texts)
            tally.romanized_otherwise += sum(
                a != b for a, b in zip(romanize_notes(texts, language), romanize_notes(texts, label)))
    for k in line_of:
        if labels[k]:
            tallies[labels[k]].words += 1
            tallies[labels[k]].heard_of += heard is not None
    for i, _ in align_words(words, heard or []):
        if labels[line_of[i]]:
            tallies[labels[line_of[i]]].heard += 1
    for i, j in pairs:
        if not labels[line_of[i]]:
            continue
        tally = tallies[labels[line_of[i]]]
        tally.found += 1
        tally.off_ms.append(gen[j].start_ms - words[i].start_ms)
        if words[i].syllables and gen[j].syllables:
            tally.syllables_of += 1
            tally.syllables_right += words[i].syllables == gen[j].syllables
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


def heard_words(out: Path) -> list[ChartWord] | None:
    """The words of the transcription a run kept, None when it made none."""
    files = [p for p in out.rglob("*.json") if p.name.startswith(("qwen3_", "whisper_"))]
    if not files:
        return None
    data = json.loads(max(files, key=lambda p: p.stat().st_mtime).read_text(encoding="utf-8"))
    return [ChartWord(key, [(1000 * w["start"], 1000 * w["end"])])
            for w in data["transcribed_data"] for key in map(normalize_word, w["word"].split()) if key]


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
    tallies = score_lines(lines, labels, load_words(txt), heard_words(run_dir / "out"), language)
    log = run_dir / "log.txt"
    return SongScore(song["id"], language, {label: t.words for label, t in tallies.items()}, tallies, fit,
                     facts_of_log(log.read_text(encoding="utf-8")) if log.exists() else [])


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

    def head(cells: list[str]) -> list[str]:
        names = [*cells, "lines", "words", *columns]
        return ["| " + " | ".join(names) + " |", "|---" * len(names) + "|"]

    out = head(["run", "songs", "lines in"])
    for run, scores in runs.items():
        out += [row([run, str(len(scores)), name], tally) for name, tally in pooled(scores).items()]
    out += ["", *head(["song", "run", "#LANGUAGE", "lines in"])]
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
