"""
ml/temporal_graph.py — Temporal Graph Analytics

Extends the static PageRank graph with time-aware transaction analysis.
Detects sudden spikes in transaction velocity over sliding time windows,
producing real-time temporal anomaly scores per node.

Author: darkphoenix2208
"""

from __future__ import annotations

import random
import time
from collections import defaultdict
from typing import Any, Dict, List

try:
    import networkx as nx
    _HAS_NX = True
except ImportError:
    _HAS_NX = False


# ---------------------------------------------------------------------------
# Temporal transaction graph
# ---------------------------------------------------------------------------

_temporal_graph: "nx.DiGraph | None" = None


def _build_temporal_graph() -> "nx.DiGraph":
    """Build a synthetic temporal transaction graph with timestamps."""
    G = nx.DiGraph()
    rng = random.Random(42)
    base_time = time.time() - 86400 * 7  # 7 days ago

    users = [f"USER_{i:04d}" for i in range(1, 41)]
    wallets = [f"WALLET_{i:03d}" for i in range(1, 21)]
    hubs = ["MIXER_001", "SHELL_CORP_A", "DARKNET_RECV"]

    all_nodes = users + wallets + hubs
    for node in all_nodes:
        G.add_node(node, type="hub" if node in hubs else "normal")

    # Normal steady transactions over 7 days
    for _ in range(150):
        src = rng.choice(users)
        dst = rng.choice(wallets)
        ts = base_time + rng.uniform(0, 86400 * 7)
        G.add_edge(src, dst, value=round(rng.uniform(50, 3000), 2),
                   timestamp=ts, tx_id=f"TX-{rng.randint(10000, 99999)}")

    # Suspicious burst: hubs receive many transactions in the last 2 hours
    burst_start = time.time() - 7200
    for hub in hubs:
        for _ in range(30):
            src = rng.choice(users)
            ts = burst_start + rng.uniform(0, 7200)
            G.add_edge(src, hub, value=round(rng.uniform(5000, 50000), 2),
                       timestamp=ts, tx_id=f"TX-{rng.randint(10000, 99999)}")
        for _ in range(20):
            dst = rng.choice(wallets)
            ts = burst_start + rng.uniform(0, 7200)
            G.add_edge(hub, dst, value=round(rng.uniform(2000, 30000), 2),
                       timestamp=ts, tx_id=f"TX-{rng.randint(10000, 99999)}")

    return G


def _get_temporal_graph() -> "nx.DiGraph":
    global _temporal_graph
    if _temporal_graph is None:
        if not _HAS_NX:
            raise RuntimeError("networkx not installed")
        _temporal_graph = _build_temporal_graph()
    return _temporal_graph


# ---------------------------------------------------------------------------
# Temporal velocity analysis
# ---------------------------------------------------------------------------

def compute_temporal_anomalies(
    window_seconds: int = 3600,
    top_k: int = 10,
) -> Dict[str, Any]:
    """Detect nodes with sudden transaction velocity spikes.

    Compares recent-window activity against the 7-day baseline average.
    Nodes with velocity > 3x the baseline are flagged as temporal anomalies.
    """
    if not _HAS_NX:
        return _fallback_result()

    try:
        G = _get_temporal_graph()
        now = time.time()
        window_start = now - window_seconds
        baseline_start = now - 86400 * 7

        # Per-node: count transactions in recent window vs baseline
        recent_counts: Dict[str, int] = defaultdict(int)
        recent_values: Dict[str, float] = defaultdict(float)
        baseline_counts: Dict[str, int] = defaultdict(int)

        for u, v, data in G.edges(data=True):
            ts = data.get("timestamp", 0)
            val = data.get("value", 0)
            for node in (u, v):
                if ts >= window_start:
                    recent_counts[node] += 1
                    recent_values[node] += val
                if ts >= baseline_start:
                    baseline_counts[node] += 1

        # Baseline daily average
        baseline_days = 7
        nodes_scored = []

        for node in G.nodes:
            recent = recent_counts.get(node, 0)
            baseline_total = baseline_counts.get(node, 0)
            baseline_hourly = baseline_total / (baseline_days * 24) if baseline_total > 0 else 0.01
            window_hours = window_seconds / 3600
            recent_hourly = recent / window_hours if window_hours > 0 else 0

            velocity_ratio = recent_hourly / max(baseline_hourly, 0.01)
            is_spike = velocity_ratio > 3.0

            nodes_scored.append({
                "node_id": node,
                "recent_tx_count": recent,
                "recent_total_value": round(recent_values.get(node, 0), 2),
                "baseline_hourly_avg": round(baseline_hourly, 3),
                "recent_hourly_rate": round(recent_hourly, 3),
                "velocity_ratio": round(velocity_ratio, 2),
                "is_temporal_anomaly": is_spike,
                "node_type": G.nodes[node].get("type", "unknown"),
            })

        nodes_scored.sort(key=lambda n: n["velocity_ratio"], reverse=True)
        anomalies = [n for n in nodes_scored if n["is_temporal_anomaly"]]

        return {
            "nodes": nodes_scored[:top_k],
            "total_anomalies": len(anomalies),
            "total_nodes": G.number_of_nodes(),
            "total_edges": G.number_of_edges(),
            "window_seconds": window_seconds,
            "spike_threshold": "3x baseline hourly average",
            "algorithm": "Temporal Velocity Spike Detection",
        }

    except Exception as exc:
        return {**_fallback_result(), "error": str(exc)}


def _fallback_result() -> Dict[str, Any]:
    return {
        "nodes": [
            {"node_id": "MIXER_001", "velocity_ratio": 12.5, "is_temporal_anomaly": True, "node_type": "hub"},
            {"node_id": "SHELL_CORP_A", "velocity_ratio": 9.8, "is_temporal_anomaly": True, "node_type": "hub"},
        ],
        "total_anomalies": 2, "total_nodes": 64, "total_edges": 240,
        "algorithm": "fallback_synthetic",
    }
