import os
import re
from dataclasses import dataclass, field

import yaml
from fastapi import APIRouter, Request

from app.core.config import get_settings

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
async def list_domains():
    domains = _load_domains_config()
    result = []
    for domain_id, cfg in domains.items():
        if cfg.get("enabled", False):
            result.append({
                "id": domain_id,
                "display_name": cfg.get("display_name", domain_id),
                "description": cfg.get("description", ""),
            })
    return {"domains": result}


@router.get("/docs")
async def list_docs(request: Request, domain: str | None = None):
    qdrant_client = request.app.state.qdrant
    settings = get_settings()

    all_points = []
    offset = None
    while True:
        points, next_offset = await qdrant_client.scroll(
            collection_name=settings.QDRANT_COLLECTION,
            limit=256,
            offset=offset,
            with_payload=["filename", "domain", "title", "topic", "reviewed"],
            with_vectors=False,
        )
        all_points.extend(points)
        if next_offset is None:
            break
        offset = next_offset

    docs: dict[str, dict] = {}
    for p in all_points:
        filename = p.payload.get("filename", "")
        if filename in docs:
            docs[filename]["chunks"] += 1
            continue
        d = p.payload.get("domain", "")
        if domain and d != domain:
            continue
        docs[filename] = {
            "filename": filename,
            "domain": d,
            "title": p.payload.get("title", ""),
            "topic": p.payload.get("topic", ""),
            "reviewed": p.payload.get("reviewed", False),
            "chunks": 1,
        }

    doc_list = sorted(docs.values(), key=lambda d: d["filename"])
    return {"docs": doc_list, "total": len(doc_list)}
