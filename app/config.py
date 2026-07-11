"""Application configuration, loaded from environment / .env.

Every setting that maps directly onto a documented 17a-4(f) compliance
control is commented with which control it implements -- see README.md
"Compliance requirement -> implementation" table for the full picture.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Postgres (audit trail) -------------------------------------------------
    database_url: str = (
        "postgresql+psycopg://worm_app:worm_app_password@localhost:5432/worm_documents"
    )

    # --- MinIO (WORM object storage) --------------------------------------------
    minio_endpoint_url: str = "http://localhost:9000"
    minio_access_key: str = "worm_minio_admin"
    minio_secret_key: str = "worm_minio_password"
    minio_bucket: str = "worm-documents"
    minio_secure: bool = False

    # --- WORM retention policy (SEC 17a-4(f)(2)(ii) WORM path) ------------------
    # COMPLIANCE mode: nobody (including root) can delete/shorten retention
    # before it expires. This is the control that satisfies the "non-erasable,
    # non-rewriteable" requirement.
    retention_mode: str = "COMPLIANCE"
    # POC default is intentionally short (1 day) so local testing doesn't
    # permanently lock disk space. Set to 2190 (~6 years) for a
    # production-realistic 17a-4 retention period.
    retention_days: int = 1
    # Independent of retain_until; off by default for the POC.
    legal_hold_on_upload: bool = False

    # --- App ----------------------------------------------------------------
    app_max_upload_bytes: int = 26_214_400  # 25 MiB
    # Stable int64 key used to serialize audit-chain inserts via
    # pg_advisory_xact_lock -- see app/db/audit_repo.py.
    audit_advisory_lock_key: int = 177_777_004
    cors_allow_origins: str = "*"
    log_level: str = "INFO"

    @property
    def cors_origins_list(self) -> list[str]:
        if self.cors_allow_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]


settings = Settings()
