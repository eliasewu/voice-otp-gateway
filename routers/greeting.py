"""Greeting WAV Upload & Assignment Router"""
import uuid
import subprocess
from pathlib import Path
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException

from routers.auth import require_auth
from config.settings import settings

router = APIRouter()
UPLOAD_DIR = Path(settings.UPLOAD_DIR)
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


@router.post("/upload/{language_id}")
async def upload_greeting(
    language_id: int,
    file: UploadFile = File(...),
    current_user: str = Depends(require_auth),
):
    """Upload a WAV greeting file and assign it to a language mapping."""
    if not file.filename.endswith(".wav"):
        raise HTTPException(400, "Only .wav files are accepted")

    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(400, f"File too large (max {MAX_FILE_SIZE // 1024 // 1024}MB)")

    # Validate WAV magic bytes
    if content[:4] != b"RIFF":
        raise HTTPException(400, "File does not appear to be a valid WAV")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = UPLOAD_DIR / f"greeting_{language_id}_{uuid.uuid4().hex[:8]}_raw.wav"
    out_path  = UPLOAD_DIR / f"greeting_{language_id}_{uuid.uuid4().hex[:8]}.wav"

    raw_path.write_bytes(content)

    # Convert to Asterisk-compatible format: 8kHz, mono, PCM 16-bit
    try:
        subprocess.run(
            ["sox", str(raw_path), "-r", "8000", "-c", "1", "-b", "16", str(out_path)],
            check=True, capture_output=True,
        )
        raw_path.unlink(missing_ok=True)
    except subprocess.CalledProcessError as e:
        raw_path.unlink(missing_ok=True)
        raise HTTPException(500, f"Audio conversion failed: {e.stderr.decode()}")
    except FileNotFoundError:
        # sox not installed — use raw file
        raw_path.rename(out_path)

    # Update DB
    from database import get_db_connection
    async with get_db_connection() as conn:
        await conn.execute(
            "UPDATE language_routing SET greeting_file=$1 WHERE id=$2",
            str(out_path), language_id,
        )

    return {
        "status":      "uploaded",
        "language_id": language_id,
        "path":        str(out_path),
        "size_bytes":  out_path.stat().st_size,
    }


@router.delete("/greeting/{language_id}")
async def remove_greeting(language_id: int, current_user: str = Depends(require_auth)):
    """Remove greeting assignment from a language mapping."""
    from database import get_db_connection
    async with get_db_connection() as conn:
        await conn.execute(
            "UPDATE language_routing SET greeting_file=NULL WHERE id=$1",
            language_id,
        )
    return {"status": "removed", "language_id": language_id}
