from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from regmap.database import import_catalog, import_handbook, initialize


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a private RegMap index from local source files")
    parser.add_argument("--catalog", required=True, help="Path to the regulatory catalog XLSX")
    parser.add_argument("--handbook", help="Path to the handbook DOCX")
    parser.add_argument("--db", default=str(PROJECT_ROOT / "var" / "regmap.db"))
    args = parser.parse_args()

    conn = initialize(args.db, PROJECT_ROOT / "data" / "sample")
    documents = import_catalog(conn, args.catalog)
    paragraphs = import_handbook(conn, args.handbook) if args.handbook else 0
    print(f"Indexed {documents} catalog records and {paragraphs} handbook paragraphs into {args.db}")


if __name__ == "__main__":
    main()

