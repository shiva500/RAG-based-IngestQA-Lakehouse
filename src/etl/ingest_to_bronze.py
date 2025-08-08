# src/etl/ingest_to_bronze.py
import os
from minio import Minio
from minio.error import S3Error

BUCKET         = os.getenv("MINIO_BUCKET", "ingestqa")
MINIO_URL    = os.getenv("MINIO_URL",           "minio:9000")
MINIO_ACCESS = os.getenv("MINIO_ROOT_USER",     "minioadmin")
MINIO_SECRET = os.getenv("MINIO_ROOT_PASSWORD", "minioadmin")

client = Minio(
    MINIO_URL,
    access_key=MINIO_ACCESS,
    secret_key=MINIO_SECRET,
    secure=False
)

def upload_raw_files(local_raw_dir: str, prefix: str = "raw/"):
    # ensure bucket exists
    if not client.bucket_exists(BUCKET):
        client.make_bucket(BUCKET)

    for fname in os.listdir(local_raw_dir):
        local_path = os.path.join(local_raw_dir, fname)
        if not os.path.isfile(local_path):
            continue

        object_name = prefix + fname
        print(f"Uploading {local_path} == {BUCKET}/{object_name}")
        client.fput_object(
            bucket_name=BUCKET,
            object_name=object_name,
            file_path=local_path
        )

if __name__ == "__main__":
    upload_raw_files(local_raw_dir="data/raw")
