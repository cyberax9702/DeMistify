#!/usr/bin/env python3
"""Invite a tester and email them their code from your Gmail.

    python scripts/add_tester.py "First name" their@email [--spanish]
    python scripts/add_tester.py "Your name" --admin

--admin makes a code for you: enter it as your tester code on the site and you can change or
remove any feedback.

Needs GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env. Without them (or without an
email) the code is only printed. The email address is not stored.
"""
import argparse
import os
import smtplib
from email.message import EmailMessage

from demistify.config import load_dotenv_file
from demistify.feedback import BucketBackend
from demistify.testing import ScenarioTracker

args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
args.add_argument("name")
args.add_argument("email", nargs="?")
args.add_argument("--spanish", action="store_true", help="fluent in Spanish")
args.add_argument("--admin", action="store_true", help="may change and remove any feedback")
a = args.parse_args()
load_dotenv_file()
# The same bucket the deploy script makes
project = os.environ.get("GCP_PROJECT_ID")
bucket = os.environ.get("FEEDBACK_BUCKET") or (project and f"{project}-demistify-feedback")
if not bucket:
    raise SystemExit("Set GCP_PROJECT_ID or FEEDBACK_BUCKET in .env, so the code is saved where the site looks for it.")
tracker = ScenarioTracker(BucketBackend(bucket, "testers"), BucketBackend(bucket, "results"))
code = tracker.invite(a.name, ["en", "es"] if a.spanish else ["en"], admin=a.admin)
print(f"{a.name}: {code}")

sender = os.environ.get("GMAIL_ADDRESS")
app_password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
if not (a.email and sender and app_password):
    print("No email sent: give an email address and set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env.")
    raise SystemExit

message = EmailMessage()
message["From"], message["To"], message["Subject"] = sender, a.email, "Your Demistify tester invite"
message.set_content(f"""Hi {a.name},

Would you help test Demistify? It explains government rules in plain English. It is free.

1. Open https://demistify.app
2. Sign in with any username and this password: {os.environ.get('SITE_PASSWORD', '')}
3. Open the "Test scenarios" tab and enter your tester code: {code}
4. Try each item, then press Pass or Fail.

Please keep the password and your code to yourself. Never type your own personal details.

Thank you!
""")
try:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(message)
    print(f"Invite sent to {a.email}")
except (OSError, smtplib.SMTPException) as exc:
    raise SystemExit(f"Email not sent ({type(exc).__name__}). Send the code above yourself.")
