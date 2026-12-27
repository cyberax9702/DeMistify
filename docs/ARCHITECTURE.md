# Demistify — System Architecture & Public Launch Blueprint

## 1. Mission & Product Thesis
**Demistify** is a free public-service AI assistant that translates dense, official government publications (IRS tax publications, state tax booklets, federal/state legal guides) into clear, plain-language explanations—**strictly grounded in primary `.gov` documents** and engineered from day one to stay cleanly on the educational side of Unauthorized Practice of Law (UPL) and tax-advice regulations.

---

## 2. How It Works

The browser removes personal numbers, then sends the question to a FastAPI app on **Google Cloud Run**. The app applies, in order:

1. Site password (when set) and per-visitor rate limit.
2. A short-lived cache of general answers.
3. Crisis check. A suicide risk gets crisis lines and no generated answer.
4. Personal-data removal, then the language check (English and Spanish are answered).
5. Safety and scope rules: fraud, place, immigration status, tax year.
6. **Vertex AI Search** (Answer API) over official documents held in Cloud Storage.
7. Citation, tax-year and dollar-figure checks. If they fail, the app abstains and links to official portals.
8. Advice is reworded as general rules, and hotlines are added for someone in danger.

---

## 3. Components

### Documents (`scripts/`, `data/`)
- [sources.json](../data/manifests/sources.json) lists each publication: title, official URL, folder and data store. [tax_fed_editions.json](../data/manifests/tax_fed_editions.json) lists federal guides by tax year.
- [seed_gov_legal_docs.py](../scripts/seed_gov_legal_docs.py), [seed_gov_tax_docs.py](../scripts/seed_gov_tax_docs.py) and [load_tax_editions.py](../scripts/load_tax_editions.py) download and index. [upload_local_docs.py](../scripts/upload_local_docs.py) takes files saved by hand.
- Legal guides and hand-saved files pass the checks in `src/demistify/source_checks.py`.
- Refreshing is run by hand. There is no scheduled job.

### App (`src/demistify/`)
- `api/app.py`: routes, password, limits, cache. `limits.py`: cost ceilings.
- `guardrails/`: crisis, fraud, personal data, advice boundary, immigration (Spanish).
- `topics.py`, `places.py`, `tax_year.py`, `language.py`, `spanish.py`: scope.
- `rag/`: the question pipeline, the Answer API client, and an alternative search plus Gemini backend (`SYNTHESIS_BACKEND=vertex_gemini`).
- `feedback.py`, `testing.py`: tester feedback and scenario sign-off.
- Routes: `/v1/ask`, `/v1/sources`, `/v1/health`, and tester-only `/v1/feedback` and `/v1/results`.
- The service runs as its own account with search access and read/write on the feedback bucket.

### Testing and release
- `python -m unittest discover -s test` runs offline. GitHub CI runs it on pushes and pull requests to `main`.
- [deploy_cloud_run.sh](../scripts/deploy_cloud_run.sh) checks the new version with [check_live.py](../scripts/check_live.py) before visitors are moved to it.
- Invited testers record pass or fail on the site's Test scenarios tab.

---

## 4. Operating Sustainably as a Free Public Service

Free AI apps fail fast if bots or viral spikes burn through API budgets. Build cost ceilings into the architecture before launch:

**In the code today** (`src/demistify/limits.py`, `src/demistify/api/app.py`):

| Control | Limit | Setting |
|---|---|---|
| Paid Google calls for one question, retries included | 3 calls and 45 seconds | `CALLS_PER_QUESTION` in `limits.py` |
| Paid Google calls for the whole site in a UTC day, counted across servers in the feedback bucket | 1,000 | `DAILY_SEARCH_LIMIT` |
| Questions from one address, counted on each server | 15 a minute | `RATE_LIMIT_PER_MINUTE` |
| Paid Google calls caused by one address, counted on each server | 60 in 24 hours, so at most 180 on 3 servers | `DAILY_SEARCHES_PER_VISITOR` |
| Repeat questions | Answered from memory for an hour, at no cost | `FAQ_CACHE_TTL_SECONDS` |
| Servers | 3 at most | `--max-instances` in `deploy_cloud_run.sh` |

People behind one shared address, such as a library, share its limit. Crisis lines always show, whatever limit is reached.

**Planned, not built:** a bot check (Firebase App Check or Turnstile), a shared cache, and an automatic cutoff when a billing budget is reached. **Set a Google Cloud budget alert by hand before the site goes public.** An alert only sends an email. The daily limit is what stops the spending. It is firm while storage works. During a storage outage each server that starts may make a tenth of it on its own.

---

## 5. Roadmap

**Done:** grounded answers with citations, federal and California tax, everyday legal guides in English and Spanish, crisis lines, cost limits, tester feedback.

**Before a public launch:** budget alert, fluent review of Spanish wording ([SPANISH_REVIEW.md](SPANISH_REVIEW.md)), a set of verified questions to measure accuracy, terms of use and privacy pages, professional review of disclaimers.

**Later:** scheduled document freshness checks, more topics and states.
