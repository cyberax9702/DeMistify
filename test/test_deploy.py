"""The deploy script, run for real against a stand-in for Google's command line tool."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import no_local_env  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
CANDIDATE = "https://candidate---demistify-x.a.run.app"
GCLOUD = f"""#!/usr/bin/env bash
echo "$*" >> "$LOG"
case "$*" in
  *"secrets versions add"*) cat >/dev/null; echo "projects/1/secrets/s/versions/7" ;;
  *"secrets create"*) cat >/dev/null ;;
  *"run services describe"*"--format=json"*)
    echo '{{"status":{{"traffic":[{{"percent":100}},{{"tag":"candidate","url":"{CANDIDATE}"}}]}}}}' ;;
  *"run services list"*) [[ -z "${{LIST_FAILS:-}}" ]] || exit 1; [[ -n "${{FIRST_DEPLOY:-}}" ]] || echo demistify ;;
esac
"""
PYTHON = f"""#!/usr/bin/env bash
if [[ "$1" == "-c" ]]; then exec {shutil.which("python3")} "$@"; fi
echo "CHECK ${{@: -1}} password=${{SITE_PASSWORD}}" >> "$LOG"
exit "${{CHECK_RESULT:-0}}"
"""
SETTINGS = "\n".join(f"{name}=made-up" for name in (
    "GCP_PROJECT_ID", "GCS_BUCKET_NAME", "DISCOVERY_ENGINE_ID", "DATA_STORE_TAX_FED", "DATA_STORE_TAX_CA",
    "DATA_STORE_LEGAL", "DATA_STORE_LEGAL_ES"))


@unittest.skipUnless(shutil.which("bash"), "needs bash")
class Deploy(unittest.TestCase):
    def deploy(self, settings="SITE_PASSWORD=long-made-up-password", **env):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("scripts", "bin", ".venv/bin"):
                (root / folder).mkdir(parents=True)
            shutil.copy(ROOT / "scripts/deploy_cloud_run.sh", root / "scripts")
            (root / ".env").write_text(f"{SETTINGS}\n{settings}\n")
            for name, text in (("bin/gcloud", GCLOUD), (".venv/bin/python", PYTHON)):
                (root / name).write_text(text)
                (root / name).chmod(0o755)
            log = root / "log"
            log.touch()
            done = subprocess.run(
                ["bash", str(root / "scripts/deploy_cloud_run.sh")], capture_output=True, text=True, timeout=30,
                env={"PATH": f"{root / 'bin'}:{os.environ['PATH']}", "LOG": str(log), "HOME": tmp, **env})
            return done, log.read_text().splitlines()

    @staticmethod
    def step(lines, text):
        return next((i for i, line in enumerate(lines) if text in line), None)

    def test_visitors_are_switched_only_after_the_checks(self):
        done, lines = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        deploy, check, switch = (self.step(lines, t) for t in ("run deploy", "CHECK", "update-traffic"))
        self.assertLess(deploy, check)
        self.assertLess(check, switch)
        self.assertIn("--no-traffic", lines[deploy])
        self.assertIn("SITE_PASSWORD=demistify-site-password:7", lines[deploy])
        self.assertIn(CANDIDATE, lines[check])
        self.assertIn("--to-latest", lines[switch])

    def test_a_failed_check_leaves_visitors_on_the_old_version(self):
        done, lines = self.deploy(CHECK_RESULT="1")
        self.assertEqual(done.returncode, 1)
        self.assertIsNone(self.step(lines, "update-traffic"))
        self.assertIn("still see the old version", done.stderr)

    def test_the_first_deploy_works_too(self):
        done, lines = self.deploy(FIRST_DEPLOY="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("--no-traffic", lines[self.step(lines, "run deploy")])
        failed, _ = self.deploy(FIRST_DEPLOY="1", CHECK_RESULT="1")
        self.assertIn("already live", failed.stderr)

    def test_the_first_deploy_is_never_public(self):
        done, lines = self.deploy("SITE_PUBLIC=true", FIRST_DEPLOY="1")
        self.assertEqual(done.returncode, 1)
        self.assertIsNone(self.step(lines, "run deploy"))
        self.assertIn("never been deployed", done.stderr)

    def test_a_failed_look_up_is_not_taken_for_a_first_deploy(self):
        done, lines = self.deploy(LIST_FAILS="1")
        self.assertNotEqual(done.returncode, 0)
        self.assertIsNone(self.step(lines, "run deploy"))

    def test_removed_posts_do_not_stay_and_settings_reach_the_site(self):
        _, lines = self.deploy("SITE_PASSWORD=long-made-up-password\nDAILY_SEARCH_LIMIT=77\nDAILY_SEARCHES_PER_VISITOR=8")
        self.assertIsNotNone(self.step(lines, "--clear-soft-delete"))
        deploy = lines[self.step(lines, "run deploy")]
        for setting in ("DAILY_SEARCH_LIMIT=77", "DAILY_SEARCHES_PER_VISITOR=8", "SHOW_TESTER_TABS=false"):
            self.assertIn(setting, deploy)

    def test_no_password_stops_the_deploy_unless_the_site_is_public(self):
        for settings in ("", "SITE_PUBLIC=yes"):
            done, lines = self.deploy(settings)
            self.assertEqual((done.returncode, lines), (1, []))
            self.assertIn("SITE_PASSWORD", done.stderr)
        done, lines = self.deploy("SITE_PUBLIC=true\nSITE_PASSWORD=left-over")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("--clear-secrets", lines[self.step(lines, "run deploy")])
        self.assertIn("SITE_PUBLIC=true", lines[self.step(lines, "run deploy")])
        self.assertTrue(lines[self.step(lines, "CHECK")].endswith("password="))
        self.assertIn("budget alert", done.stdout)

    def test_the_password_is_never_on_a_command_line(self):
        _, lines = self.deploy()
        self.assertNotIn("long-made-up-password", "\n".join(line for line in lines if not line.startswith("CHECK")))


class Pinned(unittest.TestCase):
    def test_the_site_and_the_tests_use_the_same_exact_packages(self):
        def pins(name):
            lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
            return {line.split()[0] for line in lines if line and line[0] not in " #"}

        site, tests = pins("requirements.lock"), pins("requirements-dev.lock")
        self.assertTrue(all("==" in p for p in site))
        self.assertLessEqual(site, tests)
        for file, lock in (("Dockerfile", "requirements.lock"), (".github/workflows/ci.yml", "requirements-dev.lock")):
            self.assertIn(f"--require-hashes -r {lock}", (ROOT / file).read_text(encoding="utf-8"))

    def test_the_readme_does_not_show_an_open_deploy(self):
        self.assertNotIn("gcloud run deploy", (ROOT / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
