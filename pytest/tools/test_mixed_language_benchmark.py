"""Tests for tools/mixed_language_benchmark.py"""

import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import mixed_language_benchmark as mlb  # noqa: E402

ENGLISH = ["I will be with you", "you and me in the rain"]
GERMAN = ["ich bin nicht bei dir", "und du bist mein Licht"]


def write_chart(path: Path, lines: list[str], language: str = "German", shift: int = 0, end: str = " ") -> Path:
    """Every word is one note of 4 beats (62.5 ms each at #BPM 240), the lines 40 beats apart."""
    rows = [f"#TITLE:T\n#ARTIST:A\n#LANGUAGE:{language}\n#BPM:240\n#GAP:0"]
    for k, line in enumerate(lines):
        if k:
            rows.append(f"- {k * 40 - 2}")
        rows += [f": {k * 40 + n * 5 + shift} 4 0 {word}{end}" for n, word in enumerate(line.split())]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([*rows, "E", ""]), encoding="utf-8")
    return path


def notes_of(chart: Path) -> list:
    return [n for line in mlb.reference_lines(chart) for n in line.notes]


class TestLineLanguage:
    def test_function_words_tell_latin_languages_apart(self):
        assert mlb.label_lines(ENGLISH + GERMAN, ["de", "en"]) == ["en", "en", "de", "de"]

    def test_a_line_without_function_words_is_not_counted(self):
        assert mlb.label_lines(["la la la", "..."], ["de", "en"]) == ["?", "?"]

    def test_a_single_function_word_is_a_guess(self):
        assert mlb.label_lines(["Schatten und Regen"], ["de", "en"]) == ["de?"]

    def test_the_language_without_a_profile_gets_the_other_latin_lines_as_a_guess(self):
        assert mlb.label_lines(["ketab rooye miz ast", ENGLISH[0]], ["fa", "en"]) == ["fa?", "en"]

    def test_two_function_words_are_a_guess_beside_a_language_without_a_profile(self):
        assert mlb.label_lines(["be man to goftam"], ["fa", "en"]) == ["en?"]

    def test_held_notes_do_not_hide_a_word(self):
        assert mlb.label_lines(["yo~u and m~e", "I don´t"], ["de", "en"]) == ["en", "en"]

    def test_scripts_tell_the_languages(self):
        lines = ["کتاب روی میز", "the book is here"]
        # Persian has its own script here, so any Latin line is English
        assert mlb.label_lines(lines, ["fa", "en"]) == ["fa", "en"]
        assert mlb.label_lines(["привет"], ["fa", "en"]) == ["?"]
        # a Latin line without an English function word may be romanized Persian
        assert mlb.label_lines([lines[0], "ketab rooye miz ast"], ["fa", "en"]) == ["fa", "en?"]


class TestLabelFile:
    def test_labels_are_read_as_corrected(self, tmp_path):
        chart = write_chart(tmp_path / "ref.txt", ENGLISH + GERMAN)
        lines = mlb.reference_lines(chart)
        path = tmp_path / "labels.txt"
        path.write_text("en?   a\nde+en b\n?     c\nde\n", encoding="utf-8")
        assert mlb.read_labels(path, lines) == ["en", "de+en", "", "de"]

    @pytest.mark.parametrize("text", ["en a\n", "en a\nde b\nEnglish c\nde d\n"])
    def test_a_file_that_does_not_fit_the_chart_stops(self, tmp_path, text):
        lines = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ENGLISH + GERMAN))
        path = tmp_path / "labels.txt"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(SystemExit):
            mlb.read_labels(path, lines)

    def test_label_keeps_a_corrected_file(self, tmp_path):
        chart = write_chart(tmp_path / "ref.txt", ENGLISH + GERMAN)
        (tmp_path / "songs.json").write_text(
            json.dumps([{"id": "s1", "txt": str(chart), "languages": ["de", "en"]}]), encoding="utf-8")
        assert mlb.main(["label", str(tmp_path)]) == 0
        path = mlb.labels_path(tmp_path, "s1")
        assert [row.split()[0] for row in path.read_text(encoding="utf-8").splitlines()] == ["en", "en", "de", "de"]
        path.write_text("corrected", encoding="utf-8")
        mlb.main(["label", str(tmp_path)])
        assert path.read_text(encoding="utf-8") == "corrected"
        mlb.main(["label", str(tmp_path), "--again"])
        assert path.read_text(encoding="utf-8") != "corrected"


class TestScore:
    def test_the_steps_are_scored_by_language(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ENGLISH + GERMAN))
        # The first English line is missing, the second one 5 beats (312.5 ms) late
        gen = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["", ENGLISH[1]], shift=5))
        gen += mlb.reference_lines(write_chart(tmp_path / "gen2.txt", ["", "", *GERMAN]))
        heard = notes_of(write_chart(tmp_path / "heard.txt", ["", "", *GERMAN]))
        tallies = mlb.score_lines(ref, ["en", "en", "de", "de"], gen, heard, "de")
        german, english = tallies["de"].numbers(), tallies["en"].numbers()
        assert german["heard %"] == german["in the chart %"] == german["start 0.1 s %"] == 100
        assert german["lines missing %"] == 0
        assert english["heard %"] == 0
        assert english["lines missing %"] == 50
        assert english["start 0.25 s %"] == 0 and english["over 1 s off %"] == 0
        assert english["line start 0.25 s %"] == english["right %"] == 0
        assert english["in its line 0.1 s %"] == 100  # the line is late, its words are not
        assert tallies["en"].fates == {"missing": 5, "line up to 1 s off": 6}
        assert tallies["de"].fates == {"right": 10}

    def test_a_line_without_a_label_is_not_counted(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ENGLISH))
        tallies = mlb.score_lines(ref, ["en", ""], [], None, "en")
        assert (tallies["en"].lines, tallies["en"].words) == (1, 5)
        assert tallies["en"].numbers()["heard %"] is None

    def test_syllables_are_compared_word_by_word(self, tmp_path):
        ref = tmp_path / "ref.txt"
        ref.write_text("#BPM:240\n#GAP:0\n: 0 4 0 mor\n: 5 4 0 gen \n: 10 4 0 Licht\nE\n", encoding="utf-8")
        gen = tmp_path / "gen.txt"
        gen.write_text("#BPM:240\n#GAP:0\n: 0 9 0 morgen \n: 10 4 0 Licht\nE\n", encoding="utf-8")
        tallies = mlb.score_lines(mlb.reference_lines(ref), ["de"], mlb.reference_lines(gen), None, "en")
        assert tallies["de"].numbers()["syllables %"] == 50

    def test_romanizing_in_the_songs_language_is_compared_with_the_lines(self, tmp_path):
        # Ukrainian "г" is "h", Russian "g"; the notes of the chart are romanized, whatever the reference is in
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["гора сонце", "you and me"]))
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["hora sontse", "you and me"]))
        tally = mlb.score_lines(ref, ["uk", "en"], chart, None, "ru")["uk"]
        assert (tally.notes, tally.romanized_otherwise) == (2, 1)
        assert mlb.score_lines(ref, ["uk", "en"], chart, None, "uk")["uk"].romanized_otherwise == 0

    @pytest.mark.parametrize("language, romanized, written", [
        ("ko", "saranghae neoreul", "사랑해 너를"), ("ru", "ya lyublyu tebya", "я люблю тебя"),
        ("fa", "salam khoob", "سلام خوب"),
        # the first letter spelled otherwise: "q" and "kh" when romanized here
        ("fa", "ghalbam ghashang", "قلبم قشنگ"), ("ru", "ty horosha", "ты хороша")])
    def test_a_romanized_reference_is_compared_by_letters(self, tmp_path, language, romanized, written):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", [ENGLISH[0], romanized]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", [ENGLISH[0], written]))
        heard = notes_of(write_chart(tmp_path / "heard.txt", ["", written]))
        tallies = mlb.score_lines(ref, ["en", language], chart, heard, "en")
        words = len(romanized.split())
        assert tallies[language].fates == {"right": words}
        assert tallies[language].heard == words and tallies["en"].heard == 0
        assert tallies["en"].fates == {"right": 5}

    def test_a_reference_in_the_charts_script_is_compared_by_words(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", [ENGLISH[0], "я люблю тебя"]))
        assert mlb.score_lines(ref, ["en", "ru"], ref, None, "en")["ru"].fates == {"right": 3}
        # another word that "тебя" shares its letters with is another word
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", [ENGLISH[0], "я люблю тебе"]))
        assert mlb.score_lines(ref, ["en", "ru"], chart, None, "en")["ru"].fates == {"right": 2, "missing": 1}

    def test_a_reference_in_both_scripts_is_compared_line_by_line(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["saranghae neoreul", "너를 사랑해"]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["사랑해 너를", "너를 사랑해"]))
        assert mlb.score_lines(ref, ["ko", "ko"], chart, None, "ko")["ko"].fates == {"right": 4}

    def test_a_script_without_spaces_is_compared_by_letters(self, tmp_path):
        """The chart has every character as a note with a space, a reference in the same script other notes."""
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["さ く らさ", ENGLISH[0]], end=""))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["さ く ら さ"]))
        tally = mlb.score_lines(ref, ["ja", ""], chart, None, "ja")["ja"]
        assert tally.fates == {"right": 3} and (tally.syllables_right, tally.syllables_of) == (2, 3)

    def test_a_word_after_a_script_without_spaces_is_its_own(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["さ love ~ さ"], end=""))
        assert mlb.words_of_lines(ref)[2] == ["さ", "love~", "さ"]

    def test_characters_are_read_by_the_word_they_are_in(self, tmp_path):
        """Alone, "東" is "higashi"; the chart puts a space after it."""
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["toukyou"]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["東 京"]))
        assert mlb.score_lines(ref, ["ja"], chart, None, "ja")["ja"].fates == {"right": 1}

    def test_a_first_syllable_spelled_otherwise_starts_its_word(self, tmp_path):
        """The charter wrote what is sung ("akno"), the chart has "okno"; the word starts with that note."""
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["a kno"], end=""))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["о кно"], end=""))
        tally = mlb.score_lines(ref, ["ru"], chart, None, "ru")["ru"]
        assert tally.fates == {"right": 1} and tally.numbers()["syllables %"] == 100
        # not with the word before, one the reference does not have
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["akno"], shift=5))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["эх кно"]))
        assert mlb.score_lines(ref, ["ru"], chart, None, "ru")["ru"].fates == {"right": 1}
        # nor when that word is held, so that the space stands after a "~"
        chart = tmp_path / "held.txt"
        chart.write_text("#BPM:240\n#GAP:0\n: 0 2 0 эх\n: 2 2 0 ~ \n: 5 4 0 кно \nE\n", encoding="utf-8")
        tallies = mlb.score_lines(ref, ["ru"], mlb.reference_lines(chart), None, "ru")
        assert tallies["ru"].fates == {"right": 1}

    def test_letters_in_a_line_compared_by_letters_are_single_letters_too(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["sakura rain"]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["さ く ら r a i n"]))
        tally = mlb.score_lines(ref, ["ja+en"], chart, None, "ja")["ja+en"]
        assert tally.fates == {"right": 1, "in single letters": 1}

    def test_letters_of_other_words_are_no_word_in_single_letters(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["to"]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["it on"]))
        assert mlb.score_lines(ref, ["en"], chart, None, "en")["en"].fates == {"missing": 1}

    def test_words_split_into_letters_are_not_in_the_chart(self, tmp_path):
        """A chart taken for Chinese has every letter of the English words as a note of its own."""
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["will with rain"]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", [" ".join("willwithrain")]))
        tally = mlb.score_lines(ref, ["en"], chart, None, "zh")["en"]
        assert tally.fates == {"in single letters": 3}
        assert (tally.found, tally.lines_missing) == (0, 1)

    def test_a_line_in_one_note_says_when_its_first_word_starts_only(self, tmp_path):
        """A chart taken for English has a Japanese line, written without spaces, as one word."""
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["sakura saku hana", ENGLISH[0]]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", ["さくらさくはな", ENGLISH[0]]))
        tally = mlb.score_lines(ref, ["ja", "en"], chart, None, "en")["ja"]
        assert tally.fates == {"right": 1, "inside a note": 2}
        assert tally.numbers()["syllables %"] == 0 and len(tally.off_ms) == 1

    def test_a_word_off_in_a_line_at_its_time(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["one two three four"]))
        notes = "".join(f": {beat} 4 0 {word} \n" for beat, word in ((0, "one"), (5, "two"), (10, "three"), (45, "four")))
        (tmp_path / "gen.txt").write_text(f"#BPM:240\n#GAP:0\n{notes}E\n", encoding="utf-8")
        tally = mlb.score_lines(ref, ["en"], mlb.reference_lines(tmp_path / "gen.txt"), None, "en")["en"]
        assert tally.fates == {"right": 3, "word off": 1}

    def test_a_line_far_from_its_time(self, tmp_path):
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", [ENGLISH[0]]))
        chart = mlb.reference_lines(write_chart(tmp_path / "gen.txt", [ENGLISH[0]], shift=40))
        assert mlb.score_lines(ref, ["en"], chart, None, "en")["en"].fates == {"line over 1 s off": 5}

    def test_a_line_both_parts_sing_counts_once(self, tmp_path):
        chart = tmp_path / "duet.txt"
        chart.write_text("#BPM:240\n#GAP:0\nP1\n: 0 4 0 you\n- 6\n: 10 4 0 ich\nP2\n: 0 4 0 you\nE\n", encoding="utf-8")
        assert [mlb.line_text(line) for line in mlb.reference_lines(chart)] == ["you", "ich"]

    def test_the_report_of_a_run(self, tmp_path, capsys):
        ref = write_chart(tmp_path / "ref.txt", ENGLISH + GERMAN)
        out = tmp_path / "runs" / "auto" / "s1" / "out"
        gen = write_chart(out / "T" / "T.txt", ENGLISH + GERMAN)
        (out / "cache").mkdir()
        (out / "cache" / "whisper_x.json").write_text(json.dumps({"detected_language": "de", "transcribed_data": [
            {"word": "nicht", "start": 5.6, "end": 5.8}]}), encoding="utf-8")
        (out.parent / "result.json").write_text(json.dumps({"txt": str(gen)}), encoding="utf-8")
        (out.parent / "log.txt").write_text("Lyrics alignment: 3 of 4 lines at their LRC time\n", encoding="utf-8")
        (tmp_path / "songs.json").write_text(json.dumps(
            [{"id": "s1", "txt": str(ref), "languages": ["de", "en"]},
             {"id": "s2", "txt": str(ref), "languages": ["de", "en"]}]), encoding="utf-8")
        mlb.main(["label", str(tmp_path)])
        assert mlb.main(["score", str(tmp_path)]) == 0
        captured = capsys.readouterr()
        assert "s2: no chart of auto" in captured.err
        report = (tmp_path / "mixed" / "report.md").read_text(encoding="utf-8")
        assert "| auto | 1 | the chart's | 2 | 10 | 100.0 | 10.0 | 100.0 | 0.0 |" in report
        assert "| auto | 1 | another | 2 | 11 | 100.0 | 0.0 | 100.0 | 0.0 |" in report
        assert "| auto | all | 21 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |" in report
        assert "lines at their time 3 of 4" in report


def test_a_chart_without_a_language_is_told(tmp_path):
    chart = write_chart(tmp_path / "run" / "out" / "T.txt", ENGLISH, language="")
    (tmp_path / "run" / "result.json").write_text(json.dumps({"txt": str(chart)}), encoding="utf-8")
    (tmp_path / "labels.txt").write_text("en\nen\n", encoding="utf-8")
    score = mlb.score_song({"id": "s1", "txt": str(chart)}, tmp_path / "run", tmp_path / "labels.txt")
    assert score.language is None and "no #LANGUAGE: its lines count as in another one" in score.facts
    assert mlb.pooled([score])["another"].lines == 2


def test_heard_words_are_those_of_the_newest_transcription(tmp_path):
    assert mlb.heard_words(tmp_path) is None
    for age, word in ((200, "old"), (100, "new")):
        file = tmp_path / f"qwen3_{word}.json"
        file.write_text(json.dumps({"transcribed_data": [{"word": word, "start": 1.5, "end": 2}]}), encoding="utf-8")
        os.utime(file, (time.time() - age, time.time() - age))
    assert [(n.word, n.start_ms, n.end_ms) for n in mlb.heard_words(tmp_path)] == [("new", 1500, 2000)]


@pytest.mark.parametrize("name, code", [("Persian", "fa"), ("English", "en"), ("de", "de"), ("pt-BR", "pt"),
                                        ("English, German", "en"), ("Xqzzy", None)])
def test_chart_language(tmp_path, name, code):
    assert mlb.chart_language(write_chart(tmp_path / "c.txt", ENGLISH, language=name)) == code


def test_the_language_of_the_alignment_is_that_of_the_log(tmp_path):
    from modules.Speech_Recognition.text_language import describe_languages

    chart = write_chart(tmp_path / "run" / "out" / "T.txt", GERMAN + ENGLISH, language="German")
    (tmp_path / "run" / "result.json").write_text(json.dumps({"txt": str(chart)}), encoding="utf-8")
    (tmp_path / "labels.txt").write_text("de\nde\nen\nen\n", encoding="utf-8")
    song = {"id": "s1", "txt": str(chart)}

    def score(log):
        (tmp_path / "run" / "log.txt").write_text(log, encoding="utf-8")
        return mlb.score_song(song, tmp_path / "run", tmp_path / "labels.txt")

    # an older run, or a song in one language: #LANGUAGE
    assert score("[UltraSinger] Done\n").language == "de"
    told = describe_languages({"en": 0.52, "de": 0.38, None: 0.1}, "en", "de")
    mixed = score(f"[UltraSinger] Languages of the song: {told}\n[UltraSinger] Done\n")
    assert mixed.language == "en"
    assert mixed.facts == [f"languages {told}"]
    assert mlb.pooled([mixed])["the chart's"].lines == 2


def test_find_lists_charts_of_two_languages_only(tmp_path, capsys):
    write_chart(tmp_path / "a" / "mixed.txt", ENGLISH * 6 + GERMAN * 3)
    write_chart(tmp_path / "b" / "english.txt", ENGLISH * 6)
    (tmp_path / "b" / "notes.txt").write_text("not a chart", encoding="utf-8")
    assert mlb.main(["find", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "en + de (6 of 18 lines)" in out and "english.txt" not in out
    assert "1 charts with lines in two languages" in out


def test_two_languages_of_a_romanized_chart_go_by_its_tag():
    korean = ["hakgyoe ganda", "bab meokja"] * 3
    assert mlb.two_languages(ENGLISH * 3 + korean, "ko") == ("en", "ko", 6)
    assert mlb.two_languages(ENGLISH * 3 + korean, "en") is None


def test_repeated_syllables_are_no_language():
    assert mlb.two_languages(ENGLISH * 3 + ["na na na na na"] * 6) is None
