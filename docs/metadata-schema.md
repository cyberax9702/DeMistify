# Document metadata schema (draft, not yet in use)

Files: [`document.schema.json`](document.schema.json) (one record per file) and
[`catalog-draft.json`](catalog-draft.json) (134 current files and 1 superseded file mapped to it).

## Layout

    gov/{jurisdiction}/{domain}/{doc_id}/{edition}/{language}.{ext}

Folders keep files tidy. Search filters come from the metadata, not the path.

## Rules

1. A published file is never overwritten. A new edition is a new folder.
2. When a new edition arrives, the old record becomes `superseded` and gets `effective_to`.
3. `doc_id` is the same across years and languages.
4. Spanish and English are separate records, filtered by `language`. No translation.
5. Every record needs an official government address (`.gov` in the US).

## Shared core and subject fields

Every record has the same core: id, jurisdiction, domain, topic, doc_type, language, dates, status and source.
Each subject adds only what it needs, so a new subject needs no new layout.

| Subject | Extra fields | What makes a version old | Example path |
|---|---|---|---|
| Tax | `tax_year` | a new tax year | `gov/us-ca/tax/ftb-540/2025/en.pdf` |
| Legal | `legal_citation` | law amended (`effective_from`, `effective_to`) | `gov/us-ca/legal/security-deposits/current/es.html` |
| Health and benefits | `program`, `plan_year` | a new plan year or rule change | `gov/us/health/medicare-and-you/2027/en.pdf` |
| City rules | none | ordinance amended | `gov/us-ca-san-francisco/legal/rent-ordinance/current/en.html` |
| Another country | none | as above | `gov/in/tax/{doc_id}/{edition}/en.pdf` |

The four-year window applies to tax. Legal documents stay searchable while in force.
A question searches its own jurisdiction and every level above it (city, state, country).
Health means government program and coverage rules, not medical advice.

## Default search filter

`status = current` AND `language = <question language>` AND `jurisdiction IN (us, us-ca)`,
plus `domain` or `tax_year` when the question makes it clear.

## Gaps in the draft catalog (need review)

- 108 files are undated web pages or notices (`edition: current`). Change detection needs `sha256` and `retrieved_at`.
- `retrieved_at`, `effective_from`, `effective_to` are empty; `sha256` is filled only for files kept locally.
- Only 6 documents are linked across English and Spanish. The rest need the same `doc_id` set by hand.
- `topic` is empty for tax files. `doc_type`, `language` and `doc_id` were guessed from names.

## Year rules (decided)

- **Default `tax_year` is 2026**, the year people file in early 2027. It is a setting, not the calendar year.
- **Until a 2026 document is published**, answer from the 2025 edition and say so.
- **Four-year window:** keep tax years 2023 to 2026 searchable. When 2027 becomes the default, 2023 drops out of search; the file is kept.

## Publishing calendar (from past years, not announced dates)

| Source | Tax year 2026 final versions expected |
|---|---|
| IRS Form 1040 and instructions | December 2026 to January 2027 (draft dated 2026-11-24 is posted) |
| IRS Publication 17 | about mid-January to February 2027 |
| FTB Form 540 and booklet | early January 2027 |

Check weekly from January to March, then monthly. Spanish versions can follow later.
