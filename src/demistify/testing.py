"""Scenario sign-off: invited testers record pass or fail against each scenario.

A scenario is passed after PASSES_NEEDED different testers pass it and nobody has
failed it. A fail stays until the scenario's ``rev`` is raised (after a fix or any
change to the feature), which starts the count again.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from demistify.feedback import _clean

PASSES_NEEDED = 3
SCENARIOS_FILE = Path(__file__).resolve().parents[2] / "public" / "assets" / "scenarios.json"


def _key(code: str) -> str:
    return hashlib.sha256(code.strip().lower().encode()).hexdigest()


class ScenarioTracker:
    def __init__(self, testers: Any, results: Any, scenarios_file: Path = SCENARIOS_FILE) -> None:
        self.testers, self.results = testers, results
        self.scenarios = (
            json.loads(scenarios_file.read_text(encoding="utf-8")) if scenarios_file.exists() else []
        )

    def invite(self, name: str, languages: List[str], *, admin: bool = False) -> str:
        """Create a tester and return their code. Only a hash of the code is kept."""
        code = secrets.token_hex(5)
        self.testers.write(_key(code), json.dumps(
            {"name": name, "languages": languages, **({"admin": True} if admin else {})}))
        return code

    def tester(self, code: str) -> Optional[Dict[str, Any]]:
        raw = self.testers.read(_key(code))
        return json.loads(raw) if raw else None

    def status(self) -> Dict[str, Dict[str, Any]]:
        records = [json.loads(raw) for raw in self.results.read_all()]
        out = {}
        for s in self.scenarios:
            current = [r for r in records if r["scenario"] == s["id"] and r["rev"] == s["rev"]]
            passes = sum(1 for r in current if r["verdict"] == "pass")
            fails = [{"name": r["name"], "note": r["note"]} for r in current if r["verdict"] == "fail"]
            state = ("failed" if fails else "passed" if passes >= PASSES_NEEDED
                     else "review" if passes else "untested")
            out[s["id"]] = {"state": state, "passes": passes, "needed": PASSES_NEEDED, "fails": fails}
        return out

    def record(self, *, code: str, scenario: str, verdict: str, note: str = "") -> None:
        tester = self.tester(code)
        if tester is None:
            raise PermissionError("That tester code is not recognized.")
        found = next((s for s in self.scenarios if s["id"] == scenario), None)
        if found is None:
            raise ValueError("Unknown scenario.")
        if found.get("lang") and found["lang"] not in tester["languages"]:
            raise PermissionError("This one needs a reviewer who is fluent in that language.")
        if verdict == "fail" and not note.strip():
            raise ValueError("Please say what went wrong.")
        key = f"{scenario}-{found['rev']}-{_key(code)[:16]}"
        raw = self.results.read(key)
        if raw and json.loads(raw)["verdict"] == "fail":
            return  # a fail stays until the scenario is fixed and its rev raised
        self.results.write(key, json.dumps({
            "scenario": scenario, "rev": found["rev"], "verdict": verdict,
            "name": tester["name"], "note": _clean(note), "at": time.time()}))
