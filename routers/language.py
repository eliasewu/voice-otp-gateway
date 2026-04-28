"""Language Routing CRUD Router"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List

from routers.auth import require_auth

router = APIRouter()


class LanguageMappingCreate(BaseModel):
    country_prefix: str
    language_code:  str
    sound_dir:      str
    language_name:  str
    priority:       int = 100


class LanguageMappingUpdate(BaseModel):
    language_code:  Optional[str]
    sound_dir:      Optional[str]
    language_name:  Optional[str]
    is_active:      Optional[bool]
    priority:       Optional[int]


class ModeToggle(BaseModel):
    mode:        str   # "auto" or "manual"
    forced_lang: Optional[str] = None


async def resolve_language_for_number(msisdn: str) -> dict:
    """
    Resolve the language/sound-dir for a given MSISDN.
    Tries prefixes from longest (4 digits) to shortest (1 digit).
    Falls back to English if no match found.
    """
    from database import get_db_connection
    import redis.asyncio as redis_async
    from config.settings import settings

    # Check routing mode
    r = redis_async.from_url(settings.REDIS_URL)
    mode_raw = await r.get("routing_mode")
    await r.close()

    if mode_raw:
        import json
        mode_data = json.loads(mode_raw)
        if mode_data.get("mode") == "manual" and mode_data.get("forced_lang"):
            forced = mode_data["forced_lang"]
            # Fetch that language's config
            async with get_db_connection() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM language_routing WHERE language_code=$1 AND is_active=1 LIMIT 1",
                    forced,
                )
                if row:
                    return dict(row)

    # Auto-detect by prefix
    if msisdn.startswith("+"):
        digits = msisdn[1:]
    else:
        digits = msisdn

    async with get_db_connection() as conn:
        for length in [4, 3, 2, 1]:
            prefix = "+" + digits[:length]
            row = await conn.fetchrow(
                """SELECT * FROM language_routing
                   WHERE country_prefix=$1 AND is_active=1
                   ORDER BY priority ASC LIMIT 1""",
                prefix,
            )
            if row:
                return dict(row)

    # Default fallback to English
    return {
        "country_prefix": "+0",
        "language_code":  "en",
        "sound_dir":      "/var/lib/asterisk/sounds/en/",
        "greeting_file":  None,
        "language_name":  "English (default)",
    }


@router.get("/mappings")
async def list_mappings(current_user: str = Depends(require_auth)):
    from database import get_db_connection
    async with get_db_connection() as conn:
        rows = await conn.fetch("SELECT * FROM language_routing ORDER BY priority, country_prefix")
        return [dict(r) for r in rows]


@router.post("/mappings", status_code=201)
async def create_mapping(
    data: LanguageMappingCreate,
    current_user: str = Depends(require_auth),
):
    from database import get_db_connection
    async with get_db_connection() as conn:
        await conn.execute(
            """INSERT INTO language_routing
               (country_prefix, language_code, sound_dir, language_name, priority)
               VALUES ($1,$2,$3,$4,$5)""",
            data.country_prefix, data.language_code,
            data.sound_dir, data.language_name, data.priority,
        )
    return {"status": "created", "prefix": data.country_prefix}


@router.put("/mappings/{mapping_id}")
async def update_mapping(
    mapping_id: int,
    data: LanguageMappingUpdate,
    current_user: str = Depends(require_auth),
):
    from database import get_db_connection
    updates = {k: v for k, v in data.dict().items() if v is not None}
    if not updates:
        raise HTTPException(400, "No fields to update")

    set_clause = ", ".join(f"{k}=${i+2}" for i, k in enumerate(updates))
    values = list(updates.values()) + [mapping_id]

    async with get_db_connection() as conn:
        await conn.execute(
            f"UPDATE language_routing SET {set_clause} WHERE id=$1",
            mapping_id, *values,
        )
    return {"status": "updated"}


@router.delete("/mappings/{mapping_id}")
async def delete_mapping(mapping_id: int, current_user: str = Depends(require_auth)):
    from database import get_db_connection
    async with get_db_connection() as conn:
        await conn.execute("DELETE FROM language_routing WHERE id=$1", mapping_id)
    return {"status": "deleted"}


@router.post("/mode")
async def set_routing_mode(data: ModeToggle, current_user: str = Depends(require_auth)):
    import json
    import redis.asyncio as redis_async
    from config.settings import settings

    if data.mode not in ("auto", "manual"):
        raise HTTPException(400, "mode must be 'auto' or 'manual'")
    if data.mode == "manual" and not data.forced_lang:
        raise HTTPException(400, "forced_lang required when mode=manual")

    r = redis_async.from_url(settings.REDIS_URL)
    await r.set("routing_mode", json.dumps(data.dict()))
    await r.close()

    return {"status": "ok", "mode": data.mode, "forced_lang": data.forced_lang}


@router.get("/mode")
async def get_routing_mode(current_user: str = Depends(require_auth)):
    import json
    import redis.asyncio as redis_async
    from config.settings import settings

    r = redis_async.from_url(settings.REDIS_URL)
    raw = await r.get("routing_mode")
    await r.close()

    if raw:
        return json.loads(raw)
    return {"mode": "auto", "forced_lang": None}
