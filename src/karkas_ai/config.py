"""Application settings and path resolution for Karkas AI."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    repo_root: Path = Field(default=DEFAULT_REPO_ROOT, validation_alias="KARKAS_REPO_ROOT")
    host: str = Field(default="0.0.0.0", validation_alias="KARKAS_HOST")
    port: int = Field(default=8090, validation_alias="KARKAS_PORT")
    status_base_url: str = Field(
        default="http://192.168.88.241:8090/status",
        validation_alias="DELIVERABLE_STATUS_BASE_URL",
    )
    freecad_cmd: Path = Field(
        default=Path("/data/luna-cad/runtime/freecad/usr/bin/freecadcmd"),
        validation_alias="KARKAS_FREECAD_CMD",
    )
    blender_cmd: Path = Field(
        default=Path("/data/luna-cad/runtime/blender/blender"),
        validation_alias="KARKAS_BLENDER_CMD",
    )
    # Node.js for the furnish scene builder (web/dist-server); empty: found on PATH or in nvm
    node_cmd: Path | None = Field(default=None, validation_alias="KARKAS_NODE_CMD")
    # The portal's https address (e.g. Tailscale Serve). The 3D editor needs a secure page:
    # opened over plain http on a network address it shows an empty scene, so /furnish points
    # people there.
    secure_url: str | None = Field(default=None, validation_alias="KARKAS_SECURE_URL")
    # https next to http (scripts/serve_desk.py), with the server's own CA (services/local_tls)
    https_port: int | None = Field(default=None, validation_alias="KARKAS_HTTPS_PORT")
    tls_dir: Path = Field(
        default=Path.home() / ".local" / "share" / "karkas-desk" / "tls",
        validation_alias="KARKAS_TLS_DIR",
    )
    # Addresses for the certificate, comma-separated; empty: this machine's IPs and names
    tls_hosts: str = Field(default="", validation_alias="KARKAS_TLS_HOSTS")
    # The stock Pascal editor (karkas-pascal.service, loopback) and the https port of its
    # gateway (services/pascal_gateway): ГИП edits there, everyone else gets the viewer.
    pascal_upstream: str = Field(
        default="http://127.0.0.1:3211", validation_alias="KARKAS_PASCAL_UPSTREAM"
    )
    pascal_port: int | None = Field(default=None, validation_alias="KARKAS_PASCAL_PORT")
    pascal_project: str = Field(default="yangibazar", validation_alias="KARKAS_PASCAL_PROJECT")
    # The stock editor on the person's own computer (plan К11): `pascal editor --port 3311`.
    pascal_local_editor_url: str = Field(
        default="http://pascal.localhost:3311", validation_alias="KARKAS_PASCAL_LOCAL_EDITOR_URL"
    )
    litellm_base_url: str = Field(
        default="http://127.0.0.1:4000",
        validation_alias="LITELLM_BASE_URL",
    )
    langfuse_host: str = Field(
        default="http://127.0.0.1:3001",
        validation_alias="LANGFUSE_HOST",
    )
    ollama_base_url: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias="OLLAMA_BASE_URL",
    )
    docling_serve_url: str = Field(
        default="http://192.168.192.2:5001",
        validation_alias="DOCLING_SERVE_URL",
    )
    docling_api_key: str | None = Field(
        default=None,
        validation_alias="DOCLING_API_KEY",
    )
    # Key of the shared host model gateway (LiteLLM proxy). Without it only reference
    # lookups work (straight to local Ollama); every other kind of instruction waits.
    litellm_api_key: str | None = Field(
        default=None,
        validation_alias="LITELLM_API_KEY",
    )
    # Local model used for reference lookups when the gateway key is missing.
    default_llm_model: str = Field(
        default="ollama_chat/qwen2.5-coder:7b",
        validation_alias="KARKAS_DEFAULT_LLM_MODEL",
    )
    # Owner's rule 2026-12-21: a local model only for reference lookups; everything else
    # goes to external frontier models. Values are model names of the gateway.
    llm_model_reference: str = Field(
        default="luna-local", validation_alias="KARKAS_LLM_MODEL_REFERENCE"
    )
    llm_model_work: str = Field(default="luna-smart", validation_alias="KARKAS_LLM_MODEL_WORK")
    llm_model_heavy: str = Field(default="luna-pro", validation_alias="KARKAS_LLM_MODEL_HEAVY")
    llm_model_fast: str = Field(default="luna-fast", validation_alias="KARKAS_LLM_MODEL_FAST")
    llm_external_parallel: int = Field(
        default=3,
        validation_alias="KARKAS_LLM_EXTERNAL_PARALLEL",
        ge=1,
        description="External model requests in flight at once; the gateway key's own limit.",
    )
    llm_local_parallel: int = Field(
        default=1,
        validation_alias="KARKAS_LLM_LOCAL_PARALLEL",
        ge=1,
        description="Requests to the local model in flight at once (shares the GPU with Blender).",
    )
    llm_timeout_s: int = Field(default=120, validation_alias="KARKAS_LLM_TIMEOUT_S", ge=10)
    embedding_model: str = Field(
        default="ollama/bge-m3",
        validation_alias="KARKAS_EMBEDDING_MODEL",
    )
    langfuse_public_key: str | None = Field(
        default=None,
        validation_alias="LANGFUSE_PUBLIC_KEY",
    )
    langfuse_secret_key: str | None = Field(
        default=None,
        validation_alias="LANGFUSE_SECRET_KEY",
    )
    # The host also runs other services: a heavy job starts only when the machine has room.
    host_max_load_per_core: float = Field(
        default=0.85,
        validation_alias="KARKAS_HOST_MAX_LOAD_PER_CORE",
        gt=0,
        description="1-minute load average per CPU core above which heavy jobs wait.",
    )
    host_min_free_mem_mb: int = Field(
        default=3072,
        validation_alias="KARKAS_HOST_MIN_FREE_MEM_MB",
        ge=0,
        description="Available memory below which heavy jobs wait.",
    )
    host_min_free_vram_mb: int = Field(
        default=2048,
        validation_alias="KARKAS_HOST_MIN_FREE_VRAM_MB",
        ge=0,
        description="Free video memory below which GPU jobs (EEVEE renders) wait.",
    )
    host_resource_poll_s: float = Field(
        default=10.0, validation_alias="KARKAS_HOST_RESOURCE_POLL_S", gt=0
    )
    host_resource_max_wait_s: float = Field(
        default=1800.0,
        validation_alias="KARKAS_HOST_RESOURCE_MAX_WAIT_S",
        gt=0,
        description="How long a job may wait for the machine before it fails with the reason.",
    )
    notifications_interval_s: float = Field(
        default=15.0,
        validation_alias="KARKAS_NOTIFICATIONS_INTERVAL_S",
        ge=0,
        description="How often notifications look for moves of the ball and send; 0 — off.",
    )
    telegram_bot_token: str | None = Field(
        default=None,
        validation_alias="KARKAS_TELEGRAM_BOT_TOKEN",
        description="The object's Telegram bot (secret, .env only); without it — portal only.",
    )
    telegram_bot_name: str = Field(default="", validation_alias="KARKAS_TELEGRAM_BOT_NAME")
    portal_url: str = Field(
        default="https://192.168.88.241:8443",
        validation_alias="KARKAS_PORTAL_URL",
        description="Where people open the portal: links in messages sent outside it.",
    )
    telegram_api: str = Field(
        default="https://api.telegram.org", validation_alias="KARKAS_TELEGRAM_API"
    )
    ai_routines_interval_s: float = Field(
        default=30.0,
        validation_alias="KARKAS_AI_ROUTINES_INTERVAL_S",
        ge=0,
        description="How often standing instructions of the ИИ-ГИП look for events; 0 — off.",
    )
    job_concurrency: int = Field(
        default=1,
        validation_alias="KARKAS_JOB_CONCURRENCY",
        ge=1,
        le=4,
    )
    # Record store (plan package 2.2): PostgreSQL via SQLAlchemy + psycopg 3,
    # e.g. postgresql+psycopg://karkas:…@127.0.0.1:5434/karkas
    database_url: str = Field(default="", validation_alias="KARKAS_DATABASE_URL")
    paperless_url: str | None = Field(
        default=None,
        validation_alias="PAPERLESS_URL",
    )
    paperless_token: str | None = Field(
        default=None,
        validation_alias="PAPERLESS_TOKEN",
    )
    auth_tokens: str = Field(
        default="",
        validation_alias="KARKAS_AUTH_TOKENS",
        description="Semicolon-separated 'role:Name:token' entries (roles: guest, foreman, gip).",
    )
    photo_render_timeout_s: int = Field(
        default=900,
        validation_alias="KARKAS_PHOTO_RENDER_TIMEOUT_S",
        ge=30,
        description="Upper bound for one Blender photo render (scripts/render_furnish_photo.py).",
    )
    pascal_export_timeout_s: int = Field(
        default=300,
        validation_alias="KARKAS_PASCAL_EXPORT_TIMEOUT_S",
        ge=30,
        description="Upper bound for one headless GLB export of the Pascal project.",
    )
    pascal_model_max_mb: int = Field(
        default=100,
        validation_alias="KARKAS_PASCAL_MODEL_MAX_MB",
        ge=1,
        description="Largest own 3D model file the ГИП may upload.",
    )
    pascal_model_max_triangles: int = Field(
        default=20000,
        validation_alias="KARKAS_PASCAL_MODEL_MAX_TRIANGLES",
        ge=100,
        description=(
            "Own models are simplified to this many triangles: they live inline in every "
            "revision of the Pascal project."
        ),
    )
    pascal_model_timeout_s: int = Field(
        default=600,
        validation_alias="KARKAS_PASCAL_MODEL_TIMEOUT_S",
        ge=30,
        description="Upper bound for preparing one own model in Blender.",
    )
    photo_max_scene_mb: int = Field(
        default=300,
        validation_alias="KARKAS_PHOTO_MAX_SCENE_MB",
        ge=1,
        description="Largest scene GLB a photo job may render.",
    )
    object_template: Path | None = Field(
        default=None,
        validation_alias="KARKAS_OBJECT_TEMPLATE",
        description="Object template (stages, assignments); empty: the private house one.",
    )
    auth_disabled: bool = Field(
        default=False,
        validation_alias="KARKAS_AUTH_DISABLED",
        description="Local development only: treat every request as ГИП without a token.",
    )

    def tls_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.tls_hosts.split(",") if h.strip()]

    @property
    def master_context_dir(self) -> Path:
        return self.repo_root / "00_MASTER_CONTEXT"

    @property
    def base_geometry_dir(self) -> Path:
        return self.repo_root / "01_BASE_GEOMETRY"

    @property
    def wip_dir(self) -> Path:
        return self.repo_root / "02_WORK_IN_PROGRESS"

    @property
    def deliverables_dir(self) -> Path:
        return self.repo_root / "03_DELIVERABLES"

    @property
    def archive_dir(self) -> Path:
        return self.repo_root / "99_ARCHIVE"

    @property
    def object_template_path(self) -> Path:
        """KARKAS_OBJECT_TEMPLATE if set; else the template of the object's confirmed class."""
        if self.object_template:
            return self.object_template
        from karkas_ai.services.object_class import template_path

        return template_path(self.repo_root)

    @property
    def web_dist_dir(self) -> Path:
        return self.repo_root / "web" / "dist"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
