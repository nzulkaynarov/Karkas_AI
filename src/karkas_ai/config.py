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
    litellm_api_key: str | None = Field(
        default=None,
        validation_alias="LITELLM_API_KEY",
    )
    default_llm_model: str = Field(
        default="ollama_chat/qwen2.5-coder:7b",
        validation_alias="KARKAS_DEFAULT_LLM_MODEL",
    )
    cloud_llm_model: str = Field(
        default="gemini/gemini-2.5-flash",
        validation_alias="KARKAS_CLOUD_LLM_MODEL",
    )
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
    job_concurrency: int = Field(
        default=1,
        validation_alias="KARKAS_JOB_CONCURRENCY",
        ge=1,
        le=4,
    )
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
    def web_dist_dir(self) -> Path:
        return self.repo_root / "web" / "dist"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
