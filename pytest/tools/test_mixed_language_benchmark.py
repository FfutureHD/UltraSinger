"""Tests for tools/mixed_language_benchmark.py"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import mixed_language_benchmark as mlb  # noqa: E402

ENGLISH = ["I will be with you", "you and me in the rain"]
GERMAN = ["ich bin nicht bei dir", "und du bist mein Licht"]


def write_chart(path: Path, lines: list[str], language: str = "German", shift: int = 0) -> Path:
    """Every word is one note of 4 beats (62.5 ms each at #BPM 240), the lines 40 beats apart."""
    rows = [f"#TITLE:T\n#ARTIST:A\n#LANGUAGE:{language}\n#BPM:240\n#GAP:0"]
    for k, line in enumerate(lines):
        if k:
            rows.append(f"- {k * 40 - 2}")
        rows += [f": {k * 40 + n * 5 + shift} 4 0 {word} " for n, word in enumerate(line.split())]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([*rows, "E", ""]), encoding="utf-8")
    return path


class TestLineLanguage:
    def test_function_words_tell_latin_languages_apart(self):
        assert mlb.label_lines(ENGLISH + GERMAN, ["de", "en"]) == ["en", "en", "de", "de"]

    def test_a_line_without_function_words_is_not_counted(self):
        assert mlb.label_lines(["la la la", "..."], ["de", "en"]) == ["?", "?"]

    def test_a_single_function_word_is_a_guess(self):
        assert mlb.label_lines(["Schatten und Regen"], ["de", "en"]) == ["de?"]

    def test_the_language_without_a_profile_gets_the_other_latin_lines_as_a_guess(self):
        assert mlb.label_lines(["yek rooz khoob miad", ENGLISH[0]], ["fa", "en"]) == ["fa?", "en"]

    def test_two_function_words_are_a_guess_beside_a_language_without_a_profile(self):
        assert mlb.label_lines(["be fardat to midvaram"], ["fa", "en"]) == ["en?"]

    def test_held_notes_do_not_hide_a_word(self):
        assert mlb.label_lines(["yo~u and m~e", "I don´t"], ["de", "en"]) == ["en", "en"]

    def test_scripts_tell_the_languages(self):
        lines = ["یک روز خوب", "one day soon"]
        # Persian has its own script here, so any Latin line is English
        assert mlb.label_lines(lines, ["fa", "en"]) == ["fa", "en"]
        assert mlb.label_lines(["привет"], ["fa", "en"]) == ["?"]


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
        gen = mlb.load_words(write_chart(tmp_path / "gen.txt", ["", ENGLISH[1]], shift=5))
        gen += mlb.load_words(write_chart(tmp_path / "gen2.txt", ["", "", *GERMAN]))
        heard = mlb.load_words(write_chart(tmp_path / "heard.txt", ["", "", *GERMAN]))
        tallies = mlb.score_lines(ref, ["en", "en", "de", "de"], gen, heard, "de")
        german, english = tallies["de"].numbers(), tallies["en"].numbers()
        assert german["heard %"] == german["in the chart %"] == german["start 0.1 s %"] == 100
        assert german["lines missing %"] == 0
        assert english["heard %"] == 0
        assert english["lines missing %"] == 50
        assert english["start 0.25 s %"] == 0 and english["over 1 s off %"] == 0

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
        tallies = mlb.score_lines(mlb.reference_lines(ref), ["de"], mlb.load_words(gen), None, "en")
        assert tallies["de"].numbers()["syllables %"] == 50

    def test_romanizing_in_the_songs_language_is_compared_with_the_lines(self, tmp_path):
        # Ukrainian "г" is "h", Russian "g"
        ref = mlb.reference_lines(write_chart(tmp_path / "ref.txt", ["гора сонце"]))
        tally = mlb.score_lines(ref, ["uk"], [], None, "ru")["uk"]
        assert (tally.notes, tally.romanized_otherwise) == (2, 1)
        assert mlb.score_lines(ref, ["uk"], [], None, "uk")["uk"].romanized_otherwise == 0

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
        assert "| auto | 1 | the chart's | 2 | 10 | 10.0 | 100.0 | 0.0 |" in report
        assert "| auto | 1 | another | 2 | 11 | 0.0 | 100.0 | 0.0 |" in report
        assert "lines at their time 3 of 4" in report


@pytest.mark.parametrize("name, code", [("Persian", "fa"), ("English", "en"), ("de", "de"), ("pt-BR", "pt"),
                                        ("English, German", "en"), ("Xqzzy", None)])
def test_chart_language(tmp_path, name, code):
    assert mlb.chart_language(write_chart(tmp_path / "c.txt", ENGLISH, language=name)) == code


def test_find_lists_charts_of_two_languages_only(tmp_path, capsys):
    write_chart(tmp_path / "a" / "mixed.txt", ENGLISH * 6 + GERMAN * 3)
    write_chart(tmp_path / "b" / "english.txt", ENGLISH * 6)
    (tmp_path / "b" / "notes.txt").write_text("not a chart", encoding="utf-8")
    assert mlb.main(["find", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "en + de (6 of 18 lines)" in out and "english.txt" not in out
    assert "1 charts with lines in two languages" in out


def test_two_languages_of_a_romanized_chart_go_by_its_tag():
    korean = ["nega eomneun bam", "saranghae neol"] * 3
    assert mlb.two_languages(ENGLISH * 3 + korean, "ko") == ("en", "ko", 6)
    assert mlb.two_languages(ENGLISH * 3 + korean, "en") is None


def test_repeated_syllables_are_no_language():
    assert mlb.two_languages(ENGLISH * 3 + ["na na na na na"] * 6) is None
