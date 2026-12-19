"""Every source file is type checked (pyproject.toml, [tool.mypy] files)
unless it is old code, from before the type checking (T5)."""

import os
import shutil
import subprocess
import tomllib
import unittest

import pytest

_ROOT = os.path.join(os.path.dirname(__file__), "..")
_OLD_FILES = os.path.join(os.path.dirname(__file__), "fixtures", "files_before_type_checking.txt")


def _checked_files() -> set[str]:
    with open(os.path.join(_ROOT, "pyproject.toml"), "rb") as pyproject:
        return set(tomllib.load(pyproject)["tool"]["mypy"]["files"])


def _old_files() -> set[str]:
    with open(_OLD_FILES, encoding="utf-8") as old:
        return {line.strip() for line in old if line.strip()}


def _source_files() -> set[str]:
    out = subprocess.run(["git", "ls-files", "src/*.py", "tools/*.py"], cwd=_ROOT,
                         capture_output=True, text=True, check=True)
    return set(out.stdout.split())


@pytest.mark.skipif(shutil.which("git") is None, reason="the source files are listed by git")
class TypeCheckedFilesTest(unittest.TestCase):
    def test_new_files_are_type_checked(self):
        """A file added to src/ or tools/ goes into [tool.mypy] files of pyproject.toml."""
        unchecked = _source_files() - _checked_files() - _old_files()
        self.assertEqual(set(), unchecked,
                         "add these files to [tool.mypy] files in pyproject.toml (and make mypy pass)")

    def test_lists_name_existing_files(self):
        """A file that is moved or deleted leaves both lists, so the old list only shrinks."""
        sources = _source_files()
        self.assertEqual(set(), _checked_files() - sources, "remove these from [tool.mypy] files in pyproject.toml")
        self.assertEqual(set(), _old_files() - sources, "remove these from the list of old files")

    def test_no_file_in_both_lists(self):
        """A file that is type checked now leaves the list of old files."""
        self.assertEqual(set(), _checked_files() & _old_files(), "remove these from the list of old files")


if __name__ == "__main__":
    unittest.main()
