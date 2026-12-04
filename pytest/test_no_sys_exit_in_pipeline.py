"""The pipeline raises errors (modules/errors.py) instead of ending the
process: only main() calls sys.exit."""

import ast
import os
import unittest

_SRC = os.path.join(os.path.dirname(__file__), "..", "src")
PIPELINE_FILES = (
    "UltraSinger.py",
    os.path.join("modules", "lyrics_sources.py"),
    os.path.join("modules", "lyrics_placement.py"),
    os.path.join("modules", "post_processing.py"),
)


def _exits_outside_main(path: str) -> list[int]:
    """Line numbers of the sys.exit()/exit()/quit() calls outside main()."""
    with open(path, encoding="utf-8") as source:
        tree = ast.parse(source.read())
    found = []

    def visit(node, in_main):
        if isinstance(node, ast.FunctionDef):
            in_main = in_main or (node.name == "main" and isinstance(node, ast.FunctionDef))
        if isinstance(node, ast.Call) and not in_main:
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == "exit"
                    and isinstance(func.value, ast.Name) and func.value.id == "sys") \
                    or (isinstance(func, ast.Name) and func.id in ("exit", "quit")):
                found.append(node.lineno)
        for child in ast.iter_child_nodes(node):
            visit(child, in_main)

    visit(tree, False)
    return found


class TestNoSysExitInPipeline(unittest.TestCase):
    def test_only_main_ends_the_process(self):
        for name in PIPELINE_FILES:
            with self.subTest(file=name):
                self.assertEqual(_exits_outside_main(os.path.join(_SRC, name)), [])

    def test_the_check_finds_an_exit(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "m.py")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("import sys\n\ndef main():\n    sys.exit()\n\ndef run():\n    sys.exit(1)\n")
            self.assertEqual(_exits_outside_main(path), [7])
