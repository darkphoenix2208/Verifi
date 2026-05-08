"""
ml/graph_rag.py — GraphRAG Knowledge Graph Engine

Extracts Entity-Relationship triplets from raw investigation evidence,
builds an in-memory NetworkX Knowledge Graph, and provides strict
adjacency-only queries to ground the LLM synthesizer against
relationship hallucinations.

Author: darkphoenix2208
"""

from __future__ import annotations

import os
import re
import json
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    import networkx as nx
    _HAS_NX = True
except ImportError:
    _HAS_NX = False

# ---------------------------------------------------------------------------
# Triplet extraction
# ---------------------------------------------------------------------------

def extract_triplets_llm(evidence_text: str) -> List[Tuple[str, str, str]]:
    """Use Gemini to extract (subject, predicate, object) triplets."""
    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if not api_key:
        return _extract_triplets_heuristic(evidence_text)
    try:
        from langchain.chat_models import init_chat_model
        from langchain_core.messages import HumanMessage

        model = init_chat_model("gemini-2.0-flash", model_provider="google_genai")
        prompt = (
            "Extract entity-relationship triplets from this investigation evidence.\n"
            "Return ONLY a JSON array of [subject, predicate, object] arrays.\n"
            "Example: [[\"Wallet_A\", \"TRANSFERRED_TO\", \"Wallet_B\"]]\n\n"
            f"Evidence:\n{evidence_text[:2000]}"
        )
        resp = model.invoke([HumanMessage(content=prompt)])
        raw = resp.content.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        triplets = json.loads(raw)
        return [(t[0], t[1], t[2]) for t in triplets if len(t) >= 3]
    except Exception:
        return _extract_triplets_heuristic(evidence_text)


def _extract_triplets_heuristic(text: str) -> List[Tuple[str, str, str]]:
    """Rule-based triplet extraction when LLM is unavailable."""
    triplets = []
    text_lower = text.lower()

    # Pattern: entity transferred/sent to entity
    for m in re.finditer(r'(\b[A-Z0-9_]{3,}\b)\s+(?:transferred|sent|routed)\s+(?:to|via)\s+(\b[A-Z0-9_]{3,}\b)', text, re.I):
        triplets.append((m.group(1).upper(), "TRANSFERRED_TO", m.group(2).upper()))

    # Pattern: wallet/account IDs
    ids = re.findall(r'(?:0x[a-fA-F0-9]{6,}|WALLET_\d+|USER_\d+|EMP[-_]\d+|MIXER_\d+)', text)
    for i in range(len(ids) - 1):
        triplets.append((ids[i].upper(), "LINKED_TO", ids[i + 1].upper()))

    # Scenario keywords
    if "tornado" in text_lower or "mixer" in text_lower:
        triplets.append(("SUBJECT", "USED_MIXER", "TORNADO_CASH"))
    if "flash loan" in text_lower:
        triplets.append(("SUBJECT", "EXECUTED", "FLASH_LOAN"))
    if "employee" in text_lower or "insider" in text_lower:
        triplets.append(("INSIDER", "ACCESSED", "SENSITIVE_RECORDS"))

    return triplets or [("UNKNOWN_ENTITY", "FLAGGED_IN", "INVESTIGATION")]


# ---------------------------------------------------------------------------
# In-memory Knowledge Graph
# ---------------------------------------------------------------------------

_knowledge_graph: Optional["nx.DiGraph"] = None


def _get_kg() -> "nx.DiGraph":
    global _knowledge_graph
    if _knowledge_graph is None:
        if not _HAS_NX:
            raise RuntimeError("networkx not installed")
        _knowledge_graph = nx.DiGraph()
    return _knowledge_graph


def build_knowledge_graph(evidence_text: str) -> Dict[str, Any]:
    """Extract triplets and populate the knowledge graph."""
    triplets = extract_triplets_llm(evidence_text)
    kg = _get_kg()

    for subj, pred, obj in triplets:
        kg.add_node(subj, type="entity")
        kg.add_node(obj, type="entity")
        kg.add_edge(subj, obj, relation=pred, timestamp=time.time())

    return {
        "triplets_extracted": len(triplets),
        "total_nodes": kg.number_of_nodes(),
        "total_edges": kg.number_of_edges(),
        "triplets": [(s, p, o) for s, p, o in triplets],
    }


def query_knowledge_graph(entity_id: str) -> Dict[str, Any]:
    """Retrieve only adjacent nodes for a given entity (strict grounding)."""
    if not _HAS_NX:
        return {"entity": entity_id, "neighbors": [], "error": "networkx unavailable"}

    kg = _get_kg()
    entity_id = entity_id.upper().strip()

    if entity_id not in kg:
        return {"entity": entity_id, "neighbors": [], "found": False}

    outgoing = [
        {"target": v, "relation": kg[entity_id][v].get("relation", "UNKNOWN")}
        for v in kg.successors(entity_id)
    ]
    incoming = [
        {"source": u, "relation": kg[u][entity_id].get("relation", "UNKNOWN")}
        for u in kg.predecessors(entity_id)
    ]

    return {
        "entity": entity_id,
        "found": True,
        "outgoing_edges": outgoing,
        "incoming_edges": incoming,
        "degree": kg.degree(entity_id),
    }


def reset_knowledge_graph() -> None:
    """Clear the KG for a new investigation."""
    global _knowledge_graph
    _knowledge_graph = None
