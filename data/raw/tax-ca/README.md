# California FTB Raw Documents (`tax-ca/`)

`ftb.ca.gov` returns HTTP `403 Forbidden` to automated download scripts. To index the California Franchise Tax Board publications into your California Vertex AI Search data store (`DATA_STORE_TAX_CA` in `.env`):

1. Download the PDFs manually from your browser and save them into this folder (`data/raw/tax-ca/`) using the filenames below:
   - `ftb-540-personal-income-tax-booklet.pdf` — https://www.ftb.ca.gov/forms/2025/2025-540-booklet.pdf
   - `ftb-pub-1001-supplemental-guidelines-ca-adjustments.pdf` — https://www.ftb.ca.gov/forms/2025/2025-1001-publication.pdf
   - `ftb-pub-1031-guidelines-determining-resident-status.pdf` — https://www.ftb.ca.gov/forms/2025/2025-1031-publication.pdf

2. Upload them to GCS and trigger Vertex AI Search indexing:
   ```bash
   .venv/bin/python scripts/upload_local_docs.py \
     --prefix tax-ca/ \
     --local-dir data/raw/tax-ca \
     --mode incremental
   ```
   (Pass `--dry-run` first to preview which files will be uploaded and which Discovery Engine request will be sent.)
