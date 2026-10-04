# GroundX — Build Progress

This file tracks what has been built, why each piece exists, and how it all connects. Attach this file when asking for help to provide full context.

---

## Phase 0: Project Setup & Infrastructure ✅

**What was built:**
- FastAPI backend with pydantic-settings config loading from .env
- Docker Compose file for containerized deployment (available but not required)
- Local development setup via Homebrew (Redis, MongoDB, Qdrant, Ollama)
- Health check endpoint (`GET /health`) that pings all 3 infrastructure services
- Hot-reload dev setup with uvicorn `--reload`
- Startup script (`scripts/start-local.sh`) to launch all services locally

**Why:**
- pydantic-settings validates config on startup so missing env vars fail fast, not at runtime
- Health check confirms infrastructure connectivity before anything else runs
- Hot-reload means code changes reflect instantly without restarting the server
- Local setup avoids Docker download issues and runs lighter on dev machines

**Architecture so far:**
```
Browser/curl → FastAPI (port 8000) → Qdrant (6333) / MongoDB (27017) / Redis (6379)
```

**Local dev setup (no Docker):**
```
brew services start redis
brew services start mongodb/brew/mongodb-community
brew services start ollama
./scripts/bin/qdrant &
cd backend && uvicorn app.main:app --port 8000 --reload
```

**Tech:** Python 3.14, FastAPI, uvicorn, motor (async MongoDB), redis-py (async Redis), qdrant-client, Homebrew services

---

## Phase 1: Basic RAG Chat ✅

**What was built:**
- Document loader (`backend/app/services/loader.py`): reads .md/.txt/.html files from data/ directory
- Chunker (`backend/app/services/chunker.py`): splits documents into 300-500 token pieces with 50-token overlap, respecting paragraph/sentence boundaries
- Embedding service (`backend/app/services/embeddings.py`): converts text chunks into 384-dimension vectors using all-MiniLM-L6-v2 (free, local model)
- Vector store service (`backend/app/services/vector_store.py`): creates Qdrant collection, upserts chunk embeddings with payload (original text + metadata)
- Ingestion script (`scripts/ingest.py`): batch processes all documents in data/dsa/ into Qdrant
- Retrieval service (`backend/app/services/retrieval.py`): embeds user query, searches Qdrant for top-5 most similar chunks, applies relevance threshold (0.4)
- LLM service (`backend/app/services/llm.py`): sends query + retrieved chunks to LLM via OpenAI-compatible API, returns grounded answer
- Chat endpoint (`backend/app/api/chat.py`): `POST /api/chat` — full RAG pipeline wired end-to-end with source attribution and timing metrics
- 5 sample DSA documents in `data/dsa/` (binary search, linked lists, BFS/DFS, dynamic programming, sorting algorithms)

**LLM provider:**
- Using Ollama with llama3.2 (free, runs locally, no API key needed)
- Configurable via `.env`: `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`
- Can swap to OpenAI/Anthropic by changing these env vars — the LLM service uses the OpenAI-compatible chat completions API format

**Why each piece:**
- Chunking: embedding models have input limits, and large documents produce generic vectors that are weak matches for specific questions. Focused chunks → focused vectors → precise retrieval
- Overlap: prevents context loss at chunk boundaries — the end of chunk N overlaps with the start of chunk N+1
- Local embedding model (MiniLM): free for development, no API costs. Can swap to OpenAI embeddings later for better quality
- httpx instead of OpenAI SDK: we need raw HTTP control for the multi-provider gateway in Phase 3 — the SDK would hide the request/response details we need to normalize
- Relevance threshold: prevents the LLM from receiving irrelevant chunks when the knowledge base doesn't cover a topic — better to say "I don't know" than hallucinate
- Source attribution: every answer shows which documents backed it, so the user can verify — this is what makes RAG trustworthy vs a plain chatbot

**The RAG pipeline flow:**
```
User question
    ↓
Embed question (MiniLM → 384-dim vector)
    ↓
Search Qdrant (cosine similarity, top-5)
    ↓
Retrieved chunks (text + metadata + scores)
    ↓
Build prompt (system instruction + chunks + question)
    ↓
Call LLM (llama3.2 via Ollama, OpenAI-compatible API)
    ↓
Return answer + sources + metrics
```

**Verified:**
- `python scripts/ingest.py` processes all 5 sample docs into Qdrant (10 chunks, <1 second)
- `POST /api/chat` with `{"query": "What is binary search?"}` returns grounded answer citing binary-search.md
- `POST /api/chat` with `{"query": "What is the weather today?"}` returns "I don't have enough information" (relevance threshold working)
- Response includes source attribution, similarity scores, token usage, and timing metrics

**Tech added:** sentence-transformers, torch, numpy, Ollama (llama3.2)

---

## Phase 2: SSE Streaming + Response Cache ✅

**What was built:**
- SSE streaming endpoint (`GET /api/chat/stream?query=...`): streams LLM response token-by-token via Server-Sent Events
- Adaptive pacer (`backend/app/services/pacer.py`): buffers tokens and releases at consistent ~50ms cadence for smooth typewriter effect
- Semantic response cache (`backend/app/services/cache.py`) in MongoDB: stores full responses with query embeddings, returns cached answer when a new query's embedding has >0.92 cosine similarity to a cached query
- Cache replay with pacing: cached responses stream at the same speed as live generation — user can't tell the difference
- Cache management endpoints (`backend/app/api/cache.py`): `GET /api/cache/stats` and `DELETE /api/cache`
- Original `POST /api/chat` endpoint preserved for non-streaming use, also uses cache
- Streaming LLM support (`stream_answer()` in `backend/app/services/llm.py`): async generator that yields tokens from the OpenAI-compatible streaming API

**Why each piece:**
- SSE streaming: users see text appearing progressively instead of staring at a blank screen for 3-10 seconds. Every production AI product does this. SSE is simpler than WebSocket because we only need server → client flow
- Adaptive pacing: raw LLM token streams are jittery (bursts and pauses). The pacer smooths this into a consistent typewriter feel — production polish that separates a demo from a real product
- Semantic cache: the single biggest cost optimization. "What is binary search?" and "Explain how binary search works" are different strings but the same question — both hit the same cache entry because we match on embedding similarity, not exact text. Every cache hit saves a full Qdrant search + LLM call
- Cache replay pacing: if cached responses appeared instantly, the UX would be inconsistent. Replaying at live speed makes fresh and cached responses feel identical
- Cache stats: enables monitoring cache hit rate, which directly measures cost savings

**Data flow (cache miss — streaming):**
```
GET /api/chat/stream?query=...
    ↓
Embed query (MiniLM)
    ↓
Check MongoDB cache (cosine similarity against cached embeddings)
    ↓ MISS
Search Qdrant → retrieve top-5 chunks
    ↓
Stream from LLM → pacer → SSE events to client
    ↓
Store response + embedding in MongoDB cache (async, non-blocking)
```

**Data flow (cache hit — streaming):**
```
GET /api/chat/stream?query=...
    ↓
Embed query (MiniLM)
    ↓
Check MongoDB cache → HIT (similarity > 0.92)
    ↓
Split cached text into chunks → pacer → SSE events to client
    ↓
Zero Qdrant cost, zero LLM cost
```

**Verified:**
- Streaming endpoint shows tokens appearing progressively at consistent speed
- Same query asked twice: first time = full pipeline, second time = cache hit (generation_time_ms: 0, cached: true)
- Cache stats show hit count incrementing (total_entries: 1, total_hits: 2)
- Paraphrased query "Explain how binary search works" hits the same cache entry (semantic matching working)

**Tech added:** No new dependencies — built with existing asyncio, httpx streaming, motor, and numpy

---

## Phase 3: LLM Gateway & Multi-Provider Routing (not started)
## Phase 4: Advanced RAG — 3-Layer Retrieval (not started)
## Phase 5: Voice Pipeline (not started)
## Phase 6: Production Polish (not started)
## Phase 7: Frontend — Next.js (not started)
