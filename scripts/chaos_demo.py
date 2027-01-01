#!/usr/bin/env python3
"""Live fault-injection demo against a running dev server (ENV=dev).

Scenarios (all go through the real HTTP API):
  A. Mid-stream interruption: SSE final event must carry partial=true and the
     truncated answer must NOT be cached.
  B. 100% server errors on the first candidate's provider: requests still
     succeed via fallback; the provider's circuit opens after the failure
     threshold; it is then skipped; after cooldown exactly one HALF_OPEN trial
     runs (fails -> cooldown doubles); with chaos off the next trial closes it.
  C. Chaos is always switched off at the end (try/finally).

Uses distinct comparison-style queries (route: ordered, first candidate on
groq) instead of clearing the cache, and checks every response really reached
the LLM (layer == full_search, not cached).

Needs: server running, GROQ_API_KEY + GEMINI_API_KEY set (Groq is the faulted
provider, Gemini the fallback). Consumes a handful of free-tier requests.

Usage:
    python scripts/chaos_demo.py
    python scripts/chaos_demo.py --skip-recovery      # skip the ~60s recovery wait
    python scripts/chaos_demo.py --base-url http://localhost:8000 --provider groq
"""
import argparse
import json
import sys
import time

import httpx
import os

QUERIES = [
    "compare quicksort and heapsort in terms of worst-case behavior and memory use",
    "compare write-through and write-behind caching for write-heavy workloads",
    "compare RabbitMQ and Kafka for task distribution versus event streaming",
    "compare B-tree indexes and hash indexes for database lookups",
    "compare adjacency lists and adjacency matrices for dense graphs",
    "compare optimistic and pessimistic locking under high contention",
    "compare TTL-based expiry and explicit invalidation for caches",
    "compare Kruskal and Prim for sparse graphs",
    "compare mergesort and quicksort for linked lists",
    "compare cache-aside and read-through caching patterns",
]


class Demo:
    def __init__(self, base: str, provider: str, threshold: int, cooldown: float):
        self.base = base.rstrip("/")
        self.provider = provider
        self.threshold = threshold
        self.base_cooldown = cooldown
        sys.path.insert(0, os.path.dirname(__file__))
        from gx_client import MissingAdminCredentials, admin_client

        try:
            self.http = admin_client(self.base, timeout=90)
        except MissingAdminCredentials as e:
            sys.exit(str(e))
        self._q = 0
        self.rows: list[tuple[str, str, str, str]] = []

    # ── plumbing ──
    def next_query(self) -> str:
        q = QUERIES[self._q % len(QUERIES)]
        self._q += 1
        return q

    def chaos(self, **cfg) -> dict:
        r = self.http.post(f"{self.base}/api/admin/chaos", json=cfg)
        if r.status_code == 403:
            sys.exit("chaos endpoint returned 403 — start the server with ENV=dev")
        r.raise_for_status()
        return r.json()["chaos"]

    def circuit(self) -> dict:
        r = self.http.get(f"{self.base}/api/admin/providers")
        r.raise_for_status()
        for p in r.json()["providers"]:
            if p["provider"] == self.provider:
                return p["circuit"]
        sys.exit(f"provider '{self.provider}' not found")

    def cache_entries(self) -> int:
        return self.http.get(f"{self.base}/api/cache/stats").json()["total_entries"]

    def chat(self) -> dict | None:
        """One non-streaming request that must reach the LLM; None if it didn't."""
        for _ in range(len(QUERIES)):
            q = self.next_query()
            r = self.http.post(f"{self.base}/api/chat", json={"query": q})
            if r.status_code != 200:
                return {"error": f"HTTP {r.status_code}: {r.text[:200]}", "query": q}
            body = r.json()
            if body.get("retrieval", {}).get("layer") == "full_search" and body.get("sources") \
                    and body.get("gateway", {}).get("query_type") == "comparison":
                body["query"] = q
                return body
        return None

    def stream(self, query: str) -> dict:
        tokens, final = [], None
        with self.http.stream("GET", f"{self.base}/api/chat/stream", params={"query": query}) as r:
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                ev = json.loads(line[6:])
                if ev.get("done"):
                    final = ev
                else:
                    tokens.append(ev["token"])
        return {"text": "".join(tokens), "final": final or {}}

    def record(self, scenario: str, expected: str, observed: str, ok: bool):
        self.rows.append((scenario, expected, observed, "PASS" if ok else "FAIL"))
        print(f"  -> {'PASS' if ok else 'FAIL'}: {observed}\n")

    # ── scenarios ──
    def scenario_stream_interrupt(self):
        print(f"[A] Mid-stream interruption on {self.provider}")
        self.chaos(enabled=True, stream_interrupt_pct=100, providers=[self.provider])
        time.sleep(3)
        before = self.cache_entries()
        res, q = None, None
        for _ in range(len(QUERIES)):
            q = self.next_query()
            res = self.stream(q)
            fin = res["final"]
            if fin.get("retrieval", {}).get("layer") == "full_search" and (res["text"] or fin.get("partial")):
                break
        time.sleep(3)  # cache writes are fire-and-forget tasks
        after = self.cache_entries()
        fin = res["final"]
        print(f"  query: {q}\n  tokens received: {len(res['text'])} chars; "
              f"final.partial={fin.get('partial')} final.error={fin.get('error')!r}; "
              f"cache entries {before} -> {after}")
        ok = fin.get("partial") is True and after == before
        why = []
        if fin.get("partial") is not True:
            why.append("final event not flagged partial")
        if after != before:
            why.append("truncated answer was cached")
        self.record("A stream interrupt", "final.partial=true, cache unchanged",
                    "ok" if ok else "; ".join(why), ok)
        self.chaos(enabled=False)

    def scenario_circuit(self, skip_recovery: bool):
        p = self.provider
        print(f"[B] 100% server errors on {p} (first candidate of the comparison route)")
        c0 = self.circuit()
        if c0["status"] != "closed":
            self.record("B fallback + circuit", f"{p} circuit starts closed",
                        f"circuit is {c0['status']} — wait for cooldown and re-run", False)
            return
        self.chaos(enabled=True, server_error_pct=100, providers=[p])

        served, opened_after = [], None
        for i in range(1, 7):
            body = self.chat()
            c = self.circuit()
            if not body or "error" in body:
                print(f"  req {i}: no usable response ({body})")
                break
            gw = body["gateway"]
            served.append(gw.get("provider"))
            print(f"  req {i}: served by {gw.get('provider')}/{gw.get('final_model')}; "
                  f"{p} circuit={c['status']} consecutive_failures={c['consecutive_failures']}")
            if c["status"] == "open" and opened_after is None:
                opened_after = i
                break
        ok_fallback = bool(served) and all(s and s != p for s in served)
        c = self.circuit()
        self.record("B1 fallback", f"every request answered by a provider other than {p}",
                    f"served by {served}", ok_fallback)
        self.record("B2 circuit opens", f"{p} circuit OPEN once failures >= {self.threshold}",
                    f"status={c['status']} consecutive_failures={c['consecutive_failures']}",
                    c["status"] == "open" and c["consecutive_failures"] >= self.threshold)
        if c["status"] != "open":
            return

        fails_open = c["consecutive_failures"]
        body = self.chat()
        c2 = self.circuit()
        self.record("B3 open circuit is skipped", f"{p} not attempted (failure count unchanged)",
                    f"served by {body['gateway'].get('provider') if body else None}; "
                    f"failures {fails_open} -> {c2['consecutive_failures']}",
                    bool(body) and c2["consecutive_failures"] == fails_open)

        remaining = max(0.0, c2["open_until"] - time.time())
        print(f"  waiting {remaining:.0f}s for cooldown...")
        time.sleep(remaining + 1.5)
        c3 = self.circuit()
        print(f"  after cooldown: {p} circuit={c3['status']}")
        t0 = time.time()
        body = self.chat()
        c4 = self.circuit()
        new_cd = (c4["open_until"] or 0) - t0
        delta = c4["consecutive_failures"] - c2["consecutive_failures"]
        self.record("B4 HALF_OPEN trial reopens",
                    f"half_open -> trial fails -> OPEN, cooldown doubled (~{2 * self.base_cooldown:.0f}s)",
                    f"before={c3['status']}; after={c4['status']}; new cooldown ~{new_cd:.0f}s",
                    c3["status"] == "half_open" and c4["status"] == "open"
                    and new_cd > self.base_cooldown * 1.5)
        self.record("B4b trial is ONE attempt",
                    "exactly 1 failed attempt against the half-open provider",
                    f"{delta} failed attempts during the trial request "
                    f"(known gap: half_open_used is never set; see ISSUES.md)",
                    delta == 1)

        if skip_recovery:
            print("  (recovery check skipped)\n")
            return
        self.chaos(enabled=False)
        wait = max(0.0, c4["open_until"] - time.time())
        print(f"  chaos off; waiting {wait:.0f}s for the doubled cooldown...")
        time.sleep(wait + 1.5)
        body = self.chat()
        c5 = self.circuit()
        self.record("B5 recovery", f"trial succeeds on {p} -> circuit CLOSED, failures reset",
                    f"served by {body['gateway'].get('provider') if body else None}; "
                    f"status={c5['status']} failures={c5['consecutive_failures']}",
                    c5["status"] == "closed" and c5["consecutive_failures"] == 0)

    def run(self, skip_recovery: bool) -> int:
        try:
            self.scenario_stream_interrupt()
            self.scenario_circuit(skip_recovery)
        finally:
            try:
                state = self.chaos(enabled=False)
                print(f"[C] chaos disabled: enabled={state['enabled']}")
                self.rows.append(("C chaos off", "enabled=false", f"enabled={state['enabled']}",
                                  "PASS" if not state["enabled"] else "FAIL"))
            except Exception as exc:
                print(f"[C] !!! could not disable chaos: {exc} — POST /api/admin/chaos {{\"enabled\": false}}")
                self.rows.append(("C chaos off", "enabled=false", f"error: {exc}", "FAIL"))

        print("\n" + "=" * 100)
        print(f"{'Scenario':28s} {'Expected':52s} {'Result':6s}")
        print("-" * 100)
        for s, e, o, r in self.rows:
            print(f"{s:28s} {e[:52]:52s} {r:6s}\n{'':28s} observed: {o}")
        print("=" * 100)
        return 0 if all(r == "PASS" for *_, r in self.rows) else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--provider", default="groq", help="provider that is first in the comparison route")
    ap.add_argument("--threshold", type=int, default=3, help="CB_FAILURE_THRESHOLD of the server")
    ap.add_argument("--cooldown", type=float, default=30.0, help="CB_COOLDOWN_S of the server")
    ap.add_argument("--skip-recovery", action="store_true")
    args = ap.parse_args()
    sys.exit(Demo(args.base_url, args.provider, args.threshold, args.cooldown).run(args.skip_recovery))


if __name__ == "__main__":
    main()
