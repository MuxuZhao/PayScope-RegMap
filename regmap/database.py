from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .catalog import evidence_grade, read_catalog
from .handbook import iter_paragraphs, match_document_heading, normalize_title


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS metadata (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY,
  sheet_name TEXT NOT NULL,
  source_row INTEGER NOT NULL,
  document_number TEXT,
  title TEXT NOT NULL,
  authority TEXT,
  publish_date TEXT,
  effective_date TEXT,
  chapter TEXT,
  note TEXT,
  status TEXT NOT NULL,
  evidence_grade TEXT NOT NULL,
  source_kind TEXT NOT NULL DEFAULT 'catalog'
);

CREATE TABLE IF NOT EXISTS paragraphs (
  id INTEGER PRIMARY KEY,
  position INTEGER NOT NULL,
  style TEXT,
  text TEXT NOT NULL,
  document_id INTEGER,
  FOREIGN KEY(document_id) REFERENCES documents(id)
);

CREATE TABLE IF NOT EXISTS topics (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  description TEXT NOT NULL,
  sort_order INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS requirements (
  id TEXT PRIMARY KEY,
  topic_code TEXT NOT NULL,
  name TEXT NOT NULL,
  summary TEXT NOT NULL,
  subject TEXT NOT NULL,
  object TEXT NOT NULL,
  action TEXT NOT NULL,
  trigger_condition TEXT,
  frequency TEXT,
  status TEXT NOT NULL,
  review_status TEXT NOT NULL,
  keywords_json TEXT NOT NULL,
  controls_json TEXT NOT NULL,
  evidence_chapters_json TEXT NOT NULL,
  FOREIGN KEY(topic_code) REFERENCES topics(code)
);

CREATE INDEX IF NOT EXISTS idx_documents_chapter ON documents(chapter);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
CREATE INDEX IF NOT EXISTS idx_paragraphs_document ON paragraphs(document_id);
CREATE INDEX IF NOT EXISTS idx_requirements_topic ON requirements(topic_code);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    target = str(path)
    conn = sqlite3.connect(target if target == ":memory:" else Path(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def initialize(db_path: str | Path, sample_dir: str | Path) -> sqlite3.Connection:
    if str(db_path) != ":memory:":
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    conn.executescript(SCHEMA)
    sample_dir = Path(sample_dir)
    topics = json.loads((sample_dir / "topics.json").read_text(encoding="utf-8"))
    conn.executemany(
        "INSERT OR REPLACE INTO topics(code,name,description,sort_order) VALUES(:code,:name,:description,:sort_order)",
        topics,
    )
    requirements = json.loads((sample_dir / "merchant_requirements.json").read_text(encoding="utf-8"))
    conn.executemany(
            """INSERT OR REPLACE INTO requirements(
              id,topic_code,name,summary,subject,object,action,trigger_condition,frequency,
              status,review_status,keywords_json,controls_json,evidence_chapters_json
            ) VALUES(
              :id,:topic_code,:name,:summary,:subject,:object,:action,:trigger_condition,:frequency,
              :status,:review_status,:keywords_json,:controls_json,:evidence_chapters_json
            )""",
            [
                {
                    **item,
                    "keywords_json": json.dumps(item["keywords"], ensure_ascii=False),
                    "controls_json": json.dumps(item["controls"], ensure_ascii=False),
                    "evidence_chapters_json": json.dumps(item["evidence_chapters"], ensure_ascii=False),
                }
                for item in requirements
            ],
        )
    if conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0:
        sample_documents = json.loads((sample_dir / "sample_documents.json").read_text(encoding="utf-8"))
        conn.executemany(
            """INSERT INTO documents(
              sheet_name,source_row,document_number,title,authority,publish_date,effective_date,
              chapter,note,status,evidence_grade,source_kind
            ) VALUES(
              :sheet_name,:source_row,:document_number,:title,:authority,:publish_date,:effective_date,
              :chapter,:note,:status,:evidence_grade,'sample'
            )""",
            sample_documents,
        )
    conn.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('schema_version','1')")
    conn.commit()
    return conn


def import_catalog(conn: sqlite3.Connection, catalog_path: str | Path) -> int:
    path = Path(catalog_path)
    records = read_catalog(path)
    with conn:
        conn.execute("DELETE FROM paragraphs")
        conn.execute("DELETE FROM documents")
        conn.executemany(
            """INSERT INTO documents(
              sheet_name,source_row,document_number,title,authority,publish_date,effective_date,
              chapter,note,status,evidence_grade,source_kind
            ) VALUES(
              :sheet_name,:source_row,:document_number,:title,:authority,:publish_date,:effective_date,
              :chapter,:note,:status,:evidence_grade,'private_catalog'
            )""",
            [{**record, "evidence_grade": evidence_grade(record["sheet_name"])} for record in records],
        )
        conn.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('catalog_sha256',?)", (_sha256(path),))
        conn.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('catalog_record_count',?)", (str(len(records)),))
    return len(records)


def import_handbook(conn: sqlite3.Connection, handbook_path: str | Path) -> int:
    path = Path(handbook_path)
    documents = conn.execute("SELECT id,title FROM documents ORDER BY length(title) DESC").fetchall()
    candidates = [(row["id"], normalize_title(row["title"])) for row in documents]
    batch = []
    current_document_id: int | None = None
    paragraph_count = 0
    with conn:
        conn.execute("DELETE FROM paragraphs")
        for paragraph in iter_paragraphs(path):
            heading_match = match_document_heading(paragraph.text, paragraph.style, candidates)
            if heading_match is not None:
                current_document_id = heading_match
            batch.append((paragraph.position, paragraph.style, paragraph.text, current_document_id))
            paragraph_count += 1
            if len(batch) >= 1000:
                conn.executemany(
                    "INSERT INTO paragraphs(position,style,text,document_id) VALUES(?,?,?,?)", batch
                )
                batch.clear()
        if batch:
            conn.executemany(
                "INSERT INTO paragraphs(position,style,text,document_id) VALUES(?,?,?,?)", batch
            )
        conn.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('handbook_sha256',?)", (_sha256(path),))
        conn.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES('handbook_paragraph_count',?)", (str(paragraph_count),))
    return paragraph_count


def get_metadata(conn: sqlite3.Connection) -> dict[str, str]:
    return {row["key"]: row["value"] for row in conn.execute("SELECT key,value FROM metadata")}
