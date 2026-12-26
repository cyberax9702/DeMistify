# Public Legal Guides (`legal/`)

The housing, debt, medical-bill, benefits, and workplace guides are listed in the `legal` collection of `data/manifests/sources.json` and seeded with `scripts/seed_gov_legal_docs.py`. The script prints any guide it could not download safely. Run it with `--check` first: it downloads and checks every guide and changes nothing in Google Cloud.

The Medi-Cal and CalFresh work-rule pages change often in 2027 (January 1, March 1 and July 1 are the known dates), so run the seeding script weekly until August. When DHCS publishes its letter with the full list of counties excused for high unemployment, add it in place of `dhcs-medi-cal-county-work-rule-exception.html`.

To add additional official legal guides whose portals block automated downloads:

1. Save the official `.pdf` or `.html` guide in your browser into `data/raw/legal/`, using the exact `filename` from the manifest.
2. Run the seeding script again. It uses your saved copy when the site refuses the download, and gives it the same checks and clean-up:
   ```bash
   .venv/bin/python scripts/seed_gov_legal_docs.py --check
   .venv/bin/python scripts/seed_gov_legal_docs.py
   ```

`upload_local_docs.py` gives saved files the same checks and clean-up, but it only uploads what is in the folder. The seeding script also downloads everything else and keeps the whole collection in step with the manifest.

## Pages that dhcs.ca.gov will not give a script

As of December 24, 2026, `dhcs.ca.gov` answers automated downloads with a short bot-check page. Demistify does not try to get past it. The Medi-Cal work rules, dates, renewals, past bills and asset limits come from other official sites instead: `keepwhatmatters.ca.gov` (State of California) and Los Angeles County. Appeals come from the state hearings page of CDSS.

Two DHCS pages add detail and are optional. Save them by hand if you want them:

- `dhcs-medi-cal-work-rules.html`: the full DHCS page on the work rules
- `dhcs-medi-cal-county-work-rule-exception.html`: the counties excused for high unemployment

The Santa Clara County page, `santa-clara-medi-cal-changes.html`, is optional too. It is used when the county's site gives it to the script, and `--check` passes without it.

## Withdrawn guides

`withdrawn_documents` in the manifest lists guides that must not be used. Demistify never answers from them, even if a copy is still in the index. Also delete them from the bucket and the data store, because every import reads the whole bucket folder:

```bash
.venv/bin/python scripts/seed_gov_legal_docs.py --prefix legal-es/ --remove-withdrawn --dry-run
.venv/bin/python scripts/seed_gov_legal_docs.py --prefix legal-es/ --remove-withdrawn
```
