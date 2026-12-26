# Contributing to Demistify

Thank you for helping make complex government rules understandable and actionable for everyday people!

## Core Principles (Non-Negotiable for Every PR)

1. **Privacy-First / On-Device by Default**: Never add analytics trackers, third-party cookies, user accounts, or server-side storage of user questions or personal checklists.
2. **Primary Official Sources Only**: Every indexed document MUST come from an official government publisher (`.gov`, `.ca.gov`, `.gov.uk`, `.gc.ca`, etc.) — never blogs, forums, or unofficial summaries.
3. **Educational Safe Harbor (No Personalized Legal/Tax Advice)**: Answers must translate general published rules in plain English, cite exact official passages, abstain when unindexed, and link to free official human help.
4. **Plain Language First**: Aim for ~8th-grade reading level and unpack every legal/tax term in the Jargon Translator.

---

## How to Add a New State, Domain, or Country

Demistify uses a **Manifest-Driven Jurisdiction Pack** model in [data/manifests/sources.json](data/manifests/sources.json):

1. **Create a collection entry** in `data/manifests/sources.json` specifying:
   - `prefix` (e.g., `tax-ny/`, `legal-housing-ca/`, `uk-hmrc-income/`)
   - `jurisdiction` (ISO-style code, e.g., `US-NY`, `UK`, `CA-ON`)
   - `agency` (official government body)
   - `documents` (list of official `.pdf` / `.html` publications with titles and official URLs)
2. **Stage & index official documents** in your own Google Cloud project:
   - Configure `.env` from `.env.example` with your own GCP Project ID, GCS Bucket, and Vertex AI Search Data Store IDs.
   - Give every `.html` document an `expect_text`: a short phrase from the page itself, so an error page or a different page is refused. Give tax documents a `tax_year`.
   - Run `.venv/bin/python scripts/upload_local_docs.py --prefix <prefix> --local-dir data/raw/<folder> --dry-run` to validate before uploading. Saved files get the same checks as downloads.
3. **Add Red-Team & Guardrail Tests**:
   - Start each test file with `import no_local_env`, before anything from `demistify`, so your own `.env` never affects the tests.
   - Add at least 5 test cases in `test/` covering common everyday questions, personalized-advice reframing, out-of-scope abstention, and jurisdiction-specific free help links.
4. **Run the Full Test Suite Locally**:
   ```bash
   .venv/bin/python -m unittest discover -s test -v
   ```

5. **Refusing or helping**: if a question about cheating is judged wrongly, add it to `test/fraud_examples.json` first, then change `src/demistify/guardrails/fraud.py`.

### Updating packages

`requirements.lock` holds the exact versions the site runs and `requirements-dev.lock` the ones the tests run with. After changing `pyproject.toml`, or to take updates (add `--upgrade`), run both, then the tests:

```bash
uv pip compile pyproject.toml --python-version 3.12 --generate-hashes -o requirements.lock
uv pip compile pyproject.toml --extra dev -c requirements.lock --python-version 3.12 --generate-hashes -o requirements-dev.lock
```

---

## Security & Repo Hygiene Before Opening a PR

- **Never commit** `.env`, GCP service account JSON keys, downloaded `.pdf`/`.html` binaries, or personal tax/legal data.
- Keep all code passing GitHub Actions CI (`test/` must pass 100% offline with mocked cloud clients).
