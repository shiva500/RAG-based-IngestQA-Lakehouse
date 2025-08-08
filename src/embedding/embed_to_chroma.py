#!/usr/bin/env python3
import os
import io
import argparse
from dotenv import load_dotenv

import pandas as pd
import pyarrow.parquet as pq
from minio import Minio
from sentence_transformers import SentenceTransformer

import chromadb

# ─── Load environment variables from .env ─────────────────────────────────
load_dotenv()

SILVER_PREFIX     = os.getenv("SILVER_PREFIX",     "silver/")
BUCKET         = os.getenv("MINIO_BUCKET", "ingestqa")
MINIO_URL    = os.getenv("MINIO_URL",           "minio:9000")
MINIO_ACCESS = os.getenv("MINIO_ROOT_USER",     "minioadmin")
MINIO_SECRET = os.getenv("MINIO_ROOT_PASSWORD", "minioadmin")

MODEL_NAME        = os.getenv("MODEL_NAME",         "all-MiniLM-L6-v2")
COLLECTION_NAME   = os.getenv("CHROMA_COLLECTION",  "ingestqa_docs")
CHROMA_PERSIST_DIR= os.getenv("CHROMA_PERSIST_DIR", "./chroma_store")
UPLOAD_PERSIST    = os.getenv("UPLOAD_PERSIST",    "true").lower() in ("1","true","yes")


# ─── load Parquet from MinIO into a DataFrame ──────────────────────
def load_silver_from_minio(prefix: str) -> pd.DataFrame:
    client = Minio(
        MINIO_URL,
        access_key=MINIO_ACCESS,
        secret_key=MINIO_SECRET,
        secure=False
    )
    objs = list(client.list_objects(BUCKET, prefix=prefix, recursive=True))
    if not objs:
        raise RuntimeError(f"No Parquet files found under s3://{BUCKET}/{prefix}")

    dfs = []
    for o in objs:
        raw = client.get_object(BUCKET, o.object_name).read()
        tbl = pq.read_table(io.BytesIO(raw))
        dfs.append(tbl.to_pandas())

    df = pd.concat(dfs, ignore_index=True)
    print(f"Loaded {len(df)} rows from silver layer")
    return df


# ─── upload local chroma persistence files back into MinIO ─────────
def upload_persistence_to_minio(minio_client: Minio, local_dir: str, bucket: str, prefix: str="chroma_store/"):
    # Ensure bucket exists
    if not minio_client.bucket_exists(bucket):
        minio_client.make_bucket(bucket)

    for root, _, files in os.walk(local_dir):
        for fname in files:
            local_path = os.path.join(root, fname)
            rel_path   = os.path.relpath(local_path, local_dir)
            obj_name   = f"{prefix}{rel_path}"
            minio_client.fput_object(bucket, obj_name, local_path)
            print(f"{obj_name}")

    print(f"Persisted Chroma files to s3://{bucket}/{prefix}")


# ─── Embed & Upsert into ChromaDB ─────────────────────────────────────────
def embed_and_upsert(df: pd.DataFrame, collection_name: str):
    # 1) choose text column
    for col in ("doc", "content", "text", "title"):
        if col in df.columns:
            df["doc"] = df[col].astype(str)
            print(f"Using column '{col}' for embedding")
            break
    else:
        raise KeyError("No text column found; expected one of doc/content/text/title")

    # 2) compute embeddings
    model  = SentenceTransformer(MODEL_NAME)
    texts  = df["doc"].tolist()
    embs   = model.encode(texts, show_progress_bar=True, convert_to_numpy=True)
    print(f"Computed embeddings for {len(texts)} docs")

    # 3) instantiate persistent Chroma client
    chroma_client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
    print(f"ChromaDB PersistentClient at '{CHROMA_PERSIST_DIR}'")

    # 4) get or create collection
    collection = chroma_client.get_or_create_collection(name=collection_name)
    print(f"Using collection '{collection_name}'")

    # 5) prepare IDs & metadata
    if "id" not in df.columns:
        df["id"] = df.index.astype(str)
    ids       = df["id"].astype(str).tolist()
    meta_cols = [c for c in df.columns if c not in ("id", "doc")]
    metadatas = df[meta_cols].to_dict(orient="records")

    # 6) upsert
    collection.upsert(
        documents=texts,
        embeddings=embs.tolist(),
        ids=ids,
        metadatas=metadatas
    )
    print(f"Upserted {len(ids)} embeddings")

    # 7)push persistence files to MinIO
    if UPLOAD_PERSIST:
        minio_cli = Minio(
            MINIO_URL,
            access_key=MINIO_ACCESS,
            secret_key=MINIO_SECRET,
            secure=False
        )
        upload_persistence_to_minio(minio_cli, CHROMA_PERSIST_DIR, BUCKET, prefix="chroma_store/")


# ─── CLI Entrypoint ────────────────────────────────────────────────────────
def main(silver_prefix: str, collection_name: str):
    df = load_silver_from_minio(silver_prefix)
    embed_and_upsert(df, collection_name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Embed silver-layer Parquet (from MinIO) & upsert into ChromaDB"
    )
    parser.add_argument(
        "-s", "--silver-prefix",
        default=SILVER_PREFIX,
        help="MinIO prefix for silver Parquet files"
    )
    parser.add_argument(
        "-c", "--collection",
        default=COLLECTION_NAME,
        help="ChromaDB collection name"
    )
    args = parser.parse_args()
    main(args.silver_prefix, args.collection)
