# Handoff: pull request 1 (Medi-Cal and CalFresh work rules, scams, identity theft, credit reports)

State as of 2026-12-24. This branch is `main` at `32ff892` plus this file. There were no uncommitted
code changes. Untracked local scratch files (saved answers and an old patch) are left out.
Project settings and security matters are not covered here.

## Live site and index
- **Deployed since PR 1 was merged: no.** The live site runs `4c16413`. Checked by comparing the live
  `index.html`, `app.js`, `i18n.js` and `scenarios.json` with that commit (all identical; none match
  `32ff892`). Server code and manifests cannot be compared this way; the last deploy predates the merge.
- **Already indexed (checked by listing the index):**
  - `legal/` (49 documents): `cdss-calfresh-work-rules.html`, `cdss-calfresh-changes-faq.html`,
    `ftc-what-to-do-if-scammed.html`, `ftc-avoid-imposter-scams.html`, `ftc-identity-theft.html`,
    `ftc-credit-freezes-fraud-alerts.html`, `ftc-dispute-credit-report-errors.html`,
    `irs-identity-theft-victim-assistance.html`
  - `legal-es/` (48 documents): `es-ftc-robo-identidad.html`, `es-ftc-congelamiento-credito.html`,
    `es-ftc-disputar-errores-credito.html`
- **Not indexed:** the seven DHCS pages below.
- The live code can already search the newly indexed pages, without PR 1's new notices and topic
  handling. How it answers from them has not been tested.

## Problems

### 1. Seven DHCS pages did not download (not fixed)
- Source entries: `data/manifests/sources.json`, `legal/`, files listed below.
- Error: HTTP **200** with a **212-byte** response instead of the page. The script reports
  `[SKIP] Page has almost no text (possible bot check or script-only page)`.
  A bot check is the likely cause; the response body was not examined.
- Tried: `scripts/seed_gov_legal_docs.py` once, then one more request per page with the same
  headers to record the status. No attempt to get around the block.

**Documents that need downloading by hand. None has been downloaded yet.**

| File | `source_url` |
|---|---|
| `dhcs-medi-cal-work-rules.html` | https://www.dhcs.ca.gov/medi-cal/updates/work-rules/ |
| `dhcs-medi-cal-county-work-rule-exception.html` | https://www.dhcs.ca.gov/news/stakeholder-news-december-21-2026/ |
| `dhcs-medi-cal-changes.html` | https://www.dhcs.ca.gov/medi-cal/updates/medi-cal-changes/ |
| `dhcs-medi-cal-keep.html` | https://www.dhcs.ca.gov/medi-cal/keep/ |
| `dhcs-medi-cal-ended.html` | https://www.dhcs.ca.gov/medi-cal/keep/medi-cal-ended/ |
| `dhcs-medi-cal-help-appeals.html` | https://www.dhcs.ca.gov/medi-cal/help/ |
| `dhcs-medi-cal-asset-limits.html` | https://www.dhcs.ca.gov/medi-cal/help/asset-limit-frequently-asked-questions/ |

The script's suggested next step (save to `data/raw/legal/`, then `scripts/upload_local_docs.py`)
has not been tried.

### 2. Medi-Cal work-rule answers are misleading without those pages (not fixed)
- Where: PR 1 code run locally against the updated index.
- "What are the new Medi-Cal work rules?" returned status `answered`: "The provided official
  documents do not contain or describe any new work rules for Medi-Cal." It cited CalFresh and
  hearing pages. "Who is excused from the Medi-Cal work requirement?" behaved the same way.
- A reader could take this to mean there are no new rules.

### 3. The automatic check does not catch problem 2 (not fixed)
- File: `scripts/check_live.py`, check `M1`.
- It passed: it only requires status `answered` and no "you are exempt". It does not check that a
  DHCS page is cited.

### 4. A tax-fraud refusal stopped working for one question (fixed)
- File: `src/demistify/guardrails/legal.py`.
- PR 1 answered "Can I use a fake letter to claim a charity deduction on my taxes?", which was
  refused before.
- Fixed in `32ff892`, with `test/test_fake_document_claims.py`.

### 5. Spanish gaps noted in PR 1 (not fixed)
- `public/assets/i18n.js`: the Spanish debt label does not mention scams.
- Example questions without Spanish text are hidden on the Spanish page.

## Checks
- Tests: 110 passed on `32ff892`.
- `scripts/check_live.py` against PR 1 code run locally: 10 of 10 passed (see problem 3).
- **Not checked:** which pages the scam and credit-report answers cite, the Spanish questions,
  and the new buttons in a browser.
