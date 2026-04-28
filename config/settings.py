from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "mysql+aiomysql://otpuser:password@127.0.0.1/otp_gateway"
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 40

    # JWT
    JWT_SECRET_KEY: str = "CHANGE_ME_use_secrets.token_hex_32"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 480

    # Admin
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD_HASH: str = ""  # bcrypt hash

    # Asterisk AMI
    AMI_HOST: str = "127.0.0.1"
    AMI_PORT: int = 5038
    AMI_USERNAME: str = "otpgw"
    AMI_SECRET: str = "CHANGE_ME"
    SIP_TRUNK: str = "trunk_out"
    RING_TIMEOUT: int = 30

    # Kannel
    KANNEL_ADMIN_URL: str = "http://127.0.0.1:13000"
    KANNEL_ADMIN_PASS: str = "CHANGE_ME"

    # DLR
    DEFAULT_DLR_CALLBACK_URL: str = "http://client-endpoint/dlr"
    DLR_INITIAL_DELAY: int = 10
    DLR_POLL_INTERVAL: int = 4
    DLR_MAX_DURATION: int = 120
    DLR_MAX_RETRIES: int = 2

    # Audio
    SOUNDS_BASE_DIR: str = "/var/lib/asterisk/sounds"
    ENGLISH_SOUNDS_DIR: str = "/var/lib/asterisk/sounds/en"
    UPLOAD_DIR: str = "/var/lib/asterisk/sounds/greetings"

    # Redis (for routing mode cache)
    REDIS_URL: str = "redis://127.0.0.1:6379/0"

    # CORS
    CORS_ORIGINS: List[str] = ["http://localhost", "http://127.0.0.1"]

    class Config:
        env_file = "config/.env"
        env_file_encoding = "utf-8"


settings = Settings()
