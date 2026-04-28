"""
DLR (Delivery Receipt) Manager
Implements strict 120s/4s query loop with retry awareness.

Timeline:
  T+0s   → Call initiated
  T+10s  → First status poll
  T+14s  → Second poll (if no final state)
  T+18s  → Third poll...  (every 4 seconds)
  T+120s → Timeout, push FAILED DLR
"""
import asyncio
import logging
import httpx
from datetime import datetime, timedelta
from typing import Optional

log = logging.getLogger("dlr_manager")

# Timing constants (match spec exactly)
DLR_INITIAL_DELAY_S = 10    # Wait before first check
DLR_POLL_INTERVAL_S = 4     # Poll every 4 seconds
DLR_MAX_DURATION_S  = 120   # Total window before timeout

# States that mean the call has finished
FINAL_STATES = {
    "ANSWERED", "CONNECTED",
    "BUSY", "NO_ANSWER", "NOANSWER",
    "FAILED", "CONGESTION", "CANCEL", "CANCELLED",
}

# States that count as a successful DLR
SUCCESS_STATES = {"ANSWERED", "CONNECTED"}


async def dlr_scheduler(call_uuid: str, dlr_endpoint: str) -> None:
    """
    Main DLR loop. Called as an asyncio background task after call origination.

    - Waits DLR_INITIAL_DELAY_S seconds before first poll
    - Polls every DLR_POLL_INTERVAL_S seconds
    - Stops at DLR_MAX_DURATION_S seconds (timeout → FAILED DLR)
    - Pushes result to dlr_endpoint via HTTP POST
    """
    deadline = datetime.utcnow() + timedelta(seconds=DLR_MAX_DURATION_S)
    log.info(f"DLR loop started | uuid={call_uuid} | endpoint={dlr_endpoint}")

    # Initial wait before first check
    await asyncio.sleep(DLR_INITIAL_DELAY_S)

    poll_count = 0
    while datetime.utcnow() < deadline:
        poll_count += 1
        remaining = (deadline - datetime.utcnow()).seconds
        log.debug(f"DLR poll #{poll_count} | uuid={call_uuid} | {remaining}s remaining")

        dial_status = await _query_call_status(call_uuid)

        if dial_status and dial_status.upper() in FINAL_STATES:
            dlr_result = "SUCCESS" if dial_status.upper() in SUCCESS_STATES else "FAILED"
            log.info(f"DLR final state reached | uuid={call_uuid} | dial={dial_status} | dlr={dlr_result}")
            await _push_dlr(call_uuid, dlr_result, dial_status, dlr_endpoint)
            await _update_db_dlr_status(call_uuid, dlr_result)
            return

        await asyncio.sleep(DLR_POLL_INTERVAL_S)

    # Deadline exceeded
    log.warning(f"DLR timeout after {DLR_MAX_DURATION_S}s | uuid={call_uuid}")
    await _push_dlr(call_uuid, "TIMEOUT", "NO_ANSWER", dlr_endpoint)
    await _update_db_dlr_status(call_uuid, "TIMEOUT")


async def _query_call_status(call_uuid: str) -> Optional[str]:
    """
    Query the database for the current dial_status of a call.
    Returns None if not found yet.
    """
    try:
        # Lazy import to avoid circular dep
        from database import get_db_connection
        async with get_db_connection() as conn:
            row = await conn.fetchrow(
                """
                SELECT dial_status
                FROM call_logs
                WHERE call_uuid = $1
                ORDER BY attempt_number DESC
                LIMIT 1
                """,
                call_uuid,
            )
            if row:
                return row["dial_status"]
    except Exception as e:
        log.error(f"DB query error for uuid={call_uuid}: {e}")
    return None


async def _push_dlr(
    call_uuid: str,
    dlr_status: str,
    dial_status: str,
    endpoint: str,
) -> None:
    """
    HTTP POST the DLR result to the external client callback endpoint.
    """
    payload = {
        "call_uuid":   call_uuid,
        "dlr_status":  dlr_status,   # SUCCESS | FAILED | TIMEOUT
        "dial_status": dial_status,   # ANSWERED | BUSY | NO_ANSWER | ...
        "timestamp":   datetime.utcnow().isoformat() + "Z",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(endpoint, json=payload)
            resp.raise_for_status()
            log.info(f"DLR pushed | uuid={call_uuid} | status={dlr_status} | http={resp.status_code}")
    except httpx.HTTPStatusError as e:
        log.error(f"DLR push HTTP error | uuid={call_uuid} | {e.response.status_code}: {e.response.text}")
    except Exception as e:
        log.error(f"DLR push failed | uuid={call_uuid} | {type(e).__name__}: {e}")


async def _update_db_dlr_status(call_uuid: str, dlr_status: str) -> None:
    """Update call_logs.dlr_status and dlr_sent_at in the database."""
    try:
        from database import get_db_connection
        async with get_db_connection() as conn:
            await conn.execute(
                """
                UPDATE call_logs
                SET dlr_status = $1, dlr_sent_at = NOW()
                WHERE call_uuid = $2
                """,
                dlr_status,
                call_uuid,
            )
    except Exception as e:
        log.error(f"Failed to update DLR status in DB | uuid={call_uuid}: {e}")
