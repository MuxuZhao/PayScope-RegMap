from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from regmap.database import initialize
from regmap.engine import RegMapEngine
from regmap.llm import OpenAICompatibleClient


def main() -> None:
    db_path = Path(os.getenv("REGMAP_DB_PATH", PROJECT_ROOT / "var" / "regmap.db"))
    conn = initialize(db_path, PROJECT_ROOT / "data" / "sample")
    engine = RegMapEngine(conn, OpenAICompatibleClient(None, "EMPTY", None))
    summary = engine.summary()
    result = engine.query("支付机构对特约商户需要开展哪些持续管理？")
    assert summary["topics"] == 18
    assert summary["requirements"] == 10
    assert result["requirements"]
    assert result["checks"]["human_review_required"] is True
    assert all(item["status"] != "EFFECTIVE" for item in result["requirements"])
    print(json.dumps({"summary": summary, "query_checks": result["checks"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
