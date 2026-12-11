"""Tests for the progress lines of long loops."""

from gui.ultrasinger_runner import ConversionWorker
from modules.progress import ProgressReporter


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_no_line_before_the_interval(capsys):
    clock = _Clock()
    progress = ProgressReporter("Notes", 10, interval=5.0, clock=clock)
    clock.now = 4.9
    progress.update(3)
    assert capsys.readouterr().out == ""


def test_a_line_after_the_interval_then_quiet_again(capsys):
    clock = _Clock()
    progress = ProgressReporter("Notes", 120, interval=5.0, clock=clock)
    clock.now = 5.0
    progress.update(40)
    clock.now = 7.0
    progress.update(50)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert "Notes 40/120 (33%)" in lines[0]


def test_an_empty_total_does_not_divide_by_zero(capsys):
    clock = _Clock()
    progress = ProgressReporter("Notes", 0, interval=1.0, clock=clock)
    clock.now = 2.0
    progress.update(0)
    assert "(100%)" in capsys.readouterr().out


def test_a_progress_line_changes_no_stage_of_the_gui(capsys):
    clock = _Clock()
    stages = []
    worker = ConversionWorker.__new__(ConversionWorker)
    worker.stage_changed = type("S", (), {"emit": staticmethod(stages.append)})()
    for label in ("Notes", "Chunks", "Lines"):
        progress = ProgressReporter(label, 120, interval=0.0, clock=clock)
        clock.now += 1
        progress.update(60)
    for line in capsys.readouterr().out.splitlines():
        worker._detect_stage(line)
    assert stages == []



def test_the_loops_report_progress(capsys, monkeypatch, tmp_path):
    """Each loop with a "todo: Progress?" place prints its line (interval 0, clock moving)."""
    from modules.Midi.MidiSegment import MidiSegment
    from modules.Ultrastar.coverter.ultrastar_midi_converter import convert_midi_notes_to_ultrastar_notes
    from modules.Ultrastar.ultrastar_parser import parse

    monkeypatch.setattr("modules.progress.PROGRESS_INTERVAL_SECONDS", 0.0)
    ticks = iter(range(1000))
    monkeypatch.setattr("modules.progress.time.monotonic", lambda: next(ticks))

    convert_midi_notes_to_ultrastar_notes([MidiSegment("C4", 0.0, 0.5, "la"), MidiSegment("D4", 0.5, 1.0, "la")])
    chart = tmp_path / "song.txt"
    chart.write_text("#TITLE:t\n#ARTIST:a\n#BPM:120\n#GAP:0\n: 0 4 0 la\nE\n", encoding="utf-8")
    parse(str(chart))

    out = capsys.readouterr().out
    assert "Notes 2/2 (100%)" in out
    assert "Lines " in out
