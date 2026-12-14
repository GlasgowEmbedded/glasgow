import importlib
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch


def load_tests(loader, tests, pattern):
    # Copy the two halves of the template into an applet package as instructed.
    template = Path(__file__).parents[2] / "examples" / "boilerplate.py"
    applet, test = template.read_text().split("# --- test.py ---")
    with tempfile.TemporaryDirectory() as directory:
        package = Path(directory) / "boilerplate"
        package.mkdir()
        (package / "__init__.py").write_text(applet)
        (package / "test.py").write_text(test)
        with patch.object(sys, "path", [directory, *sys.path]):
            module = importlib.import_module("boilerplate")
            tests.addTests(loader.loadTestsFromTestCase(module.BoilerplateApplet.tests()))

    return tests
