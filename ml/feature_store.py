"""
ml/feature_store.py — Real-Time Feature Store Cache

Provides <50ms latency for ML features by pre-computing and caching
risk scores, graph centrality, and anomaly signals in Redis (or an
in-memory dict fallback when Redis is unavailable).

Author: darkphoenix2208
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Optional

# ---------------------------------------------------------------------------
# Redis connection (graceful fallback to in-memory dict)
# ---------------------------------------------------------------------------
_redis_client = None
_HAS_REDIS = False
_inmemory_cache: Dict[str, str] = {}
_cache_ttls: Dict[str, float] = {}

DEFAULT_TTL = 300  # 5 minutes


def _get_redis():
    global _redis_client, _HAS_REDIS
    if _redis_client is not None:
        return _redis_client
    try:
        import redis
        _redis_client = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True, socket_timeout=1)
        _redis_client.ping()
        _HAS_REDIS = True
        print("[FeatureStore] Connected to Redis.")
    except Exception:
        _HAS_REDIS = False
        _redis_client = None
        print("[FeatureStore] Redis unavailable. Using in-memory cache.")
    return _redis_client


# ---------------------------------------------------------------------------
# Core cache operations
# ---------------------------------------------------------------------------

def cache_set(key: str, value: Any, ttl: int = DEFAULT_TTL) -> None:
    """Store a value in the feature cache."""
    serialized = json.dumps(value, default=str)
    r = _get_redis()
    if r and _HAS_REDIS:
        try:
            r.setex(key, ttl, serialized)
            return
        except Exception:
            pass
    _inmemory_cache[key] = serialized
    _cache_ttls[key] = time.time() + ttl


def cache_get(key: str) -> Optional[Any]:
    """Retrieve a value from the feature cache."""
    r = _get_redis()
    if r and _HAS_REDIS:
        try:
            val = r.get(key)
            if val:
                return json.loads(val)
            return None
        except Exception:
            pass
    # In-memory fallback
    if key in _inmemory_cache:
        if time.time() > _cache_ttls.get(key, 0):
            del _inmemory_cache[key]
            _cache_ttls.pop(key, None)
            return None
        return json.loads(_inmemory_cache[key])
    return None


def cache_delete(key: str) -> None:
    """Remove a key from cache."""
    r = _get_redis()
    if r and _HAS_REDIS:
        try:
            r.delete(key)
        except Exception:
            pass
    _inmemory_cache.pop(key, None)
    _cache_ttls.pop(key, None)


# ---------------------------------------------------------------------------
# Pre-computed feature helpers
# ---------------------------------------------------------------------------

def precompute_user_features(user_id: str) -> Dict[str, Any]:
    """Pre-compute and cache all ML features for a user."""
    cache_key = f"features:{user_id}"
    cached = cache_get(cache_key)
    if cached:
        return cached

    features: Dict[str, Any] = {"user_id": user_id, "computed_at": time.time()}

    # Transaction risk
    try:
        from investigation_agent import tool_query_transaction_risk
        features["transaction_risk"] = tool_query_transaction_risk()
    except Exception:
        features["transaction_risk"] = {"risk_score": 50, "decision": "REVIEW"}

    # Behavior anomaly
    try:
        from investigation_agent import tool_query_behavior_anomaly
        features["behavior_anomaly"] = tool_query_behavior_anomaly()
    except Exception:
        features["behavior_anomaly"] = {"is_anomaly": False}

    # Employee risk
    try:
        from investigation_agent import tool_query_employee_risk
        features["employee_risk"] = tool_query_employee_risk()
    except Exception:
        features["employee_risk"] = {"high_risk_count": 0}

    cache_set(cache_key, features)
    return features


def get_cached_feature(user_id: str, feature_name: str) -> Optional[Any]:
    """Retrieve a single cached feature for a user."""
    features = cache_get(f"features:{user_id}")
    if features:
        return features.get(feature_name)
    return None


def get_cache_stats() -> Dict[str, Any]:
    """Return cache health/stats."""
    r = _get_redis()
    if r and _HAS_REDIS:
        try:
            info = r.info("memory")
            return {
                "backend": "redis",
                "used_memory": info.get("used_memory_human", "unknown"),
                "keys": r.dbsize(),
            }
        except Exception:
            pass
    active = sum(1 for k, t in _cache_ttls.items() if time.time() < t)
    return {
        "backend": "in_memory",
        "total_keys": len(_inmemory_cache),
        "active_keys": active,
        "expired_keys": len(_inmemory_cache) - active,
    }
