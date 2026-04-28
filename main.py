"""
Multi-Language Voice OTP Gateway
FastAPI Application Entrypoint
"""
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging

from config.settings import settings
from routers import auth, language, greeting, test_call, metrics
from services.dlr_manager import dlr_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("otp-gateway")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("OTP Gateway starting up...")
    yield
    log.info("OTP Gateway shutting down...")


app = FastAPI(
    title="Multi-Language Voice OTP Gateway",
    description="Converts OTP SMS to dual-language voice calls via Asterisk + Kannel",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files and templates
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Register routers
app.include_router(auth.router)
app.include_router(language.router, prefix="/api/language", tags=["Language Routing"])
app.include_router(greeting.router, prefix="/api/greeting", tags=["Greetings"])
app.include_router(test_call.router, prefix="/api/test", tags=["Test Calls"])
app.include_router(metrics.router, prefix="/api/metrics", tags=["Metrics"])


@app.get("/")
async def root(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request})


@app.get("/health")
async def health():
    return {"status": "ok", "service": "voice-otp-gateway", "version": "1.0.0"}


@app.post("/internal/voice-trigger")
async def voice_trigger(msisdn: str, otp: str, smsc: str = "", time: str = ""):
    """
    Internal endpoint called by Kannel sms-service when OTP SMS arrives.
    Resolves language, builds audio sequence, originates Asterisk call.
    """
    from services.asterisk_ami import originate_otp_call
    from routers.language import resolve_language_for_number
    import uuid

    call_uuid = str(uuid.uuid4())
    lang = await resolve_language_for_number(msisdn)

    log.info(f"Voice trigger: msisdn={msisdn} otp={otp} lang={lang['language_code']} uuid={call_uuid}")

    await originate_otp_call(
        msisdn=msisdn,
        otp_code=otp,
        call_uuid=call_uuid,
        lang_code=lang["language_code"],
        sound_dir=lang["sound_dir"],
        greeting_file=lang.get("greeting_file", ""),
    )

    # Start DLR monitoring loop in background
    import asyncio
    dlr_endpoint = settings.DEFAULT_DLR_CALLBACK_URL
    asyncio.create_task(dlr_scheduler(call_uuid, dlr_endpoint))

    return {"status": "initiated", "call_uuid": call_uuid, "language": lang["language_name"]}
