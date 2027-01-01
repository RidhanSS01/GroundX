"""Wire protocol v1 for /ws/voice (documented in docs/voice-protocol.md)."""
from dataclasses import dataclass

PROTOCOL_VERSION = 1

# Close codes. 4xxx are ours; 1009 is the standard "message too big".
CLOSE_BAD_REQUEST = 4400
CLOSE_FORBIDDEN_ORIGIN = 4403
CLOSE_RATE_LIMITED = 4429
CLOSE_UNAVAILABLE = 4503
CLOSE_TOO_BIG = 1009


class ProtocolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class StartParams:
    conversation_id: str | None
    domains: list[str] | None


def parse_start(msg: dict, sample_rate: int = 16000) -> StartParams:
    if msg.get("sample_rate") != sample_rate:
        raise ProtocolError("unsupported_format", f"audio must be {sample_rate} Hz")
    if msg.get("format") != "pcm_s16le":
        raise ProtocolError("unsupported_format", "audio must be pcm_s16le (16-bit little-endian PCM)")
    if msg.get("channels", 1) != 1:
        raise ProtocolError("unsupported_format", "audio must be mono")
    cid = msg.get("conversation_id")
    if cid is not None and (not isinstance(cid, str) or not cid or len(cid) > 64):
        raise ProtocolError("bad_conversation_id", "conversation_id must be a string")
    domains = msg.get("domains")
    if domains is not None and (not isinstance(domains, list) or not all(isinstance(d, str) for d in domains) or len(domains) > 20):
        raise ProtocolError("bad_domains", "domains must be a list of domain ids")
    return StartParams(conversation_id=cid, domains=domains)
