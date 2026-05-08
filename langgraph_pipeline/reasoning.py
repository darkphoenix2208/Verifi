"""
langgraph_pipeline/reasoning.py — Tree-of-Thoughts Multi-Path Reasoning

Generates 3 distinct reasoning hypotheses for a given investigation,
scores each path against the Knowledge Graph and NLI entailment,
and selects the highest-scoring, verified path as the final verdict.

Author: darkphoenix2208
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List


def _msg(role: str, content: str) -> Dict[str, Any]:
    return {"role": role, "content": content, "ts": time.time()}


# ---------------------------------------------------------------------------
# Path generation
# ---------------------------------------------------------------------------

def generate_reasoning_paths(
    scenario: str,
    fiat: Dict[str, Any],
    crypto: Dict[str, Any],
    rag: Dict[str, Any],
    num_paths: int = 3,
) -> List[Dict[str, Any]]:
    """Generate multiple distinct reasoning hypotheses.

    Tries Gemini first; falls back to deterministic rule-based paths.
    """
    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if api_key:
        try:
            return _llm_generate_paths(scenario, fiat, crypto, rag, num_paths)
        except Exception:
            pass
    return _rule_based_paths(scenario, fiat, crypto, rag)


def _llm_generate_paths(scenario, fiat, crypto, rag, n) -> List[Dict[str, Any]]:
    from langchain.chat_models import init_chat_model
    from langchain_core.messages import HumanMessage

    model = init_chat_model("gemini-2.0-flash", model_provider="google_genai")
    prompt = (
        f"You are a Chief Risk Officer AI. Given this scenario and evidence, "
        f"generate exactly {n} DISTINCT fraud investigation hypotheses.\n\n"
        f"Scenario: {scenario}\n"
        f"Fiat Evidence: {json.dumps(fiat, default=str)[:800]}\n"
        f"Crypto Evidence: {json.dumps(crypto, default=str)[:800]}\n"
        f"Threat Intel: {json.dumps(rag, default=str)[:800]}\n\n"
        f"Return a JSON array of {n} objects, each with:\n"
        '  "hypothesis": "description",\n'
        '  "risk_level": "CRITICAL|HIGH|MEDIUM|LOW",\n'
        '  "confidence": 0.0-1.0,\n'
        '  "key_findings": ["f1", "f2"],\n'
        '  "recommended_actions": ["a1", "a2"]\n\n'
        "Return ONLY the JSON array."
    )
    resp = model.invoke([HumanMessage(content=prompt)])
    raw = resp.content.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    return json.loads(raw)


def _rule_based_paths(scenario, fiat, crypto, rag) -> List[Dict[str, Any]]:
    """Deterministic 3-path generation when LLM is unavailable."""
    fiat_findings = fiat.get("findings", [])
    crypto_findings = crypto.get("findings", [])
    matched = rag.get("matched_vectors", [])

    risk_signals = len([f for f in fiat_findings if "FLAG" in f.upper() or "detected" in f.lower()])
    risk_signals += len([f for f in crypto_findings if "anomal" in f.lower()])
    risk_signals += len(matched)

    paths = [
        {
            "hypothesis": f"HIGH-RISK: Multiple correlated signals ({risk_signals}) across fiat and crypto arms indicate coordinated fraud.",
            "risk_level": "CRITICAL" if risk_signals >= 4 else "HIGH",
            "confidence": min(0.95, 0.5 + risk_signals * 0.1),
            "key_findings": (fiat_findings + crypto_findings)[:4],
            "recommended_actions": ["Freeze account immediately", "File SAR", "Escalate to Fraud Ops Lead"],
        },
        {
            "hypothesis": f"MODERATE-RISK: {risk_signals} signal(s) detected but insufficient evidence for definitive conclusion. Potential false positive.",
            "risk_level": "MEDIUM",
            "confidence": 0.55,
            "key_findings": (fiat_findings + crypto_findings)[:2],
            "recommended_actions": ["Enhanced monitoring for 30 days", "Request additional documentation"],
        },
        {
            "hypothesis": "LOW-RISK: Signals are within normal operational variance. Activity consistent with legitimate high-value transactions.",
            "risk_level": "LOW",
            "confidence": max(0.3, 0.7 - risk_signals * 0.1),
            "key_findings": ["No anomalous patterns confirmed"],
            "recommended_actions": ["Continue standard monitoring", "No action required"],
        },
    ]
    return paths


# ---------------------------------------------------------------------------
# Path evaluation (reward function)
# ---------------------------------------------------------------------------

def evaluate_paths(
    paths: List[Dict[str, Any]],
    evidence_text: str,
    scenario: str,
) -> List[Dict[str, Any]]:
    """Score each path on GraphRAG alignment + NLI entailment."""

    for i, path in enumerate(paths):
        graph_score = _score_graph_alignment(path, scenario)
        nli_score = _score_nli_entailment(path, evidence_text)
        combined = (graph_score * 0.4) + (nli_score * 0.6)
        path["_graph_score"] = round(graph_score, 3)
        path["_nli_score"] = round(nli_score, 3)
        path["_combined_score"] = round(combined, 3)
        path["_path_index"] = i

    paths.sort(key=lambda p: p["_combined_score"], reverse=True)
    return paths


def _score_graph_alignment(path: Dict, scenario: str) -> float:
    """Check if the hypothesis mentions entities present in the KG."""
    try:
        from ml.graph_rag import _get_kg
        kg = _get_kg()
        if kg.number_of_nodes() == 0:
            return 0.5  # neutral if KG is empty

        hypothesis = path.get("hypothesis", "").upper()
        findings = " ".join(path.get("key_findings", [])).upper()
        text = hypothesis + " " + findings

        matched = sum(1 for node in kg.nodes if node in text)
        return min(1.0, matched / max(1, kg.number_of_nodes()) * 3)
    except Exception:
        return 0.5


def _score_nli_entailment(path: Dict, evidence_text: str) -> float:
    """Score the hypothesis against evidence using NLI verifier."""
    if not evidence_text.strip():
        return 0.5
    try:
        from ml.nli_verifier import verify_claim
        hypothesis = path.get("hypothesis", "")
        result = verify_claim(hypothesis, evidence_text)
        scores = result.get("scores", {})
        entailment = scores.get("entailment", 0.33)
        contradiction = scores.get("contradiction", 0.33)
        return max(0.0, entailment - contradiction + 0.5)
    except Exception:
        return 0.5


# ---------------------------------------------------------------------------
# Public API — select best path
# ---------------------------------------------------------------------------

def select_best_path(
    scenario: str,
    fiat: Dict[str, Any],
    crypto: Dict[str, Any],
    rag: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate, evaluate, and select the best reasoning path."""
    evidence_parts = []
    for f in fiat.get("findings", []):
        evidence_parts.append(f)
    for f in crypto.get("findings", []):
        evidence_parts.append(f)
    for v in rag.get("matched_vectors", []):
        evidence_parts.append(v.get("description", ""))
    evidence_text = " ".join(evidence_parts)

    paths = generate_reasoning_paths(scenario, fiat, crypto, rag)
    scored = evaluate_paths(paths, evidence_text, scenario)

    best = scored[0]
    return {
        "selected_path": best,
        "all_paths": scored,
        "selection_method": "Tree-of-Thoughts (GraphRAG + NLI scoring)",
    }
