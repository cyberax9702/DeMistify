# Security & Privacy Policy

## Privacy Architecture
Demistify is built so personal data stays on the user's own device:
- Personal scratchpads, saved explanations, and checklists are stored exclusively in browser `localStorage`.
- Both the browser (`public/assets/app.js`) and the backend (`src/demistify/guardrails/pii.py`) scan for high-risk personal identifiers (SSNs, ITINs, EINs, bank/card numbers) and block them before cloud inference.
- `/v1/ask` is stateless, sets `Cache-Control: no-store`, and never logs user prompts.

## Reporting a Vulnerability or Guardrail Bypass
If you discover:
- A way to bypass PII detection or cause user data leakage,
- A prompt-injection bypass that causes Demistify to output ungrounded legal/tax advice or fabricated citations, or
- Any exposed credentials or infrastructure issue,

please open a private security advisory on GitHub (or contact the repository maintainers privately) rather than posting an exploit publicly.

## Never Commit Secrets
Do not commit `.env`, Google Cloud Application Default Credentials, service account keys, or private GCP project identifiers to pull requests.
