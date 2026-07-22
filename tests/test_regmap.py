from __future__ import annotations

import unittest
import os
from pathlib import Path

from regmap.database import initialize
from regmap.engine import RegMapEngine
from regmap.llm import OpenAICompatibleClient


ROOT = Path(__file__).resolve().parents[1]


class RegMapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db_path = os.getenv("REGMAP_TEST_DB", ":memory:")
        cls.conn = initialize(db_path, ROOT / "data" / "sample")
        cls.engine = RegMapEngine(cls.conn, OpenAICompatibleClient(None, "EMPTY", None))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.conn.close()

    def test_sample_counts(self) -> None:
        summary = self.engine.summary()
        self.assertEqual(summary["topics"], 18)
        self.assertEqual(summary["requirements"], 10)
        self.assertEqual(summary["documents"], 14)

    def test_merchant_query_is_traceable_and_conservative(self) -> None:
        result = self.engine.query("支付机构对特约商户需要开展哪些持续管理？")
        ids = {item["id"] for item in result["requirements"]}
        self.assertIn("REQ-MERCHANT-003", ids)
        self.assertTrue(result["checks"]["claims_have_requirement_ids"])
        self.assertTrue(result["checks"]["evidence_is_traceable"])
        self.assertTrue(result["checks"]["human_review_required"])
        self.assertTrue(all(item["status"] != "EFFECTIVE" for item in result["requirements"]))
        self.assertIn("2024-07-29", result["report_markdown"])

    def test_empty_query_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.engine.query("  ")


if __name__ == "__main__":
    unittest.main()
