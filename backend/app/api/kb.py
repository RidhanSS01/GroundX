import asyncio
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

import yaml
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth.deps import Identity, get_identity
from app.auth.repo import new_id
from app.core.config import get_settings
from app.ratelimit.edge import configured, edge_guard, request_ip
from app.services.kb_library import KBLibrary

router = APIRouter(prefix="/api/kb")


@dataclass
class AmbiguityConfig:
    ambiguous_terms: set[str] = field(default_factory=set)
    compound_terms: dict[str, str] = field(default_factory=dict)
    disambiguators: dict[str, list[str]] = field(default_factory=dict)


def _load_full_config() -> dict:
    settings = get_settings()
    project_root = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..")
    )
    path = os.path.join(project_root, settings.DOMAINS_CONFIG_PATH)
    with open(path, "r") as f:
        return yaml.safe_load(f) or {}


def _load_domains_config() -> dict:
    return _load_full_config().get("domains", {})


load_domains_config = _load_domains_config

KB_REPORTS = "kb_reports"


def library_for(app) -> KBLibrary:
    """The library reads the markdown files; created on first use so tests can point KB_DIR elsewhere."""
    library = getattr(app.state, "kb_library", None)
    if library is None:
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        kb_dir = get_settings().KB_DIR
        library = KBLibrary(kb_dir if os.path.isabs(kb_dir) else os.path.join(project_root, kb_dir))
        app.state.kb_library = library
    return library


def get_library(request: Request) -> KBLibrary:
    return library_for(request.app)


def _enabled_domains() -> set[str]:
    return {d for d, cfg in _load_domains_config().items() if cfg.get("enabled", False)}


def load_ambiguous_terms() -> set[str]:
    domains = _load_domains_config()
    terms: set[str] = set()
    for cfg in domains.values():
        if cfg.get("enabled", False):
            for term in cfg.get("ambiguous_terms", []):
                terms.add(term.lower())
    return terms


def load_ambiguity_config() -> AmbiguityConfig:
    data = _load_full_config()
    domains = data.get("domains", {})

    terms: set[str] = set()
    disambiguators: dict[str, list[str]] = {}
    for domain_id, cfg in domains.items():
        if not cfg.get("enabled", False):
            continue
        for term in cfg.get("ambiguous_terms", []):
            terms.add(term.lower())
        disam = [d.lower() for d in cfg.get("disambiguators", [])]
        if disam:
            disambiguators[domain_id] = disam

    compound = {}
    for phrase, domain in data.get("compound_terms", {}).items():
        compound[phrase.lower()] = domain

    return AmbiguityConfig(
        ambiguous_terms=terms,
        compound_terms=compound,
        disambiguators=disambiguators,
    )


def query_has_ambiguous_term(
    query: str,
    ambiguity: AmbiguityConfig,
) -> bool:
    q = query.lower()
    for compound in ambiguity.compound_terms:
        if compound in q:
            q = q.replace(compound, "")
    for term in ambiguity.ambiguous_terms:
        if re.search(rf"\b{re.escape(term)}\b", q):
            return True
    return False


def detect_domain_from_disambiguators(
    query: str,
    ambiguity: AmbiguityConfig,
) -> str | None:
    q = query.lower()
    for domain_id, words in ambiguity.disambiguators.items():
        for word in words:
            if re.search(rf"\b{re.escape(word)}\b", q):
                return domain_id
    return None


@router.get("/domains")
async def list_domains(request: Request):
    domains = _load_domains_config()
    stats = await asyncio.to_thread(get_library(request).stats_by_domain)
    result = []
    for domain_id, cfg in domains.items():
        if cfg.get("enabled", False):
            counts = stats.get(domain_id, {"doc_count": 0, "reviewed_count": 0})
            total = counts["doc_count"]
            result.append({
                "id": domain_id,
                "display_name": cfg.get("display_name", domain_id),
                "description": cfg.get("description", ""),
                "doc_count": total,
                "reviewed_count": counts["reviewed_count"],
                "reviewed_pct": round(100 * counts["reviewed_count"] / total) if total else 0,
            })
    return {"domains": result}


@router.get("/docs")
async def list_docs(request: Request, domain: str | None = None):
    enabled = _enabled_domains()
    docs = await asyncio.to_thread(get_library(request).docs)
    items = [d.summary() for d in docs if d.domain in enabled and (not domain or d.domain == domain)]
    items.sort(key=lambda d: (d["domain"], d["title"].lower()))
    return {"docs": items, "total": len(items)}


@router.get("/docs/{domain}/{topic}")
async def get_doc(domain: str, topic: str, request: Request):
    detail = None
    if domain in _enabled_domains():
        detail = await asyncio.to_thread(get_library(request).detail, domain, topic)
    if detail is None:
        raise HTTPException(404, detail="document not found")
    return detail


class ReportRequest(BaseModel):
    reason: Literal["incorrect", "outdated", "unclear", "missing"]
    note: str = Field("", max_length=1000)


@router.post("/docs/{domain}/{topic}/report")
async def report_doc(
    domain: str, topic: str, body: ReportRequest, request: Request,
    identity: Identity = Depends(get_identity),
):
    doc = None
    if domain in _enabled_domains():
        doc = await asyncio.to_thread(get_library(request).get, domain, topic)
    if doc is None:
        raise HTTPException(404, detail="document not found")

    # Anonymous-friendly, so it is limited per person and per IP; fails closed if Redis is down.
    subject = identity.user_id or identity.guest_id or request_ip(request)
    await edge_guard(request, "kb_report", subject, *configured(request, "kb_report_per_person", 10, 3600))
    await edge_guard(request, "kb_report_ip", request_ip(request), *configured(request, "kb_report_per_ip", 30, 3600))

    report = {
        "_id": new_id(), "domain": doc.domain, "topic": doc.topic, "title": doc.title, "reason": body.reason,
        "note": body.note.strip(), "user_id": identity.user_id, "guest_id": identity.guest_id,
        "status": "untriaged", "admin_note": "", "created_at": datetime.now(timezone.utc),
        "kb_version": getattr(request.app.state, "kb_version", ""),
    }
    await request.app.state.mongodb[KB_REPORTS].insert_one(report)
    return {"status": "saved", "id": report["_id"]}
