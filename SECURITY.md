# Security & Privacy Policy

## Privacy Architecture
Demistify is built so personal data stays on the user's own device:
- Personal scratchpads, saved explanations, and checklists are stored exclusively in browser `localStorage`.
- Both the browser (`public/assets/pii.js`) and the backend (`src/demistify/guardrails/pii.py`) use the same rules to block high-risk identifiers (SSNs, ITINs, EINs, immigration, passport and license numbers, bank/card numbers) and to remove phone numbers, emails, birth dates and street addresses before cloud inference. Both are tested against `test/pii_examples.json`. No filter catches everything, so the site also asks people to leave these out.
- `/v1/ask` sets `Cache-Control: no-store` and never logs questions. Error logs hold only the kind of error. The short-lived answer cache stores a keyed hash in place of the question.
- Questions are sent to Google Cloud to find the answer. The app turns off its own access log, but Cloud Run always writes a request log with the visitor's IP address, time and page (never the question, which is in the request body). Google keeps it for 30 days by default. The project owner can stop storing it with an exclusion filter on the `_Default` log sink.

- Feedback is different: posts are saved in a private storage bucket. Each browser keeps a random code, the server stores only a hash of it, and only that browser or the site owner can change or remove a post. Removing one deletes its earlier versions too. Vote and visitor limits keep addresses in memory only.

## Reporting a Vulnerability or Guardrail Bypass
If you discover:
- A way to bypass PII detection or cause user data leakage,
- A prompt-injection bypass that causes Demistify to output ungrounded legal/tax advice or fabricated citations, or
- Any exposed credentials or infrastructure issue,

please open a private security advisory on GitHub (or contact the repository maintainers privately) rather than posting an exploit publicly.

## Never Commit Secrets
Do not commit `.env`, Google Cloud Application Default Credentials, service account keys, or private GCP project identifiers to pull requests.
