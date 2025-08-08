# In a Python REPL on your host
import chromadb
client = chromadb.PersistentClient(path="chroma_store")
coll = client.get_collection("ingestqa_docs")
print("Total embeddings:", coll.count())
