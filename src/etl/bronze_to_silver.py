# src/etl/bronze_to_silver_minio.py

import os
import io
import json
from datetime import date

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from minio import Minio

# ──────────────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────────────

SILVER_ROOT  = "silver"

BUCKET         = os.getenv("MINIO_BUCKET", "ingestqa")
MINIO_URL    = os.getenv("MINIO_URL",           "minio:9000")
MINIO_ACCESS = os.getenv("MINIO_ROOT_USER",     "minioadmin")
MINIO_SECRET = os.getenv("MINIO_ROOT_PASSWORD", "minioadmin")
# ──────────────────────────────────────────────────────────────────────────────
# Transform Function
# ──────────────────────────────────────────────────────────────────────────────
def transform_to_silver():
    client = Minio(
        MINIO_URL,
        access_key=MINIO_ACCESS,
        secret_key=MINIO_SECRET,
        secure=False
    )

    today_str = date.today().isoformat()

    # ensure the bucket exists
    if not client.bucket_exists(BUCKET):
        client.make_bucket(BUCKET)

    # list every raw/… JSON file in the bucket
    for raw_obj in client.list_objects(BUCKET, prefix="raw/", recursive=True):
        object_name = raw_obj.object_name                # e.g. "raw/bbc_headlines.json"
        basename     = os.path.basename(object_name)     # e.g. "bbc_headlines.json"
        name_no_ext  = os.path.splitext(basename)[0]     # e.g. "bbc_headlines"

        # 1) download raw JSON
        resp_data = client.get_object(BUCKET, object_name).read()
        records   = json.loads(resp_data)                # a list[dict]

        # 2) normalize into a flat DataFrame
        df = pd.json_normalize(records)

        # 3) optional: clean / type-cast / add metadata
        df = df.dropna(how="all", axis=1)                # drop empty columns
        df["scrape_date"]      = today_str               # partition column


        # 4) convert to Arrow table
        table = pa.Table.from_pandas(df, preserve_index=False)

        # 5) write Arrow table to an in-memory Parquet buffer
        buf = io.BytesIO()
        pq.write_table(
            table,
            buf,
            compression="snappy"
        )
        buf.seek(0)
        data_bytes = buf.read()
        buf.close()

        # 6) upload back into MinIO under silver/YYYY-MM-DD/
        silver_path = f"{SILVER_ROOT}/{today_str}/{name_no_ext}.parquet"
        client.put_object(
            BUCKET,
            silver_path,
            io.BytesIO(data_bytes),
            length=len(data_bytes),
            content_type="application/octet-stream"
        )

        print(f"{object_name} → {silver_path} ({len(data_bytes)//1024} KB)")

# ──────────────────────────────────────────────────────────────────────────────
# Entrypoint
# ──────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    transform_to_silver()
