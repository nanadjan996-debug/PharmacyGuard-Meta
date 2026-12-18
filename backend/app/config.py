import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ENV_FILE = _BACKEND_DIR / ".env"

INSECURE_DEV_SECRET_KEY = "pharmacyguard-hackathon-insecure-dev-key-change-in-production"


class Settings(BaseSettings):
    PROJECT_NAME: str = "PharmacyGuard"
    VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"
    
    # Environment ("development", "staging", "production")
    ENVIRONMENT: str = "development"
    # Controlled demo seeding flag (never auto-seeds in production unless explicitly enabled)
    ENABLE_DEMO_SEEDING: bool | None = None
    
    # Number of trusted reverse proxies in front of the app (0 = ignore X-Forwarded-For).
    TRUSTED_PROXY_COUNT: int = 0
    # Comma-separated list of allowed CORS origins for a separately hosted frontend.
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
    )

    # Login throttling: failed attempts per username within the lockout window.
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # Maximum accepted size of a base64-encoded prescription image (~10 MB of binary data).
    MAX_PRESCRIPTION_IMAGE_BASE64_CHARS: int = 14_000_000

    # Number of trusted reverse proxies in front of the app (0 = ignore X-Forwarded-For).
    TRUSTED_PROXY_COUNT: int = 0
    # Comma-separated list of allowed CORS origins for a separately hosted frontend.
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
    )

    # Login throttling: failed attempts per username within the lockout window.
    LOGIN_MAX_FAILED_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # Maximum accepted size of a base64-encoded prescription image (~10 MB of binary data).
    MAX_PRESCRIPTION_IMAGE_BASE64_CHARS: int = 14_000_000

    # First-run Chief Pharmacist. Created at startup only if no chief_pharmacist account exists.
    # The account must change this password at first sign-in.
    BOOTSTRAP_CHIEF_USERNAME: str | None = None
    BOOTSTRAP_CHIEF_PASSWORD: str | None = None
    # Platform owner account (the admin page). Created at startup only if none exists yet.
    BOOTSTRAP_PLATFORM_OWNER_USERNAME: str | None = None
    BOOTSTRAP_PLATFORM_OWNER_PASSWORD: str | None = None
    BOOTSTRAP_PLATFORM_OWNER_EMAIL: str = "owner@pharmacyguard.local"

    # Estimated AI prices, USD per million tokens: {"model id": [input, output]}. Edit to match
    # your provider's current price list; models not listed are reported as unpriced.
    AI_PRICES_USD_PER_MTOK: str = '{"us.anthropic.claude-sonnet-4-6": [3.0, 15.0]}'

    BOOTSTRAP_PHARMACY_NAME: str = "My Pharmacy"
    BOOTSTRAP_CHIEF_EMAIL: str = "chief@pharmacyguard.local"
    BOOTSTRAP_CHIEF_FULL_NAME: str = "Chief Pharmacist"

    # Runtime connection. On PostgreSQL this must be the restricted application role, which is
    # subject to Row Level Security. Owner/admin roles bypass RLS and must not be used here.
    DATABASE_URL: str = "sqlite:///./pharmacyguard.db"
    # Owner connection used only to create/upgrade tables and install RLS policies.
    # Defaults to DATABASE_URL (fine for SQLite; required separately for PostgreSQL + RLS).
    MIGRATION_DATABASE_URL: str | None = None
    # PostgreSQL role the application runs as; RLS policies are granted to this role.
    DATABASE_APP_ROLE: str = "pharmacyguard_app"
    
    # Security & JWT (Safe default for local development / demo only)
    SECRET_KEY: str = INSECURE_DEV_SECRET_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12  # 12 hours
    
    # Clinical Trial Protocol and advisory notice
    SYSTEM_DISCLAIMER: str = (
        "PharmacyGuard Community Pharmacy Clinical Trial Edition: Advisory clinical decision support system "
        "operating under supervising pharmacist authority. Pharmacist retains full independent clinical "
        "dispensing discretion."
    )

    # AI Provider Selection ("bedrock" or "baseten")
    AI_PROVIDER: str = "bedrock"

    # Amazon Bedrock Configuration
    AWS_ACCESS_KEY_ID: str | None = None
    AWS_SECRET_ACCESS_KEY: str | None = None
    AWS_DEFAULT_REGION: str = "us-east-1"
    BEDROCK_MODEL_ID: str = "us.anthropic.claude-sonnet-4-6"
    BEDROCK_MODEL_DISPLAY_NAME: str = "Claude Sonnet 4.6 (AWS Bedrock)"
    BEDROCK_TIMEOUT_SECONDS: float = 20.0

    # Baseten Inference Configuration (Meta Muse Spark Open)
    BASETEN_API_KEY: str | None = None
    BASETEN_MODEL: str = "meta-models/muse-spark-open-1026"
    BASETEN_BASE_URL: str = "https://inference.baseten.co/v1"
    BASETEN_TIMEOUT_SECONDS: float = 14.0

    model_config = SettingsConfigDict(
        env_file=(str(_ENV_FILE), ".env"),
        case_sensitive=True,
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def validate_production_security(self) -> None:
        """
        Validate production security invariants.
        Refuses server startup if running in production with the hardcoded development secret.
        """
        is_production = (
            self.ENVIRONMENT.lower() in ("production", "prod")
            or bool(os.getenv("RENDER"))
        )
        is_insecure = (
            not self.SECRET_KEY
            or self.SECRET_KEY == INSECURE_DEV_SECRET_KEY
            or len(self.SECRET_KEY) < 32
        )
        if is_production and is_insecure:
            raise RuntimeError(
                "CRITICAL SECURITY CONFIGURATION ERROR: PharmacyGuard cannot start in production "
                "with an insecure or default SECRET_KEY. Set a cryptographically random SECRET_KEY "
                "of at least 32 characters in your environment variables."
            )

    def should_seed_demo_data(self) -> bool:
        """
        Determine whether demonstration records should be seeded.
        Never seeds automatically in production/staging unless explicitly opted in.
        """
        is_production = (
            self.ENVIRONMENT.lower() in ("production", "prod", "staging")
            or bool(os.getenv("RENDER"))
        )
        if is_production:
            return self.ENABLE_DEMO_SEEDING is True
        if self.ENABLE_DEMO_SEEDING is not None:
            return self.ENABLE_DEMO_SEEDING
        return self.ENVIRONMENT.lower() in ("development", "dev", "local", "test")


settings = Settings()
