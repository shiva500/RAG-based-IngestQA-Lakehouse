import pyarrow.parquet as pq
# load into a pandas DF and print head
df = pq.read_table("data/silver/789b0638d2de406fbf66a129e36332f2-0.parquet").to_pandas()
print(df.head(1).to_string(index=False))