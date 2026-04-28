"""Direct Test Call Router — triggers immediate OTP call from admin panel"""
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from slowapi import Limiter
from slowapi.util import get_remote_address

from routers.auth import require_auth

router = APIRouter()
limiter = Limiter(key_func=get_remote_address)


class TestCallRequest(BaseModel):
    phone_number: str
    otp_code:     str
    language_override: str = ""   # Optional: force a language code


@router.post("/call")
async def trigger_test_call(
    data: TestCallRequest,
    current_user: str = Depends(require_auth),
):
    """Trigger an immediate OTP voice call for testing from the admin panel."""
    from routers.language import resolve_language_for_number
    from services.asterisk_ami import originate_otp_call
    from services.dlr_manager import dlr_scheduler
    from config.settings import settings
    import asyncio

    # Validate OTP code (digits and letters only)
    safe_otp = "".join(c for c in data.otp_code if c.isalnum())
    if not safe_otp:
        raise HTTPException(400, "OTP code must contain alphanumeric characters")

    # Validate phone number
    phone = data.phone_number.strip()
    if not phone.startswith("+") or len(phone) < 7:
        raise HTTPException(400, "Phone number must be in E.164 format (e.g. +8801XXXXXXXXX)")

    # Resolve language
    lang = await resolve_language_for_number(phone)
    if data.language_override:
        # Admin is forcing a specific language
        from database import get_db_connection
        async with get_db_connection() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM language_routing WHERE language_code=$1 AND is_active=1 LIMIT 1",
                data.language_override,
            )
            if row:
                lang = dict(row)

    call_uuid = str(uuid.uuid4())

    await originate_otp_call(
        msisdn=phone,
        otp_code=safe_otp,
        call_uuid=call_uuid,
        lang_code=lang["language_code"],
        sound_dir=lang["sound_dir"],
        greeting_file=lang.get("greeting_file") or "",
    )

    # Monitor DLR
    asyncio.create_task(dlr_scheduler(call_uuid, settings.DEFAULT_DLR_CALLBACK_URL))

    return {
        "call_uuid":  call_uuid,
        "msisdn":     phone,
        "otp_code":   safe_otp,
        "language":   lang["language_name"],
        "lang_code":  lang["language_code"],
        "sound_dir":  lang["sound_dir"],
        "status":     "INITIATED",
    }
