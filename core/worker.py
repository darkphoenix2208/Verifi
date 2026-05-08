"""
core/worker.py — Asynchronous Message Queue

Non-blocking background worker system to execute heavy LangGraph
gauntlet runs asynchronously. Defaults to Redis PubSub if available,
with a graceful fallback to asyncio Queues.

Author: darkphoenix2208
"""

import asyncio
import json
import logging
import os
import uuid
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("VerifiWorker")
logger.setLevel(logging.INFO)
ch = logging.StreamHandler()
ch.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
logger.addHandler(ch)

# Optional Redis support
try:
    import redis.asyncio as aioredis
    _HAS_REDIS = True
except ImportError:
    _HAS_REDIS = False

# ---------------------------------------------------------------------------
# Worker State
# ---------------------------------------------------------------------------
_redis_pool: Optional[aioredis.Redis] = None
_async_queue: Optional[asyncio.Queue] = None
_worker_task: Optional[asyncio.Task] = None


async def _get_redis() -> Optional[aioredis.Redis]:
    """Get the Redis client, or None if unavailable."""
    global _redis_pool
    if _redis_pool is not None:
        return _redis_pool
    if _HAS_REDIS:
        try:
            pool = await aioredis.from_url("redis://localhost:6379", decode_responses=True)
            await pool.ping()
            _redis_pool = pool
            return _redis_pool
        except Exception:
            logger.warning("Redis unavailable. Using in-memory asyncio Queue fallback.")
            return None
    return None


async def start_worker():
    """Start the background worker to consume investigation jobs."""
    global _worker_task, _async_queue
    if _worker_task is not None:
        return

    _async_queue = asyncio.Queue()
    r = await _get_redis()
    
    if r:
        logger.info("Starting Redis queue worker...")
        _worker_task = asyncio.create_task(_redis_worker_loop(r))
    else:
        logger.info("Starting asyncio in-memory queue worker...")
        _worker_task = asyncio.create_task(_async_queue_worker_loop())


async def stop_worker():
    """Stop the background worker."""
    global _worker_task, _redis_pool
    if _worker_task:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
    if _redis_pool:
        await _redis_pool.close()
        _redis_pool = None


async def enqueue_investigation(scenario: str, tx_id: Optional[str] = None) -> str:
    """Push a new investigation job to the queue."""
    tx_id = tx_id or f"VERIFI-JOB-{uuid.uuid4().hex[:8].upper()}"
    job_data = {"scenario": scenario, "transaction_id": tx_id}
    
    r = await _get_redis()
    if r:
        await r.lpush("verifi_investigation_queue", json.dumps(job_data))
    else:
        if _async_queue is None:
            await start_worker()
        await _async_queue.put(job_data) # type: ignore
        
    logger.info(f"Queued investigation job: {tx_id}")
    return tx_id


# ---------------------------------------------------------------------------
# Worker Loops
# ---------------------------------------------------------------------------

async def _process_job(job_data: Dict[str, Any]):
    """Execute the heavy LangGraph investigation off the main thread."""
    scenario = job_data.get("scenario", "Unknown threat")
    tx_id = job_data.get("transaction_id", "UNKNOWN")
    
    logger.info(f"Processing job {tx_id}: {scenario}")
    try:
        # Run synchronous orchestrator in executor to avoid blocking event loop
        from langgraph_pipeline.orchestrator import run_langgraph_investigation
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None, run_langgraph_investigation, scenario, tx_id
        )
        verdict = result.get("final_verdict", {})
        risk = verdict.get("risk_level", "UNKNOWN")
        logger.info(f"Job {tx_id} completed. Risk Level: {risk}")
        
        # Here we could persist the result to the DB/Redis for the UI to poll
    except Exception as exc:
        logger.error(f"Job {tx_id} failed: {exc}")


async def _async_queue_worker_loop():
    """Consume jobs from the local asyncio Queue."""
    while True:
        try:
            if _async_queue is None:
                await asyncio.sleep(1)
                continue
            job_data = await _async_queue.get()
            # Process one job at a time per worker instance
            await _process_job(job_data)
            _async_queue.task_done()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error(f"Async worker loop error: {exc}")
            await asyncio.sleep(1)


async def _redis_worker_loop(r: aioredis.Redis):
    """Consume jobs from the Redis list (brpop)."""
    while True:
        try:
            # Block for up to 5 seconds waiting for a job
            result = await r.brpop("verifi_investigation_queue", timeout=5)
            if result:
                _, payload = result
                job_data = json.loads(payload)
                await _process_job(job_data)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error(f"Redis worker loop error: {exc}")
            await asyncio.sleep(1)
