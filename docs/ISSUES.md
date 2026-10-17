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
- [Phase 1] [logic] Relevance threshold (0.4) is a magic number — may need tuning per domain. → After Phase 6 evaluation pipeline is built, tune threshold using the test set to find the optimal cutoff.
- [Phase 1] [security] OpenAI API key passed as env var, no validation that it's present before the first LLM call. → Add startup check in lifespan: warn (not crash) if OPENAI_API_KEY is empty.

### Phase 2
- [Phase 2] [performance] Cache lookup scans all cached entries and computes cosine similarity in Python. Fine for <10K entries, but will be slow at scale. → Use MongoDB Atlas vector search index or move cache lookup to Qdrant (a separate collection for cached queries). Address when cache exceeds 10K entries.
- [Phase 2] [design] Cache has no TTL — entries never expire. Stale answers persist forever. → Add a `ttl_days` config option and a background cleanup task. Not critical for a DSA knowledge base (answers don't change), but needed for dynamic content.
- [Phase 2] [logic] Cache similarity threshold (0.92) is a magic number. Too low = wrong cached answers returned. Too high = cache rarely hits. → Tune with the evaluation pipeline in Phase 6.
- [Phase 2] [design] Adaptive pacer cadence (50ms, ~80 chars) is hardcoded. → Move to config. May need different values for voice mode (Phase 5) vs text streaming.

### Phase 3
- [Phase 3] [design] Query classifier uses simple regex rules — no ML. Works for the 4 defined categories but won't generalize well to arbitrary query types. → Consider a lightweight embedding-based classifier or few-shot LLM classification in a future phase.

### Phase 4
- [Phase 4] [design] `_generate_hyde()` uses the cheapest available model via the gateway for hypothetical document generation. If no models are available (Ollama down), HyDE silently falls back to the original query embedding. → Add monitoring/logging for HyDE fallback so operators know when it's not working.

### Phase 4.5
- [Phase 4.5] [logic] Anchor layer hit count dropped from 10 to 7 after raising anchor threshold from 0.85 to 0.92 (needed to eliminate false positives). Some paraphrased anchor queries now fall through to Layer 3. → Answer quality is not affected (Layer 3 still returns correct results), but adds latency. Could add more anchor question variants or use a separate reranker for anchor verification.
- [Phase 4.5] [performance] Cross-encoder reranker adds ~200ms to Layer 3 queries (p50 went from ~200ms to ~411ms). Acceptable for dev, may need GPU acceleration or model distillation for production. → Consider `cross-encoder/ms-marco-TinyBERT-L-2-v2` for lower latency at slight quality cost, or batch reranking on GPU.
- [Phase 4.5] [design] BM25 index is built from Qdrant scroll at startup — if the collection is empty (first deploy before ingestion), the index is empty. Ingesting after startup requires calling `POST /api/admin/rebuild-bm25` or restarting. → Could add a hook to rebuild BM25 after ingestion, or make the pipeline gracefully fall back when BM25 index is empty.
- [Phase 4.5] [logic] Eval runs used `--no-llm` mode (HyDE disabled) so HyDE trigger count is 0 across all runs. HyDE effectiveness with the reranker has not been measured. → Run eval without `--no-llm` once an LLM is available to measure HyDE's contribution with the new pipeline.

### Phase 5
- [Phase 5] [design] Circuit breaker state is in-memory (single process). Each worker has its own view — if running multiple uvicorn workers, one worker's circuit breaker doesn't affect others. → Move circuit breaker state to Redis if scaling beyond a single worker.
- [Phase 5] [design] EWMA tracker is in-memory — latency history lost on restart. Cold start means no data for `fastest` routing policy, falling back to YAML candidate order. → Acceptable for dev; could persist EWMA snapshots to Redis for production.
- [Phase 5] [performance] Gemini free tier has very low RPM limits (Flash=5, Flash-Lite=15). → Route only non-time-sensitive or HyDE queries through Gemini. Use Groq models as primary for interactive queries.
- [Phase 5] [logic] Token estimation fallback (~4 chars per token) is used when provider doesn't return usage stats. This is a rough approximation. → Acceptable for cost tracking ballpark; don't use for precise billing.
- [Phase 5] [design] Quota tracker Lua scripts assume single Redis instance. If Redis is clustered, keys may be on different shards and Lua scripts can't run cross-shard. → Fine for dev; if scaling to Redis Cluster, use hash tags to colocate keys or switch to Redis Streams.
- [Phase 5] [logic] Provider auto-disable on AuthError is permanent until `POST /api/admin/reload-config` — if a key is rotated while running, the provider stays disabled. → Could add a periodic re-check or expose `POST /api/admin/providers/{name}/enable` endpoint.
- [Phase 5] [design] OpenRouter and GitHub Models free-tier model availability and quotas change frequently. Model IDs in models.yaml may become stale. → Run `scripts/list_provider_models.py` periodically to verify model availability.

### Phase 5.1
- [Phase 5.1] [logic] Reasoning models (gpt-oss, Qwen3) generate `<think>` tags and reasoning tokens that inflate token counts and appear in output. → Need `<think>` tag stripping across chunk boundaries, `reasoning_effort` config per model, and TTFT measured on first answer token (not first reasoning token).
- [Phase 5.1] [design] ChaosAdapter fault injection has no auth — any caller can enable chaos via `POST /api/admin/chaos`. → Add auth middleware to admin endpoints before exposing in production.
- [Phase 5.1] [design] Groq has no Llama models on free tier as of 2026-10-17. Current models: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`. These may change. → Verify with `scripts/list_provider_models.py` before production use.
- [Phase 5.1] [performance] Gemini 2.5 Flash has extremely low limits (RPM=5, RPD=20) on free tier. → Prefer gemini-3.5-flash-lite (RPM=15, RPD=500) for interactive queries, reserve 2.5 Flash for complex reasoning only.

---

## Resolved Issues
- [Phase 1] [security] OpenAI API key passed as env var, no validation. → Resolved: switched to Ollama (no API key needed). LLM provider is now configurable via LLM_BASE_URL/LLM_MODEL/LLM_API_KEY in .env.
- [Phase 1] [design] LLM service uses httpx directly with hardcoded OpenAI URL/format. → Resolved in Phase 3: replaced with provider adapter pattern. Gateway orchestrates all LLM calls through adapters.
- [Phase 3] [logic] OllamaAdapter URL doubled `/v1` path — `init_adapters()` passed `LLM_BASE_URL` (http://localhost:11434/v1) but the adapter also appended `/v1/chat/completions`, resulting in `/v1/v1/`. → Fixed: `init_adapters()` now passes `http://localhost:11434` (without `/v1`) to OllamaAdapter.
- [Phase 3] [performance] Cost tracking aggregation scans full `llm_usage_log` collection. → Resolved in Phase 4.5: MongoDB indexes on `llm_usage_log.timestamp`, `response_cache.embedding_model`, and `response_cache.created_at` created at startup.
- [Phase 3] [design] Ollama adapter hardcodes `base_url` in `init_adapters()`. → Resolved in Phase 4.5: added `OLLAMA_BASE_URL` config setting, `init_adapters()` reads from settings.
- [Phase 4] [performance] HyDE triggers too frequently (21/51 queries). → Resolved in Phase 4.5: HyDE threshold calibrated to 0.25 (from 0.60). Reranker scores now gate HyDE decisions instead of raw cosine similarity, so HyDE only triggers when the reranker confirms low relevance.
- [Phase 4] [logic] Anchor threshold (0.85) tradeoff — false positives vs coverage. → Resolved in Phase 4.5: calibrated to 0.92 with bge-small-en-v1.5. False-positive rate dropped from 60% to 0%.
- [Phase 4] [performance] BM25 keyword search scrolls all Qdrant points per query. → Resolved in Phase 4.5: `BM25Index` class built once at startup from Qdrant scroll. Per-query search is O(1) lookup. Rebuild via `POST /api/admin/rebuild-bm25`.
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
