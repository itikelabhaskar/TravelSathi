"""Settings from environment variables."""

import os
from dataclasses import dataclass, field

MAX_TEXT = 500
WINDOW_MINUTES = 90


@dataclass(frozen=True)
class Settings:
    backend: str
    model_path: str
    api_url: str
    api_key: str = field(repr=False)
    db_path: str


def load_settings() -> Settings:
    backend = os.getenv("PARAM_BACKEND", "local")
    if backend not in ("local", "api"):
        raise ValueError("PARAM_BACKEND must be 'local' or 'api'")
    return Settings(
        backend=backend,
        model_path=os.getenv("PARAM_MODEL_PATH", ".local/models/Param2-Embedding-1.4B"),
        api_url=os.getenv("PARAM_API_URL", "https://api-3cf4b59f.bharatgen.com/v1/embeddings"),
        api_key=os.getenv("PARAM_API_KEY", ""),
        db_path=os.getenv("TRAVELSATHI_DB", ".local/travelsathi.db"),
    )
