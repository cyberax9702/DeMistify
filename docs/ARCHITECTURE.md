# Demistify — System Architecture & Public Launch Blueprint

## 1. Mission & Product Thesis
**Demistify** is a free public-service AI assistant that translates dense, official government publications (IRS tax publications, state tax booklets, federal/state legal guides) into clear, plain-language explanations—**strictly grounded in primary `.gov` documents** and engineered from day one to stay cleanly on the educational side of Unauthorized Practice of Law (UPL) and tax-advice regulations.

---

## 2. High-Level System Architecture

```mermaid
flowchart LR
    User["Citizen / Browser"] --> CDN["Firebase Hosting (Static UI)"]
    CDN --> API["Cloud Run API (FastAPI + Guardrails)"]
    API --> Check["Bot & Rate-Limit Gate (App Check + IP Budget)"]
    Check --> PII["PII Redactor & Intent Classifier"]
    PII --> Cache["Response Cache (Common Gov Qs)"]
    Cache -- "cache miss" --> Search["Vertex AI Search (Discovery Engine)"]
    Search --> GCS["Cloud Storage ($GCS_BUCKET_NAME)"]
    Search --> LLM["GenAI App Builder Answer API / Gemini 3 Flash"]
    LLM --> Verify["Post-Gen Citation & Advice-Tone Verifier"]
    Verify --> User
```

### GCP Resource Topology (Configured via `.env`)
| Resource | Environment Variable | Status |
|---|---|---|
| GCP Project | `GCP_PROJECT_ID` | Active |
| Document Bucket | `GCS_BUCKET_NAME` | Active |
| GenAI App Builder Engine | `DISCOVERY_ENGINE_ID` | Active (`SYNTHESIS_BACKEND=discoveryengine`) |
| Federal Tax Data Store | `DATA_STORE_TAX_FED` (`tax-fed/`) | **6 IRS PDFs indexed** |
| California Tax Data Store | `DATA_STORE_TAX_CA` (`tax-ca/`) | **20 FTB docs indexed (13 PDFs + 7 HTML booklets)** |
| Legal Docs Data Store | `DATA_STORE_LEGAL` (`legal/`) | Ready for curated `.gov` legal guides |

---

## 3. Core Component Design

### A. Ingestion & Provenance Pipeline (`scripts/`, `data/`)
- **Single Source of Truth**: [sources.json](../data/manifests/sources.json) records every publication's issuing agency, jurisdiction, official URL, GCS prefix, and Discovery Engine Data Store ID.
- **Automated Seeding**: [seed_gov_tax_docs.py](../scripts/seed_gov_tax_docs.py) fetches portals that allow automated retrieval (e.g., `irs.gov`).
- **Manual/Local Staging**: [upload_local_docs.py](../scripts/upload_local_docs.py) validates and uploads locally downloaded PDFs (for portals like `ftb.ca.gov` that block automated scrapers) with explicit `.pdf` extension checks, zero-byte rejection, dry-run inspection, and incremental/full indexing modes.
- **Scheduled Freshness**: Monthly **Cloud Scheduler** job configured with an explicit IANA timezone (`America/Los_Angeles`, never static UTC offsets) triggering a Cloud Run Job to check for new tax-year revisions.

### B. Backend API (`src/demistify/`)
- **Runtime**: Python + FastAPI deployed on **Google Cloud Run** (`--min-instances=0`, `--max-instances` capped for cost protection).
- **Zero Static Secrets**: Cloud Run uses a dedicated least-privilege IAM Service Account with only `roles/discoveryengine.viewer` and `roles/aiplatform.user`.
- **Module Layout**:
  - `src/demistify/config.py`: Central typed configuration for GCP resources and data store routing.
  - `src/demistify/guardrails/`: Pre-generation PII scrubber, intent & jurisdiction router, post-generation citation + non-prescriptive tone verifier.
  - `src/demistify/rag/`: Vertex AI Search extractive retrieval + Gemini 2.5 Flash structured JSON generation.
  - `src/demistify/api/`: REST endpoints (`/v1/ask`, `/v1/sources`, `/v1/health`) with streaming support and rate-limiting middleware.

### C. Grounded Retrieval & Synthesis Strategy
1. **Explicit Jurisdiction Selection**: Users choose a domain/jurisdiction (e.g., *US Federal Tax*, *California State Tax*, *Consumer/Tenant Rights*) so retrieval only queries the matching Data Store(s).
2. **Extractive Retrieval First**: Query Vertex AI Search for top-K extractive segments with page/section metadata rather than relying on ungrounded model memory.
3. **Cite-or-Abstain Contract**: Gemini receives only the retrieved official excerpts and must return a structured response:
   - `plain_english_explanation` (8th-grade reading level, conditional phrasing)
   - `key_criteria_and_exceptions`
   - `citations` (Document title, section/page snippet, official `.gov` URL)
   - `effective_scope` (jurisdiction + publication edition/year)
   - `official_help_links` (e.g., IRS Free File, VITA, FTB Help, Legal Aid)
4. **Hard Abstention**: If retrieval confidence is below threshold or the question falls outside indexed publications, Demistify explicitly states *"This isn't covered in the official publications currently indexed"* and links to the relevant `.gov` portal.

---

## 4. Operating Sustainably as a Free Public Service

Free AI apps fail fast if bots or viral spikes burn through API budgets. Build cost ceilings into the architecture before launch:

| Layer | Control | Goal |
|---|---|---|
| **Edge / Bot Defense** | Firebase App Check (reCAPTCHA Enterprise / Turnstile) | Block automated scrapers from hitting LLM endpoints |
| **Rate Limiting** | Per-IP sliding window (e.g., 15 req/min, 60 req/day) + global daily query cap | Prevent single-actor abuse while remaining generous to real humans |
| **Caching** | Normalized FAQ + semantic cache (Firestore or Redis) keyed by `(jurisdiction, normalized_question, corpus_version)` | Serve top repeat public questions (standard deduction, IRA limits, filing deadlines) at near-$0 marginal cost |
| **Model Efficiency** | Gemini 2.5 Flash + bounded context window (`max_output_tokens <= 900`) | High quality plain-language synthesis at a fraction of Pro-tier cost |
| **Hard Billing Guard** | Cloud Run `--max-instances` cap + GCP Billing Budget alerts + automated Pub/Sub kill-switch into read-only FAQ mode | Guarantee you can never receive a runaway cloud bill |

---

## 5. Phased Build & Launch Roadmap

### Phase 1 — Core Grounded Engine & Local MVP
1. Upload the 3 California FTB PDFs via `scripts/upload_local_docs.py` so both `tax-fed/` and `tax-ca/` are indexed.
2. Implement `src/demistify/rag/` (Vertex AI Search client + Gemini grounded synthesis).
3. Implement `src/demistify/guardrails/` (PII detector/redactor, advice-intent router, post-gen citation & prescriptive-language checker).
4. Expose FastAPI `/v1/ask` and `/v1/sources` endpoints and connect a clean, accessible web UI (WCAG AA, mobile-first, plain language).
5. Build a **50+ prompt evaluation & red-team suite** under `test/` covering accuracy, citation fidelity, out-of-scope abstention, PII rejection, and UPL/tax-advice traps.

### Phase 2 — Staging, Hardening & Legal/Domain Review
1. Deploy backend to Cloud Run and frontend to Firebase Hosting.
2. Enable App Check, per-IP rate limiting, response caching, and GCP billing alerts.
3. Publish clear **Terms of Use**, **Educational Disclaimer**, **Privacy Policy (No PII Retention)**, and a **Sources & Freshness** transparency page.
4. Have a tax professional (CPA/EA) and/or civic-tech attorney review disclaimers and red-team transcripts before opening to the public.

### Phase 3 — Public Launch & Corpus Expansion
1. Soft-launch with a public "Report an inaccurate citation" feedback loop.
2. Expand `legal/` data store with high-impact, plain-text-friendly federal/state public guides (e.g., CFPB consumer guides, EEOC workplace rights, HUD/CA tenant handbooks, SSA retirement/Medicare guides).
3. Activate monthly scheduled document-freshness checks (`America/Los_Angeles`) with versioned corpus changelogs.
