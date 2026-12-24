"""Load the federal tax editions, with year metadata, into their own data store.

    PYTHONPATH=src python scripts/load_tax_editions.py [--store ID] [--engine ID]

Downloads each official PDF, uploads it under gov/, and imports it with metadata.
With --engine, creates a separate test engine over this store and the other live stores.
"""
import argparse, json, tempfile
from pathlib import Path

import requests
from google.api_core import exceptions
from google.cloud import discoveryengine_v1 as de, storage

from demistify.config import GCPConfig

ROOT = Path(__file__).resolve().parents[1]
cfg = GCPConfig()
opts = {"quota_project_id": cfg.project_id}
collection = f"projects/{cfg.project_id}/locations/{cfg.location}/collections/default_collection"


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--store", default="gv-tax-fed-editions")
    args.add_argument("--engine", default="")
    args = args.parse_args()
    store_path = f"{collection}/dataStores/{args.store}"
    bucket = storage.Client(project=cfg.project_id).bucket(cfg.bucket_name)
    lines = []
    for doc in json.loads((ROOT / "data/manifests/tax_fed_editions.json").read_text())["documents"]:
        reply = requests.get(doc["official_url"], headers={"User-Agent": "DemistifyOpenGovBot/1.0"}, timeout=120)
        reply.raise_for_status()
        if not reply.content.startswith(b"%PDF-"):
            raise SystemExit(f"Not a PDF: {doc['official_url']}")
        # A published edition is never overwritten
        blob = bucket.blob(doc["path"])
        if not blob.exists():
            blob.upload_from_string(reply.content, content_type="application/pdf")
        meta = {
            "doc_id": doc["doc_id"], "jurisdiction": "us", "domain": "tax", "language": "en",
            "tax_year": doc["tax_year"], "status": "current", "title": doc["title"],
            "official_url": doc["official_url"],
        }
        lines.append(json.dumps({
            "id": f"{doc['doc_id']}--{doc['tax_year'] or 'current'}--en", "structData": meta,
            "content": {"mimeType": "application/pdf", "uri": f"gs://{cfg.bucket_name}/{doc['path']}"},
        }))
    listing = f"gov-import/{args.store}.jsonl"
    bucket.blob(listing).upload_from_string("\n".join(lines))
    print("uploaded", len(lines))

    try:
        de.DataStoreServiceClient(client_options=opts).create_data_store(
            parent=collection, data_store_id=args.store,
            data_store=de.DataStore(
                display_name=args.store, industry_vertical="GENERIC",
                solution_types=["SOLUTION_TYPE_SEARCH"], content_config="CONTENT_REQUIRED",
            ),
        ).result(timeout=300)
    except exceptions.AlreadyExists:
        pass

    fields = {k: {"type": "string", "indexable": True, "retrievable": True}
              for k in ("doc_id", "jurisdiction", "domain", "language", "status", "official_url")}
    fields["tax_year"] = {"type": "integer", "indexable": True, "retrievable": True}
    fields["title"] = {"type": "string", "keyPropertyMapping": "title", "retrievable": True}
    de.SchemaServiceClient(client_options=opts).update_schema(
        request=de.UpdateSchemaRequest(schema=de.Schema(
            name=f"{store_path}/schemas/default_schema",
            struct_schema={"$schema": "https://json-schema.org/draft/2020-12/schema",
                           "type": "object", "properties": fields},
        ))
    ).result(timeout=300)
    print("schema set")

    op = de.DocumentServiceClient(client_options=opts).import_documents(request=de.ImportDocumentsRequest(
        parent=f"{store_path}/branches/default_branch",
        gcs_source=de.GcsSource(input_uris=[f"gs://{cfg.bucket_name}/{listing}"], data_schema="document"),
        reconciliation_mode="FULL",
    ))
    op.result(timeout=1500)
    print("imported", op.metadata.success_count, "failed", op.metadata.failure_count)

    if not args.engine:
        return
    others = [cfg.data_store_for_prefix(p) for p in ("tax-ca/", "legal/", "legal-es/") if cfg.has_data_store(p)]
    try:
        de.EngineServiceClient(client_options=opts).create_engine(
            parent=collection, engine_id=args.engine,
            engine=de.Engine(
                display_name=args.engine, solution_type="SOLUTION_TYPE_SEARCH",
                industry_vertical="GENERIC", data_store_ids=[args.store, *others],
                search_engine_config=de.Engine.SearchEngineConfig(
                    search_tier="SEARCH_TIER_ENTERPRISE", search_add_ons=["SEARCH_ADD_ON_LLM"]),
            ),
        ).result(timeout=600)
    except exceptions.AlreadyExists:
        pass
    print("engine ready:", args.engine)


if __name__ == "__main__":
    main()
