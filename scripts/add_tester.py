#!/usr/bin/env python3
"""Invite a tester: python scripts/add_tester.py "First name" [--spanish]. Prints their code once."""
import argparse
import os

from demistify.config import load_dotenv_file
from demistify.feedback import BucketBackend
from demistify.testing import ScenarioTracker

args = argparse.ArgumentParser(description=__doc__)
args.add_argument("name")
args.add_argument("--spanish", action="store_true", help="fluent in Spanish")
a = args.parse_args()
load_dotenv_file()
bucket = os.environ.get("FEEDBACK_BUCKET") or "gv-mutation-e6d172-demistify-feedback"
tracker = ScenarioTracker(BucketBackend(bucket, "testers"), BucketBackend(bucket, "results"))
print(f"{a.name}: {tracker.invite(a.name, ['en', 'es'] if a.spanish else ['en'])}")
