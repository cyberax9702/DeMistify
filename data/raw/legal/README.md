# Public Legal Guides (`legal/`)

3 official US Federal workplace & labor rights PDFs (EEOC Know Your Rights, DOL FLSA Handy Reference Guide, DOL FMLA Employee Guide) are auto-seeded via `scripts/seed_gov_legal_docs.py`.

To add additional official legal guides whose portals block automated downloads (for example, the *California Tenants Guide* from `courts.ca.gov` or state housing handbooks):

1. Download the official `.pdf` or `.html` guide manually in your browser into `data/raw/legal/`.
2. Preview and index it:
   ```bash
   .venv/bin/python scripts/upload_local_docs.py --prefix legal/ --local-dir data/raw/legal --dry-run
   .venv/bin/python scripts/upload_local_docs.py --prefix legal/ --local-dir data/raw/legal --mode incremental
   ```
