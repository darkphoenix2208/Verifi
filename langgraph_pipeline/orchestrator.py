"""
langgraph_pipeline/orchestrator.py — Hierarchical LangGraph Stateful Orchestrator

Assembles the StateGraph with conditional routing from triage,
parallel fiat/crypto investigation arms, RAG threat intel, a
Tree-of-Thoughts synthesizer, and the Zero-Hallucination Gauntlet
(Devil's Advocate → Blind Extractor → Judge → recursive retry).

Author: darkphoenix2208
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict

from langgraph_pipeline.state import GraphState
from langgraph_pipeline.nodes import (
    triage_node,
    fiat_investigator_node,
    crypto_investigator_node,
    threat_intel_rag_node,
    synthesizer_node,
    nli_verification_node,
    devils_advocate_node,
    blind_extractor_node,
    judge_node,
    formatting_node,
)

# Graceful import
try:
    from langgraph.graph import StateGraph, END

    _HAS_LANGGRAPH = True
except ImportError:
    _HAS_LANGGRAPH = False
    StateGraph = None  # type: ignore[assignment,misc]
    END = "__end__"


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

def _route_after_triage(state: GraphState) -> str:
    route = state.get("route", "fiat")
    if route == "both":
        return "both"
    if route == "crypto":
        return "crypto"
    return "fiat"


def _after_judge(state: GraphState) -> str:
    """Recursive edge: REJECTED → back to synthesizer, APPROVED → formatting."""
    ruling = state.get("judge_ruling", "APPROVED")
    loop = state.get("loop_count", 0)
    if ruling == "REJECTED" and loop < 2:
        return "synthesizer"
    return "formatting"


def build_graph():
    """Construct the StateGraph with the Zero-Hallucination Gauntlet.

    Graph topology:
        START → triage → [fiat/crypto/both] → threat_intel_rag
              → synthesizer → nli_verifier → devils_advocate
              → blind_extractor → judge
                  ├─ APPROVED → formatting → END
                  └─ REJECTED → synthesizer (max 2 loops)
    """
    if not _HAS_LANGGRAPH:
        return None

    graph = StateGraph(GraphState)

    # Add all nodes
    graph.add_node("triage", triage_node)
    graph.add_node("fiat_investigator", fiat_investigator_node)
    graph.add_node("crypto_investigator", crypto_investigator_node)
    graph.add_node("threat_intel_rag", threat_intel_rag_node)
    graph.add_node("synthesizer", synthesizer_node)
    graph.add_node("nli_verifier", nli_verification_node)
    graph.add_node("devils_advocate", devils_advocate_node)
    graph.add_node("blind_extractor", blind_extractor_node)
    graph.add_node("judge", judge_node)
    graph.add_node("formatting", formatting_node)

    # Entry point
    graph.set_entry_point("triage")

    # Conditional routing from triage
    graph.add_conditional_edges(
        "triage",
        _route_after_triage,
        {
            "fiat": "fiat_investigator",
            "crypto": "crypto_investigator",
            "both": "fiat_investigator",
        },
    )

    # Fiat -> crypto (only on "both" route) or -> threat_intel_rag
    def _after_fiat(state: GraphState) -> str:
        if state.get("route") == "both":
            return "crypto_investigator"
        return "threat_intel_rag"

    graph.add_conditional_edges(
        "fiat_investigator",
        _after_fiat,
        {
            "crypto_investigator": "crypto_investigator",
            "threat_intel_rag": "threat_intel_rag",
        },
    )

    graph.add_edge("crypto_investigator", "threat_intel_rag")

    # Investigation → Synthesis → Gauntlet
    graph.add_edge("threat_intel_rag", "synthesizer")
    graph.add_edge("synthesizer", "nli_verifier")
    graph.add_edge("nli_verifier", "devils_advocate")
    graph.add_edge("devils_advocate", "blind_extractor")
    graph.add_edge("blind_extractor", "judge")

    # Judge → recursive or formatting
    graph.add_conditional_edges(
        "judge",
        _after_judge,
        {
            "synthesizer": "synthesizer",
            "formatting": "formatting",
        },
    )

    graph.add_edge("formatting", END)

    # Compile with recursion limit to prevent infinite loops
    try:
        compiled = graph.compile(recursion_limit=25)
    except TypeError:
        compiled = graph.compile()

    return compiled


# ---------------------------------------------------------------------------
# Singleton compiled graph
# ---------------------------------------------------------------------------
_compiled_graph = None


def _get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_graph()
    return _compiled_graph


# ---------------------------------------------------------------------------
# Public API — run a full investigation
# ---------------------------------------------------------------------------

def run_langgraph_investigation(scenario: str, transaction_id: str | None = None) -> Dict[str, Any]:
    """Execute the full hierarchical orchestrator pipeline."""
    started_at = time.time()
    tx_id = transaction_id or f"VERIFI-{uuid.uuid4().hex[:8].upper()}"

    initial_state: GraphState = {
        "transaction_id": tx_id,
        "scenario": scenario,
        "initial_signals": {},
        "route": "fiat",
        "fiat_evidence": {},
        "crypto_evidence": {},
        "rag_threat_intel": {},
        "human_approved": True,
        "final_verdict": {},
        "messages": [{"role": "system", "content": f"Investigation started for: {scenario}", "ts": time.time()}],
        "critique": "",
        "facts_verified": True,
        "judge_ruling": "",
        "loop_count": 0,
    }

    graph = _get_graph()

    if graph is not None:
        try:
            final_state = graph.invoke(initial_state)
            if not isinstance(final_state, dict) or not final_state.get("final_verdict"):
                raise RuntimeError("Graph returned incomplete state")
        except Exception as exc:
            try:
                accumulated = dict(initial_state)
                for event in graph.stream(initial_state):
                    if isinstance(event, dict):
                        for _node_name, update in event.items():
                            if isinstance(update, dict):
                                accumulated.update(update)
                final_state = accumulated
                if not final_state.get("final_verdict"):
                    raise RuntimeError("Stream completed without verdict")
            except Exception:
                final_state = _sequential_fallback(initial_state)
                msgs = list(final_state.get("messages", []))
                msgs.append({"role": "system", "content": f"LangGraph failed ({exc}), used sequential fallback", "ts": time.time()})
                final_state["messages"] = msgs
    else:
        final_state = _sequential_fallback(initial_state)

    elapsed = round((time.time() - started_at) * 1000)

    return {
        "transaction_id": final_state.get("transaction_id", tx_id),
        "scenario": scenario,
        "route": final_state.get("route", "unknown"),
        "fiat_evidence": final_state.get("fiat_evidence", {}),
        "crypto_evidence": final_state.get("crypto_evidence", {}),
        "rag_threat_intel": final_state.get("rag_threat_intel", {}),
        "final_verdict": final_state.get("final_verdict", {}),
        "reasoning_trace": final_state.get("messages", []),
        "total_duration_ms": elapsed,
        "pipeline": "LangGraph Zero-Hallucination Gauntlet" if graph else "Sequential Fallback",
    }


def _sequential_fallback(state: GraphState) -> GraphState:
    """Run all nodes in sequence when LangGraph is unavailable."""
    state = {**state, **triage_node(state)}
    route = state.get("route", "fiat")
    if route in ("fiat", "both"):
        state = {**state, **fiat_investigator_node(state)}
    if route in ("crypto", "both"):
        state = {**state, **crypto_investigator_node(state)}
    state = {**state, **threat_intel_rag_node(state)}

    # Gauntlet loop (max 2 retries)
    for attempt in range(3):
        state = {**state, **synthesizer_node(state)}
        state = {**state, **nli_verification_node(state)}
        state = {**state, **devils_advocate_node(state)}
        state = {**state, **blind_extractor_node(state)}
        state = {**state, **judge_node(state)}
        if state.get("judge_ruling") == "APPROVED":
            break

    state = {**state, **formatting_node(state)}
    return state


# ---------------------------------------------------------------------------
# SSE Streaming — yield events per node transition
# ---------------------------------------------------------------------------

_NODE_ORDER = [
    ("triage", triage_node),
    ("fiat_investigator", fiat_investigator_node),
    ("crypto_investigator", crypto_investigator_node),
    ("threat_intel_rag", threat_intel_rag_node),
    ("synthesizer", synthesizer_node),
    ("nli_verifier", nli_verification_node),
    ("devils_advocate", devils_advocate_node),
    ("blind_extractor", blind_extractor_node),
    ("judge", judge_node),
    ("formatting", formatting_node),
]


def stream_langgraph_investigation(scenario: str, transaction_id: str | None = None):
    """Generator that yields SSE-formatted JSON events per node."""
    import json as _json

    started_at = time.time()
    tx_id = transaction_id or f"VERIFI-{uuid.uuid4().hex[:8].upper()}"

    state: GraphState = {
        "transaction_id": tx_id,
        "scenario": scenario,
        "initial_signals": {},
        "route": "fiat",
        "fiat_evidence": {},
        "crypto_evidence": {},
        "rag_threat_intel": {},
        "human_approved": True,
        "final_verdict": {},
        "messages": [{"role": "system", "content": f"Investigation started for: {scenario}", "ts": time.time()}],
        "critique": "",
        "facts_verified": True,
        "judge_ruling": "",
        "loop_count": 0,
    }

    def _emit(event_type: str, **kwargs):
        payload = {"event": event_type, "ts": time.time(), **kwargs}
        return f"data: {_json.dumps(payload, default=str)}\n\n"

    yield _emit("pipeline_start", transaction_id=tx_id, scenario=scenario)

    graph = _get_graph()

    if graph is not None:
        try:
            for event in graph.stream(state):
                if isinstance(event, dict):
                    for node_name, update in event.items():
                        if isinstance(update, dict):
                            state.update(update)
                        yield _emit("node_update", node=node_name, status="completed")
        except Exception as exc:
            yield _emit("graph_error", error=str(exc), fallback="sequential")
            # Fall through to sequential
            for name, fn in _NODE_ORDER:
                route = state.get("route", "fiat")
                if name == "fiat_investigator" and route not in ("fiat", "both"):
                    continue
                if name == "crypto_investigator" and route not in ("crypto", "both"):
                    continue
                yield _emit("node_update", node=name, status="running")
                state = {**state, **fn(state)}
                yield _emit("node_update", node=name, status="completed")
    else:
        # Sequential fallback with streaming events
        for name, fn in _NODE_ORDER:
            route = state.get("route", "fiat")
            if name == "fiat_investigator" and route not in ("fiat", "both"):
                continue
            if name == "crypto_investigator" and route not in ("crypto", "both"):
                continue
            yield _emit("node_update", node=name, status="running")
            state = {**state, **fn(state)}
            yield _emit("node_update", node=name, status="completed")

    elapsed = round((time.time() - started_at) * 1000)

    result = {
        "transaction_id": state.get("transaction_id", tx_id),
        "scenario": scenario,
        "route": state.get("route", "unknown"),
        "fiat_evidence": state.get("fiat_evidence", {}),
        "crypto_evidence": state.get("crypto_evidence", {}),
        "rag_threat_intel": state.get("rag_threat_intel", {}),
        "final_verdict": state.get("final_verdict", {}),
        "reasoning_trace": state.get("messages", []),
        "total_duration_ms": elapsed,
        "pipeline": "LangGraph Zero-Hallucination Gauntlet (SSE)",
    }

    yield _emit("pipeline_complete", result=result)
