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

## Phase 3: LLM Gateway & Multi-Provider Routing ✅

**What was built:**
- Provider adapter pattern (`backend/app/adapters/`): abstract base class + concrete adapters for Ollama, OpenAI, and Anthropic — each handles auth, request format, response parsing, streaming, and cost calculation
- YAML-driven model registry (`config/models.yaml`): 5 models defined (llama3.2, mistral, gemma2:2b local via Ollama + gpt-4o-mini, claude-sonnet-4 cloud providers marked unavailable)
- YAML-driven routing rules (`config/routing.yaml`): maps query types to primary model + fallback model
- Rule-based query classifier (`backend/app/services/classifier.py`): regex patterns classify queries into simple_factual, complex_reasoning, code_generation, comparison, or default
- Model registry service (`backend/app/services/registry.py`): loads YAML configs, resolves which model to use for a query type, supports hot-reload
- Gateway orchestrator (`backend/app/services/gateway.py`): ties classifier → registry → adapter together, handles fallback if primary model fails, logs cost/usage to MongoDB `llm_usage_log` collection
- Admin API (`backend/app/api/admin.py`): `GET /api/admin/models`, `GET /api/admin/routing`, `POST /api/admin/reload-config`, `GET /api/admin/costs`
- Chat endpoints updated to route through gateway instead of direct LLM calls — response now includes `gateway` metadata (query_type, model_used, provider, was_fallback, cost, latency_ms)
- Adapter factory (`backend/app/adapters/__init__.py`): `init_adapters()` creates all providers at startup, `get_adapter(provider)` returns the right one

**Why each piece:**
- Adapter pattern: each LLM provider has different auth, request format, response schema, and streaming protocol. Adapters normalize all of them behind a single interface so the gateway doesn't care which provider it's using
- YAML configs (not hardcoded): models and routing can be changed without redeploying. Hot-reload endpoint lets you update routing in production
- Query classification: different question types benefit from different models — simple factual queries run on the fastest/cheapest model (gemma2:2b), complex reasoning and code get a more capable model (mistral)
- Fallback chain: if the primary model is down or errors, the gateway automatically tries the fallback model. No user-facing errors unless ALL models fail
- Cost tracking: every LLM call logs input/output tokens, cost, latency, model, and query type to MongoDB. Admin endpoint aggregates this for monitoring spend
- Gateway metadata in response: the frontend can display which model answered and whether a fallback was used — transparency builds trust

**Routing rules:**
```
simple_factual  → gemma2:2b (fast, cheap) → fallback: llama3.2
complex_reasoning → mistral (strong reasoning) → fallback: llama3.2
code_generation → mistral (good at code) → fallback: llama3.2
comparison      → mistral → fallback: llama3.2
default         → llama3.2 (general purpose) → fallback: mistral
```

**Architecture with gateway:**
```
User question
    ↓
Classify query type (regex rules)
    ↓
Registry: resolve primary model + fallback
    ↓
Get adapter for model's provider
    ↓
Call primary model → if fails → call fallback model
    ↓
Log cost/usage to MongoDB
    ↓
Return answer + gateway metadata
```

**Verified:**
- `POST /api/chat {"query": "What is binary search?"}` → classified as simple_factual → routed to gemma2:2b → correct grounded answer
- `POST /api/chat {"query": "Compare BFS vs DFS..."}` → classified as comparison → routed to mistral → correct grounded answer
- `GET /api/chat/stream?query=What is dynamic programming?` → streaming through gateway works with pacing
- `GET /api/admin/models` → lists all 5 models with availability status
- `GET /api/admin/routing` → shows all routing rules
- `GET /api/admin/costs` → shows per-model and per-query-type cost breakdown
- `POST /api/admin/reload-config` → reloads YAML configs without server restart

**Tech added:** pyyaml

---

## Phase 4: Advanced RAG — Knowledge Base Expansion + 3-Layer Retrieval ✅

**What was built:**
- **Knowledge base expansion**: 5 documents → 38 comprehensive DSA markdown files (182 chunks) organized into 4 subdirectories:
  - `data/dsa/data-structures/` (14 files): arrays, strings, linked-lists, stacks, queues, hash-maps, trees-binary, trees-bst, trees-advanced, heaps, tries, graphs-representation, graphs-traversal, disjoint-set
  - `data/dsa/algorithms/` (13 files): sorting-comparison, sorting-non-comparison, binary-search, two-pointers, sliding-window, recursion-backtracking, dynamic-programming-intro, dynamic-programming-patterns, greedy, graph-shortest-path, graph-mst, graph-topological-sort, bit-manipulation
  - `data/dsa/patterns/` (8 files): frequency-counting, prefix-sum, fast-slow-pointers, merge-intervals, stack-monotonic, bfs-shortest-path, dfs-connected-components, binary-search-answer
  - `data/dsa/concepts/` (3 files): time-complexity, space-complexity, problem-solving-approach
- **3-layer waterfall retrieval pipeline** (`backend/app/services/retrieval_pipeline.py`):
  - Layer 1 — Intent matching (regex, 0ms/$0): 40 compiled regex patterns in `config/intents.yaml` with pre-computed answers for time complexity, definitions, comparisons, and "when to use" queries
  - Layer 2 — Semantic anchor matching (~10ms/$0): 200 curated Q&A pairs in `data/anchors.yaml`, pre-embedded in separate Qdrant collection `semantic_anchors`, matched by cosine similarity (threshold 0.85)
  - Layer 3 — Full RAG search with HyDE + hybrid search + RRF + MMR: triggered only when Layers 1-2 miss
- **Intent matcher** (`backend/app/services/intent_matcher.py`): loads YAML config, compiles regex patterns at startup, returns pre-computed answer on match
- **Anchor matcher** (`backend/app/services/anchor_matcher.py`): queries `semantic_anchors` Qdrant collection, returns curated answer if similarity exceeds threshold
- **Hybrid search** (`backend/app/services/hybrid_search.py`):
  - `semantic_search()` — Qdrant vector search
  - `keyword_search()` — BM25Okapi keyword ranking (rank-bm25 library)
  - `reciprocal_rank_fusion()` — merges semantic + keyword ranked lists using RRF formula `1/(k + rank)`, k=60
  - `maximal_marginal_relevance()` — greedy selection balancing relevance vs diversity, λ=0.7
- **HyDE (Hypothetical Document Embeddings)**: when best semantic similarity < 0.60, generates a hypothetical answer via LLM, embeds it, and re-searches with the richer embedding — improves recall for vague queries like "trees" or "sorting stuff"
- **Chat endpoints rewritten** (`backend/app/api/chat.py`): both POST and streaming GET now use the retrieval pipeline. Layer 1/2 hits return pre-computed answers directly (no LLM call). Response includes `retrieval` metadata (layer, hyde_triggered, chunks_used, retrieval_time_ms, matched_pattern/question/similarity)
- **Anchor ingestion script** (`scripts/ingest_anchors.py`): embeds all 200 anchor questions, stores in `semantic_anchors` Qdrant collection with Q&A payload
- **Evaluation framework** (`scripts/eval_retrieval.py` + `data/eval_queries.yaml`): 51 test queries across all 3 layers, measures correct layer routing, similarity scores, and HyDE trigger rate
- **Loader updated** (`backend/app/services/loader.py`): uses `os.walk()` for recursive subdirectory traversal
- **Ingestion script updated** (`scripts/ingest.py`): recreates Qdrant collection before ingestion for clean state

**Why each piece:**
- 3-layer waterfall: most questions are simple and don't need an LLM call at all. Layer 1 catches exact pattern matches (free, instant). Layer 2 catches paraphrased versions of common questions (near-instant, no LLM). Only novel/complex queries reach Layer 3 (the expensive path). This dramatically reduces cost and latency
- HyDE: vague queries like "trees" produce poor embeddings because the query is too short to capture intent. Generating a hypothetical answer first creates a richer embedding that matches relevant content better
- Hybrid search (semantic + keyword): semantic search excels at meaning but misses exact terms. BM25 keyword search catches exact matches. Using both and fusing with RRF gets the best of both worlds
- MMR diversity: without it, top-5 results might all come from the same chunk or section. MMR ensures variety across sources while keeping relevance high
- 200 anchors: these are the most-asked DSA questions. Pre-computing answers means consistent, high-quality responses for common queries without LLM variability
- Evaluation framework: quantitative measurement of retrieval quality. Without it, threshold tuning is guesswork

**The 3-layer waterfall flow:**
```
User question
    ↓
Layer 1: Regex intent match (40 patterns)
    ↓ MISS
Layer 2: Embed query → search semantic_anchors collection (200 pairs, threshold 0.85)
    ↓ MISS
Layer 3: Semantic search → check if HyDE needed (best_score < 0.60)
    ↓                         ↓ YES
    ↓                     Generate hypothetical answer → embed → re-search
    ↓
    Keyword search (BM25) in parallel
    ↓
    RRF fusion (merge semantic + keyword rankings)
    ↓
    MMR selection (diverse top-5)
    ↓
    Build prompt → LLM call via gateway
    ↓
Return answer + retrieval metadata (layer, scores, timing)
```

**Config settings added** (`backend/app/core/config.py`):
```
ANCHOR_COLLECTION = "semantic_anchors"
ANCHOR_THRESHOLD = 0.85        # cosine similarity for anchor match
HYDE_TRIGGER_THRESHOLD = 0.60  # below this, HyDE kicks in
MMR_LAMBDA = 0.7               # relevance vs diversity balance
RRF_K = 60                     # RRF ranking constant
INTENTS_CONFIG_PATH = "config/intents.yaml"
ANCHORS_DATA_PATH = "data/anchors.yaml"
```

**Evaluation results (51 queries):**
```
Layer 1 (intent) hits:     15/51 (29%) — 100% accuracy on regex-matchable queries
Layer 2 (anchor) hits:     10/51 (19%)
Layer 3 (full search):     26/51 (50%)
Correct layer routing:     39/51 (76%)
HyDE triggered:            21 times (expected 3-5, see Issues)
```

**Verified:**
- Intent matching: "Time complexity of binary search" → instant regex match → pre-computed answer (no LLM)
- Anchor matching: "Explain how breadth-first search traverses a graph" → semantic anchor hit (similarity > 0.85) → curated answer (no LLM)
- Full search with HyDE: "trees" → low semantic score → HyDE generates hypothetical → re-search → relevant chunks
- Full search without HyDE: "Design a data structure for insert/delete/getRandom in O(1)" → strong semantic match → hybrid search → RRF → MMR → LLM answer
- Streaming with retrieval metadata: response includes layer, hyde_triggered, chunks_used, retrieval_time_ms
- All 38 documents ingested (182 chunks), 200 anchors ingested into separate collection
- Eval framework runs end-to-end and produces actionable metrics

**Tech added:** rank-bm25

---

## Phase 4.5: Retrieval Hardening — Correctness, Reranking, Calibrated Thresholds ✅

**What was built:**
- **Upgraded eval framework** (`scripts/eval_retrieval.py`): standard IR metrics — Hit@5, MRR, false-positive rate, OOD refusal rate, per-layer latency (p50/p95). Supports `--no-llm` for fast eval runs and `--label` for tracking. Results saved as JSON to `eval_results/`
- **Eval comparison tool** (`scripts/compare_evals.py`): side-by-side metric diff between two eval runs
- **Expanded eval set** (`data/eval_queries.yaml`): 76 queries (66 in-domain + 10 OOD), including 15 hard negatives with `must_not_layer` constraints and `expected_sources` for IR metrics
- **Fixed Layer 1 intent matching** (`backend/app/services/intent_matcher.py`): `re.fullmatch` instead of `re.search`, word count guard (≤12 words), qualifier blocklist (18 multi-word phrases that signal complexity beyond a simple factual match). All 40 patterns in `config/intents.yaml` rewritten for fullmatch
- **Upgraded embedding model**: `all-MiniLM-L6-v2` → `BAAI/bge-small-en-v1.5` (config-driven). Added `query_prefix` support to `EmbeddingService` for asymmetric retrieval models. Model name tracked in Qdrant payloads and cache entries for compatibility
- **Cross-encoder reranker** (`backend/app/services/reranker.py`): two-stage retrieval — cheap bi-encoder recall (20 candidates), expensive cross-encoder precision. Uses `cross-encoder/ms-marco-MiniLM-L-6-v2` with sigmoid normalization. Integrated into Layer 3 pipeline: semantic(20) + BM25(20) → RRF → rerank → HyDE decision → refusal check → MMR → final 5
- **Threshold calibration** (`scripts/calibrate_thresholds.py`): data-driven sweeps for anchor threshold (0.85→0.92), HyDE threshold (0.60→0.25), relevance threshold (0.40→0.20). Uses paraphrase pairs and near-miss pairs for cache calibration
- **BM25 index at startup** (`backend/app/services/bm25_index.py`): index built once from Qdrant scroll, stored in `app.state`. Eliminates per-query corpus scan. Rebuild endpoint: `POST /api/admin/rebuild-bm25`
- **Idempotent incremental ingestion** (`scripts/ingest.py`, `scripts/ingest_anchors.py`): deterministic point IDs (`uuid5`), `content_hash` (sha256) tracking, skip unchanged files, delete stale chunks on update/removal. Default = incremental, `--rebuild` = drop and recreate. Summary output: added/updated/unchanged/removed
- **Phase 3 fixes**: `OLLAMA_BASE_URL` config setting (replaces hardcoded URL in `init_adapters`), MongoDB indexes on startup (`llm_usage_log.timestamp`, `response_cache.embedding_model`, `response_cache.created_at`)

**Why each piece:**
- Standard IR metrics: Hit@5 and MRR measure retrieval quality objectively. False-positive rate catches Layer 1/2 over-matching. OOD refusal rate ensures out-of-domain queries are rejected. Without metrics, threshold tuning is guesswork
- Hard negatives: queries like "time complexity of binary search on a linked list" look like intent matches but ask something different. These expose false positives that simple test queries miss
- fullmatch + blocklist: `re.search` allowed substring matches — "binary search" regex matched "binary search on a linked list". `fullmatch` requires the entire query to match. Blocklist catches qualifier phrases that signal the query goes beyond the pattern's scope
- bge-small-en-v1.5: better retrieval quality than MiniLM (trained specifically for retrieval), same dimension (384). Query prefix enables asymmetric search (short query → long passage)
- Cross-encoder reranker: bi-encoders are fast but imprecise. Cross-encoders see query and passage together, making much better relevance judgments. Two-stage approach keeps the cost manageable — only the top 20 candidates get reranked
- Calibrated thresholds: each threshold was swept against the eval set. Anchor threshold 0.92 eliminates false positives while keeping true hits. Relevance threshold 0.20 (on rerank scores) works because cross-encoder scores are calibrated differently than cosine similarity
- BM25 at startup: index built once at startup instead of per query; per-query scoring still visits each document (fine at this corpus size)
- Incremental ingestion: re-embedding unchanged files wastes time and compute. Content hashing and deterministic IDs make ingestion idempotent — safe to run repeatedly
- MongoDB indexes: `llm_usage_log.timestamp` speeds up cost aggregation queries. `response_cache.embedding_model` enables efficient model-filtered cache lookups

**Eval progression (76 queries, --no-llm):**
```
Run              Hit@5   MRR     FP Rate     OOD     Route Acc
─────────────────────────────────────────────────────────────────
baseline         0.9688  0.8073  60.0% (9/15)  100%   68.2%
intent-fix-v2    0.9500  0.8042   6.7% (1/15)  100%   80.3%
bge              0.9688  0.8578  40.0% (6/15)  100%   71.2%
rerank           0.9062  0.8000  40.0% (6/15)  100%   71.2%
calibrated       0.9773  0.8356   0.0% (0/15)  100%   83.3%
```

**Final calibrated config:**
```
EMBEDDING_MODEL = BAAI/bge-small-en-v1.5
EMBEDDING_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
ANCHOR_THRESHOLD = 0.92
HYDE_TRIGGER_THRESHOLD = 0.25
RELEVANCE_THRESHOLD = 0.20
RERANKER_MODEL = cross-encoder/ms-marco-MiniLM-L-6-v2
RERANK_CANDIDATES = 20
```

**Latency (calibrated run, p50):**
```
Layer 1 (intent):       0ms   (n=15)
Layer 2 (anchor):       9ms   (n=7)
Layer 3 (full search): 411ms  (n=44, includes reranking)
```

**Key results:**
- False-positive rate: 60% → 0% (eliminated all hard negative leakage)
- Hit@5: 0.9688 → 0.9773 (improved retrieval precision)
- OOD refusal: 100% maintained throughout
- Routing accuracy: 68.2% → 83.3%

**Tech added:** cross-encoder (sentence-transformers)

---

## Phase 5: LLM Gateway v2 — Real Free Cloud Providers + Production Resilience ✅

**What was built:**
- **Typed error taxonomy** (`backend/app/adapters/errors.py`): `LLMAdapterError` base with 7 subtypes — `RateLimitedError(retry_after_s, scope)`, `ProviderTimeoutError(phase)`, `ProviderServerError(status)`, `AuthError`, `BadRequestError`, `ContextLengthError`, `ProviderConnectionError`. Every adapter maps provider HTTP responses to these types so the gateway handles errors uniformly
- **OpenAI-compatible adapter** (`backend/app/adapters/openai_compatible.py`): single adapter handles Groq, Gemini, Cerebras, OpenRouter, GitHub Models, Ollama, and OpenAI — all use the same OpenAI chat completions API format. Configurable timeouts (connect, first_token, total), rate-limit header parsing, token estimation fallback (~4 chars/token when usage is missing)
- **Anthropic adapter updated** (`backend/app/adapters/anthropic.py`): same error taxonomy mapping, rate-limit header parsing
- **Provider registry** (`backend/app/adapters/__init__.py`): loads `config/providers.yaml`, creates adapters per provider, auto-disables providers with missing API keys. `ProviderConfig` dataclass with name, adapter_type, base_url, api_key_env, timeouts, limits, extra_headers, data_used_for_training flag
- **8 providers configured** (`config/providers.yaml`): Groq (rpm=30, rpd=14400), Gemini (rpm=10, rpd=1500), Cerebras (rpm=30, rpd=1000), OpenRouter (rpm=20, rpd=200), GitHub Models (rpm=15, rpd=150), Ollama (unlimited), OpenAI (rpm=500), Anthropic (rpm=50). All free-tier limits in YAML, never in code
- **Model registry v2** (`config/models.yaml`): 11 models with stable internal keys, provider model_ids, tiers (small/medium/large), context windows, max_output_tokens, supports_streaming flags
- **Routing v2** (`config/routing.yaml`): candidate chains with `ordered` or `fastest` policy. simple_factual → fastest among [groq-small, cerebras-small, gemini-flash, local-gemma, local-llama]. complex_reasoning → ordered [groq-large, cerebras-large, gemini-flash, openrouter-free-large, local-mistral, local-llama]. hyde → fastest [groq-small, cerebras-small, local-gemma, local-llama]
- **Redis quota tracker** (`backend/app/services/gateway/quota.py`): sliding window log for RPM (Lua script: ZREMRANGEBYSCORE + ZCARD + ZADD atomic), fixed window counter for RPD (Lua script: INCR + EXPIRE). `try_acquire()` checks both limits, `mark_blocked()` pauses a provider for retry_after_s
- **Circuit breaker** (`backend/app/services/gateway/circuit_breaker.py`): CLOSED → OPEN → HALF_OPEN per provider. Only health failures trip the breaker (ProviderServerError, ProviderTimeoutError, ProviderConnectionError). Rate limits and bad requests deliberately excluded. Doubling cooldown on HALF_OPEN failure, capped at max_cooldown_s
- **Retries with backoff + jitter** (`backend/app/services/gateway/retry.py`): full jitter formula `delay = random.uniform(0, min(cap, base * 2^attempt))`. RateLimitedError with retry_after ≤ 2s: wait and retry once if budget allows. Permanent errors (AuthError, BadRequestError, ContextLengthError) never retried
- **Deadline budget**: gateway_complete and gateway_stream accept deadline_s (default 45s). Budget propagated across retries and fallbacks — once exhausted, remaining candidates are skipped
- **Safe streaming fallback** (`backend/app/services/gateway/__init__.py`): failover only before first token is yielded. Partial streams flagged with `{"error": "generation interrupted", "partial": true}` and never cached
- **EWMA tracker** (`backend/app/services/gateway/__init__.py`): tracks TTFT and total latency per model using Exponentially Weighted Moving Average (α=0.2). Used by `fastest` routing policy to sort candidates by observed speed
- **Gateway orchestrator** (`backend/app/services/gateway/__init__.py`): `gateway_complete()` and `gateway_stream()` — candidate iteration, retry with backoff, circuit breaker recording, quota sync from rate-limit headers, AuthError auto-disables provider, deadline budget enforcement. Per-attempt logging to MongoDB `llm_usage_log` with skips, attempts, and outcomes
- **Router** (`backend/app/services/gateway/router.py`): `select_candidates()` filters by provider enabled, circuit state, context window; orders by policy (ordered = YAML order, fastest = EWMA sort)
- **Admin endpoints updated** (`backend/app/api/admin.py`): `GET /api/admin/providers` (enabled/disabled, circuit state, quota usage, EWMA latency per provider), `POST /api/admin/reload-config` reinits provider registry and router
- **Model benchmark script** (`scripts/bench_models.py`): benchmarks all enabled models on same retrieved context, saves JSON + markdown to `bench_results/`
- **Provider model listing** (`scripts/list_provider_models.py`): queries each enabled provider's `/models` endpoint
- **Test suite** (pytest printed 52 passed at the end of this phase): circuit breaker, quota tracker, retry logic, OpenAI-compatible adapter, Anthropic adapter, router. Uses respx for HTTP mocks, fakeredis[lua] for Redis
- **GitHub Actions CI** (`.github/workflows/tests.yml`): runs test suite on push/PR to main

**Why each piece:**
- Typed error taxonomy: the gateway needs to make different decisions for different failures — retry a 500, back off on 429, auto-disable on 401, never retry a 400. Typed errors enable this without status code inspection scattered across the codebase
- One adapter for many providers: Groq, Gemini, Cerebras, OpenRouter, GitHub Models, and OpenAI all implement the OpenAI chat completions API. One configurable adapter eliminates 6 separate adapter classes
- Provider registry from YAML: adding a new provider means adding a YAML block, not writing code. Auto-disable on missing key means the app starts cleanly regardless of which keys are configured
- Candidate chains over primary/fallback: Phase 3's single-fallback breaks when you have 8 providers. Ordered chains let the gateway try groq → cerebras → gemini → openrouter → local without code changes
- Redis quota tracker with Lua: free tiers have strict RPM/RPD limits. Lua scripts make check-and-increment atomic, preventing race conditions in concurrent requests. Sliding window log for RPM gives accurate per-minute tracking without the burst-at-boundary problem of fixed windows
- Circuit breaker: a provider returning 500s shouldn't be retried for every request — open the circuit and skip it until it recovers. Excluding rate limits and bad requests from failure counting prevents false positives
- Full jitter: thundering herd problem — if all clients back off to the same delay, they retry simultaneously. Full jitter spreads retries across the entire backoff window
- Deadline budget: without it, a chain of retries + fallbacks could take minutes. Budget enforcement ensures the user gets a response (or error) within a predictable time
- Safe streaming: once the first token is yielded, the client has started rendering. Switching providers mid-stream would produce garbled output. Failover only before first token keeps the UX clean
- EWMA for fastest policy: static priority doesn't reflect real-world latency. EWMA adapts to current provider performance — if Groq is slow today, Cerebras gets tried first

**Architecture with gateway v2:**
```
User question
    ↓
Router: get candidate chain for query_type
    ↓
Filter: skip disabled providers, open circuits, context too small
    ↓
For each candidate (respecting deadline budget):
    ↓
    Check Redis quota (RPM + RPD) → skip if exhausted
    ↓
    Call adapter → success? → record to circuit breaker, EWMA, quota sync
    ↓                          → return response
    ↓
    Error? → classify error type
    ↓   → retryable? → backoff + jitter → retry (if budget allows)
    ↓   → permanent? → skip to next candidate
    ↓   → auth error? → auto-disable provider, next candidate
    ↓
All candidates exhausted → GatewayError with full attempt log
```

**Provider configuration:**
```
Provider        RPM    RPD      Status (with Groq+Gemini keys)
─────────────────────────────────────────────────────────────
groq            30     14,400   enabled
gemini          10     1,500    enabled
cerebras        30     1,000    disabled (no key)
openrouter      20     200      disabled (no key)
github_models   15     150      disabled (no key)
ollama          ∞      ∞        enabled
openai          500    —        disabled (no key)
anthropic       50     —        disabled (no key)
```

**Config settings added** (`backend/app/core/config.py`):
```
GROQ_API_KEY, GEMINI_API_KEY, CEREBRAS_API_KEY, OPENROUTER_API_KEY, GITHUB_MODELS_TOKEN
PROVIDERS_CONFIG_PATH = "config/providers.yaml"
GATEWAY_DEADLINE_S = 45.0
CB_FAILURE_THRESHOLD = 3
CB_COOLDOWN_S = 30.0
CB_MAX_COOLDOWN_S = 300.0
RETRY_BASE_S = 0.5
RETRY_CAP_S = 4.0
EWMA_ALPHA = 0.2
```

**Verified:**
- Provider registry correctly enables Groq, Gemini, Ollama; disables providers without keys
- All 52 tests pass (circuit breaker, quota, retry, adapters, router)
- GitHub Actions CI configured for push/PR to main

**Tech added:** fakeredis[lua] (dev), respx (dev)

---

## Phase 5.1: Gateway Hardening — Multi-Scope Quotas, Orchestrator Tests, Fault Injection ✅

**What was built:**
- **Multi-scope atomic quota system** (`backend/app/services/gateway/quota.py`): complete rewrite. Lua scripts atomically check and increment all scopes (provider RPM/RPD/TPM/TPD + model RPM/RPD/TPM/TPD) — all pass or none increment. Sliding window log for RPM/TPM, fixed counter for RPD/TPD. TPM uses reserve-then-reconcile: reserve estimated tokens before call, swap with actual after success, release on failure. Token-encoded sorted set members (`request_id:token_count`) for accurate TPM tracking
- **Per-model limits in YAML** (`config/models.yaml`): verified limits from Groq console and Google AI Studio:
  - Groq: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` (RPM=30, RPD=1000, TPM=8000, TPD=200000)
  - Gemini: `gemini-2.5-flash` (RPM=5, RPD=20), `gemini-3.5-flash-lite` (RPM=15, RPD=500), `gemma-4-26b-it` (RPM=30, RPD=14400, TPM=16000)
- **Timezone-aware daily resets**: Gemini resets at midnight Pacific via `zoneinfo.ZoneInfo`. Configurable `daily_reset_tz` per provider in providers.yaml
- **Configurable rate-limit header parsing**: `groq_style` (requests→RPD scope, tokens→TPM), `openai_style` (both per-minute), `none` (Ollama). Duration string parsing for Groq's `"2m59.56s"` and `"4h15m30s"` reset formats
- **Gateway refactored into modules**: `gateway/orchestrator.py` (complete + stream), `gateway/cost.py`, `gateway/quota.py`, `gateway/router.py`, `gateway/circuit_breaker.py`, `gateway/retry.py`. Clean `__init__.py` re-exports
- **Quota moved to orchestrator**: just-in-time per-attempt quota check (not pre-filtered by router) enables per-model TPM reservation and accurate accounting
- **Stream fallback fix**: `gateway_stream` eagerly peeks first token via `__anext__()` inside candidate loop's try/except — transparent fallback on pre-first-token failures
- **ChaosAdapter** (`backend/app/adapters/chaos.py`): fault-injection wrapper. Configurable rate_limit_pct, timeout_pct, server_error_pct, latency_ms, stream_interrupt_pct, provider filter. Wraps real adapters at runtime
- **Chaos admin endpoints**: `POST /api/admin/chaos` (enable/configure), `GET /api/admin/chaos` (read config). Wraps/unwraps adapters in the live provider registry
- **Test suite expanded** (pytest printed 92 passed at the end of this phase):
  - Quota (RPM, RPD, blocked, per-model independent/shared, no partial increment, model blocked sibling, TPM reserve/reject/reconcile/release, daily timezone, duration parsing)
  - Orchestrator (FakeAdapter pattern — success, 500 retry, 429 long/short retry, auth disable, bad request, context length, circuit opens, deadline exhausted, all fail, quota sibling, EWMA fastest, stream fallback before first token, stream after tokens no fallback)
  - Chaos (passthrough disabled, rate limit/timeout/server error injection, provider filter skip/match, passthrough stream, stream interrupt, pre-stream fault, cost/availability delegation)
  - Groq headers (scope mapping, duration parsing)

**Why each piece:**
- Multi-scope atomic: Groq and Gemini have per-model limits that are independent of each other but share a provider pool. Without atomic multi-scope checking, partial increments cause phantom quota consumption
- TPM reserve-then-reconcile: we don't know actual token count until after the call. Reserving estimated tokens prevents over-admission, reconciling swaps in the actual count to free unused quota
- Timezone resets: Gemini's free tier resets at midnight Pacific, not UTC. Using the wrong timezone means the daily counter either resets too early or too late, causing unexpected rate limit errors
- Stream fallback: async generators don't execute until iterated. Without eager first-token peeking, adapter errors during streaming happen inside safe_stream (after gateway_stream returned), bypassing the candidate loop's error handling entirely
- ChaosAdapter: production resilience can't be verified without simulating failures. Fault injection tests circuit breaker, quota, retry, and fallback behavior under controlled conditions
- Orchestrator tests with FakeAdapter: testing the orchestrator against real HTTP is fragile and slow. FakeAdapter plays scripted sequences (success, 500, 429, timeout) per model_id, verifying every orchestrator decision path in <0.2s

**Routing updated** (`config/routing.yaml`):
```
simple_factual:    fastest  [groq-small, gemini-flash-lite, gemma4-26b, local-gemma, local-llama]       max_output: 600
complex_reasoning: ordered  [groq-large, groq-qwen, gemma4-26b, gemini-flash, local-mistral, local-llama] max_output: 1024
code_generation:   ordered  [groq-large, groq-qwen, gemma4-26b, gemini-flash, local-mistral, local-llama] max_output: 1024
comparison:        ordered  [groq-large, groq-qwen, gemma4-26b, gemini-flash, local-mistral, local-llama] max_output: 1024
hyde:              fastest  [gemini-flash-lite, groq-small, local-gemma, local-llama]                    max_output: 300
default:           ordered  [groq-small, gemini-flash-lite, gemma4-26b, local-llama, local-mistral]     max_output: 1024
```

**Verified:**
- 92 tests pass
- All quota edge cases verified: per-model independence, provider sharing, no partial increment, timezone rollover, TPM reserve/reconcile/release, blocked model doesn't block sibling
- Stream fallback works transparently: pre-first-token failures trigger candidate rotation, post-first-token errors are logged and stream ends gracefully
- ChaosAdapter correctly wraps/unwraps adapters via admin endpoint

**Roadmap notes from verified limits:**
- Groq `whisper-large-v3-turbo` available → use in Phase 6 (voice pipeline)
- Groq `meta-llama/llama-prompt-guard-2-86m` available → use for guardrails phase
- Reasoning models (gpt-oss, Qwen3) need `<think>` tag stripping, `reasoning_effort` config, TTFT on first answer token → Phase 5.2

**Tech added:** None (all dependencies already present)

---

## Phase 5.2: Reasoning Model Support + Housekeeping (complete)

**What was built:**
- Per-model reasoning configuration in `config/models.yaml`: `reasoning_effort`, `include_reasoning`, `reasoning_format` — vendor-specific, mutually exclusive, validated at config load time
- `system_prompt_mode: user` — merges system messages into first user message (Groq recommendation for reasoning models)
- Per-route `reasoning_effort_override` (e.g. hyde route uses `effort: none` to skip expensive reasoning)
- `reasoning_headroom` — extra TPM reservation for reasoning tokens, configurable per model
- `ThinkTagFilter` — streaming-safe `<think>` tag stripping state machine. Handles partial tags split across chunks, multiple blocks, unclosed blocks, innocent `<` characters
- `EmptyResponseError` — new error for models that spend all tokens on reasoning (empty visible text). Does NOT trip circuit breaker, does NOT retry — falls through to next candidate for transparent fallback
- TTFT measured on first visible answer character (after think-tag filtering)
- `reasoning_tokens` extracted from `usage.completion_tokens_details` and included in token reconciliation: `actual = input + output + reasoning`
- `scripts/smoke_models.py` — smoke tests every enabled model (complete + stream), reports table with TTFT, tokens, reasoning tokens
- ENV-based chaos endpoint guard (403 unless `ENV=dev`)
- HyDE fallback now logs warning with exception type and message

**Why:**
- Groq's free-tier models (gpt-oss-120b, gpt-oss-20b, qwen3.8-27b) are reasoning models that emit `<think>` blocks and consume reasoning tokens against TPM limits
- Without filtering, `<think>` tags leak into user-visible answers
- Without headroom reservation, reasoning tokens cause unexpected quota exhaustion
- Without EmptyResponseError, a model that spends all tokens on reasoning returns an empty answer with no fallback

**Config changes:**
- `config/models.yaml`: reasoning blocks for groq-large, groq-small (effort: low, include_reasoning: false, headroom: 256), groq-qwen (effort: none), gemini-flash (effort: none), gemini-flash-lite (effort: low)
- `config/routing.yaml`: `reasoning_effort_override: none` on hyde route

**Smoke test results:**
_(Requires live API keys — run `cd backend && PYTHONPATH=. python ../scripts/smoke_models.py` with keys in `.env`)_

**Files added:**
- `backend/app/adapters/think_filter.py` — ThinkTagFilter state machine
- `scripts/smoke_models.py` — model smoke test script
- `backend/tests/test_think_filter.py` — think-tag filtering
- `backend/tests/test_reasoning_adapter.py` — reasoning params, system prompt mode, reasoning filtering, config validation

**Files modified:**
- `backend/app/adapters/base.py` — added `reasoning_tokens` to LLMResponse
- `backend/app/adapters/openai_compatible.py` — reasoning params, system_prompt_mode, think-tag filtering, reasoning_tokens extraction
- `backend/app/services/registry.py` — reasoning config, headroom, system_prompt_mode, effort override, validation
- `backend/app/services/gateway/orchestrator.py` — EmptyResponseError, reasoning kwargs, headroom in TPM estimation, token reconciliation with reasoning
- `backend/app/services/gateway/__init__.py` — EmptyResponseError re-export
- `backend/app/core/config.py` — ENV setting
- `backend/app/api/admin.py` — chaos endpoint ENV guard
- `backend/app/services/retrieval_pipeline.py` — HyDE warning log improvement
- `backend/tests/test_gateway_orchestrator.py` — FakeModelRegistry reasoning support, 4 new EmptyResponseError tests
- `config/models.yaml` — reasoning blocks per model
- `config/routing.yaml` — reasoning_effort_override on hyde

**Verified:**
- 127 tests pass
- ThinkTagFilter handles all edge cases: split tags at every character boundary, multiple blocks, unclosed blocks, innocent `<`, empty input
- EmptyResponseError correctly falls through to next candidate without tripping circuit breaker or retrying
- Reasoning params are vendor-specific and validated at config load (include_reasoning + format = rejected)
- Token reconciliation includes reasoning tokens

**Tech added:** None (all dependencies already present)

---

## Phase 5.3: Reasoning Effort Validation Fix + HyDE Eval Flag (complete)

**What was fixed:**
- `reasoning_effort_override: none` on the hyde route was invalid for most candidates — gpt-oss accepts only `low|medium|high`, Gemini 3.x only `low|medium|high`. Both cloud HyDE candidates likely returned 400 → silent fallback to local models on every HyDE call
- Added `allowed_efforts` per reasoning model in `config/models.yaml` — each model declares which effort values its provider accepts
- New symbolic override `minimum` — resolves per model to its lowest allowed effort (gpt-oss → `low`, qwen → `none`, Gemini 2.5 → `none`, Gemini 3.x → `low`). Hyde route now uses `reasoning_effort_override: minimum`
- Config-load validation: every model's default effort and every route's concrete override must be in the model's `allowed_efforts`. On violation, reload fails with ERROR log and keeps previous config
- `BadRequestError` messages now logged in attempt records (truncated to 300 chars) so config errors are visible in `llm_usage_log`
- `POST /api/admin/reload-config` returns 400 on validation failure instead of silently loading invalid config

**Live verification (2026-10-18):**
- `smoke_models.py --routes`: hyde route — gemini-flash-lite (effort low) OK, groq-small (effort low) OK → 2/2. Confirms the 5.3 fix: cloud HyDE candidates now accepted
- `eval_retrieval.py --hyde-only --label hyde-dsa-only` (DSA-only corpus):
  - HyDE triggered on 2/44 Layer-3 queries (4.5%) — "graphs stuff", "number of islands problem"; model: groq-small
  - Hit@5 0.9773, MRR 0.8356 — identical to `calibrated` (no-LLM) → no measurable effect on this eval set
  - HyDE adds ~1.0s per trigger (≈1.4s vs ≈0.39s p50)
  - Observation: HyDE triggered on a specific question with weak KB coverage and not on some vague ones → the trigger reflects low reranker confidence (vague query OR coverage gap), not vagueness alone
  - Eval has only 3 vague queries → under-powered for HyDE; extended in Phase 6A
**Other additions:**
- `scripts/smoke_models.py --routes` — tests each reasoning model in routes with effort overrides, reports resolved effort and pass/fail per (route, model)
- `scripts/eval_retrieval.py --hyde-only` — enables HyDE LLM calls but skips answer generation. Records `hyde_triggered_count`, per-query HyDE details (model, rerank score), and HyDE model used
- Moved "HyDE effectiveness unmeasured" back to Open in ISSUES.md — tooling ready but live run pending
- Fixed test counts in PROGRESS.md (removed incorrect "conftest fixtures" from Phase 5.1 and 5.2 counts)

**Verified:**
- 138 tests pass

**Tech added:** None (all dependencies already present)

---

---

## Phase 6A: Multi-Domain Knowledge Base — Plumbing + Databases, Caching/Redis, Messaging ✅

**What was built:**

### Infrastructure (Sections 0-5, 9-10)
- **YAML frontmatter on all KB docs**: every .md file has required frontmatter (domain, topic, title, level, tags, related, references, reviewed: false, last_reviewed: null). `_parse_frontmatter()` in loader validates required keys; `FrontmatterError` raised on missing/invalid frontmatter
- **Markdown-aware chunker** (`backend/app/services/chunker.py`): heading-first splits, code block protection (null-byte placeholders), `heading_path` context prefix ("Parent > Child > Section"), paragraph→sentence→word fallback for oversized chunks. Replaces simple recursive splitter
- **Collection rename**: `dsa_knowledge` → `kb_chunks` throughout code, config, and .env
- **Domain payload index**: Qdrant `PayloadSchemaType.KEYWORD` index on `domain` field for efficient domain-scoped queries
- **Domain-aware retrieval**: `domains: list[str] | None` parameter flows from chat API → retrieval pipeline → semantic_search (Qdrant `MatchAny` filter) → BM25 index (in-memory set filter) → HyDE re-search
- **Ambiguous term handling**: terms loaded from `config/domains.yaml` at startup into `app.state.ambiguous_terms`. Intent matcher and anchor matcher skip (return None) when query contains an ambiguous term and no domain filter is specified — forces fallback to Layer 3 for cross-domain terms like "heap", "index", "queue", "hash", "partition", "B-tree", "LRU", "lock", "replication"
- **Cache correctness (not actually wired — see 6A checklist)**: `services/cache.py` can store and filter on `kb_version` and `domains`, but the chat endpoints only pass `embedding_model`, so re-ingestion does not invalidate cached answers by itself
- **KB version tracking**: `kb_version` = sha256 over sorted (path, content_hash) pairs, truncated to 16 hex chars. Printed during ingestion
- **Batch embedding in ingestion**: all chunks embedded in one call (was per-file), upserted in batches of 100
- **KB API** (`backend/app/api/kb.py`): `GET /api/kb/domains` (enabled domains), `GET /api/kb/docs` (per-file info with domain, title, reviewed status, chunk count)
- **Domain config** (`config/domains.yaml`): 4 enabled domains (dsa, databases, caching, messaging) with display_name, description, ambiguous_terms. 5 disabled Phase 6B domains
- **KB lint** (`scripts/kb_lint.py`): validates frontmatter on all KB docs (required keys, domain matches directory, reviewed is bool, tags is list). Also used as pytest fixture
- **KB review** (`scripts/kb_review.py`): lists unreviewed docs with --domain filter
- **New tests** (`backend/tests/test_multi_domain.py`, all offline): frontmatter parsing, markdown chunker, BM25 domain filter, ambiguous term handling, KB lint integration

### Knowledge Base Content (Sections 6-7)
- **11 databases documents** in `data/kb/databases/`: relational-model, sql-fundamentals, indexing, transactions, query-optimization, replication, partitioning, nosql-overview, connection-pooling, schema-migrations, database-monitoring (1350-1675 words each)
- **8 caching documents** in `data/kb/caching/`: caching-strategies, eviction-policies, redis-data-structures, redis-persistence, distributed-caching, cache-invalidation, cache-patterns, cdn-and-http-caching (1550-2020 words each)
- **9 messaging documents** in `data/kb/messaging/`: message-queues-intro, kafka-fundamentals, rabbitmq-fundamentals, event-driven-architecture, async-communication, message-serialization, delivery-guarantees, stream-processing, dlq-and-retry (1534-1783 words each)
- **70 new anchors** in `data/anchors.yaml`: 25 databases, 20 caching, 25 messaging curated Q&A pairs (earlier text said 75 / 25 caching; the caching section header says 25 but contains 20)
- **12 new intents** in `config/intents.yaml`: 4 databases, 4 caching, 4 messaging regex patterns with pre-computed answers

### Eval Expansion (Section 8)
- **60 new eval queries** in `data/eval_queries.yaml` (136 total − 76 before; earlier text said 75): 15 databases, 10 caching, 10 messaging, 8 cross-domain, 12 ambiguous-term hard negatives (with `must_not_layer: ["intent"]`), 5 vague queries
- Total eval set: 126 in-domain + 10 OOD = 136 queries

**Why each piece:**
- YAML frontmatter: enables domain-aware ingestion and retrieval without path-based heuristics. Required keys prevent incomplete docs from entering the KB
- Markdown-aware chunking: heading-based splits keep semantic boundaries intact. Code block protection prevents splitting mid-example. Heading path provides context when a chunk is viewed in isolation
- Domain filter plumbing: users can scope queries to specific domains (e.g., "only databases") for precise answers. Without filters, ambiguous terms like "index" return results from DSA and databases
- Ambiguous term bypass: prevents Layer 1/2 from returning a single-domain answer for terms that span multiple domains. "What is a heap" without domain context should search all domains, not return the DSA-only intent answer
- KB version in cache: prevents stale cache hits after content updates. If the KB changes, old cache entries don't match
- 28 new domain docs: comprehensive coverage of databases, caching/Redis, and messaging enables the platform to handle study queries beyond DSA
- 70 new anchors + 12 intents: fast-path routing for common domain questions without LLM calls

**Corpus stats:**
```
66 documents (38 DSA + 11 databases + 8 caching + 9 messaging)
1022 chunks in kb_chunks collection
270 anchors authored in data/anchors.yaml (200 DSA + 70 new); 268 points in semantic_anchors (2 duplicate questions collapse to one ID)
53 intents in config/intents.yaml (counted in 6A.2; earlier text said 52)
KB version: 82a2f3d397bb5fbb
```

**Eval progression (--no-llm; read from eval_results/*.json):**
```
Run                          Chunks  In-domain  Hit@5   MRR     Route Acc  FP       OOD
calibrated (Phase 4.5)         182      66      0.9773  0.8356   83.3%     0/15    100%   DSA only
post-6a                       1022     126      0.9639  0.8472   74.6%     0/24    100%   4 domains, old expectations
post-6a-calibrated *          1022     126      0.9639  0.8472  100.0%     0/24    100%   * 32 expectations edited to match output
6a-restored-expectations      1022     126      0.9639  0.8472   83.3%     0/24    100%   (6A.1) same code and index, expectations restored
```
Hit@5/MRR across the first row and the others are not like-for-like (66 DSA-only vs 126 queries over 4 domains).

**Key results (as corrected in 6A.2):**
- The "100% routing accuracy" reported at the end of 6A came from editing expectations until they matched the system's output (74.6% before the edits; 32 expectations changed). The honest value on the same index and code is 83.3%
- Hit@5 0.9773 → 0.9639 and MRR 0.8356 → 0.8472 are on different query sets; do not read them as a regression or an improvement
- OOD refusal 100%, hard-negative false-positive rate 0/24
- Earlier text claimed "all ambiguous-term hard negatives correctly bypass Layers 1/2". They did route to Layer 3, but 6A.2 shows the bypass is not what causes it: turning the ambiguity logic off changes routing for 0 of 126 in-domain queries

**Verified:**
- All 66 KB documents pass `scripts/kb_lint.py` (frontmatter validation)
- 155 tests pass (as recorded at the end of 6A)
- Full re-ingestion: 66 docs → 1022 chunks into `kb_chunks`, 268 anchor points into `semantic_anchors`

**Tech added:** None (all dependencies already present)

---

## Phase 6A retroactive checklist (added in 6A.2)

Checked against the original Phase 6A spec, section by section. "Done" means verified in the repo or on the running server in 6A.2.

| Spec § | Item | Status | Notes |
|---|---|---|---|
| 0 | `pre-6a` baseline run; fix the BM25 "O(1)" claim | Done | `eval_results/…_pre-6a.json`; wording fixed in Phase 4.5 and ISSUES |
| 1 | `data/kb/<domain>/` layout, frontmatter on all docs, `domains.yaml` with 6B disabled, loader errors name the file | Done | 66 docs. `related` entries are not validated |
| 2 | Markdown-aware chunker | Partial | Heading splits and code-block protection exist. The stored payload has no `heading_path` or `kb_version` field, and no separate raw `text` (the `[heading path]` prefix is inside `text`). Oversized-code-block-as-own-chunk with a warning: not verified. `md-chunking` run on DSA only: Hit@5 unchanged, MRR 0.8356 → 0.8227 (−0.0129). The spec said keep the chunker only if nothing regressed; it was kept and the decision was not recorded |
| 3 | One collection with a `domain` payload; payload index; domain filter in semantic + BM25; `kb_version`; rebuild-BM25 hook; batch embedding | Partial | Done: one collection `kb_chunks`, keyword index on `domain` in both collections, filters in semantic and BM25, batch embedding, BM25 rebuild hook (added in 6A.1). Not done: `kb_version` is computed and printed by ingestion but never stored in payloads or app state. The one-collection rationale was never written down; it is: cross-domain questions need one search space, one BM25 index, and filtered search on an indexed field is cheap |
| 4 | `domains` request param, 422, hard filter, `detected_domains`, `/api/kb/*` | Partial | `domains` accepted on POST and GET. 422 for unknown domains only on POST (the GET stream endpoint does not validate). Explicit `domains` filters Layer 3 only: the intent/anchor matchers use it just to skip the ambiguity bypass and do not filter by domain. `detected_domains` is the sorted set of domains of the returned chunks, not the normalized rerank-score share the spec asked for. `GET /api/kb/domains` returns id/name/description only, without enabled flag, doc/chunk counts or % reviewed. Fail-open rationale was never documented: a wrong automatic filter removes the right document before the reranker sees it, and that recall loss cannot be recovered. The `--auto-filter-threshold` experiment was not run |
| 5 | Ambiguous terms across Layers 1/2/3 | Partial | Flat `ambiguous_terms` list rather than term → domains map. Intents have no `domain` (0 of 53); anchors had none until 6A.2 (derived at ingestion). The "skip Layer 1 unless a disambiguating word is present" rule is not implemented: disambiguator lists are loaded but not used by routing. Layer-2 close-score rule exists but was inert until 6A.2 (anchors lacked `domain`). The Layer-3 system prompt was not generalized and has no "different meanings" instruction; its "note unreviewed sources" instruction cannot work because chunk `reviewed` flags are not put in the prompt context |
| 6 | 28 content docs (11 / 8 / 9), original wording, 800–2000 words, fixed section template | Partial | 28 docs, 1324–1991 words each, `reviewed: false`. 13 spec topics have no file of that name: databases `isolation-levels`, `locking-and-mvcc`, `normalization-denormalization`, `postgresql-essentials`, `mongodb-data-modeling`; caching `redis-atomicity-transactions-lua`, `redis-patterns`, `cache-failure-modes`; messaging `idempotency`, `aws-sqs`, `queue-vs-pubsub-vs-log`, `ordering-and-partitioning`, `outbox-pattern` (counterparts were judged by topic, e.g. `transactions.md` for `transactions-acid`; some content may be covered inside other docs, not checked). 13 files exist that the spec did not list. The section template was not followed (no "Interview Questions", no "In GroundX" section in any of the 28) |
| 7 | ~25 anchors per domain with `domain`; ~12 intents | Partial | 25 databases, 20 caching, 25 messaging (70, not 75). 12 intents. `domain` field absent in the YAML for both |
| 8 | ~75 new eval queries with `domain` and `expected_sources`, near-domain OOD, richer eval output, five labeled runs, thresholds in config with run references | Partial | 60 queries added (15 / 10 / 10 / 8 cross-domain / 12 ambiguous / 5 vague); spec asked ~15 per domain, 10 vague. No `domain` key on any query. No near-domain OOD queries added (still 10 OOD). Eval output has no per-domain metrics, cross-domain rate, or `detected_domains` accuracy. Runs: `6a-domains-uncalibrated` done (as `post-6a`), `6a-autofilter-*` and `6a-calibrated-hyde` not done. 6A edited 32 expectations to reach 100% routing (restored in 6A.1) |
| 9 | Cache keyed on `kb_version` + domains + model; `unreviewed_sources`; `kb_review`; `kb_lint` | Partial | The cache service supports the keys but the chat endpoints only pass `embedding_model`, so re-ingestion does not invalidate answers (6A.1 made ingestion clear the cache when the server is reachable). Source-level `reviewed` flag in responses done (6A.1); final SSE `unreviewed_sources` not done. `kb_review` has `--mark/--unmark/--stats` flags. `kb_lint` partial (see 6A.1 checklist) |
| 10 | Offline tests | Partial | Frontmatter, chunker, BM25 filter, ambiguity, lint, close-score rule exist. Missing: Qdrant filter object, `kb_version` changes, cache key includes version/domains/model, `detected_domains` computation, API 422 and explicit-filter tests |
| 11 | PROGRESS / ISSUES updates | Partial | Written, with errors corrected in 6A.1 and 6A.2 (anchor and query counts, routing claim, cache claim). The "eval queries were written alongside the content, so scores are optimistic" issue was missing; added in 6A.2 |
| V | Verification list | Partial | Not shown to hold: `"what is a heap"` answering both meanings (prompt lacks the instruction), `"what is a visibility timeout in sqs"` (no `aws-sqs` doc), re-ingest invalidating the cache (not wired). Not checked: the sorted-set cross-domain query, `domains=databases` + `"what is an index"` |

---

## Phase 6A.1: Eval Integrity, Chunk Sizes, Ambiguity Fix, Skipped Measurements ✅ (corrected in 6A.2)

> The first write-up of this section reported identical Hit@5/MRR for every run and said chunk merging caused "no retrieval regression". That was wrong. Numbers below are read from `eval_results/*.json`.

**What was built:**

### Section 1: Restore eval integrity
- Restored 11 anchor expectations that 6A had changed to `full_search`
- Changed 10 new-domain expectations to design intent (6 from `full_search` → `anchor`, 4 confirmed)
- `eval_expectation_changes.md` records every change with a reason. Some of its original justifications were wrong; see the corrections section in that file

### Section 2: Chunk stats + small-chunk merging
- `scripts/chunk_stats.py` for corpus-wide chunk size analysis
- Chunker fixes: `_split_by_headings` keeps headings with empty bodies so parent headings reach the heading stack; `_merge_small_sections` merges adjacent sections under the same H2 and does not flush trivially small buffers at H2 boundaries
- Chunks 1022 → 614 → **568**; median tokens 140 → 204 → 215; chunks under 100 tokens 230 → 78 → 36; smallest chunk 44 → 3 → 55 tokens
- Retrieval effect (`6a-restored-expectations` → `6a1-merged-chunks`): Hit@5 0.9639 → **0.9759**, MRR 0.8472 → **0.8741**, source precision@5 0.5349 → 0.5253 (precision derived from stored top sources). A controlled check in 6A.2 (same code, merging off, 1068 chunks) gave 0.9639 / 0.8514 / 0.5783

### Section 3: DSA-only measurement (partial)
- Run as `--domains dsa` on the 4-domain 568-chunk collection, not as the separate DSA-only collection the spec described. BM25 IDF statistics therefore come from the whole corpus
- The filter selects 68 in-domain queries (the 66 from Phase 4.5 plus "explain how a heap works" and "what is a hash", added in 6A) and 17 hard negatives (was 15). Result: Hit@5 0.9565 (44/46), MRR 0.8457, routing 83.8%
- Not directly comparable with Phase 4.5's 0.9773 / 0.8356. On the 44 Layer-3 queries both runs share: MRR 0.8356 → 0.8386, Hit@5 43/44 → 42/44 ("how does BFS work on a weighted graph" is a new miss). The earlier claim of identical results was wrong

### Section 4: Precise ambiguity handling
- `AmbiguityConfig` (ambiguous terms, compound terms, disambiguators), word-boundary matching instead of substring matching, compound terms ("hash map", "priority queue", "dead-letter queue", "message queue", "b-tree index" …) that override their ambiguous base word, and the Layer-2 close-score rule (top-2 anchors from different domains within 0.03 → Layer 3)
- Measured effect on the eval set: none. Routing is identical for all 136 queries across `6a1-merged-chunks`, `6a1-precise-ambiguity` and `6a1-compound-terms`. The reported 83.3% → 85.7% came from changing three expectations (B-tree index, message queue, dead-letter queue) from `full_search` to `anchor`, a value the system was already producing in every run; it is an expectation edit, not an improvement
- Disambiguator word lists are loaded but not used by routing. The close-score rule could not fire until 6A.2 because anchors had no `domain` payload

### Section 5: Recalibration, auto-filter, Layer-3 misses (partial)
- Thresholds: not recalibrated in 6A.1 (done in 6A.2)
- Auto-filter: analysis only. In the 6A.1 analysis, 84% of Layer-3 queries had ≥70% of the top chunks in one domain and 67% had ≥85%. The `--auto-filter-threshold` eval runs were not done
- Layer-3 miss list: two queries listed; causes added in 6A.2

### Section 6: Skipped 6A items
- `domain` and `reviewed` in response sources; `detected_domains` in retrieval metadata (simplified, see checklist); 422 for unknown domains on `POST /api/chat`; `kb_review.py --mark/--unmark/--stats`; stricter `kb_lint.py`; ingestion now calls `POST /api/admin/rebuild-bm25` and `DELETE /api/cache` when the server is reachable

**Eval runs (all `--no-llm`):**
```
Run                          Chunks  In-dom  Hit@5   MRR     Prec@5  Route    FP     OOD
6a-restored-expectations      1022    126    0.9639  0.8472  0.5349  83.3%   0/24   100%
6a1-merged-chunks              568    126    0.9759  0.8741  0.5253  83.3%   0/24   100%
6a1-dsa-only-merged (dsa)      568     68    0.9565  0.8457  0.5130  83.8%   0/17   100%
6a1-precise-ambiguity          568    126    0.9759  0.8741  0.5253  83.3%   0/24   100%
6a1-compound-terms             568    126    0.9759  0.8741  0.5253  85.7%   0/24   100%
```
Prec@5 for these runs is derived from the stored top sources and the eval file's `expected_sources`; the eval script records it directly from 6A.2 on.

**Corpus stats:** 66 documents (38 DSA + 11 databases + 8 caching + 9 messaging), 568 chunks, 270 anchors authored / 268 points, 53 intents, 136 eval queries.

**Verified:** 178 tests pass; all 66 KB docs pass the (partial) lint.

**Phase 6A.1 completion checklist (rewritten in 6A.2):**
| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Restore eval integrity | Done | 11 restored, 10 changed, documented. Some documented reasons were later shown wrong |
| 2 | Chunk stats + merging | Done | 1022 → 568 chunks. Retrieval effect was misreported at first; corrected above |
| 3 | DSA-only measurement | Partial | `--domains dsa` filter on the 4-domain collection, 68 vs 66 queries |
| 4 | Precise ambiguity handling | Partial | Implemented and unit-tested. No measurable effect on the eval set; disambiguator lists unused by routing; close-score rule inert until 6A.2 |
| 5a | Thresholds recalibrated | Not done in 6A.1 | Done in 6A.2 |
| 5b | Auto-filter experiment | Analysis only | Concentration statistics; `--auto-filter-threshold` runs not done; deferred |
| 5c | Layer-3 miss list with causes | Partial | List in 6A.1; causes added in 6A.2 |
| 6 | Skipped 6A items | Partial | Done as listed above. 422 only on POST; `detected_domains` simplified |
| 6k | `kb_lint` | Partial | Implemented: required keys (domain/topic/title), domain matches directory and is in `domains.yaml`, topic matches file name, `reviewed` is a bool, `tags` is a list, body ≥ 50 words, first heading is H1. Not implemented vs spec: reference URL on non-DSA docs, required section headings, word count 500–2500, unique topic per domain, `related` points to existing topics |
| 7 | Docs housekeeping | Done | Contained errors, corrected in 6A.2 |
| 8 | Completion checklist | Done | This table |

**Tech added:** None (all dependencies already present)

---

## Phase 6A.2: Close-out — Eval Sensitivity, Recalibration, Anchor and Miss Diagnosis ✅

Retrieval work is frozen after this phase. No features and no content were added.

### 1. Is the eval sensitive to the index? Yes.
The premise (identical metrics for 1022 and 568 chunks) came from PROGRESS.md, which was wrong; the saved runs differ (see Phase 6A.1 table). Checked three ways with `scripts/diff_eval_runs.py`, which compares final top-5 chunk IDs, source files and first-correct-rank per query:
```
                                         chunk IDs  chunk text  source list  source set  1st-correct rank   Hit@5            MRR
                                         differ     differ      differ       differ      changed
1022 (6a-restored) vs 568 (6a1-merged)     n/a        n/a        77/83        62/83       16/83             0.9639→0.9759    0.8472→0.8741
1068 unmerged control vs 568 merged        83/83      81/83      71/83        57/83       17/83             0.9639→0.9759    0.8514→0.8741
same run vs itself (tool check)             0/83       0/83       0/83         0/83        0/83
```
The first row uses runs from before chunk IDs were recorded, so only source files can be compared. The second row is a controlled A/B: same code and corpus, merging disabled, ingested into a separate collection. Every eval JSON now records the collection name, point count, `kb_version`, chunk-size stats, a content hash of all chunks, anchor point count, chunker settings, thresholds and config file hashes. Caveat: `kb_version` hashes file content only, so the merged and unmerged indexes share `82a2f3d397bb5fbb`; the chunk content hash is what tells them apart.

**Source precision@5** (fraction of the returned top-5 chunks whose file is in `expected_sources`, averaged over Layer-3 queries): 0.5253 on the current index, 0.5783 on the unmerged control. About half of the context handed to the LLM comes from files that are not expected sources.

### 2. Threshold recalibration (`scripts/calibrate_thresholds.py`, 136-query set, 568 chunks)
The script was changed first: rerank scores now come from the real pipeline, "pick" rules are stated (anchor and cache: the lowest zero-FP value; the old code picked the highest), the cache pairs gained non-DSA and cross-domain near-miss pairs (30 paraphrase, 32 near-miss), and 12 near-domain out-of-scope probes were added to the refusal sweep.

| Threshold | Old | Sweep picked | Applied | Reason |
|---|---|---|---|---|
| Anchor | 0.92 | 0.92 | No change | Lowest value with 0/15 hard-negative false positives (0.91 gives 1). 27/45 expected-anchor queries hit; 0.85 would hit 35/45 but with 6/15 false positives |
| Relevance (refusal) | 0.20 | 0.113 | No | Midpoint of the gap (OOD max rerank 0.017, in-domain min 0.209), but 0.113 and 0.20 refuse the same 10/10 OOD and 10/12 near-domain probes and refuse 0/65 in-domain queries; no measured benefit, and the OOD set is too easy to justify lowering it. See open issue on near-domain leaks |
| HyDE trigger | 0.25 | none | No | Not auto-picked. 2/65 Layer-3 queries trigger (3.1%). There are only 2 Hit@5 misses (top rerank 0.457 and 0.9995), so no basis to move it; its benefit can only be measured with an LLM-enabled run |
| Cache similarity | 0.92 | 0.92 | No change | Lowest value with 0/32 near-miss false hits. Highest near-miss is 0.913 ("time vs space complexity of binary search"), so the margin is thin. 7/30 paraphrases hit |

`6a2-calibrated` equals `6a1-compound-terms` on every metric (nothing was applied).

### 3. The 18 anchor routing misses
Earlier explanation ("the anchor collection grew from 198 to 270 points") was wrong: similarity is computed per query–anchor pair, so more anchors cannot lower it, and 11 of the 18 were already misses in Phase 4.5, when the threshold was raised to 0.92 with 198 anchors. Classification (`scripts/diagnose_anchor_misses.py`):
- (a) below the 0.92 threshold: **18**; (b) blocked by the ambiguity rule: 0; (c) blocked by the close-score rule: 0; (d) wrong expectation: 0
- Top-1 similarities: min 0.741, median 0.849, max 0.916; 2 below 0.80, 8 in 0.80–0.85, 7 in 0.85–0.90, 1 in 0.90–0.92
- Three were flagged as possible wrong expectations (BFS traversal, priority-queue ordering, trie autocomplete). Reading the anchors, each has an anchor whose answer addresses the question (level-by-level queue traversal; highest priority dequeued first via a heap; autocomplete named), so they stay (a)
- All 18 are served correctly by Layer 3: Hit@5 18/18, MRR 0.963, mean 393 ms. Cost is latency and an LLM call, not wrong answers. No threshold change; a reranker-verified anchor band (0.85–0.92) is a later idea

### 4. The 2 Layer-3 misses (`scripts/diagnose_l3_miss.py`)
- **"how does BFS work on a weighted graph"**: wrong (incomplete) expectation plus ranking. The final five chunks all come from `dsa/patterns/pattern-bfs-shortest-path.md`, whose text answers the question directly (lines 42, 64–66, 116: BFS only guarantees shortest paths with equal weights, use Dijkstra or 0-1 BFS). The expected `graphs-traversal.md` chunks rank 7th–16th after rerank (0.991–0.910) and `graph-shortest-path.md` has one candidate at 0.012. The expectation is left unchanged; adding the pattern doc is proposed in `eval_expectation_changes.md`, not applied
- **"explain the LRU algorithm"**: ranking (pipeline). The reranker puts the expected chunk first (0.4567, "LRU (Least Recently Used)" in `caching/eviction-policies.md`) but it is absent from the final five, which have rerank scores 0.097, 0.001, 0.0002, 0.004, 0.0000. MMR re-scores candidates by raw embedding similarity instead of the rerank score and dropped the best chunk. Both meanings of LRU were in the 20 candidates (caching at rank 1, DSA `hash-maps.md` LRU Cache at rank 4); neither made the final five, so the ambiguity is not the limiting factor. The DSA meaning is thinly covered (3 mentions in `linked-lists.md`, 1 in `hash-maps.md`): added to the 6B content list
- **MMR ablation (no code change)**: on the 83 Layer-3 queries, top-5 by rerank score vs current MMR: Hit@5 0.9759 vs 0.9759, MRR 0.8582 vs 0.8741, **source precision@5 0.6530 vs 0.5253**. MMR drops the reranker's #1 chunk for 16/83 queries. Only 2 queries differ in hit (MMR wins "binary search with duplicates", rerank-only wins the LRU query). Decision needed; see ISSUES.md

### 5. Code changes in 6A.2
- `eval_retrieval.py`: index fingerprint, thresholds and config hashes in every result, per-query chunk IDs/hashes/scores, `source_precision_at_5`
- `diff_eval_runs.py` (new), `diagnose_anchor_misses.py` (new), `diagnose_l3_miss.py` (new), `calibrate_thresholds.py` (rewritten selection rules, see above)
- **Anchors now carry a `domain` payload** derived from the KB doc topic at ingestion (every anchor topic maps to exactly one KB domain; the topic-to-domain map is part of the ingest change hash). Before this, the Layer-2 close-score rule could never fire on the real collection because it requires both anchors to have a domain; the unit tests passed only because their mocks set one. With the payload present the rule fires on 0 of 126 eval queries (closest cross-domain case among above-threshold queries has a 0.207 gap)
- **Mid-stream provider failures are no longer swallowed.** `safe_stream` used to log and end silently after tokens had been sent, so `chat.py` never reached its `partial: true` branch and the truncated answer was cached. `safe_stream` now re-raises and `pace_tokens` propagates source errors after delivering buffered text. `test_stream_after_tokens_no_fallback` was updated to expect the error; `tests/test_pacer.py` is new. One truncated cache entry created by the first demo run was removed

### 6. `scripts/chaos_demo.py` (run live against the dev server)
```
Scenario                       Expected                                                  Result
A  stream interrupt            final.partial=true, cache unchanged                       PASS (4 chars streamed, entries 9→9)
B1 fallback                    answered by a provider other than groq                    PASS (served by ollama)
B2 circuit opens               groq OPEN once failures ≥ 3                               PASS (4 failures)
B3 open circuit is skipped     groq not attempted                                        PASS (4 → 4)
B4 HALF_OPEN trial reopens     cooldown doubled after failed trial                       PASS (~61 s)
B4b trial is one attempt       exactly 1 failed attempt                                  FAIL (4 attempts; known gap)
B5 recovery                    trial succeeds, circuit closed                            PASS
C  chaos off                   enabled=false                                             PASS
```
The first run, before the stream fix, failed A: the final event was not flagged partial and a 7-character answer entered the cache. B4b is left red on purpose: `half_open_used` is never set by production code, so the half-open "one trial" is not enforced. The fallback landed on local Ollama rather than Gemini because both Gemini candidates on that route return 404 (see ISSUES.md).

**Eval runs:** `6a2-baseline`, `6a2-sens-unmerged` (control run on a separate 1068-chunk collection, since removed), `6a2-calibrated`, `6a2-anchor-domains` (final state: 85.7% routing, Hit@5 0.9759, MRR 0.8741, precision@5 0.5253, FP 0/24, OOD 100%). Per-domain Layer-3 on the final run, grouped by the domain set of `expected_sources`: dsa n=46 Hit@5 0.978 / MRR 0.850; databases n=10 1.000 / 0.845; caching n=10 0.900 / 0.900; messaging n=8 1.000 / 1.000; cross-domain n=9 1.000 / 0.889 (pooled).

**Verified:** 185 tests pass.

**Phase 6A.2 completion checklist:**
| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Eval metadata fields + diff script + sensitivity verdict | Done | Eval is sensitive; earlier "identical metrics" was a documentation error. Old runs lack chunk IDs, so the 1022 vs 568 comparison is source-level only; the controlled A/B is chunk-level |
| 1b | Source precision@5 metric | Done | Recorded per query and in metrics |
| 2 | Thresholds recalibrated + table + `6a2-calibrated` run | Done | All four values kept; reasons in the table |
| 3 | 18 anchor misses classified; only (b)/(c)/(d) fixed | Done | 18 × (a); nothing to fix in (b)/(c)/(d). Separately fixed the inert close-score rule (anchor `domain` payload) |
| 4 | 2 Layer-3 misses classified | Done | Incomplete expectation + ranking; ranking (MMR) |
| 5 | `chaos_demo.py` ready | Done | Ran live; one intentional red line (B4b) |
| 6 | ISSUES/PROGRESS corrections + both checklists | Done | |

**Tech added:** None

---

## Phase 7A: Pre-UI Fixes + Query Logging + Minimal Study UI ✅ (completed and corrected in 7A.1)

### Section 0.1: MMR on rerank scores + λ sweep ✅
- **MMR relevance term changed**: `maximal_marginal_relevance()` now uses `candidate.similarity_score` (rerank score) for relevance instead of computing embedding cosine with the query. Diversity term unchanged (embedding cosine between candidate pairs). This ensures the first pick is always the reranker's #1 chunk
- **λ sweep** (`--mmr-lambda` added to `eval_retrieval.py`): tested λ ∈ {0.5, 0.7, 0.85, 1.0}. Results: λ=0.85 chosen — Hit@5 0.9759, MRR 0.8669, source precision@5 0.6313 (up from 0.5253 at λ=0.7)
- **Config**: `MMR_LAMBDA` changed from 0.7 to 0.85
- **Tests**: 4 new tests in `backend/tests/test_mmr.py` (first pick = top rerank, near-duplicate demotion, λ=1.0 = rerank order, fewer candidates than top_k)
- 189 tests pass

### Section 0.2: HALF_OPEN single trial ✅
- **Circuit breaker refactored**: split `is_closed()` into `may_attempt()` (read-only, for router pre-filtering) and `acquire_attempt()` (consumes the trial, for orchestrator)
- **Orchestrator re-checks**: `acquire_attempt()` called before each candidate and before each retry in both `gateway_complete` and `gateway_stream`
- **Tests**: 3 new tests in `TestHalfOpenSingleTrial` — exactly one attempt reaches the provider, two candidates on same half-open provider get one attempt, circuit opening mid-request stops further attempts
- chaos_demo.py B4b now passes
- 192 tests pass

### Section 0.3: Dead model IDs + ModelNotFound handling ✅
- **Dead models fixed**: `gemma-4-26b-it` → `gemma-4-31b-it`, `gemini-2.5-flash` → `gemini-3.8-flash` (Google deprecated both; discovered via `list_provider_models.py` and `smoke_models.py`)
- **`ModelNotFoundError`** added to error taxonomy (`backend/app/adapters/errors.py`): carries `model_id` and `provider`, raised on 404 from any OpenAI-compatible provider
- **Model-level disable**: `ModelRegistry.disable_model(name, reason)` sets `model.available = False`; router skips unavailable models; orchestrator catches `ModelNotFoundError` and disables the specific model (not the provider)
- **Not retried**: `ModelNotFoundError` added to `PERMANENT` tuple in retry.py
- **Not a circuit breaker failure**: `ModelNotFoundError` inherits `LLMAdapterError`, not `HEALTH_FAILURES`, so it does not trip the breaker
- **Admin visibility**: `/api/admin/providers` now shows `disabled_models` list per provider
- **Re-enabled on reload**: `POST /api/admin/reload-config` reloads models.yaml, restoring `available: true`
- **Tests**: 4 new tests in `TestModelNotFound` — disables model and falls back, does not open circuit, is not retried, disabled model skipped by router on subsequent requests
- **Smoke test**: 9/9 enabled models pass (Gemini has transient 500/503 on streaming but all complete calls succeed)
- 196 tests pass

### Section 0.4: Cache keyed on kb_version + domains ✅
- **`kb_version` computed at startup** from Qdrant chunk content hashes via `backend/app/services/kb_version.py`
- **Cache now keyed on** `kb_version` + `domains` — both wired into `find_cached_response()` and `store_response()` in all chat code paths (POST and GET stream)
- **Tests**: 5 new tests in `backend/tests/test_cache.py` — same version+domains hits, different version misses, different domains misses, no domains vs domains misses, no version matches no version
- 203 tests pass

### Section 0.5: Multi-domain answer prompt with source headers ✅
- **System prompt updated**: instructs the model about different domains/meanings for same terms across domains
- **Source headers in context**: each chunk formatted as `[n] source_file | domain | reviewed/unreviewed`
- **`detected_domains` changed**: now a rerank-score share dict `{domain: proportion}` instead of `sorted(set)`
- **Tests**: 2 new tests in `TestPromptBuilder` — source headers include domain+reviewed, system prompt mentions different domains
- 203 tests pass

### Section 0.6: Small items + 7a-fixes eval run ✅
- **Duplicate anchors removed**: 2 duplicate questions removed from `data/anchors.yaml` (indices 184 and 194); now 268 entries, 268 unique
- **BFS weighted graph eval**: added `dsa/patterns/pattern-bfs-shortest-path.md` to expected_sources (owner-approved)
- **7a-fixes eval run**: Hit@5 0.9759, MRR 0.8729, Source Prec@5 0.6410 (up from 0.5253), FP 0/24, OOD 100%, routing 85.7%
- 203 tests pass

### Section 1: Query logging backend ✅
- **`query_log` module** (`backend/app/services/query_log.py`): `generate_query_id()` returns UUID4, `log_query()` writes to MongoDB with query_id, query, domains, retrieval, gateway, answer_preview (first 500 chars), sources, cached flag, kb_version, created_at
- **All chat code paths** (POST cached/intent/anchor/full, GET stream cached/precomputed/no-docs/live) now generate a `query_id`, return it in responses, and call `log_query()` as a background task
- **MongoDB indexes**: `query_log.created_at` and `query_log.query_id` (unique) created at startup
- 203 tests pass

### Section 2: Feedback + query log endpoints + eval-candidate export ✅
- **Feedback endpoint** (`POST /api/feedback/{query_id}`): validates query_id exists in query_log, accepts rating (-1 or 1) + comment, stores in `feedback` collection, updates `feedback_rating` on the query_log doc
- **Logs endpoint** (`GET /api/logs`): paginated query log viewer (limit/skip/rating filter), returns logs + total count
- **Eval-candidate export** (`scripts/export_eval_candidates.py`): pulls thumbs-down queries (or all with `--all`) from query_log, exports YAML for eval candidates
- **CORS middleware** added to backend for `http://localhost:3000`
- **Tests**: 6 new tests in `backend/tests/test_feedback.py` — submit thumbs up, thumbs down, query not found, invalid rating, list logs, list with filter
- 209 tests pass

### Section 3: Minimal study UI ✅
- **Next.js App Router + TypeScript + Tailwind** scaffolded in `frontend/`
- **Ask page** (`/`): textarea input with domain filter, SSE streaming with typing cursor, source list with expandable snippets showing domain + reviewed status + rerank score, "How this was answered" collapsible panel (retrieval layer/intent/anchor/domains + gateway model/latency), thumbs up/down feedback buttons
- **History page** (`/history`): paginated query log viewer with thumbs up/down/all filter, shows layer, model, cached status, domains, timestamps
- **Components**: `AskForm`, `SourceList`, `RoutePanel`, `FeedbackButtons`, `HistoryView`
- **API config**: `NEXT_PUBLIC_API_URL` in `.env.local`, defaults to `http://localhost:8000`
- `npm run build` passes clean; both `/` and `/history` routes compile

### Section 4: Live runs ✅
- **Smoke test**: 9/9 enabled models pass (groq-large, groq-small, groq-qwen, gemini-flash, gemini-flash-lite, gemma4-26b, local-llama, local-mistral, local-gemma)
- **Eval (--no-llm)**: `7a-final` — Hit@5 0.9759, MRR 0.8729, Prec@5 0.6410, FP 0/24, OOD 100%, routing 85.7%
- **Eval (--hyde-only)**: `7a-hyde` — HyDE triggers on 2/83 Layer-3 queries, no metric change; model: groq-small
- **5-question walkthrough**:
  1. "What is binary search?" → Layer 3, grounded answer citing `binary-search.md` [1][5]
  2. "Compare B-tree indexing in databases vs BST in DSA" (domains: databases, dsa) → Layer 3, cross-domain answer with both domains, notes unreviewed content
  3. "What is a heap?" (no domain) → Layer 3 (ambiguity bypass), answers from DSA
  4. "How does Redis handle cache eviction?" (domains: caching) → Layer 3, domain-scoped, groq-large model
  5. "What is the weather in Tokyo?" → OOD refusal: "I don't have enough information"

### Section 5: Docs ✅
- PROGRESS.md updated with Sections 0.4–0.6, 1, 2, 3, 4
- ISSUES.md updated: resolved 4 issues (cache keying, system prompt, duplicate anchors, domain validation), added 2 new Phase 7A issues (no auth, CORS localhost-only)
- Roadmap updated below

### Section 6: Phase 7A Completion Checklist

| # | Item | Status | Notes |
|---|---|---|---|
| 0.1 | MMR uses rerank scores; λ sweep; λ=0.85 chosen | Done | Prec@5 0.5253→0.6313; 4 new tests; 189 pass |
| 0.2 | HALF_OPEN single trial enforced | Done | `may_attempt()` / `acquire_attempt()` split; chaos B4b passes; 192 pass |
| 0.3 | Dead model IDs fixed; ModelNotFoundError handling | Done | gemma-4-31b-it, gemini-3.8-flash; model-level disable; 9/9 smoke; 196 pass |
| 0.4 | Cache keyed on kb_version + domains | Done | `compute_kb_version` at startup; all cache paths wired; 5 new tests; 203 pass |
| 0.5 | Multi-domain system prompt + source headers | Done | Domain + reviewed in context; detected_domains as score share; 2 new tests; 203 pass |
| 0.6 | Duplicate anchors removed; BFS expectation; 7a-fixes eval | Done | 268 unique anchors; Hit@5 0.9759, MRR 0.8729, Prec@5 0.6410 |
| 1 | Query logging (query_id in responses + MongoDB) | Done | All 8 chat code paths log; query_log indexes at startup |
| 2 | Feedback endpoint + logs endpoint + export script | Done | POST /api/feedback/{query_id}; GET /api/logs; export_eval_candidates.py; 6 tests; 209 pass |
| 3 | Minimal study UI (Next.js + TS + Tailwind) | Done | Ask page (streaming + sources + route panel + feedback); History page; build passes |
| 4a | Smoke test | Done | 9/9 models pass |
| 4b | Eval (--no-llm) | Done | 7a-final: Hit@5 0.9759, MRR 0.8729, Prec@5 0.6410, FP 0/24, OOD 100% |
| 4c | Eval (--hyde-only) | Done | 7a-hyde: 2/83 HyDE triggers, no metric change |
| 4d | 5-question walkthrough | Done | All 5 verified: factoid, cross-domain, ambiguous term, domain-scoped, OOD refusal |
| 5 | PROGRESS.md + ISSUES.md + roadmap | Done | Sections 0.4–4 documented; 4 issues resolved; 2 new added |
| 6 | This checklist | Done | |
| — | Tests never hit network | Yes | respx for HTTP, fakeredis for Redis |
| — | API keys only from .env | Yes | No keys in code, logs, or endpoints |
| — | Free-tier limits in YAML only | Yes | config/models.yaml + config/providers.yaml |
| — | No eval expectation edits except owner-approved BFS | Yes | Only `pattern-bfs-shortest-path.md` added to BFS expected_sources |

---

## Phase 7A.1: Complete 7A — routing check, full query log, UI gaps, bench ✅

A review of 7A against its spec found one suspected regression and several items that were simplified or dropped without being marked in the checklist. This phase completes 7A; no features beyond the 7A spec were added.

### 1. "What is binary search?" served by Layer 3: cause and a related bug

| Path | Result |
|---|---|
| Eval pipeline call (intent matcher + anchor matcher, `domains=None`, ambiguity config) | no intent; best anchor 0.8422 ("How does binary search work and what are its requirements?") < 0.92 → Layer 3 |
| `POST /api/chat` | Layer 3 answer (later calls: `cache`, because that Layer-3 answer was cached) |
| `POST /api/chat` with `"domains": []` | Layer 3 (see the cache bug below) |
| `GET /api/chat/stream`, no `domains` | `cache` (the same cached Layer-3 answer) |
| `GET /api/chat/stream`, exactly as the UI sends it | the UI omits `domains` when the field is empty, so this is the row above |

**Cause: a coverage gap, not a code-path difference.** There is no intent for a plain "what is binary search" and the closest anchor scores 0.8422 against the 0.92 threshold (the same cause as the 18 anchor misses in 6A.2). The API path and the eval path route identically; the eval simply has no plain "what is X" query for this topic. Recorded in ISSUES.md; not fixed here because it is retrieval content work.

**A real path difference found while checking, and fixed:**
- Cache lookups with no `domains` skipped the domain filter, so an unfiltered question could be answered from an entry cached for `domains=["databases"]` (the 7A cache tests covered only the other direction). `domains: []` and `null` were also cached separately, and `["dsa","databases"]` differed from `["databases","dsa"]`.
- Fix: lookups always filter on domains; the API normalizes domains (trim, de-duplicate, sort, empty → none) on POST and GET. 4 new tests (3 cache, 1 normalization).

**`scripts/api_route_check.py`** sends 15 eval queries (5 intent, 5 anchor, 5 full_search whose direct layer equals the expected layer) through `GET /api/chat/stream` exactly as the UI does and compares the final event's layer with the real `retrieval_pipeline` result. Exit 1 on any mismatch. Run result: **15/15 match**. (A full_search query answered from cache is accepted and flagged, because only Layer-3 answers are cached.)

### 2. Query log completed

Each `query_log` row now holds what answer grading (7B) and gap analysis (6B) need:
- `answer` (full text, not a 500-char preview), `partial`, `refused`, `cached`, `layer`, `top_rerank_score`, `kb_version`, `domains`
- `route`: layer, `matched_intent` (pattern/topic/confidence), `matched_anchor` (question/similarity/topic), `anchor_best_similarity` (also on a miss, so "L2 miss (best 0.87)" can be shown), `hyde_triggered`, `refused`, `cache_hit`
- `retrieval`: final `chunks` (chunk ID, file, domain, heading path, rerank score), `top_rerank_score`, `detected_domains`, `retrieval_time_ms`
- `gateway`: query type, final model, provider, `was_fallback`, `attempted` and `skipped` candidate summaries, `ttft_ms`, `latency_ms`, `total_ms`, `tokens` (input/output/reasoning/estimated), cost. The orchestrator fills a caller-supplied `trace` dict (no change to return values)
- An interrupted stream is now logged with its partial text and `partial: true`, and its final event carries the `query_id` (before, it was not logged at all)
- Background log tasks are held in a set; a bare `create_task` can be garbage-collected, which would silently drop rows

`heading_path` was not in the Qdrant payload (it was only inside chunk text), so the chunker now emits it in chunk metadata and the KB was re-ingested with `ingest.py --rebuild` (568 chunks, all with `heading_path`). Verified unchanged: chunk content hash `22561c3fc7855e99` before and after; eval `7a1-reingest` equals `7a-final` on every metric.

**Feedback**: `rating: up|down`; `reason` required for `down` (`wrong | incomplete | wrong_sources | should_refuse | other`), forbidden for `up`; optional `note`. One feedback record per query (resubmitting replaces). Stored on the log row as `feedback` and in the `feedback` collection. Legacy ±1 records are converted at startup (`down` → reason `other`, duplicates removed); the migration is idempotent.

**Endpoints**: `GET /api/logs` filters `rating`, `layer`, `refused`, `min_top_score`, `max_top_score` (invalid values → 422); new `GET /api/logs/{query_id}` returns the full record (History needs it).

**`export_eval_candidates.py`** exports thumbs-down, refused and low-confidence (top rerank score < 0.35) queries in eval-query format with `expected_sources: []`, each with `candidate.reasons` (e.g. `thumbs_down:wrong_sources`, `refused`, `low_confidence`), merged per distinct query. It refuses to write to `data/eval_queries.yaml`.

**Tests**: `test_query_log.py` (every field for a Layer-3 request via POST and stream, intent hit, anchor hit, refusal, cache hit, interrupted stream), `test_feedback.py` (reason validation, resubmission, each filter, detail, migration), `test_eval_export.py` (each category), `test_gateway_orchestrator.py` (trace). Mongo is an in-memory fake (`tests/fake_mongo.py`); nothing touches the network.

### 3. UI completed

- Answers render as **markdown with syntax highlighting**; `[n]` citations are links that open, scroll to and flash the matching source (not applied inside code, and out-of-range numbers stay plain text)
- Source rows show **heading path**, domain, unreviewed flag and rerank score; expanding shows the chunk text
- **Refusal** is a distinct amber card ("Not covered by the knowledge base"), not an answer; `partial: true` shows "Answer interrupted"
- **Thumbs-down** opens the five reason choices plus an optional note (submit disabled until a reason is chosen); a failed request now shows an error instead of "Thanks"
- **History**: rating and layer filters; clicking a row loads the full record (answer, sources, route, feedback note)
- **Route panel**: layer path (`L1 miss → L2 miss (best 0.87) → L3`, `L1 hit`, `L1 miss → L2 hit (0.95)`, `… → refused`, cache hit), HyDE, cache, model with fallback badge, attempts and skips, TTFT, total latency, detected domains
- vitest: 16 tests (the SSE parser: split chunks at every position, CRLF, malformed events, multi-line data, flush; the citation plugin; the route-path formatter)
- CI: a `frontend` job (`npm ci`, lint, typecheck, vitest, build) in `.github/workflows/tests.yml`

**Verified in a real browser** (Chrome via Playwright, production build, live backend): 27/27 checks — streaming answer, citations open/highlight sources, heading paths, route path, a thumbs-down with reason and note appearing in `GET /api/logs?rating=down` with the full answer, refusal card and path, intent path, mocked interrupted stream with highlighted code and a blue superscript citation, History filters and row detail, no console errors. The long-running `next dev` on port 3000 was serving stale CSS (custom `.md` rules missing, citations unstyled) while the production build was correct; a restart of that dev server is needed to pick the CSS up.

### 4. Items dropped from 7A

**Bench** (`scripts/bench_models.py`, rewritten: production prompt builder and reasoning settings, calls paced to each model's rpm/tpm from `config/models.yaml`, streaming for TTFT, 429s counted separately; 8 Layer-3 questions; run `bench_results/2026-10-21_2152.*`):

| Model | Provider | Success | RL | p50 answer TTFT | p50 total | tok/s | avg reasoning tokens |
|---|---|---|---|---|---|---|---|
| groq-large (gpt-oss-120b) | groq | 8/8 | 0 | 679 ms | 1319 ms | 829 | 36 (n=2) |
| groq-small (gpt-oss-20b) | groq | 8/8 | 0 | 1103 ms | 1379 ms | 1148 | 22 (n=2) |
| groq-qwen | groq | 8/8 | 0 | 376 ms | 807 ms | 586 | 0 (n=2) |
| gemini-flash | gemini | 0/8 | 0 | n/a | n/a | n/a | n/a |
| gemini-flash-lite | gemini | 8/8 | 0 | 5631 ms | 6455 ms | 1160 | 0 (n=2) |
| gemma4-26b (gemma-4-31b-it) | gemini | 7/8 | 0 | 19770 ms | 45053 ms | 31 | 0 (n=1) |
| local-llama (llama3.2) | ollama | 8/8 | 0 | 3069 ms | 11177 ms | 52 | 0 (n=2) |
| local-mistral | ollama | 8/8 | 0 | 9611 ms | 26272 ms | 16 | 0 (n=2) |
| local-gemma (gemma2:2b) | ollama | 8/8 | 0 | 2824 ms | 6697 ms | 49 | 0 (n=2) |

RL = questions that hit a rate limit after one wait-and-retry (none did; the pacing works). `gemini-flash` failed every call with an HTTP 503 from Google (and `gemma4-26b` once with a 500): provider-side overload, the same intermittent errors seen in the 7A smoke test, not a quota problem. tok/s is an estimate (characters/4 over the time after the first token); reasoning tokens come from the 2 non-streaming calls per model (n), so they are rough.

**Local small vs cloud large (impression from 8 questions, 3 read in full; not graded):** `groq-large` gave the most complete and best-structured answers (the full edit-distance walkthrough, about 850 tokens) and refused where the context really lacked the answer (insert/delete/getRandom in O(1)). `gemma2:2b` answered briefly and refused the edit-distance question that larger models answered from the same context, `llama3.2` often says "I don't have enough information" and then answers anyway, and `mistral` answered getRandom with an ungrounded BST/hash-map guess instead of refusing. The local models are also 5–25x slower end to end (6.7–26 s p50 against 0.8–1.4 s on Groq). Phase 7B grading should replace this impression with numbers. Two defects surfaced in the saved answers: `gemma-4-31b-it` leaked a `<thought>` block into 7 of 7 answers, and `gpt-oss-120b` wrote `【1†L9-L14】`-style citations in 2 of 8 (see ISSUES.md).

**λ sweep** (`--mmr-lambda`, 568 chunks, MMR relevance = rerank score; saved runs `7a-mmr-*`):

| λ | Hit@5 | MRR | Source precision@5 |
|---|---|---|---|
| 0.5 | 0.9518 | 0.8504 | 0.5783 |
| 0.7 | 0.9639 | 0.8584 | 0.6072 |
| **0.85 (chosen)** | **0.9759** | **0.8669** | **0.6313** |
| 1.0 (pure rerank order) | 0.9759 | 0.8582 | 0.6530 |
| before 7A: embedding-cosine MMR, λ=0.7 (`6a2-anchor-domains`) | 0.9759 | 0.8741 | 0.5253 |
| after the 0.6 fixes, λ=0.85 (`7a-fixes`, `7a-final`, `7a1-reingest`) | 0.9759 | 0.8729 | 0.6410 |

The four sweep rows are like-for-like; the last two rows are not (the BFS expectation and the duplicate anchors changed between them, which is why 0.85 reads 0.8669 / 0.6313 in the sweep and 0.8729 / 0.6410 afterwards). λ=1.0 has the highest precision (+0.022 over 0.85) but a lower MRR (−0.009) and no diversity protection; 0.85 was kept. The data do not separate 0.85 from 1.0 strongly, so this is a judgment call.

**Prompt headers** now carry the heading path: `[n] file | domain | heading path | reviewed: yes/no` (the system prompt names the four fields; 2 tests).

**`kb_version`** is now a hash of every chunk's ID and text (before, per-file hashes, so re-chunking did not change it), shared by the app, ingestion output and the eval fingerprint, and recomputed by `POST /api/admin/rebuild-bm25`, so the cache key changes after re-ingestion without a restart (5 tests, including the rebuild). The value changed from `82a2f3d397bb5fbb` to `e6b830310a567fb8` because the algorithm changed, not the corpus.

### Corrections to the Phase 7A write-up

- The 7A cache work (0.4) shipped with the unfiltered-lookup bug described in section 1.
- The 7A UI (Section 3) read field names the backend never sent (`snippet`, `hyde_used`, `candidates_count`, `intent`, `anchor_file`, `rerank_score`), so source snippets and parts of the route panel rendered empty; the write-up described them as working. Fixed here and verified in a browser.
- The 7A completion checklist marked Sections 1–3 "Done" although the log stored a 500-character preview, no heading path, no route/attempt fields, feedback had no reasons, and the UI lacked markdown, citation links, refusal/partial states and a CI job. Those are the 7A.1 items above.
- The 7A bench run (`bench_results/2026-10-21_2056.*`) is not a valid comparison: it called adapters directly, ignoring reasoning settings and free-tier pacing, so cloud models showed 25–38% success from rate limiting.
- 7A reported test counts of 196/203/209; the suite is now 258.

**Tests and checks:** `pytest -q` 258 passed; frontend `npm run lint`, `npm run typecheck`, `npm test` (16), `npm run build` all pass locally. The first CI run on GitHub has not been seen.

**Phase 7A.1 completion checklist:**
| # | Item | Status | Notes |
|---|---|---|---|
| 1 | "What is binary search?" cause found; fix + test if needed; `api_route_check.py` | Done | Cause: no intent and best anchor 0.8422 < 0.92 (coverage gap; the eval path and API path route identically). A real path bug was found and fixed instead: unfiltered cache lookups matched domain-scoped entries, and `domains: []` ≠ none (4 tests). `api_route_check.py` 15/15 |
| 2 | Query log complete; feedback reasons; log filters; export categories; tests | Done | Full answer, partial/refused/cache flags, route, chunks with heading path and rerank score, gateway attempts/skips/TTFT/latency/tokens; `up\|down` + required reason for down; legacy ±1 migrated; filters `rating`, `layer`, `refused`, score range; `GET /api/logs/{id}` added; export of thumbs-down, refused and top score < 0.35, tagged, never writing `eval_queries.yaml`. Rows from before 7A.1 keep only the old preview. `heading_path` required a chunker change and `ingest.py --rebuild` (chunk hash unchanged) |
| 3 | UI: markdown, citations, heading path, refusal/partial states, down reasons, history detail, route path, vitest, CI job | Done | All items built and checked in Chrome on the production build (27/27). CI job added; the first GitHub run has not been seen (each step ran locally). The long-running `next dev` on :3000 serves stale CSS until restarted |
| 4 | Bench table; λ table; heading path in prompt; kb_version on rebuild + test | Done | Bench rewritten (the 7A run was invalid) and run; `gemini-flash` 0/8 from Google 503s. λ table from saved runs. `kb_version` redefined as a chunk-content hash (value changed, corpus did not) |
| 5 | Docs + roadmap | Done | BFS and `kb_version` issues resolved; new issues recorded; roadmap replaced with the specified list; 7A header and write-up corrected |

---

## Phase 8: Users, Auth (Password + GitHub), Per-User Rate Limits ✅

GroundX is now multi-user: accounts, sessions, GitHub sign-in, roles, per-user data and per-user rate limits. Every decision below carries its reason.

### 0. Gateway fixes (from the 7A.1 ISSUES)
- **`max_tokens` is sent.** The route's `max_output_tokens` was only reserved against TPM and never sent, so answers were uncapped. It now goes to the provider on complete and stream calls (request bodies tested at the adapter and the orchestrator).
- **Streaming reports real usage.** OpenAI-compatible streams request `stream_options: {include_usage: true}`; the final usage chunk (empty `choices`) is read into a caller-supplied `usage_out` dict (no change to the generator's type), and the chars/4 estimate stays as the fallback. `stream_usage` in `providers.yaml` can switch it off per provider if one rejects the parameter (none did: Groq, Gemini and Ollama accepted it). Verified live on Groq: 2326 in / 683 out / 44 reasoning, `estimated: false`.

### 1. Data model (MongoDB)
`users`, `refresh_tokens`, `auth_tokens` as specified, plus `user_id`/`guest_id` on `query_log` and `feedback`. Indexes verified on a real database: unique `email`; unique `identities.provider + identities.provider_user_id` as a **partial** index (without the filter, every user with no identities would collide on `(null, null)`); unique `token_hash` on both token collections; **TTL indexes** on `expires_at` (Mongo deletes expired tokens itself); `user_id`/`family_id` lookups. User ids are opaque UUID4 strings (no ObjectId conversions, nothing guessable from a timestamp). The response cache stays shared and holds no user id: answers about the KB are not personal, and sharing is what makes the cache pay off.

### 2. Passwords
- **argon2id** (`argon2-cffi` defaults) because it is memory-hard, which blunts GPU cracking; `check_needs_rehash` runs on every login and the hash is upgraded in place when parameters change (tested with a deliberately weak hash). Hashing runs in a worker thread so ~50 ms of argon2 does not block the event loop.
- **Policy: 10 to 128 characters, nothing else.** Composition rules push people to predictable substitutions; length is what raises guessing cost. The upper bound stops a huge password being used to burn CPU.
- **No user enumeration.** Wrong password, unknown email and a GitHub-only account all return the identical `401 invalid email or password`, and the last two spend one argon2 verification against a dummy hash created with the same parameters, so timing matches (test spies on the verify calls). Signup with a known email returns a generic message plus a notice email to the real owner; the residual leak (201 vs 202) is in ISSUES.md.

### 3. Tokens, cookies, CSRF, CORS
| Piece | Design | Why |
|---|---|---|
| Access token | JWT HS256, 15 min, claims `sub role plan iat exp jti iss aud typ`; always decoded with `algorithms=["HS256"]`, `audience`, `issuer`, required claims and `typ == access` | explicit algorithm list blocks `alg: none` and algorithm confusion (tested with `none` and HS512 forgeries); HS256 is fine while one service signs and verifies (switch to RS256/EdDSA when others must verify). Expiry is checked against the injected clock so time is testable |
| Secret | `JWT_SECRET`, startup fails outside dev if missing or under 32 bytes; in dev a random per-restart secret with a warning | a weak or absent secret must not reach production; dev should still start |
| Refresh token | opaque `token_urlsafe(32)`, only its SHA-256 stored, 30 days **absolute per family** (a rotated token inherits the old `expires_at`) | a stolen database cannot yield usable tokens; rotation never extends a login past 30 days |
| `gx_access` | httpOnly, Lax, Path=/, 15 min, Secure via `COOKIE_SECURE` | JS (and so XSS) cannot read it; sent automatically on fetch/SSE |
| `gx_refresh` | httpOnly, Lax, **Path=/api/auth**, 30 days | the long-lived credential only travels to the endpoints that use it |
| `gx_csrf` | not httpOnly, Lax, Path=/ | JS reads it and echoes it in `X-CSRF-Token` (double submit); rotated at every sign-in |
| CSRF | pure ASGI middleware: every POST/PUT/PATCH/DELETE under `/api` (login and signup included, to stop login CSRF) needs the header to equal the cookie, constant-time compare, else 403; GETs never change state | default-deny, so a new endpoint cannot forget it; not `BaseHTTPMiddleware`, so SSE streams untouched |
| CORS | explicit origins from `CORS_ORIGINS`, `allow_credentials=True`, a `*` is refused at startup; CORS wraps CSRF so a 403 still carries CORS headers | credentialed requests with a wildcard are unsafe and rejected by browsers |

The client uses the token returned by `GET /api/auth/csrf` when the cookie is not readable (page and API on different hosts in production), and re-fetches once on a CSRF 403.

**Refresh rotation and reuse detection** (`POST /api/auth/refresh`): an **atomic claim** (`update_one` on `rotated_at: null, revoked_at: null, expires_at > now`) decides a winner when two tabs refresh at once. Winner: mark rotated, issue a new token in the same family (`replaced_by` links them) and a new access token. A rotated or revoked token presented again after the **10 s grace window** means it was copied, so the whole family is revoked (`reuse_detected`), cookies cleared, 401, and a WARNING logs user id and family id (never a token). Inside the grace window the answer is `409 retry` without revoking: the first tab's `Set-Cookie` already reached the browser, so one retry succeeds, and revoking would punish a harmless race. Tested: rotation, absolute lifetime, reuse revokes everyone (including the legitimate holder), grace boundary at 10 s, simultaneous refreshes (one 200, one 409), disabled user, expired/unknown token, cookie clearing, and that token values never reach the log.

### 4. Endpoints
`GET /api/auth/csrf` · `POST /api/auth/signup` (201, or 202 generic for a known email) · `login` · `refresh` · `logout` (revokes the family) · `logout-all` · `GET /api/auth/me` · `verify-email/request` · `verify-email/confirm` · `password-reset/request` (always 202) · `password-reset/confirm` (also revokes every family and counts as email verification, because the link proves control of the mailbox) · `GET /api/auth/github/start` · `GET /api/auth/github/callback` · `GET /api/me/usage` · `POST /api/me/identities/github/unlink` (only if a password exists, so nobody is locked out) · `DELETE /api/me` (password, or a recent sign-in for GitHub-only accounts; removes the user, tokens, logs and feedback) · `GET /api/logs`, `GET /api/logs/{id}`, `POST /api/feedback/{id}` (now per-user). Email tokens are random, stored hashed, single use (an atomic claim), 60 minutes, and a new link invalidates the older one. `ConsoleEmailSender` prints the link only when `ENV == dev` (the link contains a token; elsewhere it logs a warning and drops the message).

### 5. GitHub sign-in (OAuth 2.0 authorization code flow)
GitHub's docs confirm PKCE: `code_challenge` + `code_challenge_method=S256` on the authorize request and `code_verifier` on the token exchange, so PKCE is on (`GITHUB_USE_PKCE` can switch it off). Flow: `start` stores `{code_verifier, next}` in Redis under `oauth:{state}` (10 min TTL) and sets the state in an httpOnly `gx_oauth_state` cookie (Path=/api/auth/github), then redirects. `callback` requires the `state` to equal the cookie **and** exist in Redis, and consumes it with `GETDEL` (single use even if later steps fail), exchanges the code, reads `/user` and `/user/emails`, and uses the **primary verified** email. People are matched by GitHub's **numeric id**, never the login (logins can be renamed or reassigned). Account rules: linked identity → sign in; else a local user with the same email that is **verified** → link; else a local user whose email is **unverified** → refuse (`link_requires_password_login`; someone could have pre-registered the victim's address); else create a verified, passwordless user. GitHub's access token is used inside one function and discarded (never stored, returned or logged). `next` must be a same-site relative path (`//host`, backslashes, control characters and schemes fall back to `/`). GitHub reports a bad code as HTTP 200 with an `error` field; both shapes are handled. 33 tests (respx for every GitHub call) cover new user, returning user, linking, refusing unverified, bad/reused/expired state, token-exchange errors, denial, open redirect, unlink, deletion.

### 6. Authorization, guests, per-user data
`get_identity` reads the access cookie and loads the user from the database; **role, plan and `status` come from the database, not the token**, so a demoted admin or a disabled account loses access immediately (a forged `role: admin` claim is worthless; tested). Guests get an httpOnly `gx_guest` id (1 year); endpoints that build their own response attach the cookie themselves because dependencies cannot add headers to a returned `StreamingResponse`. Guests can ask and rate **their own** answers; History needs an account. Every `/api/admin/*` route and `/api/cache*` needs an admin (401 guest, 403 non-admin), tested over the full route list; `scripts/create_admin.py --email` promotes a user. Users see only their own logs (`?all=true` is admin-only); another user's query answers **404, not 403**, so ids cannot be probed. The maintenance scripts (`ingest.py`, `chaos_demo.py`, `api_route_check.py`) sign in as an admin via `scripts/gx_client.py` (credentials from env or `.env`).

### 7. Per-user rate limiting
`config/plans.yaml` holds every limit (costs: cache hit/intent/anchor/refusal 1, full search 5, HyDE +2; plans guest 10/2 per min/30 per day/1 stream, free 30/6/300/2, admin unlimited; guest-per-IP 60 per day; stale slot 300 s; edge limits).
- **Token bucket in Redis, one atomic Lua script** for admission: daily cap, concurrency and burst bucket are all checked before anything changes, so a denied request takes no token, slot or daily unit. It reads `redis.call('TIME')` so every app server shares one clock (tests inject a clock). Denial order: daily, then concurrency, then burst, and `scope` reports which.
- **Two-step charge**: admission charges 1 because the layer is unknown; after the answer a second script charges the rest (+4 full search, +2 more with HyDE). The bucket may go into debt down to `-capacity`, so the next request waits `(cost - tokens) / rate`. Same reserve-then-reconcile idea as the provider TPM quotas.
- **Daily cap** `rl:day:{subject}:{UTC date}` (post-charges count too); **concurrency** sorted set where entries older than 5 minutes are ignored, so a crashed request cannot hold a slot forever; released in a `finally` on success, error and client disconnect (scheduled as a task so a cancelled request cannot cancel its own cleanup).
- **Edge limits** (sliding window Lua, same ZSET approach as the provider RPM quota): login 5/15 min per email and 20/15 min per IP (counting attempts, unknown emails included), signup 5/hour per IP, reset 3/hour per email. They **fail closed** (503) if Redis is down: these endpoints are anonymous, exactly what password guessing targets.
- **Client IP**: `X-Forwarded-For` is honoured only when the TCP peer is in `TRUSTED_PROXIES` (empty by default), walking the chain from the right past our own proxies; otherwise anyone could spoof an IP.
- **Responses**: `429 {error, scope, retry_after_s}` with `Retry-After` and `X-RateLimit-Limit/Remaining/Reset`, returned **before** an SSE stream starts. Order in the chat path: identity → validate input (a 422 costs nothing) → admission → cache/retrieval → gateway → post-charge → release.
- **Redis down on chat**: guests fail **closed** (503), signed-in users fail **open** with an ERROR log and a counter on `/api/admin/providers`. Why: anonymous traffic is where abuse comes from, and an outage must not become a free-for-all; signed-in users are accountable accounts, and refusing them because our cache is down punishes the wrong people.

### 8. Frontend (minimal; redesigned in Phase 9)
`lib/apiClient.ts`: one fetch wrapper with `credentials: "include"`, `X-CSRF-Token` on state-changing calls, and on 401 a **single-flight** refresh (concurrent requests share one `/refresh`) followed by one retry; a 409 from refresh is retried once; a failed refresh signs out; a refresh that succeeded in the last 3 s is not repeated for a late 401. Pages `/login` (password + "Continue with GitHub", `next` honoured through a relative-path check), `/signup`, `/reset-password` (request and confirm), `/verify-email` (the emailed link needs somewhere to land). Header: avatar and name menu, usage meter, sign-out, an unverified-email banner with resend; "Sign in" for guests. `/history` redirects guests to `/login?next=/history`. A 429 shows the retry time, and guests are pointed at sign-up. vitest: 34 tests (single-flight, 409 retry, CSRF behaviour, rate-limit wording, redirect guard, plus the earlier parser/citation/route tests).

### How to set up
1. `JWT_SECRET`: `python -c "import secrets; print(secrets.token_urlsafe(48))"` into `.env` (required outside dev).
2. GitHub: GitHub > Settings > Developer settings > OAuth Apps > New OAuth App. Homepage `http://localhost:3000`, callback `http://localhost:8000/api/auth/github/callback`; put `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in `.env` and restart the backend.
3. Admin: sign up in the app, then `cd backend && PYTHONPATH=. python ../scripts/create_admin.py --email you@example.com`. For the maintenance scripts add `GROUNDX_ADMIN_EMAIL` / `GROUNDX_ADMIN_PASSWORD` to `.env`.
4. Production: `COOKIE_SECURE=true`, explicit `CORS_ORIGINS`, `TRUSTED_PROXIES` for your load balancer, `FRONTEND_URL`/`API_PUBLIC_URL`.

**Replaying an old refresh token (manual check, curl):**
```
B=http://localhost:8000; rm -f jar old_jar
T=$(curl -s -c jar -b jar $B/api/auth/csrf | python3 -c "import sys,json;print(json.load(sys.stdin)['csrf_token'])")
curl -s -c jar -b jar -H "X-CSRF-Token: $T" -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"a long enough password","display_name":"Me"}' $B/api/auth/signup
T=$(awk '$6=="gx_csrf"{print $7}' jar); cp jar old_jar          # keep the first refresh token
curl -s -c jar -b jar -X POST -H "X-CSRF-Token: $T" $B/api/auth/refresh   # 200: rotates it
curl -s -b old_jar    -X POST -H "X-CSRF-Token: $T" $B/api/auth/refresh   # 409 inside 10 s (grace)
sleep 11
curl -s -b old_jar    -X POST -H "X-CSRF-Token: $T" $B/api/auth/refresh   # 401 reuse: family revoked
curl -s -b jar        -X POST -H "X-CSRF-Token: $T" $B/api/auth/refresh   # 401: the newest token is dead too
```

### Verification
- **pytest: 447 passed** (up from 258 at the start of the phase). Frontend lint, typecheck, vitest (34) and build pass.
- **Real browser (Chrome, production build, isolated backend and throwaway database): 26/26 checks**: sign up (weak password rejected, then success), verification link from the dev console, sign out (session cookies cleared), wrong password message, password sign-in landing on `?next=`, cookie flags as designed and unreadable by page JS, silent refresh after deleting `gx_access`, ask + thumbs-down with a reason, per-user history, a guest **rate limited on the 11th quick question** with "Try again in 28 seconds. Sign up for higher limits." and a sign-up link, GitHub button wiring and linking-error message, no console errors.
- **curl reuse check** as above against the real stack: 200, 200, 409 (grace), then 401 `reuse` with every token of the family revoked and one WARNING with ids only; the secrets scan of the backend log found no passwords, hashes, tokens, cookies or the signing secret.
- **Admin**: guest 401, non-admin 403 on `/api/admin/providers` and `/api/cache/stats`, 200 after `create_admin.py` (effective immediately), admin usage `unlimited`.
- **Not verified**: a real GitHub sign-in in the browser (no OAuth app existed; the flow is covered by mocked tests and the start redirect), the first GitHub Actions run, and the Redis-outage behaviour against a real Redis (tested with a failing stub). `JWT_SECRET`, `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` were not in `.env`, so the live server on :8000 runs with an ephemeral dev secret until you add them.

**Phase 8 completion checklist:**
| # | Item | Status | Notes |
|---|---|---|---|
| 0 | `max_tokens` sent; streaming usage | Done | Request bodies tested for complete and stream; usage from the provider's final chunk with estimate fallback; verified live on Groq |
| 1 | Collections + indexes | Done | Indexes verified on a real Mongo (partial unique identity index, TTL on both token collections); `user_id`/`guest_id` on logs and feedback |
| 2 | argon2id, rehash, no enumeration | Done | Dummy verify on the unknown-email and GitHub-only paths; the signup 201/202 status difference remains (ISSUES.md) |
| 3 | JWT, refresh rotation + reuse detection + grace, cookies, CSRF, CORS | Done | Atomic claim, absolute family lifetime, 10 s grace, reuse revokes the family; CORS wildcard refused at startup |
| 4 | Auth endpoints incl. verify/reset (console email), usage, delete account | Done | Console email prints the link only in dev; reset also verifies the email; delete needs password or a recent login |
| 5 | GitHub OAuth (state, PKCE or recorded reason, linking rules, open-redirect guard) | Partial | Fully implemented and tested with respx; PKCE confirmed in GitHub's docs and used. No real GitHub sign-in was run because no OAuth app was configured |
| 6 | Roles, guests, admin lock-down, per-user logs/feedback | Done | Role read from the DB; 404 for other users' rows; every admin and cache route tested; pre-Phase-8 log rows have no owner (ISSUES.md) |
| 7 | Token bucket + post-charge + daily + concurrency + edge limits + IP handling + 429s | Done | One atomic admission script; debt floored at -capacity; slots released on success, error and disconnect; guests fail closed, users fail open |
| 8 | Frontend auth pages, single-flight refresh, usage meter | Done | Also added `/verify-email` (the emailed link needs a landing page); browser-verified |
| 9 | Docs + roadmap | Done | ISSUES.md: four items resolved, ten limitations recorded; roadmap replaced with the specified list |

---

## Phase 9A: Answer-Quality Fixes, Design System, App Shell, Chat with Multi-Turn Conversations ✅ (GitHub sign-in and first CI run still pending)

### 0. Answer-quality fixes and guest cookie
- **`<thought>` filter.** `ThinkTagFilter` takes a tag list; a model opts in with `reasoning.inline_tags` in `models.yaml` (validated at load: letters/digits only, so a config typo cannot become a regex). `gemma-4-31b-it` now filters `think` and `thought`. Partial tags split across stream chunks are held back (`_partial_suffix_len`), tested chunk by chunk.
- **Citation normalizer.** `CitationNormalizer` rewrites `【1†L9-L14】` and similar forms to `[1]` in streaming (a 64-character cap bounds how much it holds back) and in complete responses (`normalize_once`, same state machine so the two paths cannot disagree). It runs after the think filter and its tail is flushed after the stream ends. The prompt now also says to cite only as `[n]`.
- **Slow models out of the chains.** `complex_reasoning`, `code_generation` and `comparison` were `[groq-large, groq-qwen, gemma4-26b, gemini-flash, local-mistral, local-llama]` and are now `[groq-large, groq-qwen, local-mistral, local-llama]`. Why: the 7A.1 bench showed `gemini-3.8-flash` returning 503 on 8/8 calls and `gemma4-26b` with a 45 s p50. Both stay configured and can be put back by editing YAML.
- **Guest cookie middleware.** `GuestCookieMiddleware` sets `gx_guest` for any request without one, so a first request that fails with an HTTP error no longer loses the identity (the 7A/8 ISSUES item). It runs between CSRF and CORS and puts the id in the ASGI scope for `deps`.

### 1. Conversations
- Collections `conversations` and `messages`; messages carry `role`, `content`, `sources`, `layer`, `trace`, `partial`, `rewritten_query`. Cursor pagination on `(updated_at, _id)` so a list does not shift while someone chats. Ownership is by `user_id` or `guest_id`; another person's conversation is a 404, never a 403 (no confirming that an id exists). Title is the first question, trimmed on a word boundary; rename and delete (with messages) are supported; deleting an account deletes its conversations.
- The chat stream sends a `meta` SSE event first (`conversation_id`, `message_id`, and the rewritten question when there is one). The user message is stored before generation starts; the assistant message is stored when the stream ends, **including when the client disconnects**: the `BaseException` branch in `stream_live` stores what was generated with `partial: true`, and `guarded()` closes the inner generator so the provider call stops.
- Timestamps are stored as naive UTC by Mongo; the server converts with `as_utc` and the client with `parseServerDate`, because a conversation created seconds ago was showing under "Yesterday" in a UTC+ timezone (found in the browser, covered by tests on both sides).

### 2. Follow-up query rewriting
- **Trigger is a heuristic, not an LLM call**: there must be history, and the question must contain a reference word (it, that, this, they, its, "the former"…), start with a continuation ("and", "what about", "how about"), or be very short (whitespace-separated word count; a regex count had split hyphenated words in two). Everything is in `config/rewrite.yaml`. No trigger → no call, no cost.
- **`rewrite` gateway route**: `[groq-qwen, groq-small, gemini-flash-lite, local-gemma, local-llama]`, `policy: fastest`, `max_output_tokens: 80`, `temperature: 0`, lowest reasoning effort. `temperature` is a new per-route setting, passed through the orchestrator.
- **Validation and fallback**: the model output is stripped of quotes and prefixes, and rejected when empty, longer than 300 characters, a refusal, or an answer instead of a question; on any rejection or provider failure the original question is searched. The user sees a "rewritten" chip with the standalone question, so a wrong rewrite is visible and not silent.
- **Answer prompt** gets the last two exchanges (400 characters each) only to resolve references; retrieval uses the standalone question. Partial assistant messages are skipped as history.
- **Cost**: a rewrite is one extra unit in the post-charge (`rewrite: 1` in `plans.yaml`), charged only when the model was actually called, and recorded in the query log (`conversation_id`, `original_query`, `rewritten_query`, `rewrite_skipped_reason`; the searched question is the logged `query`).
- **Live eval** (`scripts/eval_rewrite.py`, `data/eval_conversations.yaml`: 12 conversations over four domains, 9 follow-ups that depend on history and 3 standalone controls; results in `eval_results/2026-10-23_0030_rewrite.json`; expectations were written before the run and not edited after it):

| Follow-ups | n | Hit@5 without | Hit@5 with | MRR without | MRR with |
|---|---|---|---|---|---|
| All | 12 | 0.583 | 1.000 | 0.542 | 0.938 |
| Depend on history | 9 | 0.444 | 1.000 | 0.389 | 0.917 |
| Standalone (should not trigger) | 3 | 1.000 | 1.000 | 1.000 | 1.000 |

Trigger accuracy 12/12 (the 3 standalone questions never called the model). 9 LLM calls, 0 failed rewrites; rewrite latency was 186–274 ms for five calls and 971–1095 ms for four (the cause of the two groups was not investigated).
- **One regression, reported and not fixed**: "How about RabbitMQ?" after a Kafka question was rewritten to "How does RabbitMQ partition or route messages compared to Kafka's partitioning by message key?"; the right chunk dropped from rank 1 to rank 4 (MRR 1.00 → 0.25) because the rewrite added a comparison the user did not ask for. Hit@5 still holds. Tightening the rewrite prompt against adding content is a candidate; with one case it is not evidence enough to tune.
- The eval set is small (12) and written by the same author as the rewrite prompt, so the table shows the mechanism works, not how well it generalises. Phase 7B should measure it on real follow-ups.

### 3. Design tokens, light theme, fonts, shadcn/ui
- Tokens live as CSS variables in `globals.css` (values taken from the mockups), dark by default, light under `[data-theme="light"]` and under `prefers-color-scheme: light` when the user has not chosen. Components use semantic utilities (`bg-card`, `text-text-muted`…), never raw hex. shadcn's semantic names map onto them; shadcn's `accent` means a hover surface, so the brand green is exposed as `brand`.
- Light tokens were derived, not copied (the mockups are dark only), and **checked, not eyeballed**: `scripts/check_contrast.mjs` parses `globals.css`, computes WCAG ratios for the text/background pairs the UI uses, and fails on low contrast. Result: dark 40 pairs, lowest `text-subtle` on `card-2` = 5.67:1; light 40 pairs, lowest `accent` on `accent-soft` = 4.40:1 (a non-text pair, held to 3:1). The script runs in CI.
- Fonts: Geist and Geist Mono through `next/font` (self-hosted, no layout shift). The theme store uses `useSyncExternalStore`, writes `data-theme` before paint from an inline script (no flash on reload), and stores the choice in `localStorage` (try/catch, so a blocked storage falls back to the OS setting).
- shadcn/ui in this project uses **Base UI**, not Radix: components take a `render` prop instead of `asChild`. The generated files were patched where they broke the tokens or the build (`CommandDialog` must wrap its children in `<Command>`).

### 4. App shell and chat screen (matches `Main.dc.html`)
- Shell: sidebar with new chat, conversations grouped Today/Yesterday/Earlier, row menu (rename, delete with a confirmation dialog), usage card, user menu; command palette (Ctrl/Cmd+K), Ctrl+Shift+O for a new chat, theme toggle. Under 768 px the sidebar and the sources panel open as sheets. `/` and `/history` redirect to `/chat` (the landing page is Phase 9B; history now lives in the sidebar).
- Chat: composer with a label, a disabled microphone button that explains itself (voice is Phase 10), four suggested questions on an empty chat, streaming with Stop (keeps the text and shows "Answer interrupted" plus Retry), inline 429 countdown with a sign-up nudge for guests, retry after a network error, thumbs up/down with a reason, citation hover cards (file, domain, snippet, reviewed/unreviewed badge) that select the source in the panel, and a "How this was answered" trace that shows only fields the API sent (it does not invent a candidate count).
- Routing: `/chat/[[...id]]`; after the first turn the URL is updated with `history.replaceState` so the chat does not remount mid-stream, and a conversation-id ref keeps the route and state in sync. Next 16 Cache Components needed `<Suspense>` around `usePathname`, and hidden (Activity) routes keep their old DOM, which the browser script accounts for.
- **Model output is never rendered as HTML**: `react-markdown` + `remark-gfm` + `rehype-highlight`, no `rehype-raw`, a `urlTransform` that only allows `http(s)` URLs and the internal citation links (everything else, including `javascript:`, becomes plain text), images never loaded, links `rel="noopener noreferrer"`.

### 5. Auth pages (match `SignIn.dc.html`)
Sign in, sign up, reset password and verify email share `AuthForm`: split layout with the benefits panel on desktop (hidden below the breakpoint), GitHub button, labelled fields, inline errors, `?next=` honoured, tokens from the shared single-flight API client. Account-level screens (profile, delete account, usage detail) are Phase 9B.

### Verification
- **pytest: 601 passed** (447 at the start of the phase). **Frontend**: lint, `tsc`, **116 vitest tests**, production build, and the contrast check all pass; the contrast step was added to the `frontend` job in `.github/workflows/tests.yml`.
- **Real browser (system Chrome driven by Playwright, production build, isolated backend and throwaway database): 38/38 checks.** In words: a question gets a cited answer and a sources panel; the URL becomes `/chat/<id>` and the chat appears in the sidebar; a follow-up with "its" shows the "rewritten" chip with the standalone question and has sources; **reloading keeps both turns**; the stored conversation has 4 messages and the rewritten query; an answer containing `<img src=x onerror=alert(1)>` and a `<script>` tag renders as visible text with no element created and no `alert()` ever fired; a `javascript:` link is plain text, an `https` link opens safely, and model-supplied images are not loaded; code blocks are highlighted with a copy button; a guest's 429 shows the countdown and sign-up nudge and Retry unlocks at zero; a network error offers Retry; Stop keeps the text and the stored message has `partial: true`; Ctrl+K, theme toggle (survives reload without a flash), Ctrl+Shift+O, rename and confirmed delete work; at **390 px** the empty chat, the sidebar sheet, the sources sheet, and a message with a long token, a wide table and a code block all have **no horizontal scroll**; the sign-in page shows the benefits panel on desktop and hides it at 390 px; no unexpected console errors.
- Accessibility: `vitest-axe` runs on the chat screen (conversation with sources, code and a rewritten follow-up; also with the trace panel open), the empty chat, and the login and signup pages including the GitHub error state; the first run found a disabled microphone with no accessible name and `aria-label` on role-less `div`s, both fixed.
- Live smoke (`smoke_models.py`) 8/9: `gemini-3.8-flash` returned 503, as in the bench. This is why it left the chains.
- **Not verified**: a real GitHub sign-in (see below); the first GitHub Actions run (each CI step was run locally); the light theme was checked by the contrast script and one screenshot, not by a full browser pass.

### Human steps still to do (not done by this phase)
1. Add `JWT_SECRET` to `.env` (at least 32 bytes, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`). It is **not** in `.env` yet; the dev server runs with a random per-restart secret, so every restart signs everyone out.
2. Create the GitHub OAuth app (Settings → Developer settings → OAuth Apps; callback `http://localhost:8000/api/auth/github/callback`) and add `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` to `.env`. Neither is set yet.
3. Do **one real GitHub sign-in** in the browser, then record the result here. Until then the GitHub flow is verified only against mocked GitHub.
4. If CSS or routes look stale in your running `next dev`, restart it: the production build in `frontend/.next` was rebuilt while it was running.

**Phase 9A completion checklist:**
| # | Item | Status | Notes |
|---|---|---|---|
| 0 | `<thought>` filter, citation normalizer, slow models out of chains, guest cookie middleware | Done | Chains changed as listed above; unit-tested; gemma4 and gemini-flash remain configured but unused by those chains |
| 1 | Conversations backend: CRUD, cursor pagination, ownership, meta event, partial storage | Done | 404 for other users' rows; partial storage verified in the browser (Stop → `partial: true`, 198 chars) |
| 2 | Follow-up rewriting with live eval table | Done | Hit@5 0.44 → 1.00 and MRR 0.39 → 0.92 on the 9 history-dependent follow-ups; one regression (Kafka → RabbitMQ, MRR 1.00 → 0.25) reported, not hidden; eval set is small and author-written |
| 3 | Tokens, light theme, contrast script in CI, fonts, shadcn | Done | Contrast passes (dark 5.67:1 lowest, light 4.40:1 lowest on a non-text pair); light theme not browser-tested beyond one screenshot |
| 4 | App shell and chat screen | Done | 38/38 browser checks incl. 390 px and reload; built from the mockups; no automated or pixel comparison was run |
| 5 | Auth pages | Done | Browser-checked at desktop and 390 px; the real GitHub sign-in is pending (human step) |
| 6 | Tests: backend, vitest + Testing Library, XSS, axe | Done | 601 pytest, 116 vitest; XSS tested in unit tests and in the browser; axe on key components, not every screen |
| 7 | Docs + exact roadmap | Done | This section, ISSUES.md updates, roadmap replaced with the specified block |
| – | Human prerequisites | **Pending** | `JWT_SECRET`, GitHub OAuth app, one real GitHub sign-in, first GitHub Actions run |

---

## Phase 9B: Rewrite Fix, Landing, Library, Account, Admin Dashboard, End-to-End Tests ✅ (GitHub sign-in and first CI run still pending)

### 0. Rewrite fix
- **Prompt.** The rewrite instruction now says: replace references with what they refer to, and nothing more; do not add comparisons, entities, constraints or details the user did not say; on a topic switch ask about the new topic only. Two worked examples are in the prompt, written in the same labels as the real message (a "How about merge sort?" switch kept to the new topic, and a pronoun case). Their topics (quicksort, Bloom filter) are not in the eval set, so the prompt is not tuned on the test.
- **Eval.** 4 conversations were appended to `data/eval_conversations.yaml` *before* running (two "How about / What about X?" switches, one "the second one", one "and in Postgres?"); no existing expectation was edited. 16 conversations, live, same retrieval, same model (`qwen/qwen3.8-27b`) for all 13 rewrites. Before = old prompt (`eval_results/2026-10-24_2319_rewrite-old-prompt-16.json`), after = new prompt (`…_2323_rewrite-new-prompt-16-clean.json`):

| Follow-ups | n | Hit@5 raw | Hit@5 old → new | MRR raw | MRR old → new |
|---|---|---|---|---|---|
| Depend on history | 13 | 0.538 | 1.000 → 1.000 | 0.423 | 0.865 → **0.910** |
| of which the original 9 | 9 | 0.444 | 1.000 → 1.000 | 0.389 | 0.917 → 0.926 |
| of which the 4 new | 4 | 0.750 | 1.000 → 1.000 | 0.500 | 0.750 → 0.875 |
| Standalone (must not call the model) | 3 | 1.000 | 1.000 → 1.000 | 1.000 | 1.000 → 1.000 |
| All | 16 | 0.625 | 1.000 → 1.000 | 0.531 | 0.891 → 0.927 |

- `eval_results/…_2320_…` and `…_2321_…` are intermediate runs of the same prompt (before the example labels were aligned with the real message, and the one where the quota fallback switched models mid-run); the table uses the old-prompt run and the clean run above.
- **Decision: keep the new prompt** (history-dependent MRR did not drop; it rose 0.865 → 0.910). Be modest about the size of that gain: only **two** rows changed rank (Kafka → RabbitMQ 0.25 → 0.33, "the second one" 0.50 → 1.00); the other rewrites changed wording but not ranking. The prompt no longer adds comparisons ("How about RabbitMQ?" is now "How does RabbitMQ partition messages?" instead of a Kafka comparison), but that case is **still weak** (MRR 0.33): the rewrite carries "partition" over from the Kafka answer, which RabbitMQ does not do. Left as is (ISSUES.md); 16 hand-written conversations are not evidence to tune on.
- **Latency groups from 9A, explained as far as the evidence goes.** The "likely different models" guess was **wrong**: all 9 slow-and-fast calls in 9A were the same model (`groq-qwen`), with near-identical token counts (138–151 in, 9–41 out), 0 reasoning tokens, no skipped candidates, no retry (from `llm_usage_log`). The two groups (186–274 ms vs 971–1095 ms) sat entirely inside the provider call. The 13 calls in 9B were all 167–277 ms. So the slow group did not reproduce and its cause is **not proven**; the adapter opens a new HTTP connection for every call (TCP + TLS in every latency), which is the leading suspect (ISSUES.md). What *did* change latency in 9B, and is now visible: when I ran the eval twice inside a minute, `groq-qwen` hit its 8000 tokens/minute quota and the gateway fell back to `groq-small` for 5 calls (~0.5 s, with reasoning tokens). The eval output and JSON now record the model, the gateway attempts (outcome, latency, tokens, reasoning tokens) per rewrite and a per-model latency summary.

### 1. Landing page (`/`, matches `Landing.dc.html`)
- `GET /api/public/stats` (no auth, cached 1 h in the API, errors never cached): the newest **full** eval run that has the retrieval metrics (a run limited to some domains, or with fewer questions than the largest run, is skipped), plus document counts per enabled domain read from the KB files. The page renders only those values: Hit@5 `0.976`, hard-negative false positives `0 / 24`, out-of-scope refusal `100%` (10 of 10), and, instead of the mockup's "~0 ms" (which I could not back with a measurement), the **share of in-domain eval questions answered on the fast paths with no AI call** (`34%`, 43 of 126, from the run's layer distribution), with the real question count (136), run label and date in the note. The hero trace is labelled **Example**.
- Server-rendered and cached for an hour. If the API is down the stats strip and the document counts are left out (the page, hero and the rest stay), and `next build` still succeeds with no API (a throw inside a `"use cache"` function is a fatal prerender error, so cached fetchers return a failure value with a short cache life; this was found by testing the build with the API down).
- SEO and sharing: title, description, Open Graph and Twitter tags (with a generated `opengraph-image`), canonical URLs, an SVG favicon from the logo mark that follows light/dark (replacing the default Next icon), `robots.txt` (disallows `/admin`, `/account`, `/chat`, `/api/`), `sitemap.xml` including every library document. Signed-in visitors are sent to `/chat`.

### 2. Library
- **API.** `GET /api/kb/domains` (+ doc count, reviewed count, reviewed %), `GET /api/kb/docs?domain=` (title, topic, tags, level, reviewed, last_reviewed, word count), `GET /api/kb/docs/{domain}/{topic}` (frontmatter, markdown, headings with GitHub-style slugs, related docs that exist, http(s)-only references; unknown or unsafe ids are 404), all public. They read the markdown files (the source of truth for what a reader sees; Qdrant holds the chunks), re-reading a file when its modification time changes. `POST …/report` (`incorrect | outdated | unclear | missing` + note ≤ 1000 characters): guests and users, edge-limited per person and per IP (limits in `plans.yaml`), stored in `kb_reports`.
- **Review toggle (dev only).** `POST /api/admin/kb/review` uses one shared function (`kb_review.set_reviewed`, also used by `scripts/kb_review.py --mark/--unmark`; the old script had a regex bug that turned `last_reviewed: null` into `false` when un-marking), then re-embeds **only that file**, rebuilds BM25 and recomputes `kb_version`, and clears the cache. Two hidden defects had to be fixed for the verification to be true: the incremental ingest hashed only the body (a flag change looked like "no change") and `kb_version` hashed only chunk text. Now the ingest hash covers text and frontmatter, and reviewed chunks hash differently in `kb_version` (an all-unreviewed corpus keeps exactly its old value). **Decision recorded:** it answers 403 unless `ENV=dev`; in production reviews happen in git (a web request must not rewrite repository files), followed by an ingest. Consequence: the next `scripts/ingest.py` run re-embeds every document once (the stored hashes use the old definition).
- **Pages.** `/library` (domain cards with real counts and reviewed %, client-side search over title and tags, level and review filters, empty and error states) and `/library/[domain]/[topic]` (server-rendered; sticky table of contents with the section being read highlighted, reviewed/unreviewed badge with last-reviewed date, "unreviewed" warning, related docs, references, heading anchors, code highlighting, **Ask about this** → `/chat` with the domain selected and the question typed but not sent, **Report a problem** dialog, and for admins in dev **Mark reviewed / unreviewed**). KB markdown goes through the **same safe renderer as answers** (no raw HTML, http(s) links only, images never loaded). A test renders all 66 real documents and checks the page's heading ids equal the slugs the API returns (1067 headings; `kb_headings.json` snapshot, kept fresh by a pytest).

### 3. Account (`/account`)
- Profile (editable display name, verified state with resend), sign-in methods (set/change password; GitHub link and unlink; unlink still needs a password), sessions, usage, data, appearance, delete account.
- **Sessions design.** A session is a refresh-token family. The list shows the family's current token: device ("Chrome on macOS" parsed from the user agent), sign-in time, last used (the last refresh, so accurate to 15 minutes), network masked to /24 (IPv4) or /48 (IPv6), and "this device". "This device" needed a session id in the access token (`sid`), because the refresh cookie is path-scoped to `/api/auth` and never reaches `/api/me`. Revoking a session (or signing out everywhere, changing the password, or an admin disabling the user) now takes effect on the **next request**, not within 15 minutes: every request checks the family is still live (one indexed query); this also resolves the Phase 8 limitation about stale access tokens. Someone else's session id is a 404. Changing the password signs out every *other* device.
- **GitHub link.** `GET /api/auth/github/start?link=1` stores the signed-in user in the OAuth state; the callback attaches the identity to that user only if the browser is still signed in as them, refuses an identity owned by someone else (or a second GitHub on the same account), and returns to `/account?linked=github` or `?error=…`.
- **Usage:** plan, today's units against the cap, the bucket now, and the last 7 days from the daily counters (kept 8 days; the number of days is `usage_history_days` in `plans.yaml`). **Export** is a JSON download (profile, conversations with messages, feedback; no hash or token; tested). **Delete** needs the typed email plus the password (or a recent sign-in for GitHub-only accounts).

### 4. Admin dashboard (`/admin`, matches `Admin.dc.html`)
- **Aggregations** (`GET /api/admin/overview?range=today|7d`, from `query_log` with `count_documents` on the indexed `created_at`, tested on seeded data): questions; share answered without an LLM (cache, Layer 1, Layer 2, refused); fallback rate (of questions a model answered); thumbs-down and untriaged counts; first-token p50/p95 by nearest rank via a sorted single-row lookup (no window is loaded into memory). Empty windows show dashes, never zeros.
- Provider health (the existing endpoint plus the models list with limits; circuit badges; "Reload config" with a confirmation), feedback triage (status/reason filters, note, triage/reopen, cursor pagination, **Export as eval candidates** for the selected rows through the existing exporter, as a YAML download), library-report triage, rate-limit counts (429s per scope per UTC day in `rl:stats:{date}:{scope}`, 8-day expiry, 7-day and today columns), users (search, plan, disable/enable with confirmation; an admin cannot disable or change their own account; disabling revokes the refresh families), and a KB card (version, unreviewed count, chaos state, environment and LLM mode).
- Everything shown comes from an API; every route needs an admin (401 for guests, 403 for users, tested route by route). **Gate:** a non-admin sees the same 404 page as for an unknown address (guarded in the browser; the HTTP status is 200, see ISSUES.md).

### 5. Polish
One 404 page and one error-boundary page (plus a last-resort `global-error`), loading skeletons, empty and error states on every new screen, tables scroll inside their own box, light and dark themes checked in a real browser on every screen (below). The chat sidebar's "Library: soon" is now a link, and the user menu links to Account (and Admin for admins).

### 6. End-to-end tests (`cd frontend && npm run e2e`)
- **Fake LLM** (`LLM_MODE=fake`): every provider is replaced by a deterministic adapter (no network, no keys). A marker in the question picks the behaviour: default (cites `[1]` and `[2]`), `[[fake:thought]]` (a `<thought>` block and `【1†L9-L14】` marks, which the real filter and normalizer must clean), `[[fake:xss]]` (HTML and a `javascript:` link), `[[fake:slow]]` (long, slowly streamed, so Stop can be pressed), `[[fake:fail]]`. The raw text goes through the same `ThinkTagFilter` and `CitationNormalizer` as a real provider's, in 3-character pieces. **Safety:** `Settings` refuses `LLM_MODE=fake` when `ENV` is `prod`/`production`, and the provider registry refuses again if settings were bypassed (both tested). The marker is read from the current question only (a first version also read the history; the e2e run caught it).
- **Harness.** `e2e/stack.cjs` builds a throwaway stack: its own MongoDB database (`gx_e2e_*`), Qdrant collections (`e2e_*`), Redis database 5, a copy of the KB (so the review toggle never edits repo files), the API on :8101 and the frontend (built into `.next-e2e`) on :3101, with an admin and ten verified users seeded; and removes all of it afterwards (verified: no database, collection, Redis key, temp directory or process left). Chrome is the installed Google Chrome (`channel: "chrome"`). MongoDB, Redis and Qdrant must be running. `npm run e2e:cleanup` removes a crashed run's leftovers; `E2E_SCREENSHOTS=1` also writes screenshots to `frontend/e2e-screens/`.
- **Result: 71 passed, 2 skipped (the opt-in screenshot specs), 97 s wall time including ingestion and the build.** In words: a guest asks and sees sources; sign-up in the browser → ask → follow-up shows the rewritten chip → reload keeps the conversation; Stop → "Answer interrupted" and the stored message is `partial`; a model answer with `<img onerror>`, `<script>` and a `javascript:` link renders as text with no alert, and `<thought>` / `【1】` marks are cleaned; the landing numbers equal the newest eval JSON, plus SEO tags, robots and sitemap; library → document → Ask about this lands in chat with the domain set and the question typed; every table-of-contents link has a target; a report is stored and visible to an admin; **marking a document reviewed (dev) changes its badge, the `reviewed` flag of its chunks in Qdrant, the file in the KB copy and `kb_version`, and un-marking restores the same `kb_version`**; revoking a session in one browser makes the other's very next request 401 (before its token expires) and its page go to sign-in; display name, usage list (7 days), theme, export (file name, JSON content, no secrets), delete account; admin overview/providers/rate limits load, a thumbs-down item is triaged with a note and leaves the untriaged list, disabling a user signs them out immediately and blocks login, an admin cannot disable themselves, non-admins and guests get the 404 page.
- **Accessibility and mobile on every page:** `@axe-core/playwright` (WCAG 2.0/2.1 A and AA, including real colour contrast) reports no serious or critical violation on 12 pages (landing, library, a document, sign in, sign up, reset password, verify email, 404, empty chat, a conversation, account, admin) in **both themes**, and at 390 px `scrollWidth <= innerWidth` on all of them: 48 checks. It found three real label-in-name violations (the domain picker, the ⌘K button, the session buttons), fixed; unit-level axe in jsdom cannot see that rule.
- **CI decision: the e2e job stays local.** Measured here: about 1.6 minutes of tests plus about half a minute of ingestion and build when the embedding and reranker models are already on disk. In GitHub Actions it would additionally need the three service containers, a cold download of two models (a few hundred MB) and the Python dependencies, a Chrome, and I cannot run Actions from here, so I cannot show that it is reliably under 10 minutes (and an unverified job that goes red or flaky costs more than it protects). The unit, API, build, contrast and heading-parity checks do run in CI. To add it later: service containers for MongoDB, Redis and Qdrant, a cache for `~/.cache/huggingface`, `npx playwright install-deps` if needed, then `npm run e2e` in `frontend/`.

### Verification
- **pytest: 731 passed** (601 at the end of 9A). **vitest: 192 passed.** lint, `tsc`, production build and the contrast check pass (dark lowest 5.67:1, light lowest 4.40:1 on a non-text pair). **e2e: 71 passed, 2 skipped.** The production build also succeeds with the API unreachable (CI has none).
- Landing numbers match the newest eval JSON: asserted by the e2e landing test, which recomputes them from `eval_results/`. Review toggle and session revocation: asserted by the e2e tests above.
- **Not verified:** a real GitHub sign-in (and the new account-linking flow) in the browser, because no OAuth app exists; the first GitHub Actions run; a run of the e2e suite on any machine but this one.

### Human steps still to do (not done by this phase)
1. Add `JWT_SECRET` to `.env` (at least 32 bytes: `python -c "import secrets; print(secrets.token_urlsafe(48))"`). It is **not** there yet, so the dev server still signs everyone out on every restart.
2. Create the GitHub OAuth app (Settings → Developer settings → OAuth Apps; callback `http://localhost:8000/api/auth/github/callback`) and add `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` to `.env`. Neither is set.
3. Do one real GitHub sign-in, and one real "Link GitHub" from `/account`, and record the result here.
4. Run `python scripts/ingest.py` once (it re-embeds every document because the change hash now includes frontmatter), then restart the API.
5. Confirm the first GitHub Actions run is green.

**Phase 9B completion checklist:**
| # | Item | Status | Notes |
|---|---|---|---|
| 0 | Rewrite prompt fix + 4 new eval conversations + before/after table + latency explanation | Done, partly | Prompt kept (dependent MRR 0.865 → 0.910, but only two rows changed rank); Kafka → RabbitMQ still weak (0.33). The "different models" explanation was wrong; the slow group did not reproduce and its cause is not proven |
| 1 | Landing with real stats endpoint, SEO basics | Done | Numbers asserted against the eval JSON in e2e; the mockup's "~0 ms" stat was replaced by a measured fast-path share |
| 2 | Library: API, pages, report, dev-only review toggle with re-ingest | Done | Verified end to end (badge, Qdrant flag, file, `kb_version`); production reviews happen in git (recorded); first ingest after this phase re-embeds everything |
| 3 | Account: profile, sign-in methods incl. GitHub link, sessions, usage, export, delete, theme | Done, partly | GitHub link tested with mocked GitHub only (no OAuth app yet); revocation is immediate (new `sid` check) |
| 4 | Admin: overview, providers, feedback + KB-report triage, rate limits, users | Done | Provider table is per provider (per-model usage not exposed, ISSUES.md); `/admin` gate is client-side (HTTP 200 with the 404 view) |
| 5 | 404/error pages, states, 390 px, light theme | Done | Checked by axe and the 390 px assertion on every page in both themes, plus screenshots |
| 6 | Fake LLM mode + Playwright suite + axe on every page in both themes + CI decision | Done | 71 passed + 2 opt-in skipped; e2e stays out of CI (reason above) |
| 7 | Docs + roadmap | Done | This section, ISSUES.md (3 earlier items resolved, the rewrite item mostly resolved, 5 defects found and fixed this phase, 13 new open items), roadmap replaced with the specified block |
| – | Human steps (JWT_SECRET, GitHub app + real sign-in, first CI run) | **Pending** | Not done; `.env` still lacks all three values |

## Maintenance: Next.js 16.4.2 → 16.5.3 ✅

**What:** `next` and `eslint-config-next` updated to 16.5.3. The lockfile changes only Next.js, its own packages and image library (`sharp`), and one nested `semver`. No application code changed.

**Why:** seven security advisories (rated moderate together) cover Next.js 16.0.0 to 16.4.4, including cache leaks between users and an image check that could be bypassed. 16.4.2 also stops the first `next build` to show a security notice, which makes `npm run e2e` fail.

**Verification (2027-01-02):** lint, typecheck, contrast check, 193 unit tests and the production build pass; the dev server serves `/`, `/login`, `/library`, a document, `/chat` and the 404 page. End-to-end: 70 of 71 passed in the full run (2 opt-in screenshot tests skipped). The failure, and a second one seen when repeating the admin tests, were both reproduced on 16.4.2, so the update did not cause them (see ISSUES.md, Phase 9B).

**Still open:** `npm audit --omit=dev` reports 9 other vulnerable packages (8 moderate, 1 critical: `cross-spawn`, Windows only). They are not part of Next.js.

---

## Phase 10A: Voice Pipeline (Backend) — WebSocket, VAD, STT/TTS, Sentence Streaming, Barge-in, Latency ✅ (browser UI is Phase 10B)

> Closed out in Phase 10A.1: everything below comes from the code or from command output seen in that phase (dates 2026-10-26). Protocol: [docs/voice-protocol.md](voice-protocol.md). Problems found are in ISSUES.md (`### Phase 10A`).

### Inventory (what exists in the code)
Nothing from Phases 8–10A is committed yet (`git log` ends at the Phase 4 merge `1f8c64b`), so `git diff <9B commit>` does not exist; the voice work is the set of untracked/changed files below.

| 10A section | Exists | Where |
|---|---|---|
| 0 Shared HTTP clients | yes | `adapters/base.py` (`CLIENT_LIMITS`, `client` property, `aclose`), `openai_compatible.py`, `anthropic.py`, `chaos.py`, `adapters/__init__.py` (`ProviderRegistry.aclose`, `close_adapters`), `main.py` lifespan (closes voice + providers), `api/admin.py` reload closes the old adapters; tests `test_shared_clients.py` (12); `scripts/bench_rewrite_latency.py` |
| 1 Config + plan limits | yes | `config/voice.yaml`, `app/voice/config.py` (validated), `config/plans.yaml` (`voice_seconds_daily`, `guest_ip_voice_seconds_daily`), `ratelimit/plans.py`, `core/config.py` (`VOICE_MODE`, refused in prod); `test_voice_config.py`, `test_voice_limits.py` |
| 2 WebSocket | yes | `api/voice_ws.py` (Origin check → 4403, guest cookie, session slot, voice-seconds cap → 4429), `app/voice/session.py`, `protocol.py`; `docs/voice-protocol.md`; `test_voice_ws.py` (real uvicorn socket), `test_voice_session.py` |
| 3 VAD | yes | `voice/vad.py` (Silero, 512-sample windows), `voice/segmenter.py` (pre-roll, min speech, end silence, gap tolerance); `test_voice_segmenter.py` |
| 4 STT / TTS | yes | `voice/stt.py` (Groq whisper + local faster-whisper, gateway `CircuitBreaker`), `voice/tts.py` (Kokoro + disk LRU cache), `voice/services.py`, `voice/fakes.py`; `test_voice_engines.py` |
| 5 Shared chat path | yes | `api/chat.py` (`prepare_turn`/`Turn`, `VOICE_ADDENDUM`), `services/cache.py` (`style`), `voice/speech_text.py`, `voice/sentences.py`; `test_voice_speech.py`, `test_voice_turn.py` |
| 6 Barge-in | yes | `session.py` (`_interrupt`, bounded queues), `chat.py` (`Turn.abort`, `mark_assistant_partial`); tests in `test_voice_session.py` (`TestBargeIn`) |
| 7 Latency metrics | yes | `voice/metrics.py`, `metrics` event, `query_log.voice`, `services/admin_stats.py` + `api/admin_dashboard.py` (`GET /api/admin/voice`), frontend `KpiCards.tsx` voice TTFA card |
| 8 Tools | yes | `scripts/voice_client.py`, `scripts/bench_voice.py`, `scripts/voice_stack.py`, `scripts/fetch_voice_models.py`; slow test `tests/test_voice_roundtrip_slow.py` |
| 9 Docs | yes | this section, `docs/voice-protocol.md`, roadmap (Phase 10B line), ISSUES.md `### Phase 10A` |

### Packages and models (installed in `env/`, pinned in `backend/requirements.txt`)
`faster-whisper 1.2.1` (ctranslate2 4.8.4, av 19.0.2, tokenizers 0.23.2), `kokoro-onnx 0.4.7` (onnxruntime 1.31.0, espeakng-loader 0.2.4, phonemizer-fork 3.3.1), `silero-vad 6.2.3` (torch 2.14.1), `scipy 1.18.1`, `soundfile 0.14.0` (installed; no code of ours imports it), `websockets 17.2` (client and tests; `requirements-dev.txt`).
Models: STT primary Groq `whisper-large-v3-turbo`; STT fallback local `base.en`, int8, beam 1, `vad_filter=False`; TTS Kokoro `kokoro-v1.0.int8.onnx`, voice `af_heart`, 24 kHz; VAD Silero. Kokoro files: `python scripts/fetch_voice_models.py` (SHA-256 checked).
Machine for all timings: Apple M5, 10 cores, 16 GB RAM, macOS, CPU only.

### 10A.1 close-out, step B: tests (2026-10-26)
| Run | Result |
|---|---|
| `cd backend && pytest -q` | `1056 passed, 2 skipped, 1 warning in 32.77s` (the 2 skips are the `RUN_SLOW` tests; the warning is PyJWT's short-HMAC-key notice from a test key, not production) |
| `cd backend && RUN_SLOW=1 pytest -q -m slow` | `2 passed, 1056 deselected in 5.77s` (real Silero VAD + real Kokoro/whisper round trip) |
| `cd frontend && npm run lint` | clean (no output) |
| `npm run typecheck` | clean |
| `npm test` (vitest) | `Test Files 25 passed (25)`, `Tests 193 passed (193)` |
| `npm run build` | succeeds, all routes listed |
| `npm run e2e` | `71 passed, 2 skipped (1.4m)`; the 2 skips are the screenshot specs, skipped by design. Chat specs (guest answer, signup + follow-up, Stop keeps partial, HTML rendering) pass, so voice did not break chat. |

No failures, so nothing had to be fixed in this step.

### 10A.1 close-out, step C: shared HTTP clients (2026-10-26)
**Code.** `adapters/base.py`: `CLIENT_LIMITS` (20 connections, 10 keep-alive, 30 s expiry), a `client` property that lazily (re)creates one `httpx.AsyncClient`, and `aclose()`. `openai_compatible.py` and `anthropic.py` create the client in `__init__` (startup) and every `complete`/`stream` call uses `self.client.post` / `self.client.stream` (`openai_compatible.py:247,339`, `anthropic.py:109,156`). `chaos.py` forwards `aclose`. `ProviderRegistry.aclose` / `close_adapters` close all of them; `main.py` lifespan closes them on shutdown and `api/admin.py` reload closes the old adapters. Covered by `tests/test_shared_clients.py` (12 tests).

**Benchmark.** `scripts/bench_rewrite_latency.py --calls 20 --gap 3`: the real `rewrite` call on `qwen/qwen3.8-27b` (Groq), 20 calls per variant, interleaved A,B / B,A so network drift hits both, 3 s apart (under the 8000 TPM limit; no fallback occurred, 1 distinct output text). A = a fresh `httpx.AsyncClient` per call (the pre-10A behaviour), B = the shared client.

| Run | A: client per call p50 / p95 | B: shared client p50 / p95 | p50 saved |
|---|---|---|---|
| first (`bench_results/2026-10-26_0117_rewrite_latency.json`) | 235 / 400 ms | 158 / 347 ms | 77 ms |
| second (`bench_results/2026-10-26_1954_rewrite_latency.json`) | 260 / 581 ms | 183 / 591 ms | 77 ms |

**Reading.** The median is about 77 ms lower with the shared client in both runs, which is the connection setup. The tail is not: p95 is 400 → 347 in one run and 581 → 591 in the other, and with 20 samples p95 is just the second-slowest call (the shared variant had a 1298 ms call in run two, the per-call variant a 1215 ms call in run one). The 9A "slow group" (4 of 9 calls at ~1 s) did not reproduce in either variant, so the 9B ISSUES item is updated with these numbers but its cause is still not proven; the part we can claim is the ~77 ms median.

**Next: step D** (live verification), then E, F. Not started as a recorded step: a second Claude session (`groundx-c8`) has a background `run_bench.sh` running `scripts/bench_voice.py` (started 2026-10-26 19:58, same port 8102, same Redis db 6, same seeded admin), so a second voice stack on this machine collides with it (port, the one-voice-session-per-person slot, CPU). Resume D/E only when that run has finished or the human has said which session owns it.


### What each part does, and why
- **Shared HTTP clients (0).** One long-lived `httpx.AsyncClient` per provider (keep-alive: 20 connections, 10 kept, 30 s expiry), per-request timeouts, created with the adapter and closed in the lifespan and on admin reload, so TCP+TLS setup is no longer inside every call. Measured on the real `rewrite` route, 20 + 20 interleaved calls per run, three runs: per-call client p50 235 / 260 / 249 ms against shared 158 / 183 / 219 ms (median lower every time, by 30–77 ms); p95 400 → 347, 581 → 591, 2874 → 683 ms (lower in two runs, equal in one). Records in `bench_results/`. The 9A "slow group" did not reproduce, so its cause stays unproven (ISSUES.md).
- **Config (1).** `config/voice.yaml` is validated at startup (unknown key, engine or bad number stops the server and names the field). `voice_seconds_daily` is a plan limit (guest 60, free 900, admin unlimited), plus a per-IP guest allowance (180 s) so clearing cookies does not reset it. `VOICE_MODE=fake` swaps in fake engines for tests and is refused in production.
- **Endpoint (2).** Cookie identity like HTTP; the **Origin check** closes a disallowed origin with 4403 because a WebSocket handshake carries cookies but is covered by neither CORS nor the CSRF header (cross-site WebSocket hijacking); one live session per person through a Redis slot that expires by itself; the voice-seconds cap is checked at start and before each utterance (4429 / `voice_limit`). The socket is accepted before refusing so a browser sees the close code.
- **VAD (3).** Silero (512-sample windows) behind a segmenter with 300 ms pre-roll (the first syllable is not lost), `min_speech_ms` 250 (coughs and clicks dropped), gap tolerance, `end_silence_ms` **600**, and `barge_in_min_speech_ms` 300. Why 600: it is the single biggest fixed part of TTFA (608 ms in every row of the benchmark), so shorter is faster, but ordinary pauses inside a sentence are 300–500 ms and a shorter value would cut people off. **600 was chosen by reasoning, not tuned with recordings**; tuning it needs real speakers (ISSUES.md).
- **STT (4).** Chain Groq `whisper-large-v3-turbo` then local `faster-whisper base.en` (int8, beam 1), `language="en"`; the gateway's circuit breaker and error types are reused, Groq's usage is registered in the quota tracker (audio seconds). Local inference runs on its own single thread, never on the event loop. Fallback was exercised for real (below).
- **TTS (4).** Kokoro v1.0 int8 through `kokoro-onnx`, voice `af_heart`, 24 kHz, on CPU; chosen because it is free, offline and quick enough on this machine (first sentence ~1.0 s); **no other TTS engine was benchmarked**. Synthesised sentences are cached on disk (LRU, 200 MB) under sha256(text | engine | voice | speed | rate).
- **Shared chat path, voice prompt, filters (5).** `prepare_turn` / `Turn` is the one answer path for SSE and WebSocket (so rewrite, cache, retrieval, gateway, limits and the query log are identical). `style="voice"` adds a prompt addendum (short, spoken sentences, no markdown, about N sentences then stop; the cap in the session is 1.25 × `max_spoken_words`) and separates the response cache by style. The speech-text filter turns screen text into speech: citations `[1]`, markdown, code fences and symbols removed or spoken ("O(log n)" as "O of log n"), with chunk-independent streaming (fuzz-tested, 0 of 1000 mismatches). The sentence splitter cuts at sentence ends (not at "etc."), the **first** chunk early at a comma/colon/semicolon after 6 words or at 10 words (`first_chunk_max_words`; a 17-word first chunk was the slowest thing to synthesise), others at 200 characters.
- **Pipelining and the audio lead (5).** Model → sentences → synthesis → paced 100 ms frames, with bounded queues (2) so the model is read only a few sentences ahead of speech (an interruption then usually finds the answer unfinished and the provider stream is closed), and audio is sent at most 400 ms ahead of real time so a cancel takes effect within about one frame. Embedding is computed once, in a thread.
- **Barge-in (6).** Voice for 300 ms while thinking or speaking, or `{"type":"interrupt"}`, cancels the turn task, closes the model stream, drops queued audio, sends `interrupted`, and processes the interrupting speech as the next question. The assistant message is stored `partial: true` (also when the model had already finished: "not fully heard"; see the cache caveat in ISSUES.md), an answer cut off mid-generation is never cached, and the person is charged the refusal-sized cost if the model had not started writing.
- **Metrics (7).** `metrics` event, `query_log.voice`, admin overview voice TTFA p50/p95 and a card in the dashboard, `GET /api/admin/voice` (engine status). TTFA = from the true end of speech (taken from the audio timeline) to the first audio frame sent; stages sum to it with an `unaccounted_ms` (4–9 ms in the benchmark).
- **Protocol (2).** Version 1, in [docs/voice-protocol.md](voice-protocol.md): JSON control and event messages, binary PCM s16le (16 kHz mono in, 24 kHz out), close codes 1009 / 4400 / 4401 / 4403 / 4429 / 4503.

### Tests (10A.1, 2026-10-26)
- `cd backend && pytest -q`: **1056 passed, 2 skipped** (the two real-model tests) in 33 s.
- `RUN_SLOW=1 pytest -q -m slow`: **2 passed** in 4.4 s: Silero rejects silence, and the round trip *text → Kokoro speech → Silero segmentation (exactly one utterance) → local Whisper → the same words* ("what is binary search").
- Frontend: lint and `tsc --noEmit` clean, **vitest 193 passed** (25 files), production build succeeds; **e2e: 71 passed, 2 skipped** (the opt-in screenshots), so chat is not broken by voice.
- Unit tests run on fakes (`VOICE_MODE=fake`), never the network. Real-socket tests use uvicorn; `test_shared_clients.py` covers the shared client (same object across calls, per-call timeout, close and re-create, idempotent close, chaos wrapper).

### Live verification (throwaway stack: own MongoDB database, Redis db 6, TTS cache; Groq STT, real LLM, Kokoro)
1. **`voice_client.py --say "how does bellman ford handle negative edges"`**: transcript `How does Bellman Ford handle negative edges?`; layer `full_search`; **TTFA 3184 ms** = endpoint 608 + STT 307 + cache lookup 126 + retrieval 412 + model first token 668 + first sentence ready 67 + first-sentence TTS 991 + unaccounted 5; client-side TTFA 3178 ms; 29.1 s of speech saved. **How it sounds: I could not listen** (no audio output in this environment). What I can show is the text sent to the voice: citation marks `[2][3]` removed, "Bellman‑Ford" and "V‑1" spoken as written, and the model's aside "(All this comes from unreviewed notes.)" read in full. Whether the audio is clear and how "V-1" and the hyphenated names are pronounced still needs a human ear.
2. **Intent question twice (`what is the CAP theorem`)**: run 1 TTFA **1998 ms** (first-sentence TTS 1022 ms, `tts_cache_hit=False`); run 2 TTFA **915 ms** (TTS 3 ms, `tts_cache_hit=True`): the cache removes about 1.1 s.
3. **Barge-in (`--interrupt-after-ms 1500`)**: barge speech began at 6.24 s, `interrupted` arrived 0.38 s later (6.62 s), **0 old-answer audio frames after it**, the new answer then streamed and finished with `done`. Stored in MongoDB: the interrupted answer is `partial: true` (512 characters), and **no response-cache entry exists for the interrupted question** (3 cache entries for the 3 completed answers).
4. **Origin**: `https://evil.example` → closed with **4403** "origin not allowed"; the allowed origin `http://localhost:3000` → `ready`.
5. **Limits**: a second concurrent session → `error too_many_sessions`, closed **4429** (the first stayed open). Daily cap: with a *temporary plans file* (`PLANS_CONFIG_PATH`, guest = 3 s/day; `config/plans.yaml` untouched) the first two ~2 s utterances were transcribed and the third got `voice_limit` with `retry_after_s` 31563 (until UTC midnight); the close code after that error is covered by `test_voice_ws.py`, the CLI stops at the error.
6. **STT fallback**: with an invalid `GROQ_API_KEY` (this stack only) all 3 of 3 utterances were transcribed by **`stt_model: "faster-whisper:base.en"`** with the right text.

### Benchmark (`scripts/bench_voice.py`, 2026-10-26)
Machine: Apple M5, 10 cores, 16 GB, macOS, CPU only, on battery (kept awake with `caffeinate`). 12 questions, 3 per domain (dsa, databases, caching, messaging): 2 intent, 5 anchor, 5 full-search by design (the layer that actually answered is in the layer table). Spoken by Kokoro, sent in real time one at a time through a real WebSocket to a throwaway stack. Passes: **groq-cold** (Groq STT, empty TTS cache), **groq-warm** (the same questions again: the response cache *and* TTS cache are warm, so it is a repeat-question number), **local** (local Whisper only, empty TTS cache), **prompt** (transcript only, with a vocabulary hint). 48 of 48 answers completed; no errors in the final run.

Per-stage latency, milliseconds, p50 / p95 over the questions of each pass

| stage | groq-cold | groq-warm | local |
|---|---|---|---|
| endpoint silence | 608 / 608 | 608 / 608 | 608 / 608 |
| speech recognition | 352 / 967 | 311 / 359 | 272 / 301 |
| cache lookup | 56 / 274 | 67 / 226 | 32 / 190 |
| rewrite | 0 / 0 | 0 / 0 | 0 / 0 |
| retrieval | 406 / 1055 | 4 / 1499 (n=4) | 432 / 3101 |
| model first token | 1633 / 13542 (n=8) | - / - (n=0) | 1719 / 14378 (n=7) |
| first sentence ready | 34 / 544 | 0 / 1 | 6 / 333 |
| first-sentence TTS | 967 / 1316 | 4 / 4 | 987 / 1243 |
| unaccounted | 4 / 7 | 3 / 3 | 6 / 9 |
| TTFA (server) | 3620 / 14715 | 1013 / 1898 | 3600 / 13868 |

| pass | questions | answered | TTFA seen by client p50 / p95 | WER | TTS cache hits | errors |
|---|---|---|---|---|---|---|
| groq-cold | 12 | 12 | 3615 / 14671 | 5.3% (5/94 words) | 0/12 | none |
| groq-warm | 12 | 12 | 993 / 1859 | 5.3% (5/94 words) | 12/12 | none |
| local | 12 | 12 | 3535 / 13850 | 12.8% (12/94 words) | 2/12 | none |
| prompt | 12 | 0 | - / - | 4.3% (4/94 words) | 0/0 | none |

TTFA (server, ms) by the layer that answered, p50 / p95 (n)

| layer | groq-cold | groq-warm | local |
|---|---|---|---|
| anchor | 2151 / 2151 (1) | 1067 / 1067 (1) | 2096 / 2096 (1) |
| cache | - | 1000 / 1129 (8) | - |
| full_search | 4203 / 16568 (9) | 2767 / 2767 (1) | 4100 / 15186 (10) |
| intent | 1908 / 1920 (2) | 1074 / 1176 (2) | 1987 / 1987 (1) |

(Notes on reading it: "model first token" and "retrieval" have fewer samples where a layer skips them (`n=` shown); the `prompt` row has no latency because only the transcript was requested; layers in `groq-warm` are `cache` for repeat questions.)

**WER:** Groq 5.3 % (5 of 94 words), local 12.8 % (12 of 94). Mistakes by Groq: "Kruskal's" → "Kreskel's", "single-leader" → "single-liter", "cache" → "cash", "dead-letter queue" → "dead letter Q". These are a clean synthetic voice, a best case. **`stt.prompt` stays empty**: the hint run scored 4.3 % but the hint contained words from the test questions, so it proves nothing (ISSUES.md).

**What dominates TTFA (evidence from the table above).** For a question that needs the full RAG path, the median TTFA is about 3.6 s and the biggest piece is **the model's first token (p50 1.6 s)**, then **speech synthesis of the first sentence (~1.0 s, every time it is not cached)**, then the fixed **0.6 s of end-of-speech silence**, retrieval (~0.4 s) and recognition (~0.35 s). Intent and anchor answers skip the model and finish in about 2.0 s, of which 1.0 s is synthesis. The **tail is the model, not the voice stages**: p95 TTFA 14.7 s with model first token p95 13.5 s, from calls the gateway sent to `gemini-flash-lite` (19 s to the first token in a probe; ISSUES.md). What would help most, in order of what the numbers show: (1) a first-token deadline / voice routing that avoids the slow model (fixes the p95, by up to ~13 s); (2) removing the 1.0 s first-sentence synthesis for repeats is already shown to work (TTFA 1.0 s warm against 3.6 s cold), while for new answers only a faster or streaming synthesis would help (not tried); (3) shortening `end_silence_ms`, worth at most the 0.6 s it costs and not safe to change without real recordings. Not measured: any effect of running STT and TTS at the same time.

### Honest 10A summary and what was found in 10A.1
- Fixed in 10A.1: an interrupted answer that the model had already finished was stored `partial: false` (found on the real stack; now flagged partial, with a test); the CLI client waited 90 s after a barge-in (wrong `done` count) and counted the new answer's audio as "old"; the voice prompt now asks for a short answer and the speech cap is tighter; `VoiceStack` leaked a server process after a failed start.
- The benchmark was lost twice (laptop sleep on battery; a leaked server) before it completed; details and the one unexplained mid-run server loss are in ISSUES.md.
- Human steps still pending (not done by this phase): `JWT_SECRET` in `.env`, GitHub OAuth app and one real GitHub sign-in (and "Link GitHub"), first GitHub Actions run, `python scripts/ingest.py` once. `.env` also lacks `GROUNDX_ADMIN_EMAIL/PASSWORD`. To use voice on a new machine: `pip install -r backend/requirements.txt` and `python scripts/fetch_voice_models.py`.

**Phase 10A completion checklist:**
| # | 10A item | Status | Evidence / notes |
|---|---|---|---|
| 0 | Shared HTTP clients + before/after latency | Done, partly | One client per provider, closed at shutdown/reload, 12 tests. Median 30–77 ms lower in 3 of 3 runs; p95 lower in 2 of 3 (the 9A slow group never reproduced, cause unproven) |
| 1 | `voice.yaml` + validation + voice-seconds plan limits | Done | Validated at startup (`test_voice_config.py`); caps shown live (guest 3 s test via a temporary plans file) |
| 2 | `/ws/voice`: cookie auth, Origin check, admission, protocol v1 documented | Done | 4403, 4429 and `voice_limit` shown live; `docs/voice-protocol.md`; real-socket tests |
| 3 | VAD segmentation with pre-roll + tests | Done, partly | 26 segmenter tests + Silero slow test; **600 ms end-of-speech and the 300 ms barge-in threshold are reasoned, not tuned on human recordings**; no echo/noise test |
| 4 | STT chain (Groq + local), TTS, fallback, TTS cache | Done | Fallback shown live (`faster-whisper:base.en`); TTS cache hit shown (TTFA 1998 → 915 ms); local WER is 12.8 % against Groq 5.3 %; only Kokoro was benchmarked |
| 5 | Shared chat path, voice prompt, speech-text filter, sentence splitter, pipelining | Done | Same `prepare_turn` as SSE; 41 speech + 13 turn tests; fuzz 0/1000; **spoken audio quality not listened to** |
| 6 | Barge-in: cancel, partial storage, no cache, tests | Done | Live: `interrupted` 0.38 s after barge speech, 0 stale frames, `partial: true`, no cache entry; caveat: a fully generated answer is cached even if its speech was interrupted (ISSUES.md) |
| 7 | Latency metrics in event, query log, admin overview | Done | Stage sums leave 4–9 ms unaccounted; admin card and `/api/admin/voice`; TTFA is valid for real-time clients only |
| 8 | `voice_client.py`, `bench_voice.py` with table, slow round-trip test | Done | Table above (48/48 answers); slow test passes with `RUN_SLOW=1`; the TTFA tail (p95 14.7 s) comes from the gateway's model choice |
| 9 | Docs + roadmap | Done | This section, `docs/voice-protocol.md`, ISSUES.md `### Phase 10A`, roadmap line "Phase 10B: Voice UI … (not started)" before Phase 7B |
| – | Human steps (JWT_SECRET, GitHub app + real sign-in, first CI run, ingest) | **Pending** | Not done |

---

## Phase 12: Structure-Aware Retrieval — Recall/nDCG, Cross-References, Parent-Section Expansion, File Diversity ✅ (all three features off by default)

**What was built, and why:** every chunk stores a `heading_path` and every document has `related:` links, but retrieval used neither. Hit@5 also hid that questions needing two documents often got only one.
- **A. Metrics.** `scripts/eval_retrieval.py` reports Recall@5 and nDCG@5 (file level), split into single-source and multi-source queries, plus cross-referenced chunks added and context size. `compare_evals.py` shows them.
- **B. Cross-reference resolution** (`XREF_ENABLED`, `--xref`). After MMR, documents linked from the retrieved ones are searched (one Qdrant query) and reranked. The best chunk per file scoring at least `XREF_SCORE_THRESHOLD` is admitted, at most `XREF_MAX_ADDED`, and marked `via_xref` (also in the API's `sources`). Refused queries return before this step.
- **C. Parent-section expansion** (`SECTION_EXPANSION_ENABLED`, `--section-expansion`). Each chunk's text is replaced by its full H2 section from the source markdown. Chunks of one section collapse into one `[n]`. Done before the prompt and source list are built, so citations stay aligned.

**Results** (2027-01-02, `--no-llm`, 568 chunks, 83 Layer-3 queries, 30 of them multi-source):

| metric | `saR-baseline` | `saR-xref` | `saR-section` | `saR-xref-section` |
|---|---|---|---|---|
| **Recall@5, multi-source (n=30)** | 0.6889 | **0.7389** | 0.6889 | 0.7389 |
| **nDCG@5, multi-source** | 0.6582 | **0.6828** | 0.6582 | 0.6828 |
| Recall@5, all | 0.8755 | 0.8936 | 0.8755 | 0.8936 |
| nDCG@5, all | 0.8392 | 0.8481 | 0.8392 | 0.8481 |
| Hit@5 / MRR | 0.9759 / 0.8729 | same | same | same |
| Source precision@5 | 0.6410 | **0.5807** | 0.6404 | 0.5801 |
| Cross-ref chunks added (from an expected file) | – | 35 (3) | – | 35 (3) |
| Context words, median / max | 1217 / 1774 | 1279 / 1774 | 1074 / 1895 | 1140 / 1895 |
| L1/L2 false positives / OOD refused | 0/24, 10/10 | same | same | same |

**How to read it:**
- The cross-reference gain is **3 more correct documents on 3 of 30 queries**, paid for with lower source precision: 32 of the 35 chunks added are not from a labelled file.
- **Cross-references are not the best way to get this gain.** A one-off control that used the same swap rule and threshold, but took chunks from files already in the reranked top 20 (no links, no extra search or rerank), scored **0.7722** multi-source Recall@5 and 0.7004 nDCG@5, with source precision 0.540. It was then built as its own flag and confirmed in a saved run: see "File diversity" below.
- Of 19 documents missed on multi-source queries, 11 are one `related:` hop away, but only 3 of those score above 0.35. "partition in databases vs Kafka" is not helped: no retrieved document links to `databases/partitioning.md`.

**Differences from the phase brief:**
- **Swap, not append.** Chunks appended after a full top 5 are at ranks 6–7, so Recall@5 could not change (measured: 0.6889). When the result is full, an admitted chunk replaces the lowest-scored chunk whose file still has another chunk in the result. Context stays at `TOP_K` chunks and no retrieved file is lost.
- **Sections are found with the chunker's own heading splitter**, not `extract_headings`, which strips markdown from headings and so would not match the stored `heading_path`.
- **A chunk is expanded only if the section contains its own text.** The chunker glues a bare `# Title` onto the first H2 and stores only the title's path (46 of 568 chunks). Both keys now map to that section. The check also covers files edited since ingestion.

**Config added:** `XREF_ENABLED=False`, `XREF_SCORE_THRESHOLD=0.35`, `XREF_MAX_ADDED=2`, `SECTION_EXPANSION_ENABLED=False`, `SECTION_MAX_TOKENS=600`, `SECTION_CONTEXT_MAX_TOKENS=2000` (the context ceiling; above it chunks stay as they are). "Tokens" are words, as in `CHUNK_SIZE`.

**Files:** new `backend/app/services/section_expansion.py`; changed `retrieval_pipeline.py`, `hybrid_search.py`, `kb_library.py` (services), `chat.py`, `kb.py`, `admin.py` (api; the related-docs map is rebuilt with BM25), `main.py`, `config.py`, `.env.example`, `scripts/eval_retrieval.py`, `scripts/compare_evals.py`.

**Verification:** 25 new offline tests (`test_recall_ndcg.py`, `test_xref_resolution.py`, `test_section_expansion.py`); full backend suite 1081 passed, 2 skipped. Prompts built for the three example queries contain whole sections, 777–1638 words. Not done: answers from a real model with cross-references or section expansion on, and a run of the full server.

### File diversity (`FILE_DIVERSITY_ENABLED`, `--file-diversity`)

**What:** the same swap as cross-references, but the new files come from the reranked candidates (`RERANK_CANDIDATES`), so there is no extra search or rerank. Needs the reranker. `FILE_DIVERSITY_SCORE_THRESHOLD=0.35` and `FILE_DIVERSITY_MAX_ADDED=2` copy the cross-reference values; **neither was tuned**, because the only multi-source queries are the 30 used for reporting. Both features share `_swap_in_new_files` in `retrieval_pipeline.py`. If both are on, file diversity runs first.

**Retrieval** (2027-01-02, `--no-llm`):

| metric | `saR-baseline-2` | `saR-xref` | `saR-file-diversity` |
|---|---|---|---|
| **Recall@5, multi-source (n=30)** | 0.6889 | 0.7389 | **0.7722** |
| **nDCG@5, multi-source** | 0.6582 | 0.6828 | **0.7004** |
| Recall@5 / nDCG@5, all | 0.8755 / 0.8392 | 0.8936 / 0.8481 | 0.9056 / 0.8545 |
| Hit@5 / MRR | 0.9759 / 0.8729 | same | same |
| Source precision@5 | 0.6410 | 0.5807 | **0.5398** |
| Chunks swapped in (from an expected file) | – | 35 (3) | 56 (5) |
| L1/L2 false positives / OOD refused | 0/24, 10/10 | same | same |
| Layer-3 p50 | 392 ms | 459 ms (earlier session) | 387 ms |

**Real answers, flag off and on** (`scripts/compare_answers.py`, `eval_results/2027-01-02_0054_answers-file-diversity.json`). The flag changes the context of 16 of the 30 multi-source queries; 10 were drawn with a fixed seed before any answer was seen. Two production models (`groq-small`, `groq-large`) answered with the production prompt, so there are 20 off/on pairs. The flag-off answer was generated twice as a noise control. The judge (`gemini-flash-lite`) saw the full expected documents and unlabelled answers in both orders, and a win counts only if both orders agree. A second AI reviewer read the off/on pairs with labels hidden and picked winners before seeing the verdicts.

| 20 pairs | flag on better | flag off better | tie |
|---|---|---|---|
| Judge | 2 | 6 | 12 |
| Second blind read (AI reviewer) | 5 | 4 | 11 |
| Noise control (flag off against flag off again), judge | – | 3 of 20 had a winner | 17 |

- **Answers did not get better overall, so the flag stays off.** Higher Recall@5 did not carry over to answers: only 4 of the 20 flag-on answers cite a swapped-in chunk.
- **One clear win:** "partition in databases vs Kafka" on `groq-large` was refused both times with the flag off and answered from both documents with it on.
- **One consistent loss:** "what is a queue in messaging vs data structures" got worse on both models, for the judge and the blind read. File-level recall was already 1.0; the swap replaced two `message-queues-intro.md` chunks (rerank scores 0.99 and 0.97) with chunks from two files that are not expected (0.89 and 0.75).
- The `groq-large` win on "redis" is noise: one of the two flag-off answers was a refusal and the other was not.
- **Limits:** 10 queries, one small judge model, and the judge sees only the expected documents, so it can mark correct facts from a swapped-in document as unsupported. That counts against the flag.

**Files:** `retrieval_pipeline.py`, `hybrid_search.py`, `config.py`, `chat.py`, `.env.example`, `scripts/eval_retrieval.py`; new `scripts/compare_answers.py` and `backend/tests/test_file_diversity.py` (4 tests). Full backend suite: 1085 passed, 2 skipped.

**Before turning a flag on:** clear the response cache (`DELETE /api/cache`). `kb_version` does not change with these flags, so old answers would still be served.

---

## Phase 10B: Voice UI — Microphone, Playback, Barge-in, Latency ✅ (not yet tried with a human voice and real speakers)

**What was built:** the microphone button in the chat opens voice mode. Ask out loud, read the transcript and the answer as it is written, hear it spoken, and talk over it to interrupt. Spoken turns are normal chat messages: same sources, trace, feedback, history and usage units. The server was not changed.

| Piece | Where | Why it is this way |
|---|---|---|
| Capture | `public/voice-capture.worklet.js`, `lib/voice/microphone.ts`, `pcm.ts` | An audio-thread worklet, so a busy page does not drop sound. Browsers record at 44.1/48 kHz; a low-pass resampler converts to the protocol's 16 kHz in 20 ms frames. Echo cancellation is requested so the answer does not interrupt itself. |
| Playback | `lib/voice/player.ts` | 100 ms chunks are scheduled back to back on the audio clock and can be dropped at once. |
| Session | `lib/voice/session.ts`, `protocol.ts` | Plain class, no React, every browser API replaceable: the awkward orders (interrupt while audio is in flight, speech during the last words, an error with no `done`) are unit tested. |
| Chat | `lib/voice/useVoice.ts`, `lib/useChat.ts`, `components/chat/VoiceBar.tsx`, `ChatScreen.tsx`, `Composer.tsx` | The voice bar replaces the text box, so there is one answer at a time. Retry, a new chat or another conversation ends voice mode. |
| Latency | `lib/trace.ts` (`buildVoiceStats`), `TracePanel.tsx` | "How this was answered" shows time to first audio and its stages. |

**Details worth knowing:**
- The microphone is opened before the socket, so no server session runs while the permission question is open. For signed-in users an API call first renews an expired session cookie, which a WebSocket cannot do.
- The server decides when to interrupt (300 ms of voice), so a cough does not cut an answer off. "Stop answer" silences at once. "I'm done" ends a question by hand in a noisy room. Mute sends silence, which keeps the session open.
- The bar says that speech is sent to a speech recognition service (Groq, or local Whisper as the fallback).
- The landing page no longer says "coming soon" for voice.

**Verification (2027-01-03):**
- 234 frontend unit tests (41 new), lint, typecheck, contrast check and production build pass. Full end-to-end suite: 75 passed, 2 skipped (the opt-in screenshots). The 4 new tests in `e2e/voice.spec.ts` use Chrome's fake microphone and the real server session with fake speech engines (`VOICE_MODE=fake` in the e2e stack).
- One run in Chrome with the real Silero, local Whisper and Kokoro models, a fake LLM, and a macOS `say` recording as the microphone: both questions were transcribed word for word; speech over the answer was reported as `interrupted` 60 ms after the server detected it; 99 audio chunks played with no gap or overlap; time to first audio 2.4 s (endpoint 608, STT 279, TTS 987 ms). With a real LLM it is longer (Phase 10A measured p50 3.6 s).
- **Not tested:** a human voice, real speakers (echo), Safari, Firefox, phones, and Groq speech recognition from the browser.

---

## Roadmap
## Phase 7B: Answer-quality eval — LLM-as-judge on logged real questions + labeled eval candidates (not started)
## Phase 11: Providers expansion + Docker + deploy (not started)
## Later: Arena mode, Phase 6B content expansion
