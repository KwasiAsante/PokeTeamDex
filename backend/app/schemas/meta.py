"""Small response models for /docs (#405): health, app version, PS data
manifest. ``extra="allow"`` so a field added to a route's output is never
dropped by its response model."""

from pydantic import BaseModel, ConfigDict, Field


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")


class HealthResponse(_Open):
    """The server is up."""

    status: str = Field(description="Always 'ok'.")


class AppVersionResponse(_Open):
    """The latest app release."""

    latest_version: str = Field(description="Version without a leading 'v', e.g. '1.4.0'.")
    release_url: str = Field(description="GitHub release page; empty until CI first notifies.")


class PsDataVersionResponse(_Open):
    """Version manifest of the PS data files (written by scripts/sync_ps_data.py)."""

    generated_at: str = Field(description="When the files were generated (ISO 8601).")
    sha: dict[str, str] = Field(
        description="File name (without .json) → content hash; a changed hash means re-download "
                    "`GET /ps-data/file/{name}.json`.")
