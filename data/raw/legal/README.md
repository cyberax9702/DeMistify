# Public Legal Guides (`legal/`)

The housing, debt, medical-bill, benefits, and workplace guides are listed in the `legal` collection of `data/manifests/sources.json` and seeded with `scripts/seed_gov_legal_docs.py`. The script prints any guide it could not download safely.

The Medi-Cal and CalFresh work-rule pages change often in 2027 (January 1, March 1 and July 1 are the known dates), so run the seeding script weekly until August. When DHCS publishes its letter with the full list of counties excused for high unemployment, add it in place of `dhcs-medi-cal-county-work-rule-exception.html`.

To add additional official legal guides whose portals block automated downloads:

1. Download the official `.pdf` or `.html` guide manually in your browser into `data/raw/legal/`, using the exact `filename` from the manifest.
2. Preview and index it:
   ```bash
   .venv/bin/python scripts/upload_local_docs.py --prefix legal/ --local-dir data/raw/legal --dry-run
   .venv/bin/python scripts/upload_local_docs.py --prefix legal/ --local-dir data/raw/legal --mode incremental
   ```
