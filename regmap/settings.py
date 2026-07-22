from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    root: Path
    db_path: Path
    host: str
    port: int
    model_base_url: str | None
    model_api_key: str
    model_name: str | None


def load_settings(root: Path | None = None) -> Settings:
    project_root = (root or Path(__file__).resolve().parents[1]).resolve()
    default_db = project_root / "var" / "regmap.db"
    return Settings(
        root=project_root,
        db_path=Path(os.getenv("REGMAP_DB_PATH", default_db)).resolve(),
        host=os.getenv("REGMAP_HOST", "127.0.0.1"),
        port=int(os.getenv("REGMAP_PORT", "8501")),
        model_base_url=os.getenv("REGMAP_MODEL_BASE_URL") or None,
        model_api_key=os.getenv("REGMAP_MODEL_API_KEY", "EMPTY"),
        model_name=os.getenv("REGMAP_MODEL_NAME") or None,
    )

