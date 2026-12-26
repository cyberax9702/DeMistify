# California FTB Raw Documents (`tax-ca/`)

`ftb.ca.gov` returns HTTP `403 Forbidden` to automated download scripts. To index the California Franchise Tax Board publications into your California Vertex AI Search data store (`DATA_STORE_TAX_CA` in `.env`):

1. Save each page or PDF from your browser into this folder (`data/raw/tax-ca/`), under the exact `filename` that `data/manifests/sources.json` lists for the `tax-ca` collection, such as `2025-540-booklet.html`. The entry's `url` is the page to save. Files with any other name are refused.

2. Upload them to GCS and trigger Vertex AI Search indexing:
   ```bash
   .venv/bin/python scripts/upload_local_docs.py \
     --prefix tax-ca/ \
     --local-dir data/raw/tax-ca \
     --mode incremental
   ```
   (Pass `--dry-run` first to preview which files will be uploaded and which Discovery Engine request will be sent.)
