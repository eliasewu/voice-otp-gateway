"""System Metrics Router — dashboard data"""
import os
import psutil
from fastapi import APIRouter, Depends
from routers.auth import require_auth

router = APIRouter()


@router.get("/system")
async def system_metrics(current_user: str = Depends(require_auth)):
    """Return live system metrics for the admin dashboard."""
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    cpu = psutil.cpu_percent(interval=0.5)

    from database import get_db_connection
    async with get_db_connection() as conn:
        pending_dlr = await conn.fetchval(
            "SELECT COUNT(*) FROM call_logs WHERE dlr_status='PENDING'"
        )
        calls_last_hour = await conn.fetchval(
            "SELECT COUNT(*) FROM call_logs WHERE initiated_at >= NOW() - INTERVAL '1 hour'"
        )
        active_calls = await conn.fetchval(
            "SELECT COUNT(*) FROM call_logs WHERE dial_status='RINGING'"
        )

    return {
        "cpu_percent":     cpu,
        "ram_total_mb":    mem.total // (1024 * 1024),
        "ram_used_mb":     mem.used  // (1024 * 1024),
        "ram_percent":     mem.percent,
        "disk_total_gb":   round(disk.total / (1024**3), 2),
        "disk_used_gb":    round(disk.used  / (1024**3), 2),
        "disk_percent":    disk.percent,
        "dlr_pending":     pending_dlr,
        "calls_last_hour": calls_last_hour,
        "active_calls":    active_calls,
    }


@router.get("/call-logs")
async def call_logs(
    limit: int = 50,
    offset: int = 0,
    current_user: str = Depends(require_auth),
):
    """Paginated call log retrieval."""
    from database import get_db_connection
    async with get_db_connection() as conn:
        rows = await conn.fetch(
            """SELECT call_uuid, msisdn, language_code, attempt_number,
                      dial_status, dlr_status, initiated_at, completed_at, duration_secs
               FROM call_logs
               ORDER BY initiated_at DESC
               LIMIT $1 OFFSET $2""",
            limit, offset,
        )
        total = await conn.fetchval("SELECT COUNT(*) FROM call_logs")
    return {"total": total, "logs": [dict(r) for r in rows]}
