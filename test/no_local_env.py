"""Import this before anything from demistify, so tests never see your own settings.

demistify.config reads .env when it is imported. That is right for the app and the scripts, but in
tests it switched on the site password and could point at a real feedback bucket.
"""

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

if "demistify.config" in sys.modules:
    raise RuntimeError("Import no_local_env before anything from demistify")

# Settings exported in the shell would get in the same way
_example = ROOT / ".env.example"
_names = set(re.findall(r"(?m)^(\w+)=", _example.read_text(encoding="utf-8")) if _example.exists() else ())
_names |= {
    "SITE_PASSWORD", "FEEDBACK_BUCKET", "FAQ_CACHE_MAX_ENTRIES", "FAQ_CACHE_TTL_SECONDS",
    "DEMISTIFY_USER_AGENT", "K_SERVICE",
}
for _name in _names:
    os.environ.pop(_name, None)

_before = dict(os.environ)

from demistify import config  # noqa: E402

for _name in set(os.environ) - set(_before):  # whatever .env added, known or not
    del os.environ[_name]

config.load_dotenv_file = lambda *args, **kwargs: {}  # scripts load it again when imported
