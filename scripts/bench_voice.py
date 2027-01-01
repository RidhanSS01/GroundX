#!/usr/bin/env python3
"""Voice benchmark: time to first audio (TTFA) per stage, speech-recognition accuracy, and the TTS cache effect.

    python scripts/bench_voice.py                 # all passes (about 25 minutes: every answer is spoken in real time)
    python scripts/bench_voice.py --quick         # 4 questions, groq pass only
    python scripts/bench_voice.py --json out.json # also write the raw numbers

12 questions (3 per domain; layers: 2 intent, 5 anchor, 5 full search) are spoken by the project's own
TTS (Kokoro) and sent through /ws/voice of a throwaway stack (own database, Redis db, TTS cache; nothing
of the dev stack is touched), in real time, one at a time. Passes:

  groq-cold   speech recognition = Groq whisper; TTS cache empty
  groq-warm   the same 12 questions again: the response cache AND the TTS cache are warm (a repeat question)
  local       speech recognition = local faster-whisper only; TTS cache empty (compare with groq-cold)
  prompt      transcript only, Groq whisper with the technical-vocabulary prompt (decides stt.prompt)

Run it under `caffeinate -dimsu` on a laptop (a machine that sleeps mid-run ruins the numbers), and use
`--rows FILE` to keep every answer as it finishes (`--report FILE` prints the tables from such a file).

Honest limits: the "speaker" is a clean synthetic voice (one voice, no noise, no accent), so the word
error rates are a best case; they show relative differences between configurations, not what a student
on a laptop microphone will see. The model's first-token time varies run to run; 12 samples give a
rough p95 (it is close to the slowest sample).
"""
import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from voice_client import ROOT, login, run_utterance, say_to_pcm        # noqa: E402
from voice_stack import VoiceStack                                      # noqa: E402

QUESTIONS = [
    ("dsa", "intent", "What is a stable sort?"),
    ("dsa", "anchor", "How does Kruskal's algorithm find a minimum spanning tree?"),
    ("dsa", "full", "How does Dijkstra fail with negative edge weights?"),
    ("databases", "intent", "What is the CAP theorem?"),
    ("databases", "anchor", "What is database sharding and when do you need it?"),
    ("databases", "full", "Explain the difference between single-leader and multi-leader replication."),
    ("caching", "anchor", "How do you prevent a cache stampede?"),
    ("caching", "anchor", "What is stale-while-revalidate?"),
    ("caching", "full", "What is consistent hashing in distributed caching?"),
    ("messaging", "anchor", "What is a dead-letter queue and when do you use one?"),
    ("messaging", "full", "How do Kafka topics and partitions work?"),
    ("messaging", "full", "How does the outbox pattern ensure reliable message publishing?"),
]
STAGES = [("endpoint_ms", "endpoint silence"), ("stt_ms", "speech recognition"), ("cache_ms", "cache lookup"),
          ("rewrite_ms", "rewrite"), ("retrieval_ms", "retrieval"), ("llm_first_token_ms", "model first token"),
          ("first_sentence_ready_ms", "first sentence ready"), ("tts_first_chunk_ms", "first-sentence TTS"),
          ("unaccounted_ms", "unaccounted"), ("ttfa_ms", "TTFA (server)")]
VOCAB_PROMPT = ("Computer science: Dijkstra, Kruskal, Bellman-Ford, B-tree, trie, heap, DFS, BFS, Kafka, Redis, "
                "RabbitMQ, PostgreSQL, CAP theorem, sharding, idempotent, stale-while-revalidate, memoization.")


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower().replace("-", " ")).split()


def wer(reference: str, hypothesis: str) -> tuple[int, int]:
    """(word errors, reference words) by word-level edit distance."""
    ref, hyp = words(reference), words(hypothesis)
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1], len(ref)


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


ROWS_FILE = None            # set by --rows: every finished answer is appended here at once (a lost process loses nothing)


async def run_pass(name: str, stack: VoiceStack, questions, pcms, *, transcript_only: bool = False) -> dict:
    os.environ.update(stack.admin)
    cookie, _ = await login(stack.url, False)
    url = stack.url.replace("http", "ws", 1) + "/ws/voice"
    rows = []
    for (domain, layer, text), pcm in zip(questions, pcms):
        t = time.time()
        for attempt in range(6):
            result = await run_utterance(url, cookie, pcm, tail_ms=1000, timeout_s=90, stop_after_transcript=transcript_only)
            if [e["code"] for e in result.of("error")] != ["too_many_sessions"]:
                break
            print(f"  [{name}] the previous session's slot is not free yet; waiting (attempt {attempt + 1})", flush=True)
            await asyncio.sleep(5)
        if stack.proc is not None and stack.proc.poll() is not None:
            raise RuntimeError(f"the voice server died during the benchmark (exit code {stack.proc.returncode}) at: {text!r}")
        errors = [e["code"] for e in result.of("error")]
        m = result.metrics or {}
        err, n = wer(text, result.transcript)
        rows.append({"domain": domain, "asked_layer": layer, "question": text, "transcript": result.transcript,
                     "wer_errors": err, "wer_words": n, "errors": errors, "metrics": m, "client_ttfa_ms": result.ttfa_client_ms})
        if ROWS_FILE:
            with open(ROWS_FILE, "a") as f:
                f.write(json.dumps({"pass": name, **rows[-1]}) + "\n")
        shown = f"TTFA {m.get('ttfa_ms')} ms ({m.get('layer')})" if m else "transcript only" if transcript_only and result.transcript else f"NO METRICS {errors}"
        print(f"  [{name}] {text[:55]:<55} {shown}   ({time.time() - t:.0f}s)", flush=True)
        await asyncio.sleep(3.2)                  # stays under Groq's published free-tier requests per minute
    return {"name": name, "rows": rows}


def summarize(p: dict) -> dict:
    rows = p["rows"]
    ok = [r for r in rows if r["metrics"].get("ttfa_ms") is not None]
    stage = {}
    for key, _ in STAGES:
        values = [r["metrics"][key] for r in ok if r["metrics"].get(key) is not None]
        stage[key] = (pct(values, 0.5), pct(values, 0.95), len(values))
    errs, total = sum(r["wer_errors"] for r in rows), sum(r["wer_words"] for r in rows)
    client = [r["client_ttfa_ms"] for r in ok if r["client_ttfa_ms"] is not None]
    return {"n": len(rows), "with_ttfa": len(ok), "stage": stage, "wer": errs / total if total else None,
            "wer_errors": errs, "wer_words": total, "errors": [e for r in rows for e in r["errors"]],
            "client_ttfa_p50": pct(client, 0.5), "client_ttfa_p95": pct(client, 0.95),
            "tts_hits": sum(1 for r in ok if r["metrics"].get("tts_cache_hit")),
            "layers": sorted({str(r["metrics"].get("layer")) for r in ok})}


def fmt(v) -> str:
    return "-" if v is None else f"{v:.0f}"


def print_tables(passes: list[dict]) -> str:
    sums = {p["name"]: summarize(p) for p in passes}
    full = [n for n in sums if sums[n]["with_ttfa"]]
    out = ["", "Per-stage latency, milliseconds, p50 / p95 over the questions of each pass", ""]
    out.append(f"| stage | " + " | ".join(full) + " |")
    out.append("|---|" + "---|" * len(full))
    for key, label in STAGES:
        cells = []
        for n in full:
            p50, p95, count = sums[n]["stage"][key]
            cells.append(f"{fmt(p50)} / {fmt(p95)}" + ("" if count == sums[n]["with_ttfa"] else f" (n={count})"))
        out.append(f"| {label} | " + " | ".join(cells) + " |")
    out += ["", "| pass | questions | answered | TTFA seen by client p50 / p95 | WER | TTS cache hits | errors |", "|---|---|---|---|---|---|---|"]
    for p in passes:
        s = sums[p["name"]]
        wer_text = f"{s['wer'] * 100:.1f}% ({s['wer_errors']}/{s['wer_words']} words)" if s["wer"] is not None else "-"
        out.append(f"| {p['name']} | {s['n']} | {s['with_ttfa']} | {fmt(s['client_ttfa_p50'])} / {fmt(s['client_ttfa_p95'])} | {wer_text} | "
                   f"{s['tts_hits']}/{s['with_ttfa']} | {', '.join(s['errors']) or 'none'} |")
    out += ["", "TTFA (server, ms) by the layer that answered, p50 / p95 (n)", "", "| layer | " + " | ".join(full) + " |", "|---|" + "---|" * len(full)]
    layers = sorted({str(r["metrics"].get("layer")) for p in passes for r in p["rows"] if r["metrics"].get("ttfa_ms") is not None})
    for layer in layers:
        cells = []
        for p in passes:
            if p["name"] not in full:
                continue
            values = [r["metrics"]["ttfa_ms"] for r in p["rows"] if r["metrics"].get("ttfa_ms") is not None and str(r["metrics"].get("layer")) == layer]
            cells.append(f"{fmt(pct(values, 0.5))} / {fmt(pct(values, 0.95))} ({len(values)})" if values else "-")
        out.append(f"| {layer} | " + " | ".join(cells) + " |")
    text = "\n".join(out)
    print(text)
    return text


async def main() -> int:
    ap = argparse.ArgumentParser(description="Benchmark the voice pipeline")
    ap.add_argument("--quick", action="store_true", help="4 questions, the groq pass only")
    ap.add_argument("--json", help="write the raw results here")
    ap.add_argument("--rows", help="append every finished answer to this JSONL file as it completes")
    ap.add_argument("--report", help="print the tables from a --rows file (no measurement) and exit")
    ap.add_argument("--passes", default="groq-cold,groq-warm,local,prompt")
    args = ap.parse_args()
    if args.report:
        by_pass: dict[str, list] = {}
        for line in open(args.report):
            row = json.loads(line)
            by_pass.setdefault(row.pop("pass"), []).append(row)
        passes = [{"name": n, "rows": r} for n, r in by_pass.items()]
        print_tables(passes)
        return 0
    global ROWS_FILE
    ROWS_FILE = args.rows
    questions = QUESTIONS[::3] if args.quick else QUESTIONS
    wanted = ["groq-cold", "groq-warm"] if args.quick else args.passes.split(",")

    print(f"Making speech for {len(questions)} questions...", flush=True)
    pcms = [await say_to_pcm(q) for _, _, q in questions]
    passes = []

    if "groq-cold" in wanted or "groq-warm" in wanted:
        with VoiceStack(stt_chain=["groq-whisper"]) as stack:
            print("voice status:", {k: v for k, v in stack.wait_voice_ready().items() if k in ("mode", "ready", "load_error", "load_ms")}, flush=True)
            if "groq-cold" in wanted:
                passes.append(await run_pass("groq-cold", stack, questions, pcms))
            if "groq-warm" in wanted:
                passes.append(await run_pass("groq-warm", stack, questions, pcms))
    if "local" in wanted:
        with VoiceStack(stt_chain=["local-whisper"]) as stack:
            stack.wait_voice_ready()
            passes.append(await run_pass("local", stack, questions, pcms))
    if "prompt" in wanted:
        with VoiceStack(stt_chain=["groq-whisper"], stt_prompt=VOCAB_PROMPT) as stack:
            stack.wait_voice_ready()
            passes.append(await run_pass("prompt", stack, questions, pcms, transcript_only=True))

    print_tables(passes)
    print("\nTranscripts that differ from what was said:")
    for p in passes:
        for r in p["rows"]:
            if words(r["question"]) != words(r["transcript"]):
                print(f"  [{p['name']}] said {r['question']!r}\n{'':8}heard {r['transcript']!r}")
    if args.json:
        json.dump(passes, open(args.json, "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
