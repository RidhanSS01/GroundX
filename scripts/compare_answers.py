#!/usr/bin/env python3
"""Compare real model answers with FILE_DIVERSITY_ENABLED off and on.

Queries: a seeded random sample of the multi-source eval queries whose retrieved context the flag changes.
For each query and model it generates three answers: flag off, flag off again, flag on. Off against
off-again is the noise control: it shows how often the judge prefers one of two answers written from the
same context. The judge (another provider's model) sees the full expected documents and the two answers,
unlabelled, in both orders; a win counts only when both orders agree.

Usage:
    python scripts/compare_answers.py --label answers-file-diversity
    python scripts/compare_answers.py --resume-judging eval_results/<file>.json   # only the failed comparisons
"""
import argparse
import asyncio
import json
import os
import random
import re
import sys
from datetime import datetime

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from qdrant_client import AsyncQdrantClient

from app.adapters import get_adapter, init_adapters
from app.api.chat import _build_messages
from app.api.kb import load_ambiguity_config
from app.core.config import get_settings
from app.services.anchor_matcher import AnchorMatcher
from app.services.bm25_index import BM25Index
from app.services.embeddings import EmbeddingService
from app.services.gateway.orchestrator import _build_reasoning_kwargs
from app.services.intent_matcher import IntentMatcher
from app.services.kb_library import KBLibrary
from app.services.registry import ModelRegistry
from app.services.reranker import Reranker
from app.services.retrieval_pipeline import retrieval_pipeline
from bench_models import Pacer, est_tokens, with_rate_limit_retry

SEED = 0
MAX_ANSWER_TOKENS = 1024        # the "default" and "comparison" routes in config/routing.yaml
VARIANTS = ("off", "off_again", "on")

JUDGE_PROMPT = """You are grading two answers to a student's question. The reference documents are the ground truth.
Judge only (1) factual correctness against the references and (2) how completely the answer covers what the question asks. Ignore length, style, formatting and citation marks. Extra material that does not help answer the question is not a plus. If the answers are about equally good, say "tie".

Question: {query}

Reference documents:
{references}

=== Answer A ===
{a}

=== Answer B ===
{b}

Reply with one JSON object and nothing else: {{"winner": "A" or "B" or "tie", "reason": "one sentence"}}"""


async def retrieve_pairs(root, settings, registry):
    """[(query, expected_sources, off chunks, on chunks)] for the multi-source queries that reach Layer 3."""
    with open(os.path.join(root, "data", "eval_queries.yaml"), encoding="utf-8") as f:
        queries = [q for q in yaml.safe_load(f)["eval_queries"] if len(set(q.get("expected_sources", []))) >= 2]
    qdrant = AsyncQdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
    bm25 = BM25Index()
    await bm25.build(qdrant, settings.QDRANT_COLLECTION)
    common = dict(
        embedding_service=EmbeddingService(settings.EMBEDDING_MODEL, query_prefix=settings.EMBEDDING_QUERY_PREFIX),
        qdrant_client=qdrant, intent_matcher=IntentMatcher(os.path.join(root, settings.INTENTS_CONFIG_PATH)),
        anchor_matcher=AnchorMatcher(settings.ANCHOR_COLLECTION, settings.ANCHOR_THRESHOLD),
        collection_name=settings.QDRANT_COLLECTION, registry=registry, db=None, top_k=settings.TOP_K,
        relevance_threshold=settings.RELEVANCE_THRESHOLD, hyde_threshold=0.0, mmr_lambda=settings.MMR_LAMBDA,
        rrf_k=settings.RRF_K, reranker=Reranker(settings.RERANKER_MODEL),
        rerank_candidates=settings.RERANK_CANDIDATES, bm25_index=bm25, ambiguous_terms=load_ambiguity_config(),
        file_diversity_score_threshold=settings.FILE_DIVERSITY_SCORE_THRESHOLD,
        file_diversity_max_added=settings.FILE_DIVERSITY_MAX_ADDED,
    )
    pairs = []
    for q in queries:
        off = await retrieval_pipeline(query=q["query"], **common)
        if off.layer == "full_search" and off.chunks:
            on = await retrieval_pipeline(query=q["query"], file_diversity_enabled=True, **common)
            pairs.append((q["query"], q["expected_sources"], off.chunks, on.chunks))
    await qdrant.close()
    return pairs


async def generate(model_key, registry, items, contexts, save):
    model = registry.models[model_key]
    adapter = get_adapter(model.provider)
    pacer = Pacer(model.limits.get("rpm"), model.limits.get("tpm"))
    reasoning = _build_reasoning_kwargs(model, None)
    for item in items:
        answers = item["answers"].setdefault(model_key, {})
        for variant in VARIANTS:
            messages = _build_messages(item["query"], contexts[item["query"]]["on" if variant == "on" else "off"])
            reserve = est_tokens(" ".join(m["content"] for m in messages)) + 700

            async def call():
                return await adapter.complete(
                    messages, model.model_id, timeout=90, reasoning=reasoning,
                    system_prompt_mode=model.system_prompt_mode,
                    max_tokens=MAX_ANSWER_TOKENS,
                )

            try:
                resp, limited = await with_rate_limit_retry(pacer, reserve, call)
                answers[variant] = None if limited or not resp.text.strip() else resp.text
            except Exception as exc:
                answers[variant] = None
                print(f"[{model_key}] {variant} failed: {type(exc).__name__}", flush=True)
            print(f"[{model_key}] {variant:9s} {'ok' if answers[variant] else 'MISSING'}  {item['query'][:50]}", flush=True)
            save()


async def judge(judge_key, registry, items, references, save):
    model = registry.models[judge_key]
    adapter = get_adapter(model.provider)
    pacer = Pacer(model.limits.get("rpm"), model.limits.get("tpm"))
    reasoning = _build_reasoning_kwargs(model, None)

    async def ask(item, a, b):
        prompt = JUDGE_PROMPT.format(
            query=item["query"], a=a, b=b, references="\n\n".join(references[f] for f in item["expected_sources"]),
        )
        messages = [{"role": "user", "content": prompt}]

        async def call():
            return await adapter.complete(messages, model.model_id, timeout=90, temperature=0, reasoning=reasoning)

        try:
            resp, limited = await with_rate_limit_retry(pacer, est_tokens(prompt) + 300, call)
            if limited:
                print("[judge] rate limited", flush=True)
                return None
            verdict = json.loads(re.search(r"\{.*\}", resp.text, re.DOTALL).group(0))
            return verdict if verdict.get("winner") in ("A", "B", "tie") else None
        except Exception as exc:
            print(f"[judge] failed: {type(exc).__name__}", flush=True)
            return None

    async def compare(item, model_key, challenger):
        """Judge `challenger` against `off` in both orders; store which one won."""
        answers = item["answers"][model_key]
        if not (answers["off"] and answers[challenger]):
            return
        first = await ask(item, answers["off"], answers[challenger])
        second = await ask(item, answers[challenger], answers["off"])
        if not (first and second):
            outcome = "error"
        elif (first["winner"], second["winner"]) == ("B", "A"):
            outcome = challenger
        elif (first["winner"], second["winner"]) == ("A", "B"):
            outcome = "off"
        else:
            outcome = "tie"
        item["verdicts"].setdefault(model_key, {})[challenger] = {
            "outcome": outcome, "off_first": first, "challenger_first": second,
        }
        save()

    for item in items:          # one call at a time: the pacer does not support concurrent callers
        for mk in item["answers"]:
            for challenger in ("on", "off_again"):
                done = item["verdicts"].get(mk, {}).get(challenger)
                if done is None or done["outcome"] == "error":
                    await compare(item, mk, challenger)


def summarize(items, model_keys):
    out = {}
    for mk in model_keys:
        counts = {}
        for challenger in ("on", "off_again"):
            outcomes = [i["verdicts"].get(mk, {}).get(challenger, {}).get("outcome", "missing") for i in items]
            counts[f"{challenger}_vs_off"] = {o: outcomes.count(o) for o in sorted(set(outcomes))}
        cited = 0
        for i in items:
            marks = {int(n) for n in re.findall(r"\[(\d+)\]", i["answers"][mk].get("on") or "")}
            cited += any(n in marks for n, c in enumerate(i["chunks"]["on"], 1) if c["via_diversity"])
        out[mk] = {**counts, "on_answers_citing_a_swapped_in_chunk": cited}
    return out


async def main():
    parser = argparse.ArgumentParser(description="Compare answers with file diversity off and on")
    parser.add_argument("--label")
    parser.add_argument("--resume-judging", metavar="FILE", help="Judge the failed comparisons of a saved run")
    parser.add_argument("--queries", type=int, default=10)
    parser.add_argument("--models", default="groq-small,groq-large")
    parser.add_argument("--judge", default="gemini-flash-lite")
    args = parser.parse_args()
    if bool(args.label) == bool(args.resume_judging):
        parser.error("give either --label or --resume-judging")

    settings = get_settings()
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    registry = ModelRegistry(
        os.path.join(root, settings.MODELS_CONFIG_PATH), os.path.join(root, settings.ROUTING_CONFIG_PATH),
    )
    init_adapters(settings=settings)
    references = {d.filename: d.body for d in KBLibrary(os.path.join(root, settings.KB_DIR)).docs()}

    if args.resume_judging:
        path = args.resume_judging
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    else:
        path = os.path.join(root, "eval_results", f"{datetime.now():%Y-%m-%d_%H%M}_{args.label}.json")
        pairs = await retrieve_pairs(root, settings, registry)
        changed = [p for p in pairs if [c.chunk_id for c in p[2]] != [c.chunk_id for c in p[3]]]
        picked = sorted(random.Random(SEED).sample(range(len(changed)), min(args.queries, len(changed))))
        print(f"{len(pairs)} multi-source queries, {len(changed)} with a changed context, {len(picked)} sampled", flush=True)
        contexts = {q: {"off": off, "on": on} for q, _, off, on in (changed[i] for i in picked)}
        data = {
            "label": args.label, "timestamp": datetime.now().isoformat(),
            "config": {
                "models": [m.strip() for m in args.models.split(",")], "judge": args.judge, "seed": SEED,
                "multi_source_queries": len(pairs), "queries_with_changed_context": len(changed),
                "file_diversity_score_threshold": settings.FILE_DIVERSITY_SCORE_THRESHOLD,
                "file_diversity_max_added": settings.FILE_DIVERSITY_MAX_ADDED,
            },
            "summary": None,
            "items": [
                {
                    "query": changed[i][0], "expected_sources": changed[i][1], "answers": {}, "verdicts": {},
                    "chunks": {
                        k: [{"chunk_id": c.chunk_id, "score": round(c.similarity_score, 4),
                             "via_diversity": c.via_diversity} for c in v]
                        for k, v in contexts[changed[i][0]].items()
                    },
                }
                for i in picked
            ],
        }
    items, model_keys = data["items"], data["config"]["models"]

    def save():
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    if not args.resume_judging:
        await asyncio.gather(*(generate(mk, registry, items, contexts, save) for mk in model_keys))
    await judge(data["config"]["judge"], registry, items, references, save)
    data["summary"] = summarize(items, model_keys)
    save()
    print(json.dumps(data["summary"], indent=2))
    print(f"Saved: {path}")


if __name__ == "__main__":
    asyncio.run(main())
