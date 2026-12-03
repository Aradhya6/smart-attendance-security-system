"""
Application Configuration (pydantic-settings)
Loaded once via lru_cache; validates environment before startup.
"""
from functools import lru_cache
from typing import List
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    app_name: str = "Smart Attendance & Security System"
    app_version: str = "0.1.0"
    app_env: str = "development"  # development | staging | production
    log_level: str = "INFO"

    # Database
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/smart_attendance"
    sync_database_url: str = ""

    # Security
    secret_key: str = "CHANGE_ME"
    jwt_secret: str = ""
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    jwt_expire_minutes: int = 30
    login_rate_limit: str = "5/minute"

    @property
    def token_secret(self) -> str:
        return self.jwt_secret if self.jwt_secret else self.secret_key

    # CORS — comma-separated list in env, parsed to list
    cors_origins: str = "http://localhost:8501,http://127.0.0.1:8501"

    # AI / device
    device: str = "cpu"
    onnx_provider: str = "CPUExecutionProvider"
    insightface_model_name: str = "buffalo_s"

    # Phase 10: Detection thresholds
    det_size: int = 640
    det_threshold: float = 0.5
    min_face_pixels: int = 80

    # Phase 11: Embedding / recognition
    face_match_threshold: float = 0.50
    face_detection_confidence: float = 0.60

    # Phase 13: Recognition
    recognition_threshold: float = 0.50   # cosine similarity to accept identity
    recognition_margin: float = 0.05      # min gap between top-2 identities
    top_k: int = 5                         # pgvector nearest-neighbour count

    # Phase 14: Camera worker
    process_every_n_frames: int = 3
    confirm_frames: int = 3
    stream_jpeg_quality: int = 70
    stream_max_fps: int = 15
    webcam_index: int = 0
    frame_sample_interval: int = 5
    default_camera_source: str = "0"

    # Phase 15: Attendance
    attendance_cooldown_seconds: int = 300
    attendance_session_label: str = "DEFAULT"
    attendance_late_after: str = ""
    deduplication_cooldown_seconds: int = 1800

    # Phase 17: Detection events
    unknown_event_cooldown_seconds: int = 30
    recognized_event_cooldown_seconds: int = 30
    unknown_snapshot_enabled: bool = False
    retain_raw_images: bool = False

    # Registration
    face_samples_required: int = 30
    face_min_samples: int = 5
    session_ttl_seconds: int = 600

    # Timezone
    app_timezone: str = "Asia/Kolkata"

    # Security pipeline defaults (used by SecurityVisionPipeline)
    default_camera_id: str = "00000000-0000-0000-0000-000000000000"
    default_camera_location: str = "Main Entrance"
    alert_dedup_window_seconds: int = 10

    # Email / SMTP (Password Reset OTP)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    otp_expiry_seconds: int = 300
    otp_resend_cooldown_seconds: int = 60
    otp_max_attempts: int = 5

    # Optional provisioning code to gate ADMIN self-signup when set
    admin_signup_code: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        """Fail fast if secret_key is still CHANGE_ME in non-development environments."""
        if self.app_env != "development" and self.secret_key in (
            "CHANGE_ME",
            "change_this_to_a_secure_random_string_in_production",
        ):
            raise ValueError(
                "SECRET_KEY must be changed from the default value before running in "
                f"'{self.app_env}' environment. Generate one with: "
                "python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return self


@lru_cache()
def get_settings() -> Settings:
    return Settings()


# Module-level alias so that ``from backend.app.core.config import settings``
# works throughout the codebase.  The object is the same lru_cache singleton.
settings: Settings = get_settings()
