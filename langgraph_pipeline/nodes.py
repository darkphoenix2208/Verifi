"""
langgraph_pipeline/nodes.py — Graph Node Functions

Each function takes the current GraphState, performs work, and returns
a partial state update dict.  All external calls are wrapped in
try/except with graceful fallbacks per CLAUDE.md.

Author: darkphoenix2208
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict

from langgraph_pipeline.state import GraphState


# ── helpers ─────────────────────────────────────────────────────────────
def _msg(role: str, content: str) -> Dict[str, Any]:
    """Construct a timestamped message entry for the reasoning trace."""
    return {"role": role, "content": content, "ts": time.time()}


# ── 1. Triage Node ──────────────────────────────────────────────────────
def triage_node(state: GraphState) -> dict:
    """Analyse initial ML signals and decide which investigation arms to activate.

    Routes to "fiat", "crypto", or "both" based on signal composition.
    """
    signals = state.get("initial_signals", {})
    scenario = state.get("scenario", "").lower()
    msgs = list(state.get("messages", []))

    # Gather upstream ML signals
    tx_risk: float = 0.0
    behavior_anomaly: bool = False
    employee_risk: float = 0.0
    crypto_anomaly: bool = False

    try:
        from investigation_agent import (
            tool_query_transaction_risk,
            tool_query_behavior_anomaly,
            tool_query_employee_risk,
            tool_assess_crypto_threat,
        )
        tx = tool_query_transaction_risk()
        beh = tool_query_behavior_anomaly()
        emp = tool_query_employee_risk()
        cry = tool_assess_crypto_threat()

        tx_risk = float(tx.get("risk_score", 0))
        behavior_anomaly = bool(beh.get("is_anomaly", False))
        employee_risk = float(emp.get("high_risk_count", 0))
        crypto_anomaly = bool(cry.get("is_anomaly", False))

        signals = {
            "transaction": tx,
            "behavior": beh,
            "employee": emp,
            "crypto": cry,
        }
    except Exception as exc:
        msgs.append(_msg("system", f"Triage ML probe failed: {exc}. Using heuristic routing."))

    # Routing logic
    has_fiat = tx_risk > 0.5 or behavior_anomaly or employee_risk > 0
    has_crypto = crypto_anomaly or any(
        kw in scenario for kw in ("eth", "crypto", "defi", "wallet", "blockchain", "token")
    )

    if has_fiat and has_crypto:
        route = "both"
    elif has_crypto:
        route = "crypto"
    else:
        route = "fiat"  # default arm

    msgs.append(_msg("triage", f"Routed to '{route}' — fiat_signals={has_fiat}, crypto_signals={has_crypto}"))

    return {
        "initial_signals": signals,
        "route": route,
        "messages": msgs,
    }


# ── 2. Fiat Investigator Node ───────────────────────────────────────────
def fiat_investigator_node(state: GraphState) -> dict:
    """Gather banking / employee-side evidence using existing ML tools."""
    msgs = list(state.get("messages", []))
    evidence: Dict[str, Any] = {"source": "fiat_investigator", "findings": []}

    try:
        from investigation_agent import tool_query_transaction_risk, tool_query_employee_risk

        tx = tool_query_transaction_risk()
        emp = tool_query_employee_risk()

        evidence["transaction_risk"] = tx
        evidence["employee_risk"] = emp

        if tx.get("decision") == "FLAG":
            evidence["findings"].append("Transaction ensemble FLAGGED — elevated fraud probability")
        if emp.get("high_risk_count", 0) > 0:
            evidence["findings"].append(
                f"{emp['high_risk_count']} insider-threat employee(s) detected"
            )
        if not evidence["findings"]:
            evidence["findings"].append("No significant fiat-side risk signals detected")

    except Exception as exc:
        evidence["error"] = str(exc)
        evidence["findings"].append(f"Fiat investigation tool failure: {exc}")

    msgs.append(_msg("fiat_investigator", f"Collected {len(evidence['findings'])} finding(s)"))
    return {"fiat_evidence": evidence, "messages": msgs}


# ── 3. Crypto Investigator Node ─────────────────────────────────────────
def crypto_investigator_node(state: GraphState) -> dict:
    """Gather DeFi / on-chain evidence using the IsolationForest engine."""
    msgs = list(state.get("messages", []))
    evidence: Dict[str, Any] = {"source": "crypto_investigator", "findings": []}

    try:
        from investigation_agent import tool_assess_crypto_threat

        cry = tool_assess_crypto_threat()
        evidence["crypto_threat"] = cry

        if cry.get("is_anomaly"):
            evidence["findings"].append(
                f"IsolationForest flagged anomalous on-chain pattern (score={cry.get('anomaly_score')})"
            )
        else:
            evidence["findings"].append("On-chain transaction features within normal range")

    except Exception as exc:
        evidence["error"] = str(exc)
        evidence["findings"].append(f"Crypto investigation tool failure: {exc}")

    msgs.append(_msg("crypto_investigator", f"Collected {len(evidence['findings'])} finding(s)"))
    return {"crypto_evidence": evidence, "messages": msgs}

# ── 4. Threat Intelligence RAG Node (Hybrid 2-Stage) ───────────────────

def threat_intel_rag_node(state: GraphState) -> dict:
    """2-Stage Hybrid RAG: BM25 + Dense retrieval -> RRF -> Cross-Encoder reranking."""
    msgs = list(state.get("messages", []))
    scenario = state.get("scenario", "")
    fiat_ev = state.get("fiat_evidence", {})
    crypto_ev = state.get("crypto_evidence", {})

    # Build enriched query from all available context
    query_parts = [scenario]
    for f in fiat_ev.get("findings", []):
        query_parts.append(f)
    for f in crypto_ev.get("findings", []):
        query_parts.append(f)
    query = " ".join(query_parts)

    intel: Dict[str, Any] = {"source": "hybrid_rag_2stage"}

    try:
        from ml.threat_retrieval import hybrid_retrieve
        rag_result = hybrid_retrieve(query, top_k=5)

        matched_vectors = []
        for r in rag_result.get("results", []):
            matched_vectors.append({
                "vector_id": r.get("id", "unknown"),
                "title": r.get("title", ""),
                "match_score": r.get("rerank_score", r.get("rrf_score", 0)),
                "severity": r.get("severity", "MEDIUM"),
                "description": r.get("text", "")[:200],
                "ttps": r.get("ttps", []),
            })

        intel["matched_vectors"] = matched_vectors
        intel["total_searched"] = rag_result.get("total_corpus", 0)
        intel["bm25_hits"] = rag_result.get("bm25_hits", 0)
        intel["dense_hits"] = rag_result.get("dense_hits", 0)
        intel["pipeline"] = rag_result.get("pipeline", "unknown")
        intel["coverage"] = f"{len(matched_vectors)}/{intel['total_searched']} vectors matched"

        msgs.append(_msg("threat_intel", f"Hybrid RAG returned {len(matched_vectors)} result(s) via {intel['pipeline']}"))

    except Exception as exc:
        msgs.append(_msg("system", f"Hybrid RAG failed: {exc}. Using empty results."))
        intel["matched_vectors"] = []
        intel["total_searched"] = 0
        intel["coverage"] = "0/0 — retrieval failed"

    return {"rag_threat_intel": intel, "messages": msgs}


# ── 5. Synthesizer Node (Chief Risk Officer + Tree-of-Thoughts) ─────────
def synthesizer_node(state: GraphState) -> dict:
    """Final synthesis using Tree-of-Thoughts multi-path reasoning.

    1. Build GraphRAG knowledge graph from evidence.
    2. Generate 3 reasoning paths (hypotheses).
    3. Score each path on GraphRAG alignment + NLI entailment.
    4. Select the highest-scoring, verified path as the verdict.
    Falls back to single-shot Gemini or rule-based if ToT fails.
    """
    msgs = list(state.get("messages", []))
    fiat = state.get("fiat_evidence", {})
    crypto = state.get("crypto_evidence", {})
    rag = state.get("rag_threat_intel", {})
    scenario = state.get("scenario", "")
    tx_id = state.get("transaction_id", "N/A")

    verdict: Dict[str, Any] = {}

    # Step 1: Build GraphRAG knowledge graph from evidence
    try:
        from ml.graph_rag import build_knowledge_graph, reset_knowledge_graph
        reset_knowledge_graph()
        evidence_blob = f"{scenario} {json.dumps(fiat, default=str)} {json.dumps(crypto, default=str)}"
        kg_result = build_knowledge_graph(evidence_blob)
        msgs.append(_msg("graphrag", f"KG built: {kg_result['triplets_extracted']} triplets, {kg_result['total_nodes']} nodes"))
    except Exception as exc:
        msgs.append(_msg("system", f"GraphRAG build failed: {exc}"))

    # Step 2: Tree-of-Thoughts multi-path reasoning
    try:
        from langgraph_pipeline.reasoning import select_best_path
        tot_result = select_best_path(scenario, fiat, crypto, rag)
        best = tot_result["selected_path"]

        verdict = {
            "risk_level": best.get("risk_level", "MEDIUM"),
            "confidence": best.get("confidence", 0.5),
            "summary": best.get("hypothesis", ""),
            "key_findings": best.get("key_findings", []),
            "recommended_actions": best.get("recommended_actions", []),
            "matched_ttps": [],
            "reasoning_method": "Tree-of-Thoughts (3 paths evaluated)",
            "path_scores": {
                "graph_alignment": best.get("_graph_score", 0),
                "nli_entailment": best.get("_nli_score", 0),
                "combined": best.get("_combined_score", 0),
            },
        }

        # Merge TTPs from RAG
        for vec in rag.get("matched_vectors", []):
            verdict["matched_ttps"].extend(vec.get("ttps", []))
        verdict["matched_ttps"] = list(dict.fromkeys(verdict["matched_ttps"]))[:5]

        msgs.append(_msg("synthesizer", f"ToT selected path {best.get('_path_index', 0)} (score={best.get('_combined_score', 0)})"))
    except Exception as exc:
        msgs.append(_msg("system", f"Tree-of-Thoughts failed: {exc}. Falling back."))

    # Fallback: single-shot Gemini or rule-based
    if not verdict:
        api_key = os.environ.get("GOOGLE_API_KEY", "")
        if api_key:
            try:
                from langchain.chat_models import init_chat_model
                from langchain_core.messages import HumanMessage

                model = init_chat_model("gemini-2.0-flash", model_provider="google_genai")
                prompt = (
                    "You are the Chief Risk Officer AI for the Verifi Security Platform.\n"
                    f"## Scenario\n{scenario}\n\n"
                    f"## Evidence\n{json.dumps(fiat, default=str)[:500]}\n{json.dumps(crypto, default=str)[:500]}\n\n"
                    "Return a JSON with: risk_level, confidence, summary, key_findings, recommended_actions, matched_ttps."
                )
                response = model.invoke([HumanMessage(content=prompt)])
                raw = response.content.strip()
                if raw.startswith("```"):
                    raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
                verdict = json.loads(raw)
                msgs.append(_msg("synthesizer", "CRO verdict via Gemini 2.0 Flash (single-shot fallback)"))
            except Exception as exc:
                msgs.append(_msg("system", f"Gemini fallback failed: {exc}"))

    if not verdict:
        verdict = _rule_based_verdict(scenario, fiat, crypto, rag)
        msgs.append(_msg("synthesizer", "CRO verdict via rule-based fallback"))

    verdict["transaction_id"] = tx_id
    verdict["investigation_pipeline"] = "LangGraph Hierarchical Orchestrator"

    return {"final_verdict": verdict, "messages": msgs}



def _rule_based_verdict(
    scenario: str,
    fiat: Dict[str, Any],
    crypto: Dict[str, Any],
    rag: Dict[str, Any],
) -> Dict[str, Any]:
    """Deterministic fallback when Gemini is unavailable."""
    risk_signals = 0
    findings = []
    ttps = []

    # Fiat signals
    fiat_findings = fiat.get("findings", [])
    for f in fiat_findings:
        if "FLAGGED" in f.upper() or "detected" in f.lower():
            risk_signals += 2
            findings.append(f)

    # Crypto signals
    crypto_findings = crypto.get("findings", [])
    for f in crypto_findings:
        if "anomal" in f.lower() or "flagged" in f.lower():
            risk_signals += 2
            findings.append(f)

    # RAG intel
    for vec in rag.get("matched_vectors", []):
        risk_signals += 1
        findings.append(f"Matched historical vector: {vec['description']}")
        ttps.extend(vec.get("ttps", []))

    if risk_signals >= 5:
        risk_level = "CRITICAL"
        confidence = 0.92
    elif risk_signals >= 3:
        risk_level = "HIGH"
        confidence = 0.78
    elif risk_signals >= 1:
        risk_level = "MEDIUM"
        confidence = 0.60
    else:
        risk_level = "LOW"
        confidence = 0.45
        findings = findings or ["No significant risk indicators across all investigation arms."]

    actions = []
    if risk_level in ("CRITICAL", "HIGH"):
        actions.extend(["Freeze account immediately", "Escalate to Fraud Operations Lead"])
    actions.append("File SAR if risk is HIGH or CRITICAL")
    actions.append("Continue enhanced monitoring for 30 days")

    return {
        "risk_level": risk_level,
        "confidence": confidence,
        "summary": f"Investigation of scenario '{scenario[:80]}...' yielded {risk_signals} risk signal(s). "
                   f"Assessment: {risk_level}.",
        "key_findings": findings[:5],
        "recommended_actions": actions,
        "matched_ttps": list(dict.fromkeys(ttps))[:5],
    }


# ── 6. NLI Verification Node (Anti-Hallucination) ─────────────────────
def nli_verification_node(state: GraphState) -> dict:
    """Verify the synthesizer's verdict against raw evidence using NLI.

    If contradiction > 0.5 for any claim, flag the verdict.
    """
    msgs = list(state.get("messages", []))
    verdict = dict(state.get("final_verdict", {}))

    # Build the evidence text from all upstream data
    evidence_parts = []
    for f in state.get("fiat_evidence", {}).get("findings", []):
        evidence_parts.append(f)
    for f in state.get("crypto_evidence", {}).get("findings", []):
        evidence_parts.append(f)
    for v in state.get("rag_threat_intel", {}).get("matched_vectors", []):
        evidence_parts.append(v.get("description", ""))
    evidence_text = " ".join(evidence_parts)

    # The report text to verify
    report_text = verdict.get("summary", "")
    for f in verdict.get("key_findings", []):
        report_text += f" {f}"

    if not report_text.strip() or not evidence_text.strip():
        msgs.append(_msg("nli_verifier", "Skipped — no report or evidence to verify"))
        verdict["nli_verification"] = {"verified": True, "skipped": True}
        return {"final_verdict": verdict, "messages": msgs}

    try:
        from ml.nli_verifier import verify_report
        nli_result = verify_report(report_text, evidence_text)

        verdict["nli_verification"] = {
            "verified": nli_result["verified"],
            "hallucination_count": nli_result.get("hallucination_count", 0),
            "total_checked": nli_result.get("total_checked", 0),
            "flags": nli_result.get("hallucination_flags", []),
            "model": nli_result.get("model", "unknown"),
        }

        if not nli_result["verified"]:
            verdict["nli_warning"] = "HALLUCINATION DETECTED — claims contradict evidence"
            msgs.append(_msg("nli_verifier", f"WARNING: {nli_result['hallucination_count']} hallucination(s) detected"))
        else:
            msgs.append(_msg("nli_verifier", f"Verified {nli_result['total_checked']} claim(s) — no hallucinations"))

    except Exception as exc:
        msgs.append(_msg("system", f"NLI verification failed: {exc}"))
        verdict["nli_verification"] = {"verified": True, "error": str(exc)}

    return {"final_verdict": verdict, "messages": msgs}


# ── 7. Devil's Advocate Node ──────────────────────────────────────────
def devils_advocate_node(state: GraphState) -> dict:
    """Ruthless cross-examination of the synthesizer's verdict."""
    msgs = list(state.get("messages", []))
    verdict = state.get("final_verdict", {})
    fiat = state.get("fiat_evidence", {})
    crypto = state.get("crypto_evidence", {})
    scenario = state.get("scenario", "")

    critique = ""
    logic_holds = True

    api_key = os.environ.get("GOOGLE_API_KEY", "")
    if api_key:
        try:
            from langchain.chat_models import init_chat_model
            from langchain_core.messages import HumanMessage

            model = init_chat_model("gemini-2.0-flash", model_provider="google_genai")
            prompt = (
                "You are a ruthless defense attorney. Cross-examine this fraud report.\n"
                "Find logic gaps, ignored safe signals, or overreactions.\n\n"
                f"Verdict: {json.dumps(verdict, default=str)[:1000]}\n"
                f"Fiat Evidence: {json.dumps(fiat, default=str)[:500]}\n"
                f"Crypto Evidence: {json.dumps(crypto, default=str)[:500]}\n\n"
                "Respond with a JSON: {\"critique\": \"...\", \"logic_holds\": true/false}"
            )
            resp = model.invoke([HumanMessage(content=prompt)])
            raw = resp.content.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
            parsed = json.loads(raw)
            critique = parsed.get("critique", "")
            logic_holds = parsed.get("logic_holds", True)
        except Exception as exc:
            msgs.append(_msg("system", f"Devil's Advocate LLM failed: {exc}"))

    # Deterministic fallback
    if not critique:
        findings = verdict.get("key_findings", [])
        risk = verdict.get("risk_level", "MEDIUM")
        fiat_f = fiat.get("findings", [])
        safe_signals = [f for f in fiat_f if "no significant" in f.lower() or "normal" in f.lower()]

        if risk in ("CRITICAL", "HIGH") and safe_signals:
            critique = f"Overreaction risk: {len(safe_signals)} safe signal(s) ignored. Findings may overweight flagged signals."
            logic_holds = False
        elif risk == "LOW" and len(findings) > 2:
            critique = f"Under-reaction risk: {len(findings)} findings present but risk rated LOW."
            logic_holds = False
        else:
            critique = "Verdict logic is consistent with the evidence presented."
            logic_holds = True

    msgs.append(_msg("devils_advocate", f"Logic holds: {logic_holds}. {critique[:100]}"))
    return {"critique": critique, "messages": msgs}


# ── 8. Blind Claim Extractor Node ─────────────────────────────────────
def blind_extractor_node(state: GraphState) -> dict:
    """Extract atomic claims from the verdict (blind to evidence), then verify."""
    msgs = list(state.get("messages", []))
    verdict = state.get("final_verdict", {})
    fiat = state.get("fiat_evidence", {})
    crypto = state.get("crypto_evidence", {})

    # Extract claims from verdict text
    claims = _extract_claims(verdict)

    # Build evidence corpus for verification
    evidence_corpus = json.dumps(fiat, default=str).lower() + " " + json.dumps(crypto, default=str).lower()

    # Verify each claim
    verified_count = 0
    failed_claims = []
    for claim in claims:
        if _claim_in_evidence(claim, evidence_corpus):
            verified_count += 1
        else:
            failed_claims.append(claim)

    facts_verified = len(failed_claims) == 0

    msgs.append(_msg("blind_extractor", f"Verified {verified_count}/{len(claims)} claims. Failed: {len(failed_claims)}"))

    # Attach verification details to verdict
    v = dict(verdict)
    v["claim_verification"] = {
        "total_claims": len(claims),
        "verified": verified_count,
        "failed": failed_claims[:3],
        "all_verified": facts_verified,
    }

    return {"facts_verified": facts_verified, "final_verdict": v, "messages": msgs}


def _extract_claims(verdict: dict) -> list:
    """Extract atomic factual claims from a verdict dict."""
    claims = []
    summary = verdict.get("summary", "")
    # Split on sentence boundaries
    import re
    for sentence in re.split(r'[.!?]\s+', summary):
        s = sentence.strip()
        if len(s) > 15:
            claims.append(s)
    for finding in verdict.get("key_findings", []):
        if len(finding) > 10:
            claims.append(finding)
    return claims[:8]


def _claim_in_evidence(claim: str, evidence_corpus: str) -> bool:
    """Check if key tokens from a claim appear in the evidence."""
    import re
    tokens = set(re.findall(r'\b\w{4,}\b', claim.lower()))
    tokens -= {"with", "from", "that", "this", "have", "been", "were", "will", "into"}
    if not tokens:
        return True
    matched = sum(1 for t in tokens if t in evidence_corpus)
    return matched / len(tokens) > 0.3


# ── 9. Supreme Court Judge Node ───────────────────────────────────────
def judge_node(state: GraphState) -> dict:
    """Final ruling: APPROVED or REJECTED based on all gauntlet evidence."""
    msgs = list(state.get("messages", []))
    verdict = state.get("final_verdict", {})
    critique = state.get("critique", "")
    facts_verified = state.get("facts_verified", True)
    loop_count = state.get("loop_count", 0)

    ruling = "APPROVED"

    # Auto-approve after max retries
    if loop_count >= 2:
        msgs.append(_msg("judge", "Max retries reached. Issuing APPROVED with caveats."))
        verdict = dict(verdict)
        verdict["judge_note"] = "Approved after maximum review cycles."
        return {"judge_ruling": "APPROVED", "final_verdict": verdict, "messages": msgs}

    # Check gauntlet signals
    if not facts_verified:
        ruling = "REJECTED"
        msgs.append(_msg("judge", "REJECTED: Blind extractor found unverified claims."))
    elif "overreaction" in critique.lower() or "under-reaction" in critique.lower():
        ruling = "REJECTED"
        msgs.append(_msg("judge", f"REJECTED: Devil's Advocate flagged logic issue."))
    else:
        msgs.append(_msg("judge", "APPROVED: All gauntlet checks passed."))

    if ruling == "REJECTED":
        # Increment loop counter and inject feedback for the synthesizer
        verdict = dict(verdict)
        verdict["judge_feedback"] = critique
        return {
            "judge_ruling": ruling,
            "loop_count": loop_count + 1,
            "final_verdict": verdict,
            "messages": msgs,
        }

    return {"judge_ruling": ruling, "final_verdict": verdict, "messages": msgs}


# ── 10. Formatting Node ───────────────────────────────────────────────
def formatting_node(state: GraphState) -> dict:
    """Ensure the final output matches the expected JSON schema for the UI."""
    verdict = dict(state.get("final_verdict", {}))
    tx_id = state.get("transaction_id", "N/A")

    # Enforce required fields with defaults
    verdict.setdefault("risk_level", "MEDIUM")
    verdict.setdefault("confidence", 0.5)
    verdict.setdefault("summary", "Investigation completed.")
    verdict.setdefault("key_findings", [])
    verdict.setdefault("recommended_actions", [])
    verdict.setdefault("matched_ttps", [])
    verdict["transaction_id"] = tx_id
    verdict["investigation_pipeline"] = "LangGraph Zero-Hallucination Gauntlet"

    return {"final_verdict": verdict}
