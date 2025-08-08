Here you go — copy/paste this into `README.md` at the root of your repo:

---

# RAG-based IngestQA Lakehouse

End-to-end Retrieval-Augmented Generation (RAG) system that ingests web/news data, lands it in a **lakehouse** (MinIO/S3), transforms to a **Silver** dataset (Parquet), builds a **vector index** (ChromaDB + SentenceTransformers), and serves a **FastAPI** QA endpoint backed by a **local LLaMA (llama.cpp)** model.

##  What you get

* **ETL/Lakehouse**: bronze → silver pipeline on MinIO (S3-compatible)
* **Embeddings & Vector Store**: SentenceTransformers → ChromaDB (persistent)
* **RAG API**: FastAPI `/qa` endpoint that retrieves contexts and calls llama.cpp
* **Local LLM**: llama.cpp server exposing an OpenAI-style `/v1/completions` API
* **Docker Compose**: one command brings up the stack
* **Logging & Debuggability**: detailed logs in the QA service + curl recipes
* **Optional Orchestration**: hooks/readiness for Airflow & CI/CD

---

## Architecture

```
        ┌───────────────┐     Bronze (raw)      ┌───────────────┐
        │   Scrapers    ├───────────────┬──────▶│    MinIO      │
        │  (e.g., BBC)  │               │        │ s3://ingestqa │
        └──────┬────────┘               │        └───────┬───────┘
               │                        │                │
               │      Silver (Parquet)  │                │ Chroma persistence (optional)
               │                        ▼                │
          ┌────▼───────────┐       ┌───────────────┐     │
          │ bronze_to_...  │       │  embed_to_... │─────┘
          │   / ETL        │       │  (ChromaDB)   │
          └────┬───────────┘       └───────┬───────┘
               │                            │
               │                            ▼
               │                      ┌───────────────┐
               │                      │  QA Service   │───▶ /qa (RAG)
               │                      │ (FastAPI)     │
               │                      └──────┬────────┘
               │                             │
               │         /v1/completions     ▼
               │                         ┌───────────────┐
               └────────────────────────▶│ llama.cpp LLM │
                                         └───────────────┘
```

---

## Tech Stack

* **Compute**: Docker Compose
* **Storage**: MinIO (S3-compatible)
* **ETL**: Python (Pandas, PyArrow)
* **Vector DB**: ChromaDB (persistent store)
* **Embeddings**: `sentence-transformers` (default `all-MiniLM-L6-v2`)
* **LLM**: llama.cpp HTTP server (OpenAI-style `/v1/completions`)
* **API**: FastAPI
* **(Optional)**: Airflow for orchestration; GitHub Actions for CI/CD

---

## Repository layout

```
.
├── docker-compose.yml
├── src/
│   ├── api/main.py                # FastAPI RAG service (with logging)
│   └── etl/
│       ├── ingest_to_bronze.py    # (example) scrape -> bronze
│       ├── bronze_to_silver.py    # clean -> silver Parquet
│       ├── embed_to_chroma.py     # embed & upsert into Chroma
│       ├── seed_chroma.py         # optional: pre-load docs
│       └── scrape_bbc.py          # example scraper
├── tests/
│   └── test_qa.py                 # simple /qa test
├── models/                        # put *.gguf here (git-ignored)
├── chroma_store/                  # persistent Chroma files (git-ignored)
├── Dockerfile.api                 # QA service image
├── Dockerfile.etl                 # ETL image
├── requirements.txt
└── README.md
```

> **Large files** (models, Chroma store, Parquets, venv, etc.) are ignored via `.gitignore`.

---

## Configuration

Create a `.env` file in the repo root:

```ini
# MinIO / S3
MINIO_URL=minio:9000
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=minioadmin
MINIO_BUCKET=ingestqa

# Lakehouse prefixes
SILVER_PREFIX=silver/

# Chroma persistence
CHROMA_PERSIST_DIR=/opt/app/chroma_store
CHROMA_COLLECTION=ingestqa_docs

# Embeddings (QA service)
EMBED_MODEL=all-MiniLM-L6-v2

# LLM server host:port (inside docker network)
TGI_HOST=llm-server
TGI_PORT=8000

# (ETL embedding script)
MODEL_NAME=all-MiniLM-L6-v2

# Optional: upload Chroma store back to MinIO
UPLOAD_PERSIST=true

# (Optional) Airflow
AIRFLOW__CORE__EXECUTOR=CeleryExecutor
AIRFLOW__CORE__LOAD_EXAMPLES=False
```

> In this project, the QA service reads **`EMBED_MODEL`**, and the ETL script reads **`MODEL_NAME`**. Set both if you want them to match.

---

## Quickstart

1. **Bring up the stack**

   ```bash
   docker compose up -d
   ```

2. **Load data**

   * Run ETL locally (or via docker):

     ```bash
     # Bronze -> Silver
     python src/etl/bronze_to_silver.py

     # Embed -> Chroma
     python src/etl/embed_to_chroma.py
     ```

   * Or exec into the ETL container if you prefer:

     ```bash
     docker compose exec etl bash
     python /opt/app/src/etl/bronze_to_silver.py
     python /opt/app/src/etl/embed_to_chroma.py
     ```

3. **Health check**

   ```bash
   curl http://localhost:8000/health
   # → { "status": "ok", "service": "RAG API" }
   ```

4. **Ask a question**

   ```bash
   curl -s -X POST http://localhost:8000/qa \
     -H "Content-Type: application/json" \
     -d '{"query":"What does the raw data contain?"}'
   ```

   **PowerShell (Windows)**

   ```powershell
   $body = @{ query = "What does the raw data contain?" } | ConvertTo-Json
   Invoke-RestMethod -Uri 'http://localhost:8000/qa' -Method POST -ContentType 'application/json' -Body $body
   ```

---

## Testing

```bash
python tests/test_qa.py
```

Make sure:

* `docker compose up -d` is running
* You’ve embedded documents into Chroma (the collection isn’t empty)
* The llama server is fully loaded (see Troubleshooting below)

---

##  Logging & Debugging

The QA service (`src/api/main.py`) logs configuration, retrieval counts, and LLM calls:

* Check logs:

  ```bash
  docker compose logs -f qa-service
  ```

* Common error patterns:

  * `422 Unprocessable Entity`: Bad JSON (PowerShell escaping) — use `ConvertTo-Json`.
  * `500 Internal Server Error`: See logs; likely LLM timeout or no contexts.
  * `503 Loading model`: llama.cpp is still loading; wait and retry.

* Test llama **from inside the qa-service container**:

  ```bash
  docker compose exec qa-service sh -lc '
    (apk add curl || apt-get update && apt-get install -y curl) >/dev/null 2>&1 || true
    curl -s -X POST http://llm-server:8000/v1/completions \
      -H "Content-Type: application/json" \
      -d "{\"model\":\"llama\",\"prompt\":\"Hello\",\"max_tokens\":3}"
  '
  ```

---

## RAG API

**`POST /qa`**

Request

```json
{
  "query": "What does the raw data contain?",
  "top_k": 3
}
```

Response

```json
{
  "answer": "…",
  "contexts": ["ctx1", "ctx2", "ctx3"]
}
```

**`GET /health`** → `{ "status": "ok", "service": "RAG API" }`

---

## 🧬 ETL & Vector Indexing

Typical flow:

1. **Ingest** (optional demo): `src/etl/scrape_bbc.py` → write to **Bronze**
2. **Transform**: `src/etl/bronze_to_silver.py` → write **Silver** Parquet to `s3://ingestqa/silver/`
3. **Embed & Upsert**: `src/etl/embed_to_chroma.py`

   * Detects text column (`doc/content/text/title`)
   * Encodes via `SentenceTransformer`
   * `chromadb.PersistentClient(path=$CHROMA_PERSIST_DIR)` (Docker volume)
   * Optionally **uploads Chroma files to MinIO** if `UPLOAD_PERSIST=true`

Environment:

* `MINIO_URL`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_BUCKET`
* `SILVER_PREFIX`
* `CHROMA_PERSIST_DIR`, `CHROMA_COLLECTION`
* `MODEL_NAME` (ETL embedding model)
* `UPLOAD_PERSIST=true|false`

---

## Model Files & Git

**Do not commit models.** Put your `*.gguf` in `models/` — it’s git-ignored.

If you accidentally added one, remove from history:

```bash
# If it's staged but not committed:
git restore --staged models/llama-2-7b.Q4_K_M.gguf

# If already committed, purge it from history (requires git-filter-repo)
pip install git-filter-repo
git filter-repo --force --invert-paths --path models/llama-2-7b.Q4_K_M.gguf

git push --force-with-lease origin main
```

---

## Troubleshooting

* **`503 { "message": "Loading model" }` from llama.cpp**

  * The LLM is still loading; wait until the server logs “model loaded”.
  * The QA service logs will show the 503 error from `llm-server:8000`.

* **Read timeouts (60s) calling llama**

  * Model too slow or still busy. Try smaller `max_tokens`, confirm prompt size.
  * Ensure `TGI_HOST=llm-server`, `TGI_PORT=8000` in `.env` (inside Docker network).

* **`422 JSON decode error` with PowerShell curl**

  * PowerShell escapes differ; use `Invoke-RestMethod` + `ConvertTo-Json`.

* **No contexts found (404)**

  * Your Chroma collection is empty. Re-run `embed_to_chroma.py`.

---

## (Optional) Airflow & CI/CD

### Airflow (conceptual wiring)

* Use Airflow to schedule:

  * `scrape_bbc.py` → `bronze_to_silver.py` → `embed_to_chroma.py`
* Example DAG outline:

  ```python
  # dags/rag_lakehouse_dag.py (not included by default)
  with DAG("rag_lakehouse", schedule="@daily", ...) as dag:
      t1 = BashOperator(cmd="python /opt/app/src/etl/scrape_bbc.py")
      t2 = BashOperator(cmd="python /opt/app/src/etl/bronze_to_silver.py")
      t3 = BashOperator(cmd="python /opt/app/src/etl/embed_to_chroma.py")
      t1 >> t2 >> t3
  ```

### GitHub Actions (example)

* Lint & test:

  ```yaml
  name: CI
  on: [push, pull_request]
  jobs:
    test:
      runs-on: ubuntu-latest
      steps:
        - uses: actions/checkout@v4
        - uses: actions/setup-python@v5
          with: { python-version: '3.10' }
        - run: pip install -r requirements.txt
        - run: python -m pytest -q
  ```
* You can add a CD job to build/push Docker images and deploy on your infra.

---

## Sample Windows commands

**PowerShell: correct JSON**

```powershell
$body = @{ model="llama"; prompt="Hello"; max_tokens=3 } | ConvertTo-Json
Invoke-RestMethod -Uri 'http://localhost:8001/v1/completions' -Method POST -ContentType 'application/json' -Body $body
```

**Avoiding `curl` JSON pitfalls**

```powershell
curl.exe -X POST http://localhost:8001/v1/completions `
  -H "Content-Type: application/json" `
  -d '{ "model": "llama", "prompt": "Hello", "max_tokens": 3 }'
```

---

##  License

MIT — feel free to adapt for your own RAG projects.

---

## Support

If you run into issues (timeouts, 503s, contexts missing), check:

* `docker compose logs -f llm-server`
* `docker compose logs -f qa-service`
* Your `.env` hosts & ports
* That Chroma has documents (after running `embed_to_chroma.py`)

Happy hacking! 
