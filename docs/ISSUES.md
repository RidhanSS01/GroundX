# GroundX — Issues & Improvements

Track design issues, logic problems, and better approaches discovered during implementation. Items here get fixed in the next iteration before moving to the next phase.

Format: [PHASE] [TYPE: design/logic/performance/security] Description → Suggested fix

---

## Open Issues

### Phase 0
_(none found)_

### Phase 1
- [Phase 1] [design] Embedding model loaded into app.state — if the model is large or multiple workers run, each worker loads its own copy into RAM. → For production, consider a dedicated embedding microservice or use a cloud embedding API. Fine for single-worker dev setup.
- [Phase 1] [performance] Ingestion script is serial — one file at a time. → Phase 6 introduces concurrent ingestion with arq task queue. Acceptable for 50-100 files.

### Phase 2
- [Phase 2] [performance] Cache lookup scans all cached entries and computes cosine similarity in Python. Fine for <10K entries, but will be slow at scale. → Use MongoDB Atlas vector search index or move cache lookup to Qdrant (a separate collection for cached queries). Address when cache exceeds 10K entries.
- [Phase 2] [design] Cache has no TTL — entries never expire. Stale answers persist forever. → Add a `ttl_days` config option and a background cleanup task. Not critical for a DSA knowledge base (answers don't change), but needed for dynamic content.
- [Phase 2] [design] Adaptive pacer cadence (50ms, ~80 chars) is hardcoded. → Move to config. May need different values for voice phase vs text streaming.

### Phase 3
- [Phase 3] [design] Query classifier uses simple regex rules — no ML. Works for the 4 defined categories but won't generalize well to arbitrary query types. → Consider a lightweight embedding-based classifier or few-shot LLM classification in a future phase.

### Phase 4.5
- [Phase 4.5] [logic] Anchor layer hit count dropped from 10 to 7 after raising anchor threshold from 0.85 to 0.92 (needed to eliminate false positives). Some paraphrased anchor queries now fall through to Layer 3. → Answer quality is not affected (Layer 3 still returns correct results), but adds latency. Could add more anchor question variants or use a separate reranker for anchor verification.
- [Phase 4.5] [performance] Cross-encoder reranker adds ~200ms to Layer 3 queries (p50 went from ~200ms to ~411ms). Acceptable for dev, may need GPU acceleration or model distillation for production. → Consider `cross-encoder/ms-marco-TinyBERT-L-2-v2` for lower latency at slight quality cost, or batch reranking on GPU.
- [Phase 4.5] [design] BM25 index is built from Qdrant scroll at startup — if the collection is empty (first deploy before ingestion), the index is empty. → Partially resolved in Phase 6A.1: ingestion script auto-notifies server. Pipeline already falls back gracefully when BM25 index is empty.

### Phase 5
- [Phase 5] [design] Circuit breaker state is in-memory (single process). Each worker has its own view — if running multiple uvicorn workers, one worker's circuit breaker doesn't affect others. → Move circuit breaker state to Redis if scaling beyond a single worker.
- [Phase 5] [design] EWMA tracker is in-memory — latency history lost on restart. Cold start means no data for `fastest` routing policy, falling back to YAML candidate order. → Acceptable for dev; could persist EWMA snapshots to Redis for production.
- [Phase 5] [performance] Gemini free tier has very low RPM limits (Flash=5 RPM/20 RPD, Flash-Lite=15 RPM/500 RPD). → Prefer gemini-3.5-flash-lite for interactive queries, reserve 2.5 Flash for complex reasoning only. Use Groq models as primary.
- [Phase 5] [logic] Token estimation fallback (~4 chars per token) is used when provider doesn't return usage stats. This is a rough approximation. → Acceptable for cost tracking ballpark; don't use for precise billing.
- [Phase 5] [design] Quota tracker Lua scripts assume single Redis instance. If Redis is clustered, keys may be on different shards and Lua scripts can't run cross-shard. → Fine for dev; if scaling to Redis Cluster, use hash tags to colocate keys or switch to Redis Streams.
- [Phase 5] [logic] Provider auto-disable on AuthError is permanent until `POST /api/admin/reload-config` — if a key is rotated while running, the provider stays disabled. → Could add a periodic re-check or expose `POST /api/admin/providers/{name}/enable` endpoint.
- [Phase 5] [design] OpenRouter and GitHub Models free-tier model availability and quotas change frequently. Model IDs in models.yaml may become stale. → Run `scripts/list_provider_models.py` periodically to verify model availability.

### Phase 5.1
- [Phase 5.1] [design] ChaosAdapter chaos endpoint guarded by `ENV=dev` check (returns 403 otherwise), but admin endpoints have no real auth. → Add admin auth middleware in production-polish phase.
- [Phase 5.1] [design] Groq has no Llama models on free tier as of 2026-10-17. Current models: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`. These may change. → Verify with `scripts/list_provider_models.py` before production use.

### Phase 5.2
- [Phase 5.2] [logic] `reasoning_headroom` (extra TPM reservation for reasoning tokens) is a rough estimate per model (256 for gpt-oss at low effort). Actual reasoning token counts vary widely. → Monitor actual vs reserved via attempt logs; tune after gathering production data.
- [Phase 5.2] [design] ThinkTagFilter cannot distinguish between `<think>` tags from reasoning and literal `<think>` in code examples. Unlikely in RAG-for-DSA but possible. → If code output needs literal `<think>`, add an escape mechanism or disable filtering per-model.
- [Phase 4.5] [logic] HyDE effectiveness with reranker unmeasured (all eval runs used `--no-llm`). Measurement tooling ready (`--hyde-only`); live run pending. → Run `scripts/eval_retrieval.py --label hyde-eval --hyde-only` with API keys configured.

### Phase 6A
- [Phase 6A] [design] All 28 new domain docs have `reviewed: false` — content was LLM-authored and needs human review before being marked as reviewed. → Run `scripts/kb_review.py` to track; domain expert should review before production use.
- [Phase 6A] [design] Hit@5 dropped from 0.9773 (DSA-only, 44 L3 queries) to 0.9639 (4 domains, 83 L3 queries). Some new domain queries don't find their expected source in top-5. → Expected with 3x more content competing for top-5 slots. May improve with domain-scoped queries or cross-encoder threshold tuning.
- [Phase 6A] [design] Cache entries with old `kb_version` (pre-6A) will never match new queries — effectively orphaned. → Add a cache cleanup script or TTL-based expiry. Not urgent since cache is small.
### Phase 6A.1
- [Phase 6A.1] [logic] 18 anchor queries expected `anchor` but routed to `full_search` — anchor similarity below 0.92 threshold after collection grew from 198→270 points. Answer quality unaffected (Layer 3 still returns correct results), but adds ~370ms latency. → Could add more anchor question variants, tune threshold per domain, or use reranker for anchor verification.
- [Phase 6A.1] [performance] Auto-domain-filter experiment showed 84% of L3 queries have ≥70% domain concentration — viable for automatic domain scoping. Not implemented yet. → Implement auto-domain filter using chunk domain distribution to scope re-searches.
- [Phase 6A.1] [logic] Layer-3 misses: "how does BFS work on a weighted graph" and "explain the LRU algorithm" (both DSA) consistently fail Hit@5. → May need additional KB content or anchor coverage for these edge cases.

---

## Resolved Issues
- [Phase 1] [security] OpenAI API key passed as env var, no validation. → Resolved: switched to Ollama (no API key needed). LLM provider is now configurable via LLM_BASE_URL/LLM_MODEL/LLM_API_KEY in .env.
- [Phase 1] [design] LLM service uses httpx directly with hardcoded OpenAI URL/format. → Resolved in Phase 3: replaced with provider adapter pattern. Gateway orchestrates all LLM calls through adapters.
- [Phase 3] [logic] OllamaAdapter URL doubled `/v1` path — `init_adapters()` passed `LLM_BASE_URL` (http://localhost:11434/v1) but the adapter also appended `/v1/chat/completions`, resulting in `/v1/v1/`. → Fixed: `init_adapters()` now passes `http://localhost:11434` (without `/v1`) to OllamaAdapter.
- [Phase 3] [performance] Cost tracking aggregation scans full `llm_usage_log` collection. → Resolved in Phase 4.5: MongoDB indexes on `llm_usage_log.timestamp`, `response_cache.embedding_model`, and `response_cache.created_at` created at startup.
- [Phase 3] [design] Ollama adapter hardcodes `base_url` in `init_adapters()`. → Resolved in Phase 4.5: added `OLLAMA_BASE_URL` config setting, `init_adapters()` reads from settings.
- [Phase 4] [performance] HyDE triggers too frequently (21/51 queries). → Resolved in Phase 4.5: HyDE threshold calibrated to 0.25 (from 0.60). Reranker scores now gate HyDE decisions instead of raw cosine similarity, so HyDE only triggers when the reranker confirms low relevance.
- [Phase 4] [logic] Anchor threshold (0.85) tradeoff — false positives vs coverage. → Resolved in Phase 4.5: calibrated to 0.92 with bge-small-en-v1.5. False-positive rate dropped from 60% to 0%.
- [Phase 4] [performance] BM25 keyword search scrolls all Qdrant points per query. → Resolved in Phase 4.5: `BM25Index` class built once at startup instead of per query; per-query scoring still visits each document (fine at this corpus size). Rebuild via `POST /api/admin/rebuild-bm25`.
- [Phase 4] [logic] Eval routing accuracy 76% — misroutes conflated with quality issues. → Resolved in Phase 4.5: upgraded eval framework with Hit@5, MRR, false-positive rate, and OOD refusal rate. Routing accuracy improved to 83.3%.
- [Phase 4] [design] Ingestion scripts delete and recreate collections on every run. → Resolved in Phase 4.5: idempotent incremental ingestion with deterministic `uuid5` IDs, content hashing, skip unchanged files, `--rebuild` flag for full re-ingest.
- [Phase 3] [logic] Fallback logic is single-level — if primary fails, try one fallback. No retry with backoff, no circuit breaker. → Resolved in Phase 5: full candidate chain routing with circuit breaker (CLOSED→OPEN→HALF_OPEN), exponential backoff with full jitter, deadline budget, and per-provider quota tracking.
- [Phase 3] [design] OpenAI and Anthropic adapters exist but are untested (no API keys configured). → Resolved in Phase 5: OpenAI-compatible adapter tested via respx mocks (9 tests). Anthropic adapter tested (5 tests). Real provider integration verified with Groq and Gemini keys.
- [Phase 5] [design] Quota tracker only supported provider-level limits. Per-model limits not tracked — two models on the same provider sharing a pool couldn't be independently rate-limited. → Resolved in Phase 5.1: multi-scope atomic Lua scripts check all scopes (provider RPM/RPD/TPM/TPD + model RPM/RPD/TPM/TPD) atomically. Per-model limits defined in models.yaml.
- [Phase 5] [design] RPM quota used simple sliding window. No TPM tracking, no reserve-then-reconcile for token budgets. → Resolved in Phase 5.1: TPM tracked via token-encoded sorted set members (`request_id:token_count`). Reserve before call, reconcile with actual after success, release on failure.
- [Phase 5] [design] Daily limits (RPD/TPD) used UTC midnight for all providers. Gemini resets at Pacific midnight. → Resolved in Phase 5.1: `daily_reset_tz` per provider in providers.yaml, using `zoneinfo.ZoneInfo` for timezone-correct daily key generation.
- [Phase 5] [design] Groq rate-limit headers map `remaining-requests` to RPD (daily), not RPM. Generic OpenAI-style parsing was incorrect for Groq. → Resolved in Phase 5.1: configurable `ratelimit_headers` per provider (`groq_style`, `openai_style`, `none`) with scope tagging.
- [Phase 5] [logic] Stream fallback didn't work before first token — async generators don't execute until iterated, so adapter errors during streaming happened inside safe_stream (after gateway_stream returned), not in the candidate loop. → Resolved in Phase 5.1: gateway_stream eagerly peeks first token with `__anext__()` inside the candidate try/except, enabling transparent fallback on pre-first-token failures.
- [Phase 5] [design] Gateway code was in a single `__init__.py` file (orchestrator, cost, router, quota, circuit breaker). → Resolved in Phase 5.1: extracted into `gateway/orchestrator.py`, `gateway/cost.py`, `gateway/quota.py`, `gateway/router.py`, `gateway/circuit_breaker.py`, `gateway/retry.py`.
- [Phase 5] [design] No fault injection capability for testing resilience. → Resolved in Phase 5.1: ChaosAdapter wraps real adapters, configurable via `POST /api/admin/chaos` with rate_limit_pct, timeout_pct, server_error_pct, latency_ms, stream_interrupt_pct, provider filter.
- [Phase 1] [logic] Relevance threshold (0.4) is a magic number. → Resolved in Phase 4.5: calibrated to 0.20 on cross-encoder rerank score via data-driven threshold sweep.
- [Phase 1] [security] OpenAI API key passed as env var, no validation. → Resolved in Phase 5: providers without keys are auto-disabled at startup and logged; no crash, no silent failure.
- [Phase 2] [logic] Cache similarity threshold (0.92) is a magic number. → Resolved in Phase 4.5: calibrated via `scripts/calibrate_thresholds.py` using paraphrase and near-miss pairs; 0.92 confirmed as optimal for bge-small-en-v1.5.
- [Phase 4] [design] HyDE fallback not logged. → Resolved in Phase 5.2: `_generate_hyde()` logs a WARNING with the exception type and message on failure before falling back to plain query embedding.
- [Phase 5.1] [logic] Reasoning models (gpt-oss, Qwen3) generate `<think>` tags and reasoning tokens. → Resolved in Phase 5.2: ThinkTagFilter strips `<think>` tags in streaming and non-streaming; `reasoning_effort` config per model; `include_reasoning: false` for gpt-oss; TTFT measured on first visible answer character; `EmptyResponseError` for all-reasoning responses with transparent fallback.
- [Phase 5.1] [design] ChaosAdapter chaos endpoint had no auth guard. → Partially resolved in Phase 5.2: `POST /api/admin/chaos` returns 403 unless `ENV=dev`. Full admin auth deferred to production-polish phase.
- [Phase 5.2] [logic] `reasoning_effort_override: none` on the hyde route was invalid for most candidates — gpt-oss only accepts `low|medium|high`, Gemini 3.x only `low|medium|high`. Both cloud HyDE candidates likely returned 400 → silent fallback to local models. → Resolved in Phase 5.3: added `allowed_efforts` per model, symbolic `minimum` override (resolves per model to its lowest allowed effort), config-load validation rejects invalid concrete overrides, `BadRequestError` messages logged in attempt records. Measured on DSA-only corpus (hyde-dsa-only): 2/44 triggers, no change in Hit@5/MRR, +1.0s per trigger. Inconclusive due to only 3 vague eval queries.
- [Phase 6A] [logic] Ambiguous term detection was keyword-based (`any(term in query_lower for term in ambiguous_terms)`). Substring matching caused false positives (e.g., "partition" in "bipartition"). → Resolved in Phase 6A.1: word-boundary matching (`\b` regex), compound term overrides (multi-word phrases like "hash map", "priority queue" skip ambiguity check), `AmbiguityConfig` dataclass replaces bare `set[str]`.
- [Phase 4.5] [design] BM25 index not rebuilt after ingestion — required manual `POST /api/admin/rebuild-bm25` or server restart. → Resolved in Phase 6A.1: ingestion script now auto-calls `POST /api/admin/rebuild-bm25` and `DELETE /api/cache` after ingestion (prints reminder if server not running).