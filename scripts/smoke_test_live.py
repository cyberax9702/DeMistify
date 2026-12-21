"""Live end-to-end smoke test against Vertex AI Search and Vertex AI Gemini."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from demistify.rag.pipeline import DemistifyPipeline  # noqa: E402


def main() -> int:
    pipeline = DemistifyPipeline()
    question = "What is the California Earned Income Tax Credit (CalEITC) and who generally qualifies?"
    print(f"Testing live pipeline with question: {question}\n")
    result = pipeline.ask(question, jurisdiction="both")
    print(json.dumps(result, indent=2))
    return 0 if result.get("status") == "answered" and result.get("citations") else 1


if __name__ == "__main__":
    raise SystemExit(main())
