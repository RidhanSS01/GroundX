# Voice WebSocket protocol, version 1

`GET /ws/voice` (WebSocket). Implemented in `backend/app/api/voice_ws.py` (handshake) and
`backend/app/voice/session.py` (the session). The browser client is `frontend/src/lib/voice/session.ts`;
`scripts/voice_client.py` is the reference client.

English only. Speech recognition runs with `language="en"`; no other language is supported or claimed.

## Connecting

| What | Rule |
|---|---|
| Identity | The same cookies as the HTTP API: `gx_access` (signed in) or `gx_guest`. A browser sends them with the handshake automatically. |
| Origin | A browser always sends `Origin`; it must be one of `CORS_ORIGINS`, otherwise the socket is accepted and immediately closed with **4403**. (A WebSocket handshake is covered by neither CORS nor the CSRF header, so without this any web page could open a voice session as the signed-in visitor.) A client with no `Origin` header (a CLI) is allowed. |
| Guests | A guest needs a guest cookie to exist already (open the app first). Without one: `error guest_cookie_required`, close **4401**. |
| One session per person | A second concurrent session gets `error too_many_sessions`, close **4429**. The slot frees when the socket ends, and expires by itself if the server dies. |
| Daily allowance | Seconds of speech per UTC day come from `config/plans.yaml` (`voice_seconds_daily`; guests also share a per-IP allowance). When it is used up: `error voice_limit` (with `retry_after_s`), close **4429**. |

The first message from the client must be `start` within a few seconds, otherwise `error start_timeout`, close 4400.

## Client to server

**Text frames (JSON):**

| Message | Meaning |
|---|---|
| `{"type":"start","sample_rate":16000,"format":"pcm_s16le","channels":1,"conversation_id":"…","domains":["dsa"]}` | Required first. `conversation_id` (optional) continues one of the person's conversations; `domains` (optional) restricts retrieval. Any other audio format closes with 4400 (`unsupported_format`). |
| `{"type":"end_utterance"}` | Optional push-to-talk: finish the utterance now instead of waiting for silence. |
| `{"type":"interrupt"}` | Stop the current answer (thinking or speaking) now. |
| `{"type":"stop"}` | End the session (close 1000). |

**Binary frames:** raw PCM, signed 16-bit little-endian, 16 kHz, mono. The browser sends 20 ms frames
(320 samples, 640 bytes), continuously while the microphone is open (silence included; the server decides
where speech starts and ends). A frame larger than `max_frame_bytes` (32 KiB) closes with **1009**.
An odd number of bytes is ignored with a one-time `error bad_audio`.

## Server to client

**Text frames (JSON), each with a `type`:**

| `type` | Payload | When |
|---|---|---|
| `ready` | `v` (1), `input` {sample_rate, format, frame_ms, max_frame_bytes}, `output` {sample_rate 24000, format, chunk_ms 100}, `limits` {idle_timeout_s, max_session_s}, `conversation_id` | After `start` is accepted. Audio may be sent from now on. |
| `vad` | `speaking` (bool) | Speech started / stopped, for a "listening" indicator. |
| `transcript` | `text`, `final` (true), `stt_model`, `audio_ms` | The recognised question. |
| `meta` | `conversation_id`, `message_id`, `query_id`, `rewritten_query` | The answer has started; the question is stored. |
| `sources` | `sources`, `retrieval`, `gateway`, `cached`, `partial` | As soon as retrieval is done (before the first word). |
| `answer_delta` | `text` | The answer's text for the screen, as the model writes it (citations and markdown included). |
| `sentence` | `index`, `text` | The speech text of the next spoken sentence (citations, code and markdown removed). |
| `audio_start` | `index`, `sample_rate`, `format` | The binary frames that follow belong to sentence `index`. |
| `audio_end` | `index` | That sentence's audio is complete. |
| `interrupted` | `reason`: `speech` (the person talked over it) or `client` (an `interrupt` message) | The current answer was cancelled; **no further audio frames for it will follow**. |
| `metrics` | per-stage latencies (see below) | After the answer has been spoken to the end. |
| `done` | `query_id`, `partial` (bool), `gateway` | The turn is complete. An interrupted turn emits no `done`. |
| `error` | `code`, `message`, sometimes `scope`, `retry_after_s` | See below. |

**Binary frames:** PCM s16le mono at 24 kHz (`output.sample_rate`), in chunks of `chunk_ms` (100 ms).
The server sends audio at most ~400 ms ahead of real time (`audio_lead_ms`), so an interruption cuts in
within one chunk.

**Error codes** (`error.code`): `voice_unavailable` (models not loaded yet), `start_timeout`, `bad_json`,
`unsupported_format`, `bad_conversation_id`, `bad_domains`, `conversation_not_found`, `already_started`,
`unknown_message`, `bad_audio`, `stt_unavailable`, `rate_limited` (a per-minute or concurrency limit; has
`scope` and `retry_after_s`), `answer_unavailable`, `unavailable` (rate-limit store down), `voice_limit`,
`too_many_sessions`, `guest_cookie_required`, `idle_timeout`, `session_time_limit`, `internal`.

**Close codes:** 1000 normal (stop, idle timeout, session time limit), 1009 frame too big, 1011 internal
error, 4400 bad request, 4401 guest cookie required, 4403 origin not allowed, 4429 rate limited (daily
voice allowance, or a second session), 4503 voice not available.

## State machine

```
            speech >= min_speech_ms, then end_silence_ms of quiet
 LISTENING ───────────────────────────────────────────────▶ TRANSCRIBING ──▶ THINKING ──▶ SPEAKING ──▶ LISTENING
     ▲                                                                           │           │
     │            speech >= barge_in_min_speech_ms (300 ms) or {"type":"interrupt"}          │
     └──────────────────────────── INTERRUPTED ◀───────────────────────────────┴───────────┘
```

Barge-in: while the assistant is thinking or speaking, voice that lasts `barge_in_min_speech_ms` cancels
the turn (the model stream is closed, queued audio is dropped), the server sends `interrupted`, and the
speech that caused it is processed as the next question. Shorter noises (a cough, a click) are ignored.

What an interruption leaves behind: the assistant message is stored with `partial: true` (the text that
was generated; if the model had already finished, the full text, flagged partial because it was not fully
heard), a partial answer is never put in the response cache, and the person is charged the refusal-sized
cost if the model had not started writing.

## Latency metrics

`metrics` (also stored on the query-log row as `voice`): times in milliseconds. **`ttfa_ms` is the
headline: time to first audio, from the moment the person stopped speaking to the first audio frame sent
by the server.** It is derived from the audio's own timeline, which equals wall-clock time for a client
that streams in real time (the browser and the CLI client do). The stages add up to it:

`endpoint_ms` (silence needed to know speech ended) + `stt_ms` + `admission_ms` + `rewrite_ms` +
`cache_ms` + `retrieval_ms` + `llm_first_token_ms` + `first_sentence_ready_ms` + `tts_first_chunk_ms` +
`unaccounted_ms` = `ttfa_ms`.

Also present: `ttfa_after_endpoint_ms`, `total_ms`, `audio_ms`, `stt_model`, `tts_cache_hit`, `layer`,
`cached`, `interrupted`.

## Example

```
client → {"type":"start","sample_rate":16000,"format":"pcm_s16le"}
server → {"type":"ready","v":1,"input":{…},"output":{"sample_rate":24000,…},"limits":{…},"conversation_id":null}
client → [binary 640 B] × N          (the question, then silence)
server → {"type":"vad","speaking":true} … {"type":"vad","speaking":false}
server → {"type":"transcript","text":"What is a min heap used for?","final":true,"stt_model":"whisper-large-v3-turbo","audio_ms":2304}
server → {"type":"meta","conversation_id":"…","query_id":"…"}
server → {"type":"sources","sources":[…],"retrieval":{"layer":"full_search",…}}
server → {"type":"answer_delta","text":"A min-heap keeps "} …
server → {"type":"sentence","index":0,"text":"A min-heap keeps the smallest element at the root."}
server → {"type":"audio_start","index":0,"sample_rate":24000,"format":"pcm_s16le"}
server → [binary 4800 B] × K         (100 ms each; the first one ends the TTFA clock)
server → {"type":"audio_end","index":0}
server → {"type":"sentence","index":1,…} {"type":"audio_start","index":1,…} [binary …] {"type":"audio_end","index":1}
   (client speaks over the answer)
client → [binary 640 B] × 15         (≥ 300 ms of voice)
server → {"type":"interrupted","reason":"speech"}      (no audio for the old answer after this)
   (the new utterance ends)
server → {"type":"transcript","text":"Wait, tell me about heaps instead.",…}
server → {"type":"meta",…} {"type":"sources",…} … {"type":"metrics","ttfa_ms":2876,…} {"type":"done","partial":false,…}
client → {"type":"stop"}
```
