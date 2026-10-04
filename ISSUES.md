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
- [Phase 1] [design] LLM service uses httpx directly with hardcoded OpenAI URL/format. → Phase 3 replaces this with the provider adapter pattern. This is intentionally temporary.
- [Phase 1] [security] OpenAI API key passed as env var, no validation that it's present before the first LLM call. → Add startup check in lifespan: warn (not crash) if OPENAI_API_KEY is empty.

### Phase 2
- [Phase 2] [performance] Cache lookup scans all cached entries and computes cosine similarity in Python. Fine for <10K entries, but will be slow at scale. → Use MongoDB Atlas vector search index or move cache lookup to Qdrant (a separate collection for cached queries). Address when cache exceeds 10K entries.
- [Phase 2] [design] Cache has no TTL — entries never expire. Stale answers persist forever. → Add a `ttl_days` config option and a background cleanup task. Not critical for a DSA knowledge base (answers don't change), but needed for dynamic content.
- [Phase 2] [logic] Cache similarity threshold (0.92) is a magic number. Too low = wrong cached answers returned. Too high = cache rarely hits. → Tune with the evaluation pipeline in Phase 6.
- [Phase 2] [design] Adaptive pacer cadence (50ms, ~80 chars) is hardcoded. → Move to config. May need different values for voice mode (Phase 5) vs text streaming.

---

## Resolved Issues
- [Phase 1] [security] OpenAI API key passed as env var, no validation. → Resolved: switched to Ollama (no API key needed). LLM provider is now configurable via LLM_BASE_URL/LLM_MODEL/LLM_API_KEY in .env.
