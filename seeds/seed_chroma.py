# seed_chroma.py
from sentence_transformers import SentenceTransformer
import chromadb

# 1) Connect to your same Chroma DB
client = chromadb.PersistentClient(path="./../chroma_store")
coll   = client.get_or_create_collection("ingestqa_docs")

# 2) A trivial doc and its embedding
doc_text = "2 + 2 equals 4."
model    = SentenceTransformer("all-MiniLM-L6-v2")
embedding = model.encode([doc_text]).tolist()[0]

# 3) Add it (give it an ID)
coll.add(
    ids=["doc1"],
    documents=[doc_text],
    embeddings=[embedding]
)

print("Seeded 1 document.")
