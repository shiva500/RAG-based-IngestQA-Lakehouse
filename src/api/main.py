
import os
import logging
import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

import chromadb
from sentence_transformers import SentenceTransformer

# ─── Configure Logging ─────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s %(levelname)s %(name)s %(message)s',
)
logger = logging.getLogger("qa_service")

# ─── Load environment variables from .env ─────────────────────────────────────────
load_dotenv()

MODEL_NAME  = os.getenv("EMBED_MODEL", "all-MiniLM-L6-v2")
LLAMA_HOST  = os.getenv("TGI_HOST", "localhost")
LLAMA_PORT  = int(os.getenv("TGI_PORT", 8001))
TOP_K       = int(os.getenv("RAG_TOP_K", 3))
CHROMA_DIR  = os.getenv("CHROMA_PERSIST_DIR", "./chroma_store")
COLL_NAME   = os.getenv("CHROMA_COLLECTION", "ingestqa_docs")

logger.info(f"Configuration - MODEL_NAME={MODEL_NAME}, LLAMA_HOST={LLAMA_HOST}, LLAMA_PORT={LLAMA_PORT}, TOP_K={TOP_K}, CHROMA_DIR={CHROMA_DIR}, COLL_NAME={COLL_NAME}")

# ─── Initialize Embedder and Chroma Client ────────────────────────────────────
try:
    embedder = SentenceTransformer(MODEL_NAME)
    logger.info("SentenceTransformer model loaded successfully.")
except Exception as e:
    logger.exception(f"Failed to load SentenceTransformer model '{MODEL_NAME}': {e}")
    raise

try:
    rag_client = chromadb.PersistentClient(path=CHROMA_DIR)
    coll = rag_client.get_or_create_collection(COLL_NAME)
    logger.info(f"ChromaDB collection '{COLL_NAME}' ready at '{CHROMA_DIR}'.")
except Exception as e:
    logger.exception(f"Failed to initialize ChromaDB at '{CHROMA_DIR}': {e}")
    raise

app = FastAPI()

class QARequest(BaseModel):
    query: str
    top_k: int = TOP_K

class QAResponse(BaseModel):
    answer: str
    contexts: list[str]

# ─── Helper to call LLM ─────────────────────────────────────────────────────────
def llm_generate(prompt: str, temperature: float = 0.0, max_tokens: int = 256) -> str:
    url = f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1/completions"
    payload = {
        "model": "llama",
        "prompt": prompt,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    logger.debug(f"Sending LLM request to {url} with payload: {{'prompt': prompt[:50] + '...', 'max_tokens': max_tokens, 'temperature': temperature}}")
    try:
        resp = requests.post(url, json=payload, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        logger.debug(f"LLM response: {data}")
        return data["choices"][0]["text"].strip()
    except requests.RequestException as e:
        logger.exception(f"HTTP error when calling LLM endpoint: {e}")
        raise
    except (KeyError, ValueError) as e:
        logger.exception(f"Unexpected response structure from LLM: {e}")
        raise

# ─── FastAPI Endpoints ───────────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    logger.info(f"Incoming request: {request.method} {request.url}")
    response = await call_next(request)
    logger.info(f"Response status: {response.status_code} for {request.method} {request.url}")
    return response

@app.get("/health", tags=["health"])
def health_check():
    """
    Simple health check endpoint.
    """
    logger.debug("Health check requested.")
    return {"status": "ok", "service": "RAG API"}

@app.post("/qa", response_model=QAResponse)
async def qa(req: QARequest):
    logger.info(f"QA request received: query='{req.query}', top_k={req.top_k}")
    # 1) Retrieval
    try:
        q_emb = embedder.encode(req.query).tolist()
        logger.debug(f"Query embedding computed, length={len(q_emb)}.")
        res = coll.query(
            query_embeddings=[q_emb],
            n_results=req.top_k,
            include=["documents"]
        )
        contexts = res.get("documents", [[]])[0]
        logger.debug(f"Retrieved {len(contexts)} contexts from Chroma.")
        if not contexts:
            logger.warning("No contexts found for query.")
            raise HTTPException(status_code=404, detail="No relevant context found")
    except Exception as e:
        logger.exception(f"Error during context retrieval: {e}")
        raise HTTPException(status_code=500, detail=f"Context retrieval error: {e}")

    # 2) Build prompt
    joined = "\n\n---\n\n".join(contexts)
    prompt = (
        "You are a knowledgeable assistant. Use these excerpts to answer the question:\n\n"
        f"{joined}\n\nQ: {req.query}\nA:"
    )
    logger.debug(f"Generated prompt of length {len(prompt)} characters.")

    # 3) Generation
    try:
        answer = llm_generate(prompt)
        logger.info("LLM generation successful.")
    except Exception as e:
        logger.exception(f"LLM generation error: {e}")
        raise HTTPException(status_code=500, detail=f"LLM generation error: {e}")

    return QAResponse(answer=answer, contexts=contexts)

