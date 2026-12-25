"""The suite must give the same result whatever is in the developer's .env."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import no_local_env  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


class LocalSettingsTests(unittest.TestCase):
    def settings_seen(self, first_line: str) -> dict:
        """Import the config in a scratch copy that has its own made-up .env."""
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("src/demistify/__init__.py", "src/demistify/config.py", "test/no_local_env.py"):
                (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / name, Path(tmp) / name)
            (Path(tmp) / ".env").write_text("SITE_PASSWORD=made-up\nSOME_FUTURE_SETTING=made-up\n")
            code = (
                f"import sys; sys.path[:0] = [{tmp + '/src'!r}, {tmp + '/test'!r}]\n{first_line}\n"
                "import json, os\nfrom demistify import config\nconfig.load_dotenv_file()\n"
                "print(json.dumps({k: v for k, v in os.environ.items() if v == 'made-up'}))"
            )
            done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                                  check=True, timeout=30)
            return json.loads(done.stdout)

    def test_tests_do_not_see_it(self):
        self.assertEqual(self.settings_seen("import no_local_env"), {})

    def test_the_app_still_loads_it(self):
        self.assertEqual(self.settings_seen(""),
                         {"SITE_PASSWORD": "made-up", "SOME_FUTURE_SETTING": "made-up"})

    def test_every_test_file_is_protected(self):
        for path in Path(__file__).parent.glob("test_*.py"):
            with self.subTest(file=path.name):
                text = path.read_text(encoding="utf-8")
                shield = re.search(r"(?m)^import no_local_env\b", text)
                self.assertIsNotNone(shield, "add: import no_local_env")
                app = re.search(r"(?m)^(?:from|import) demistify\b", text)
                if app:
                    self.assertLess(shield.start(), app.start())


if __name__ == "__main__":
    unittest.main()
