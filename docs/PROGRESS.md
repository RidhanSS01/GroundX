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
- **Test suite** (52 tests): circuit breaker (10), quota tracker (7), retry logic (13), OpenAI-compatible adapter (9), Anthropic adapter (5), router (6). Uses respx for HTTP mocks, fakeredis[lua] for Redis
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
- **Test suite expanded** (92 tests total, all passing):
  - Quota: 17 tests (RPM, RPD, blocked, per-model independent/shared, no partial increment, model blocked sibling, TPM reserve/reject/reconcile/release, daily timezone, duration parsing)
  - Orchestrator: 14 tests (FakeAdapter pattern — success, 500 retry, 429 long/short retry, auth disable, bad request, context length, circuit opens, deadline exhausted, all fail, quota sibling, EWMA fastest, stream fallback before first token, stream after tokens no fallback)
  - Chaos: 11 tests (passthrough disabled, rate limit/timeout/server error injection, provider filter skip/match, passthrough stream, stream interrupt, pre-stream fault, cost/availability delegation)
  - Groq headers: 1 test (scope mapping, duration parsing)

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
- 92 tests pass (quota 17 + orchestrator 14 + chaos 11 + circuit breaker 10 + retry 13 + adapter 9 + anthropic 5 + router 6 + groq headers 1)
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
- `backend/tests/test_think_filter.py` — 20 tests for think-tag filtering
- `backend/tests/test_reasoning_adapter.py` — 11 tests for reasoning params, system prompt mode, reasoning filtering, config validation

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
- 127 tests pass (quota 17 + orchestrator 18 + chaos 11 + circuit breaker 10 + retry 13 + adapter 9 + anthropic 5 + router 6 + groq headers 1 + think filter 20 + reasoning adapter 11)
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
- 138 tests pass (quota 21 + orchestrator 20 + think filter 20 + reasoning adapter 20 + retry 15 + chaos 11 + adapter 10 + circuit breaker 10 + router 6 + anthropic 5)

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
- **Cache correctness**: cache entries now store `kb_version`, `domains` filter, and `embedding_model` — prevents stale cross-domain cache hits
- **KB version tracking**: `kb_version` = sha256 over sorted (path, content_hash) pairs, truncated to 16 hex chars. Printed during ingestion
- **Batch embedding in ingestion**: all chunks embedded in one call (was per-file), upserted in batches of 100
- **KB API** (`backend/app/api/kb.py`): `GET /api/kb/domains` (enabled domains), `GET /api/kb/docs` (per-file info with domain, title, reviewed status, chunk count)
- **Domain config** (`config/domains.yaml`): 4 enabled domains (dsa, databases, caching, messaging) with display_name, description, ambiguous_terms. 5 disabled Phase 6B domains
- **KB lint** (`scripts/kb_lint.py`): validates frontmatter on all KB docs (required keys, domain matches directory, reviewed is bool, tags is list). Also used as pytest fixture
- **KB review** (`scripts/kb_review.py`): lists unreviewed docs with --domain filter
- **17 new tests** (`backend/tests/test_multi_domain.py`): frontmatter parsing (5), markdown chunker (5), BM25 domain filter (1), ambiguous term handling (4), KB lint integration (1), all offline

### Knowledge Base Content (Sections 6-7)
- **11 databases documents** in `data/kb/databases/`: relational-model, sql-fundamentals, indexing, transactions, query-optimization, replication, partitioning, nosql-overview, connection-pooling, schema-migrations, database-monitoring (1350-1675 words each)
- **8 caching documents** in `data/kb/caching/`: caching-strategies, eviction-policies, redis-data-structures, redis-persistence, distributed-caching, cache-invalidation, cache-patterns, cdn-and-http-caching (1550-2020 words each)
- **9 messaging documents** in `data/kb/messaging/`: message-queues-intro, kafka-fundamentals, rabbitmq-fundamentals, event-driven-architecture, async-communication, message-serialization, delivery-guarantees, stream-processing, dlq-and-retry (1534-1783 words each)
- **75 new anchors** in `data/anchors.yaml`: 25 databases, 25 caching, 25 messaging curated Q&A pairs
- **12 new intents** in `config/intents.yaml`: 4 databases, 4 caching, 4 messaging regex patterns with pre-computed answers

### Eval Expansion (Section 8)
- **75 new eval queries** in `data/eval_queries.yaml`: 15 databases, 10 caching, 10 messaging, 8 cross-domain, 12 ambiguous-term hard negatives (with `must_not_layer: ["intent"]`), 5 vague queries
- Total eval set: 126 in-domain + 10 OOD = 136 queries

**Why each piece:**
- YAML frontmatter: enables domain-aware ingestion and retrieval without path-based heuristics. Required keys prevent incomplete docs from entering the KB
- Markdown-aware chunking: heading-based splits keep semantic boundaries intact. Code block protection prevents splitting mid-example. Heading path provides context when a chunk is viewed in isolation
- Domain filter plumbing: users can scope queries to specific domains (e.g., "only databases") for precise answers. Without filters, ambiguous terms like "index" return results from DSA and databases
- Ambiguous term bypass: prevents Layer 1/2 from returning a single-domain answer for terms that span multiple domains. "What is a heap" without domain context should search all domains, not return the DSA-only intent answer
- KB version in cache: prevents stale cache hits after content updates. If the KB changes, old cache entries don't match
- 28 new domain docs: comprehensive coverage of databases, caching/Redis, and messaging enables the platform to handle study queries beyond DSA
- 75 new anchors + 12 intents: fast-path routing for common domain questions without LLM calls

**Corpus stats:**
```
66 documents (38 DSA + 11 databases + 8 caching + 9 messaging)
1022 chunks in kb_chunks collection
270 anchors in semantic_anchors collection (195 DSA + 75 new)
52 intents in config/intents.yaml (40 DSA + 12 new)
KB version: 82a2f3d397bb5fbb
```

**Eval progression (136 queries, --no-llm):**
```
Run                Hit@5   MRR     FP Rate      OOD     Route Acc
──────────────────────────────────────────────────────────────────
calibrated (5.3)   0.9773  0.8356  0.0% (0/15)  100%    83.3%   (76 queries, DSA-only)
post-6a            0.9639  0.8472  0.0% (0/24)  100%    83.3%   (136 queries, 4 domains, honest expectations)
post-6a.1          0.9639  0.8472  0.0% (0/24)  100%    85.7%   (136 queries, +compound terms fix)
```

**Key results:**
- Routing accuracy: 83.3% → 85.7% (compound terms restored 3 queries; 18 anchor queries still borderline at 0.92 threshold)
- MRR: 0.8356 → 0.8472 (improved)
- Hit@5: 0.9773 → 0.9639 (slight dip expected with 3x more queries across 4 domains)
- OOD refusal: 100% maintained
- False-positive rate: 0% maintained across 24 hard negatives (was 15)
- All ambiguous-term hard negatives correctly bypass Layers 1/2
- Note: 6A originally reported 100% routing accuracy but had changed expectations to match system output. Phase 6A.1 restored honest expectations.

**Verified:**
- All 66 KB documents pass `scripts/kb_lint.py` (frontmatter validation)
- 178 tests pass (138 original + 17 multi-domain + 23 Phase 6A.1 tests)
- Full re-ingestion: 66 docs → 1022 chunks into `kb_chunks`, 270 anchors into `semantic_anchors`
- Eval framework expanded and re-calibrated with correct layer expectations

**Tech added:** None (all dependencies already present)

---

## Phase 6A.1: Eval Integrity, Chunk Sizes, Ambiguity Fix, Skipped Measurements ✅

**What was built:**

### Section 1: Restore eval integrity
- Restored 11 anchor expectations that 6A had changed to `full_search` — these queries have written anchors and should be measured honestly
- Changed 10 new-domain expectations to match design intent (6 from `full_search` → `anchor`, 4 confirmed)
- Created `eval_expectation_changes.md` documenting every expectation change with reasons

### Section 2: Chunk stats + small-chunk merging
- Added `scripts/chunk_stats.py` for corpus-wide chunk size analysis (min/max/median/p10/p90, under-100 count, per-domain breakdown)
- Fixed `_split_by_headings` in chunker: `if body or last_heading or sections:` preserves heading hierarchy (was dropping parent headings with empty bodies)
- Added trivial-buffer check in `_merge_small_sections`: prevents flushing tiny heading-only buffers at H2 boundaries while respecting size limits
- Chunk progression: 1022 → 614 → **568 chunks** (median 140→204→215 tokens, under-100: 230→78→36, min: 44→3→55)

### Section 3: DSA-only merged-chunk eval
- Ran `--domains dsa --no-llm` eval after merging: Hit@5 0.9773, MRR 0.8356, routing 83.3% — **no regression from chunk merging**

### Section 4: Precise ambiguity handling
- `AmbiguityConfig` dataclass: `ambiguous_terms`, `compound_terms`, `disambiguators`
- Word-boundary matching (`\b` regex) replaces substring matching — no more "heap" matching "cheap"
- Compound terms in `config/domains.yaml`: "hash map", "priority queue", "dead letter queue", "message queue", "b-tree index" etc. override base ambiguous terms
- Disambiguators per domain: keyword lists that resolve ambiguous terms to specific domains
- Close-score anchor rule: top 2 anchors from different domains within 0.03 gap → fall through to Layer 3
- +3 routing accuracy from compound term fix (85.7% total)

### Section 5: Recalibrate + auto-filter + Layer-3 miss list
- Measured per-domain Layer-3 metrics: caching Hit@5=1.000/MRR=0.881, databases 1.000/0.955, dsa 0.959/0.829, messaging 1.000/1.000
- 2 Layer-3 misses: "how does BFS work on a weighted graph", "explain the LRU algorithm" (both DSA)
- 18 routing misses: all expected `anchor` but got `full_search` — borderline at 0.92 threshold
- Auto-filter analysis: 84% of L3 queries have ≥70% domain concentration, 67% have ≥85%

### Section 6: Complete skipped 6A spec items
- `domain` and `reviewed` fields on `ScoredChunk` dataclass, populated from Qdrant/BM25 payloads
- `domain` and `reviewed` in `_format_sources()` response
- `detected_domains` in `_retrieval_metadata()` from chunk domains
- `_validate_domains()` → HTTP 422 for unknown domains
- `kb_review.py` enhanced: `--mark FILE`, `--unmark FILE`, `--stats`
- `kb_lint.py` enhanced: domain validation against domains.yaml, minimum body word count (50), heading structure check (first heading must be H1)
- Ingestion script auto-calls `POST /api/admin/rebuild-bm25` and `DELETE /api/cache` after ingest (prints reminder if server not running)

**Eval runs saved:**
```
eval_results/2026-10-20_1245_6a-restored-expectations.json  — Section 1 baseline
eval_results/2026-10-20_1255_6a1-merged-chunks.json         — Section 2 post-merge
eval_results/2026-10-20_1258_6a1-dsa-only-merged.json       — Section 3 DSA-only
eval_results/2026-10-20_1426_6a1-precise-ambiguity.json     — Section 4 pre-compound
eval_results/2026-10-20_1428_6a1-compound-terms.json        — Section 4 post-compound
```

**Eval progression (136 queries, --no-llm):**
```
Run                        Hit@5   MRR     Route Acc   Chunks
───────────────────────────────────────────────────────────────
6a-restored-expectations   0.9639  0.8472  83.3%       1022
6a1-merged-chunks          0.9639  0.8472  83.3%       568
6a1-compound-terms         0.9639  0.8472  85.7%       568
```

**Corpus stats (final):**
```
66 documents (38 DSA + 11 databases + 8 caching + 9 messaging)
568 chunks in kb_chunks (post-merge, median 215 tokens)
270 anchors, 52 intents, 136 eval queries
```

**Verified:**
- 178 tests pass (168 + 10 new Section 6 tests)
- All eval expectations documented with reasons in `eval_expectation_changes.md`
- Chunk merging improved size distribution with no retrieval regression
- Compound terms fix restored 3 queries to correct routing
- All 66 KB docs pass enhanced lint (domain validation, body length, heading structure)

**Tech added:** None (all dependencies already present)

**Phase 6A.1 Completion Checklist:**
| # | Section | Status | Notes |
|---|---------|--------|-------|
| 1 | Restore eval integrity | ✅ Done | 11 restored, 10 changed, all documented in eval_expectation_changes.md |
| 2 | Chunk stats + merging | ✅ Done | 1022→568 chunks, median 215 tokens, no retrieval regression |
| 3 | DSA-only merged eval | ✅ Done | Hit@5 0.9773, MRR 0.8356 — identical to pre-merge |
| 4 | Precise ambiguity | ✅ Done | Word-boundary matching, compound terms, close-score rule, +3 routing fixes |
| 5 | Recalibrate + misses | ✅ Done | Per-domain L3 metrics, 2 misses identified, auto-filter analysis (84% viable) |
| 6 | Skipped 6A items | ✅ Done | domain/reviewed in sources, 422 validation, kb_review mark/stats, kb_lint enhanced, ingest→rebuild-bm25+cache-clear |
| 7 | Docs housekeeping | ✅ Done | PROGRESS.md + ISSUES.md updated, 6A routing claim corrected |
| 8 | Completion checklist | ✅ Done | This table |

**Honest assessment:**
- Routing accuracy improved from 83.3% → 85.7% but 18 anchor queries still fall through to Layer 3 due to the 0.92 threshold being borderline with 270 anchor points
- Hit@5 and MRR are stable — no regressions from any changes
- Auto-domain-filter is viable (84% concentration) but not implemented — deferred
- 2 persistent Layer-3 misses may need additional KB content

---

## Roadmap

## Phase 6B: Multi-domain knowledge base expansion — Python, backend, DevOps, observability, system design (not started — domains defined but disabled in config/domains.yaml)
## Phase 7: Study UI + query logging + answer-quality eval (LLM-as-judge) (not started)
## Phase 8: Voice pipeline — local STT/TTS behind adapters; Groq whisper-large-v3-turbo as free cloud STT (not started)
## Phase 9: Production polish — admin auth, per-user rate limits, tracing, guardrails (Groq llama-prompt-guard-2-86m) (not started)
## Phase 10: Full frontend + Docker + deploy (not started)
