# GroundX — Complete Project Handover

> **What this file is:** A complete reference of every concept, decision, and detail discussed while planning the GroundX project. Use this as context when starting new implementation conversations.

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [Problems It Solves](#problems-it-solves)
3. [How LLMs Work](#how-llms-work)
4. [Training vs Inference](#training-vs-inference)
5. [Hallucination](#hallucination)
6. [Tool Use / Function Calling](#tool-use--function-calling)
7. [What Is RAG](#what-is-rag)
8. [Embeddings](#embeddings)
9. [Cosine Similarity](#cosine-similarity)
10. [Vector Databases & Qdrant](#vector-databases--qdrant)
11. [Chunking](#chunking)
12. [Complete RAG Pipeline](#complete-rag-pipeline)
13. [3-Layer Retrieval System](#3-layer-retrieval-system)
14. [LLM (Lossy) vs RAG (Lossless)](#llm-lossy-vs-rag-lossless)
15. [Streaming vs Non-Streaming](#streaming-vs-non-streaming)
16. [LLM Gateway & Multi-Provider Routing](#llm-gateway--multi-provider-routing)
17. [Query Classification](#query-classification)
18. [Voice Pipeline](#voice-pipeline)
19. [Response Caching](#response-caching)
20. [Use Cases & Real-World Examples](#use-cases--real-world-examples)
21. [Tech Stack](#tech-stack)
22. [Feature List](#feature-list)
23. [Build Phases](#build-phases)
24. [Pre-Implementation Learning Plan](#pre-implementation-learning-plan)

---

## Project Overview

**GroundX** is a grounded AI platform with two user-facing modes and a routing layer behind both.

**Layer 1 — RAG Chat (text mode).** User types a question. Instead of the LLM answering from training memory (hallucination risk), GroundX first searches a pre-indexed knowledge base for relevant documents, feeds those documents to the LLM as context, and generates an answer grounded in real sources. Looks like ChatGPT from the user's perspective — the grounding is invisible.

**Layer 2 — LLM Gateway (model registry).** Both modes are powered by a routing layer that can send queries to 4 providers (OpenAI, Anthropic, Gemini, Ollama/local). It picks the best model based on query type, cost, latency, and availability. If one provider goes down, it automatically retries on another. Routing rules can be changed without redeploying (zero-redeploy hot-swapping).

**Layer 3 — Voice Interface.** User speaks a question. System converts speech to text (STT), runs it through the same RAG pipeline, generates an answer, converts to speech (TTS), and speaks it back. Designed specifically for visually impaired users.

---

## Problems It Solves

1. **Hallucination** — LLMs confidently fabricate answers. GroundX grounds every answer in actual retrieved documents.
2. **Vendor lock-in** — Building on one provider's SDK means rewriting everything to switch. GroundX's adapter layer makes switching a config change.
3. **No single best model** — Different models excel at different tasks. GroundX routes to the right model automatically.
4. **Accessibility** — Most AI tools are text-only. The voice pipeline makes grounded AI available to visually impaired users.
5. **Duplicate cost waste** — Same question 200 times = 200 LLM calls. GroundX caches responses and replays them at natural speed, costing nothing after the first call.

---

## How LLMs Work

An LLM (Large Language Model) is a next-word prediction machine. Given text, it predicts the most probable next token (a token ≈ ¾ of a word). Every response is generated one token at a time, left to right.

**Parameters:** Billions of internal numbers (weights) adjusted during training. After training, these parameters ARE the model — they encode everything the model "knows." The original training documents are gone; only parameters remain.

**Context window:** The maximum text the model can "see" at once. GPT-4: 128K tokens. Claude: 200K tokens. Gemini: 1M+ tokens. Everything — question, system instructions, retrieved documents, conversation history, response being generated — must fit inside this window.

**Training data:** Comes from the open internet (Wikipedia, books, Stack Overflow, GitHub, etc.), collected before the model is released. NOT from past users. Training data has a cutoff date — the model knows nothing after it. For the API (which GroundX uses), providers guarantee API data is NOT used for training.

**Training phases:** Pre-training (next-word prediction on billions of documents, costs months and millions of dollars) → Fine-tuning (learning to be a helpful assistant from human-written example conversations) → RLHF (Reinforcement Learning from Human Feedback — humans rate responses, model adjusts to produce highly-rated ones).

---

## Training vs Inference

**Training (months ago, by the company):** Model reads documents, error signals flow backward (backpropagation), parameters are permanently adjusted. The model learns. This happens ONCE.

**Inference (every time you use it):** Data flows forward through frozen parameters only. NO backpropagation, NO parameter adjustment. The model reads input, processes it using fixed skills, generates a response. After the response, everything is discarded — the model learns nothing and remembers nothing.

**Critical insight:** When RAG feeds retrieved documents to the LLM, the model is in inference mode. It's READING, not LEARNING. The documents are just more text in the context window. Parameters don't change. The model's skills (understanding, reasoning, explaining) were built during training and never change during use. RAG changes what the model HAS TO WORK WITH, not what it CAN DO.

---

## Hallucination

The model isn't lying — it's predicting the most probable text continuation. "Most likely sounding answer" ≠ "correct answer."

**Why it happens:** Training is lossy. Knowledge dissolved into billions of parameters, like paint drops in a bucket — you can never extract the original drops. Specific details get blurred, confused, or lost.

**The dangerous case:** Partial knowledge. Questions where the model has outdated or partially correct information. It generates a confident answer mixing correct general info with potentially wrong specifics. You can't tell which parts are current.

**How GroundX solves this:** Searches a controlled knowledge base first, retrieves actual documents, gives them to the LLM with "answer using ONLY these documents." The LLM becomes a reading and summarizing engine, not a guessing engine.

**LLM results reliability spectrum:** Very common knowledge → almost always correct. Moderately specific → usually correct, sometimes outdated. Niche/specific → unreliable, often fabricated. Recent events → cannot know (training cutoff). The model's confidence doesn't change across this spectrum — outputs are unverifiable from text alone.

---

## Tool Use / Function Calling

The LLM alone cannot search the internet, read files, or access external systems. Products like Claude.ai and ChatGPT are the brain PLUS tools wired around it.

**How it works:** LLM outputs a structured tool call (e.g., `{"tool": "web_search", "query": "..."}`). The product's infrastructure executes the actual search, returns results. Results are fed back into the LLM's context window as text. LLM generates a grounded answer from those results.

**This is exactly what GroundX does.** Claude.ai web search and GroundX RAG follow the identical pattern. Differences: Claude.ai searches the open internet when the LLM decides to. GroundX ALWAYS searches a private knowledge base (Qdrant). GroundX controls the source data quality.

---

## What Is RAG

**RAG = Retrieval-Augmented Generation.** Retrieval (find relevant documents) + Augmented (add them to the prompt) + Generation (LLM generates answer from those documents).

Instead of asking "What is X?" and hoping the LLM knows, you first search your knowledge base, then ask "Given THESE documents, what is X?" The LLM has real context instead of guessing.

**What the LLM does with RAG results (not just "polishing"):**
- **Synthesis** — combining information from multiple chunks into one coherent answer
- **Reasoning** — drawing conclusions the chunks never explicitly state
- **Nuance** — connecting facts across chunks to surface tradeoffs
- **Addressing the specific question** — restructuring raw info to directly answer what was asked
- **Natural language** — converting textbook-style chunks into clear explanations

All FACTS come from retrieved chunks. The REASONING that connects them is the LLM's contribution.

---

## Embeddings

A list of numbers (vector) representing the MEANING of text. Similar meanings → similar numbers. Like GPS coordinates but for meaning instead of geography.

- "puppy" = [0.21, -0.45, 0.88, ...] and "young dog" = [0.23, -0.42, 0.85, ...] → similar numbers, similar meaning
- "democracy" = [-0.67, 0.91, -0.12, ...] → very different numbers, very different meaning

**Dimensions:** 384 (all-MiniLM-L6-v2, free local model) to 1536 (OpenAI text-embedding-3-small). More dimensions = more precise meaning representation.

**Embedding model:** A small, specialized AI model. NOT a chat model. One job: text in, numbers out. Trained on millions of text pairs so similar texts produce similar vectors.

---

## Cosine Similarity

Measures how similar two embedding vectors are. Score 0 to 1 for text embeddings. 1.0 = identical meaning, 0.0 = completely unrelated. In practice: 0.9+ very similar, 0.7-0.9 related, below 0.5 unrelated. Computed automatically by vector databases.

---

## Vector Databases & Qdrant

Regular databases (MySQL, PostgreSQL) do exact matching. Vector databases do similarity search: "find the 5 most similar vectors in 10 million vectors, fast."

**Qdrant (chosen for GroundX):**
- Native hybrid search (semantic + keyword in one query) — directly maps to Layer 3 retrieval
- Filtering and payload indexing (search within specific topics/chapters)
- Production-grade, excellent Python client
- Runs as a Docker container with REST API
- Fast search via HNSW indexing (pre-organizes vectors into clusters, searches only the relevant neighborhood — millisecond searches across millions of vectors)

**Each entry stores:** embedding vector (for searching) + original chunk text (to send to LLM) + metadata (source file, page number, tags).

---

## Chunking

Documents are split into smaller pieces (chunks) before embedding. Embedding models have input limits, and a 50-page chapter produces a generic vector that's a weak match for specific questions.

**Sweet spot:** 300-500 tokens per chunk. Too small (50 tokens): lacks context. Too big (2000 tokens): meaning diluted across multiple topics.

**Overlapping chunks:** Include some overlap between consecutive chunks to preserve context at boundaries.

---

## Complete RAG Pipeline

### Phase 1: Indexing (done once, before any user asks)

Gather documents → chunk each into 300-500 token pieces → embed each chunk through embedding model → store embedding + original text + metadata in Qdrant. For GroundX, a multi-worker concurrent ingestion pipeline (asyncio/multiprocessing) processes documents in parallel.

### Phase 2: Querying (every user question, real-time)

Embed the question (same model) → search Qdrant for most similar embeddings → get top-K results ranked by similarity → build prompt combining question + retrieved chunks ("answer using ONLY these documents") → send to LLM via gateway → stream grounded response back to user.

---

## 3-Layer Retrieval System

What separates GroundX from tutorial-level RAG. A waterfall — questions only fall to the next layer if the current one can't handle it.

**Layer 1: Regex Intent Matching (instant, free).** Pattern-match known question types. "What is the time complexity of binary search?" matches a regex → return pre-computed answer. No embedding, no vector search, no LLM call.

**Layer 2: Semantic Anchor Matching (fast, cheap).** Embed the question, compare against ~500 curated anchor embeddings for well-covered topics. Match found → return curated answer. Only a small similarity search, no LLM call.

**Layer 3: Full Corpus Vector Search (complete, expensive).** Only if layers 1 and 2 fail. Full RAG pipeline plus: HyDE (hypothetical answer for better search on vague queries), Hybrid Search (semantic + keyword simultaneously), RRF (Reciprocal Rank Fusion — merges two result lists), MMR (Maximal Marginal Relevance — picks diverse results).

**Why this matters:** Common questions → instant and free. Well-covered topics → fast and cheap. Only novel/complex questions → full pipeline. Dramatically reduces costs at scale.

---

## LLM (Lossy) vs RAG (Lossless)

**LLM training is LOSSY.** Documents absorbed into parameters, then discarded. Like a student who read everything and burned the books. Answers from memory — might mix up details, can never check the source.

**RAG indexing is LOSSLESS.** Original text stored character for character. Embeddings are just an index for fast search. Like a librarian who organized books on labeled shelves. The actual text is right there, unchanged.

**Three components, three roles:**
- Embedding model: "I can find similar texts, but can't explain anything."
- Qdrant: "I can store and retrieve documents fast, but don't understand them."
- LLM: "I can read, reason, and explain, but make things up without source material."
- Together: find → retrieve → read and explain → accurate, well-written answer.

**Key practical differences:**
- LLM: can't get original text back (gone forever), knowledge update requires retraining (millions of dollars)
- RAG: original text preserved word-for-word, knowledge update = add new documents (minutes, nearly free)

---

## Streaming vs Non-Streaming

**Non-streaming (API default):** Wait until all tokens generated, get full response at once. User sees loading spinner for 5-8 seconds, then entire answer appears.

**Streaming (what GroundX uses):** Each token sent the moment it's generated via SSE (Server-Sent Events). Text appears progressively.

**SSE:** Keeps connection open so server pushes data continuously. Client opens connection → server pushes token 1 → keeps open → pushes token 2 → ... → final token → closes.

**Adaptive pacing (GroundX enhancement):** Basic streaming is jittery (irregular bursts). GroundX buffers tokens and releases at consistent rate (~80 chars per chunk), smooth "typing" speed.

**Multi-provider stream normalization:** OpenAI, Anthropic, Gemini all stream in different formats. GroundX normalizes into one consistent format — frontend doesn't need separate code paths.

**Cached response replay:** Cached answers from MongoDB replayed via same SSE mechanism at same speed as live generation. User can't tell difference between fresh and cached answers.

---

## LLM Gateway & Multi-Provider Routing

A routing and translation layer between GroundX and all LLM providers. The application talks to the gateway using ONE consistent format.

### Component 1: Provider Adapters

Each provider has a completely different API (different URLs, auth headers, JSON structures, response formats). An adapter translates GroundX's internal format to each provider's format and back. Adding a new provider = writing one new adapter. Application code doesn't change.

OpenAI: `response.choices[0].message.content`
Anthropic: `response.content[0].text`
Gemini: `response.candidates[0].content.parts[0].text`

### Component 2: Model Registry

A YAML config file (not code) mapping query types to models. Changing which model handles a query type = editing one line. No code changes, no redeployment. "Zero-redeploy hot-swapping."

```yaml
routing_rules:
  - query_type: "simple_factual"
    primary_model: "gemini-flash"
    fallback_model: "gpt-4.1-nano"
  - query_type: "complex_reasoning"
    primary_model: "gpt-4"
    fallback_model: "claude-sonnet"
```

### Component 3: Automatic Fallback

Primary model's provider down → gateway automatically retries on fallback model. User never sees an error.

### Component 4: Cost Tracking

Every API call logged: model used, input/output tokens, calculated cost, latency. Enables per-request cost visibility, daily dashboards, budget enforcement.

### Component 5: Rate Limiting (Redis)

Manages provider rate limits (approaching limit → route overflow to another provider). Enforces user-level rate limits (free: 10/hour, premium: 100/hour).

### Query Classification

How to decide which model handles each query. Combined scoring approach:
- Query length (short = likely simple)
- Complexity keywords ("compare", "tradeoff", "design" = complex)
- Code keywords ("implement", "debug" = code generation)
- RAG context size (more chunks = needs better synthesis)
- Multi-part detection

Start with a single model (Phase 1), add rules (Phase 2), optimize with data (Phase 3).

---

## Voice Pipeline

Wraps the same RAG + LLM pipeline with audio I/O. Audio → STT → text → [RAG + LLM] → text → TTS → audio. The core pipeline doesn't care whether input came from typing or speaking.

### Audio Capture

Browser's MediaRecorder API captures microphone audio as continuous chunks (~100ms each). Format: 16kHz PCM — raw uncompressed audio, 16,000 samples/second (sweet spot for speech).

### Why WebSocket, Not HTTP

HTTP requires recording full audio, uploading, then waiting. WebSocket streams chunks as they arrive. Server starts processing while user is still speaking. Delay from user stopping to first word of response: ~1-2 seconds vs 15-20 seconds with HTTP.

### STT (Speech-to-Text)

Azure Speech Services in streaming mode. Audio chunks flow in continuously, partial transcriptions return in real time: "How..." → "How does..." → "How does Dijkstra's..." Connection between server and Azure STT is itself a WebSocket.

### TTS (Text-to-Speech) with SSML

Plain text sounds robotic. SSML adds natural speech controls: `<break>` for pauses, `<emphasis>` for important words, `<prosody>` for speed/pitch. GroundX converts LLM text output to SSML via rules before sending to Azure TTS.

### TTS Audio Caching

Cache TTS audio alongside text responses. Cache hit returns both text and audio from MongoDB — zero LLM cost AND zero TTS cost.

### Full-Duplex

One WebSocket carrying audio in both directions simultaneously. For portfolio: push-to-talk (simpler, still demonstrates core pipeline). Full barge-in with Voice Activity Detection as future enhancement.

### WebSocket Authentication

Browsers don't support custom headers in WebSocket handshakes. Workaround: pass JWT in Sec-WebSocket-Protocol header. Server extracts, verifies, accepts/rejects.

### Latency Budget

Audio capture ~50ms → STT ~200-400ms → RAG retrieval ~50-100ms → LLM first token ~200-500ms → SSML ~10ms → TTS first chunk ~200-300ms → audio delivery ~50ms. Total: ~800-1400ms. Key optimization: pipeline processing — send completed sentences to TTS while LLM still generates the rest.

---

## Response Caching

Complete responses cached in MongoDB. On new queries, compute embedding, check semantic similarity against cached embeddings. Near-duplicates ("What is a BST?" ≈ "Explain binary search trees") return cached response.

Replay pacing: cached answers streamed via SSE at same speed as live generation. User cannot distinguish fresh from cached.

At 50K daily queries with 20% cache hit rate = 10K free responses/day.

---

## Use Cases & Real-World Examples

GroundX is a domain-specific Q&A engine, not a general-purpose chatbot. Pattern: specific knowledge domain + users needing reliable answers + high cost of wrong answers = perfect use case.

**Customer support:** Shopify, Intercom, Zendesk — answer from indexed help docs, no hallucinated policies.
**Internal knowledge:** Notion AI, Glean — search company workspace, answer from actual internal docs.
**Legal research:** Harvey AI, CaseText — retrieve case law, synthesize with citations.
**Education:** AI tutor grounded in real course materials (what GroundX could be).
**Healthcare:** Hippocratic AI — grounded in medical literature, wrong answers unacceptable.
**Developer docs:** Cursor — index codebase, answer from actual code files.

**Knowledge base for this project — Hybrid (2 domains):**
- **Primary: DSA/CS Education (1,500-2,000 docs)** — GeeksforGeeks articles, textbook chapters, algorithm explanations, competitive programming resources. The deep, well-evaluated primary showcase. Evaluation test sets are built from this domain.
- **Secondary: Developer Documentation (500-1,000 docs)** — FastAPI/Python official docs. Shows cross-domain capability — same pipeline, same gateway, same voice interface, different knowledge base.
- Total: 2,000-3,000 documents. Hybrid approach demonstrates the platform is domain-agnostic.

---

## Tech Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| Backend | Python + FastAPI (async-heavy) + httpx | Async concurrency, LLM ecosystem is Python-first, httpx for concurrent provider API calls |
| Frontend | Next.js + TypeScript | SSR, SSE support, TypeScript is industry standard |
| Vector DB | Qdrant | Native hybrid search (semantic + keyword in one query), filtering, production-grade |
| Database | MongoDB (Motor async driver) | Flexible documents for variable-structure cached responses and logs |
| Rate Limiting | Redis (async redis-py) | Industry standard for counters and short-lived caching |
| Task Queue | arq | Lightweight async task queue on Redis, for background document ingestion |
| LLM Providers | OpenAI + Anthropic + Gemini + Ollama (local) | 3 cloud + 1 local, demonstrates routing to both cloud and local models |
| Embeddings | sentence-transformers (local, free) + OpenAI API (cloud) | Configurable: free for dev, cloud for production quality |
| STT/TTS | Azure Speech Services | 50+ languages, WebSocket streaming, SSML, free tier |
| Observability | OpenTelemetry + Jaeger | Auto-instrumentation for FastAPI, custom spans per component |
| Deployment | Docker + Docker Compose | One command runs everything |
| Auth | JWT (PyJWT) | Stateless, works with HTTP and WebSocket |

### Why Python Over Go

Go has better concurrency (goroutines) and compiles smaller. But Go adds 4-6 weeks of language learning. Python's asyncio + FastAPI provides sufficient concurrency. LLM ecosystem is Python-first. GroundX stands out because of architecture and features, not language. Time saved goes into building more features.

---

## Feature List

### Tier 1: Core Features
1. **RAG Chat Engine** — document ingestion, chunking with overlap, embedding (local + cloud), Qdrant storage/retrieval, prompt construction, streamed response generation
2. **3-Layer Retrieval System** — regex intent (instant, free), semantic anchors (fast, cheap), full vector search with HyDE + hybrid search + RRF + MMR (complete)
3. **LLM Gateway** — provider adapters for 4 providers, config-driven model registry, automatic fallback, query classification

### Tier 2: Production Features
4. **Adaptive SSE Streaming** — buffered pacing, multi-provider stream normalization
5. **Response Caching with Replay** — semantic similarity matching, replay via SSE at live-generation speed
6. **Rate Limiting** — Redis-based, per-user, tiered, automatic overflow routing
7. **Source Attribution** — every answer shows which documents backed it with relevance scores

### Tier 3: Voice Pipeline
8. **STT with Streaming Recognition** — Azure WebSocket, real-time partial transcriptions
9. **TTS with SSML** — natural speech with pauses/emphasis, audio caching
10. **Full Voice Pipeline** — audio → STT → RAG → LLM → SSML → TTS → audio, JWT WebSocket auth

### Tier 4: Observability & Evaluation
11. **Distributed Tracing** — OpenTelemetry + Jaeger, per-request latency breakdown
12. **Cost & Usage Dashboard** — live metrics: requests/hour, cost/day by provider, cache hit rate
13. **Evaluation Pipeline** — 100+ test questions, automated scoring, accuracy improvement charts
14. **Guardrails** — prompt injection detection on input, hallucination detection on output

### Tier 5: Polish
15. **Multi-Turn Conversation Memory** — session context for follow-up questions
16. **Configurable Knowledge Base** — admin interface for document upload and re-indexing
17. **Concurrent Ingestion Pipeline** — multi-worker processing with progress tracking

---

## Build Phases

### Phase 1: Basic RAG Chat (Week 1-2)
Set up FastAPI backend + Qdrant + one LLM provider. Chunk and embed a small DSA corpus first (50-100 GeeksforGeeks articles). Basic query → embed → search → LLM → response. Simple chat UI. Add developer docs as secondary domain once the pipeline works.

### Phase 2: Streaming + Cache (Week 2-3)
SSE streaming with adaptive pacing. MongoDB response cache with semantic similarity matching. Replay pacing for cached responses.

### Phase 3: Multi-Provider Gateway (Week 3-4)
Provider adapters for 3+ providers. Model registry (YAML config). Automatic fallback. Basic cost tracking. Query classification.

### Phase 4: Advanced RAG (Week 4-5)
Hybrid search (semantic + keyword via Qdrant). RRF fusion. MMR diversity reranking. HyDE for vague queries. Regex intent layer. Semantic anchor layer.

### Phase 5: Voice Pipeline (Week 5-7)
Azure Speech Services (STT + TTS). WebSocket endpoint for audio. JWT auth via Sec-WebSocket-Protocol. Wire STT → RAG pipeline → TTS with SSML. TTS audio caching. Voice UI.

### Phase 6: Scale & Polish (Week 7-8)
Concurrent ingestion pipeline. Rate limiting (Redis). Cost/usage dashboard. Evaluation pipeline with test set. Observability (OpenTelemetry + Jaeger). Source attribution. Guardrails.

---

## Pre-Implementation Learning Plan (Week 0)

- Day 1-2: Docker tutorial → set up MongoDB + Redis + Qdrant via docker-compose
- Day 2-3: Make 10+ real LLM API calls with OpenAI and Anthropic, with and without streaming — notice format differences
- Day 3-4: Embed 50-100 sentences, store in Qdrant, query with different questions, examine similarity scores
- Day 4-5: Build a simple JWT login + protected endpoint
- Day 5-6: Build a simple WebSocket chat, then try sending audio chunks instead of text

---

## Key Terms Glossary

| Term | Definition |
|------|-----------|
| RAG | Retrieval-Augmented Generation — search first, then generate |
| Embedding | List of numbers representing text meaning, for similarity search |
| Vector DB | Database for "find similar vectors" queries (Qdrant) |
| HyDE | Generate a fake answer, embed that, search with it — better matches for vague queries |
| RRF | Reciprocal Rank Fusion — formula to merge two ranked lists |
| MMR | Maximal Marginal Relevance — pick diverse results |
| SSE | Server-Sent Events — one-way streaming server to client |
| WebSocket | Persistent bidirectional connection (for voice audio) |
| STT | Speech-to-Text — audio in, text out |
| TTS | Text-to-Speech — text in, audio out |
| SSML | Speech Synthesis Markup Language — controls pronunciation, pauses, emphasis |
| JWT | JSON Web Token — signed token for stateless authentication |
| PCM | Pulse Code Modulation — raw audio format. 16kHz = 16,000 samples/second |
| Provider Adapter | Translates internal request format to a specific provider's API format |
| Model Registry | Config-driven mapping of query types to models |
| Full-Duplex | Both sides send data simultaneously |
| Cosine Similarity | Measures how similar two vectors are (1.0 = identical, 0.0 = unrelated) |
| Token | Unit LLMs process text in. ~0.75 words. Billed per token |
| Backpropagation | Process of adjusting parameters during training. Does NOT happen during inference |
| Inference | Using the model — parameters frozen, no learning |
| arq | Lightweight async Python task queue on Redis |
| Qdrant | Production-grade vector database with native hybrid search |
| httpx | Async HTTP client for Python |
| Motor | Async MongoDB driver for Python |
