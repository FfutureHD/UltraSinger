"""The version of UltraSinger is written once, in pyproject.toml; Settings.APP_VERSION
reads it, and the same text lands in the charts' #CREATOR line and the release notes."""

import importlib.metadata
import tomllib
from pathlib import Path

import pytest

import src.Settings as settings_module
from modules.ProcessData import MediaInfo
from modules.Midi.MidiSegment import MidiSegment
from modules.Ultrastar.coverter.ultrastar_txt_converter import create_ultrastar_txt_from_automation
from modules.Ultrastar.ultrastar_txt import FormatVersion
from src.Settings import Settings

ROOT = Path(__file__).resolve().parent.parent


def _pyproject_version():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def test_app_version_is_the_version_of_pyproject():
    assert Settings.APP_VERSION == _pyproject_version()


def test_version_is_not_written_a_second_time_in_settings():
    assert _pyproject_version() not in (ROOT / "src" / "Settings.py").read_text(encoding="utf-8")


def test_chart_creator_line_carries_the_version(tmp_path):
    media = MediaInfo(title="T", artist="A", bpm=120.0, audio_extension="wav")
    notes = [MidiSegment("C4", 0.0, 0.5, "la ")]
    create_ultrastar_txt_from_automation(
        "A - T", str(tmp_path), notes, media, FormatVersion.V1_0_0, False, Settings.APP_VERSION)
    chart = (tmp_path / "A - T.txt").read_text(encoding="utf-8")
    assert f"#CREATOR:UltraSinger [GitHub] {_pyproject_version()}\n" in chart


def test_release_notes_start_with_the_version():
    first_line = (ROOT / "ReleaseNotes.md").read_text(encoding="utf-8").splitlines()[0]
    assert first_line == f"# Version: {_pyproject_version()}"


@pytest.fixture
def no_pyproject(monkeypatch, tmp_path):
    monkeypatch.setattr(settings_module, "PYPROJECT_PATH", str(tmp_path / "missing.toml"))


def test_without_pyproject_the_installed_metadata_answers(no_pyproject, monkeypatch):
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "9.9.9" if name == "UltraSinger" else "?")
    assert settings_module.read_app_version() == "9.9.9"


def test_without_pyproject_and_metadata_the_version_is_unknown(no_pyproject, monkeypatch):
    def not_installed(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", not_installed)
    assert settings_module.read_app_version() == "unknown"


def test_pyproject_without_a_version_falls_back(monkeypatch, tmp_path):
    bad = tmp_path / "pyproject.toml"
    bad.write_text("[project]\nname = 'x'\n", encoding="utf-8")
    monkeypatch.setattr(settings_module, "PYPROJECT_PATH", str(bad))
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "1.2.3")
    assert settings_module.read_app_version() == "1.2.3"
