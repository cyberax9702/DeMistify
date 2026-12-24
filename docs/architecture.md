# Demistify architecture (as of 2026-12-23)

## 1. Answering a question

```mermaid
flowchart TD
  U[Browser] -->|HTTPS + site password| A[Cloud Run: FastAPI]
  A --> R{Under rate limit?}
  R -->|no| X[429: try later]
  R -->|yes| C{Cached general answer?}
  C -->|yes| OUT[Answer with official links]
  C -->|no| P[Scrub personal data]
  P --> L{Language}
  L -->|Spanish| ES[Spanish safety rules]
  L -->|Other unsupported| H[Point to language help]
  L -->|English| EN[Safety and scope rules]
  ES -->|refuse or other state| S[Stop with official resources]
  EN -->|refuse or out of scope| S
  ES -->|official Spanish guides only| V[Vertex AI Search Answer API]
  EN -->|chosen collections| V
  V --> G[Check citations, drop old dollar figures]
  G -->|no source| AB[Abstain with official portals]
  G -->|cited| OUT
  A --> F[Feedback API] --> B[(Feedback bucket)]
```

## 2. Getting documents in

```mermaid
flowchart TD
  W[Government sites] -->|seed scripts| CK[Check and strip menus]
  H[Files saved by hand] -->|upload script| GCS
  W -.->|blocked downloads| H
  CK --> GCS[(Docs bucket: one folder per collection)]
  GCS -->|manual import| DS[(Data stores: tax-fed, tax-ca, legal, legal-es)]
  DS --> E[Search engine]
  M[sources.json] -.->|which files| CK
  M -.->|titles and links for citations| APP[Cloud Run app]
```

## 3. Data schema today

```mermaid
erDiagram
  COLLECTION ||--o{ DOCUMENT : lists
  COLLECTION {
    string prefix "tax-fed, tax-ca, legal, legal-es"
    string jurisdiction
    string domain
    string data_store_env_var
  }
  DOCUMENT {
    string filename "used to match citations"
    string title
    string source_url "missing for tax-ca"
    string retrieval_mode
    string topic "legal only"
    string language "legal-es only"
  }
  FEEDBACK {
    string id
    string kind "comment or feature"
    string name
    string text
    float created
    float updated
  }
```

## 4. Proposed schema

```mermaid
erDiagram
  WORK ||--o{ EDITION : "published as"
  EDITION ||--o{ FILE : "one per language"
  WORK {
    string doc_id
    string jurisdiction
    string domain
    string topic
    string doc_type
    string agency
    string program "health, benefits"
    string legal_citation "legal"
  }
  EDITION {
    string edition
    int tax_year "tax"
    int plan_year "health, benefits"
    date effective_from
    date effective_to
    string status
  }
  FILE {
    string language
    string title
    string official_url
    date retrieved_at
    string sha256
    string storage_path
  }
```

Each search record is one FILE with its WORK and EDITION fields copied in.
See [metadata-schema.md](metadata-schema.md).
