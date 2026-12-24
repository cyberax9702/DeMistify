# Public Legal Guides (`legal/`)

The housing, debt, medical-bill, benefits, and workplace guides are listed in the `legal` collection of `data/manifests/sources.json` and seeded with `scripts/seed_gov_legal_docs.py`. The script prints any guide it could not download safely.

To add additional official legal guides whose portals block automated downloads:

1. Download the official `.pdf` or `.html` guide manually in your browser into `data/raw/legal/`, using the exact `filename` from the manifest.
2. Preview and index it:
   ```bash
   .venv/bin/python scripts/upload_local_docs.py --prefix legal/ --local-dir data/raw/legal --dry-run
   .venv/bin/python scripts/upload_local_docs.py --prefix legal/ --local-dir data/raw/legal --mode incremental
   ```
