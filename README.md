# Demistify

**An open-source, privacy-first public-service AI translator that turns dense, official government rules into plain English — with primary-source citations and built-in legal guardrails.**

> **Educational Information Only:** Demistify explains published government documents so everyday people can understand and act on official rules. It is **not** a lawyer, CPA, enrolled agent, or government agency, and does not provide personalized legal or tax advice.

---

## Why Demistify Exists

Government tax codes, benefits handbooks, and legal regulations are written in convoluted bureaucratic prose — forcing ordinary people to either guess or pay for experts just to understand public rules.

Demistify is designed around four civic-tech principles:
1. **Your Data Stays On Your Device**: No accounts, no tracking cookies, no database of user questions. Personal notes, saved explanations, and interactive checklists live strictly in browser `localStorage`, and an on-device + server-side PII shield stops SSNs, ITINs, EINs, and bank/card numbers before they ever leave your browser.
2. **Primary `.gov` Sources Only (Cite or Abstain)**: Answers are strictly grounded in indexed official government documents (**US Federal IRS** and **California FTB** taxes, plus `legal/` guides on California housing, hospital bills, CalFresh and Medi-Cal (with the 2027 work rules), unemployment and paid leave, plus debt collection, scams, identity theft, credit reports and workplace rights).
3. **Plain English Without the Mumbo Jumbo**: Every answer returns a **Short Answer**, **Step-by-Step Breakdown**, **Jargon Translator**, **Watch Out For**, **Private Action Checklist**, **Official Citations**, and links to **Free Official Human Help** (IRS Free File, VITA/TCE, FTB CalFile, Taxpayer Advocate Service, LawHelp.org).
4. **Extensible Across States, Domains & Nations**: Add a new US state, legal guide, or country via [data/manifests/sources.json](data/manifests/sources.json) + environment variables — no core Python rewrites required.

---

## Project Structure

```text
├── .github/workflows/ci.yml   # Automated GitHub Actions test suite
├── data/
│   ├── manifests/sources.json # Dynamic Jurisdiction Pack registry (.gov sources)
│   └── raw/                   # Local staging folders (gitignored binaries)
├── docs/
│   ├── ARCHITECTURE.md        # System design, cost ceilings & launch blueprint
│   └── LEGAL_GUARDRAILS.md    # UPL, Circular 230, PII & citation verification design
├── public/                    # Accessible, local-first plain-English web UI
├── scripts/
│   ├── seed_gov_tax_docs.py   # Automated downloader -> GCS -> Discovery Engine
│   ├── load_tax_editions.py   # The same IRS guides, kept apart by tax year
│   ├── seed_gov_legal_docs.py # Same for everyday legal guides (--check changes nothing)
│   ├── upload_local_docs.py   # Validated local PDF/HTML uploader -> Discovery Engine
│   └── smoke_test_live.py     # End-to-end live GCP verification
├── src/demistify/
│   ├── config.py              # .env + dynamic Jurisdiction Pack loader
│   ├── guardrails/            # PII shield, crisis lines & legal/UPL boundaries
│   ├── rag/                   # Discovery Engine Answer API & Vertex Gemini backends
│   └── api/app.py             # Stateless FastAPI server + rate limiter
├── test/                      # Offline unit, contract & adversarial guardrail tests
├── Dockerfile                 # Non-root container ready for Google Cloud Run
├── CONTRIBUTING.md            # Guide for adding new states, domains, or nations
├── SECURITY.md                # Privacy guarantees & vulnerability reporting
└── LICENSE                    # GNU AGPL v3.0
```

---

## Quickstart (Run Locally in 3 Minutes)

### 1. Clone & Install
```bash
git clone https://github.com/cyberax9702/DeMistify.git
cd DeMistify
uv venv .venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

### 2. Configure Your Google Cloud Project
```bash
cp .env.example .env
# Edit .env with your own GCP_PROJECT_ID, GCS_BUCKET_NAME, DISCOVERY_ENGINE_ID,
# and DATA_STORE_* IDs. Never commit .env!
gcloud auth application-default login
```

By default, `SYNTHESIS_BACKEND=discoveryengine` runs **100% inside Google Cloud GenAI App Builder (Discovery Engine)** so both retrieval and plain-English synthesis can run inside GenAI App Builder trial credits. Set `SYNTHESIS_BACKEND=vertex_gemini` to use hybrid Discovery Engine Search + Vertex AI Gemini.

### 3. Seed Official Documents
```bash
# Auto-download & index official IRS publications (the current edition of each)
python scripts/seed_gov_tax_docs.py

# Or keep each tax year apart, so a question about 2024 gets the 2024 rules. This makes its own data store:
# put its ID in DATA_STORE_TAX_FED and the years in TAX_YEARS in .env
PYTHONPATH=src python scripts/load_tax_editions.py --store your-tax-editions-store --engine your-engine-id

# Everyday legal guides: housing, debt, scams, medical bills, benefits, Medi-Cal, work
python scripts/seed_gov_legal_docs.py --check   # downloads and checks only
python scripts/seed_gov_legal_docs.py

# Or upload locally downloaded PDFs / HTML booklets (e.g., California FTB)
python scripts/upload_local_docs.py --prefix tax-ca/ --local-dir data/raw/tax-ca --dry-run
python scripts/upload_local_docs.py --prefix tax-ca/ --local-dir data/raw/tax-ca --mode incremental

# See how old each guide is, and what is indexed but no longer listed
python scripts/seed_gov_legal_docs.py --dates
python scripts/seed_gov_legal_docs.py --remove-unlisted --dry-run
```

### 4. Test & Launch
```bash
# Run all offline unit, PII, UPL guardrail & API contract tests
python -m unittest discover -s test -v

# Start the local web app at http://127.0.0.1:8080
.venv/bin/uvicorn demistify.api.app:app --app-dir src --host 127.0.0.1 --port 8080
```

---

## Deploy to Google Cloud Run (Free-Tier / Scale-to-Zero Friendly)

Set `SITE_PASSWORD` in `.env`, then:

```bash
./scripts/deploy_cloud_run.sh
```

The script puts the new version at a separate address, runs `scripts/check_live.py` against it, and only then sends visitors to it. If a check fails, visitors keep the old version. The very first deploy has no old version, so it is live at once: do that one with a password, never with `SITE_PUBLIC=true`.

**The site needs a password.** On a server it refuses to start without `SITE_PASSWORD`, unless `SITE_PUBLIC=true` says the site is meant to be open. Before you set that:

1. Set a [budget alert](https://console.cloud.google.com/billing/budgets) for the project.
2. Check the daily limits in `.env` (`DAILY_SEARCH_LIMIT`, `DAILY_SEARCHES_PER_VISITOR`).
3. Finish the Spanish review in [docs/SPANISH_REVIEW.md](docs/SPANISH_REVIEW.md).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for what limits the cost today and what is still planned.

---

## Contributing New States, Legal Domains, or Nations

We welcome contributors! See [CONTRIBUTING.md](CONTRIBUTING.md) for how to submit a new **Jurisdiction Pack** in [data/manifests/sources.json](data/manifests/sources.json) with primary `.gov` publications and red-team guardrail tests.

## License

Licensed under the [GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE). If you run a modified version as a public network service, you must share your source modifications under the same license.
