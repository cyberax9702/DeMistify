"""Keep tests independent of the developer's local .env."""

import os

# config.py only fills variables that are unset, so an empty value wins over .env
os.environ["SITE_PASSWORD"] = ""
os.environ["TAX_YEARS"] = ""
