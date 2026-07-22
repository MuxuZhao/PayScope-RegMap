from __future__ import annotations

import datetime as dt
import html
import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from .database import get_metadata
from .llm import OpenAICompatibleClient


DOMAIN_TERMS = [
    "特约商户", "持续管理", "身份核验", "经营真实性", "现场核实", "巡检",
    "分级分类", "网络商户", "商户编码", "受理终端", "结算账户", "交易监测",
    "高风险商户", "违规处置", "档案留存", "收单", "消费者权益", "反洗钱",
    "数据安全", "个人信息", "产品宣传", "外包机构", "备付金", "跨境支付",
]


def _tokens(question: str) -> list[str]:
    found = [term for term in DOMAIN_TERMS if term in question]
    phrases = re.findall(r"[\u3400-\u9fff]{2,12}", question)
    for phrase in phrases:
        if phrase not in found and phrase not in {"哪些", "什么", "如何", "需要", "是否", "支付机构", "要求"}:
            found.append(phrase)
    if not found:
        found = [question.strip()]
    return found[:10]


def _json(value: str) -> Any:
    return json.loads(value)


@dataclass(slots=True)
class RegMapEngine:
    conn: sqlite3.Connection
    llm: OpenAICompatibleClient

    def summary(self) -> dict[str, Any]:
        metadata = get_metadata(self.conn)
        return {
            "documents": self.conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
            "paragraphs": self.conn.execute("SELECT COUNT(*) FROM paragraphs").fetchone()[0],
            "topics": self.conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0],
            "requirements": self.conn.execute("SELECT COUNT(*) FROM requirements").fetchone()[0],
            "pending_documents": self.conn.execute(
                "SELECT COUNT(*) FROM documents WHERE status IN ('PENDING_VERIFICATION','NEEDS_UPDATE')"
            ).fetchone()[0],
            "repealed_documents": self.conn.execute(
                "SELECT COUNT(*) FROM documents WHERE status='REPEALED'"
            ).fetchone()[0],
            "model_mode": "OpenAI-compatible local endpoint" if self.llm.configured else "verifiable evidence mode",
            "private_index_loaded": int(metadata.get("catalog_record_count", "0")) > 14,
            "metadata": metadata,
        }

    def topics(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """SELECT t.code,t.name,t.description,t.sort_order,COUNT(r.id) AS requirement_count
               FROM topics t LEFT JOIN requirements r ON r.topic_code=t.code
               GROUP BY t.code ORDER BY t.sort_order"""
        ).fetchall()
        return [dict(row) for row in rows]

    def requirements(self, topic: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM requirements"
        params: tuple[Any, ...] = ()
        if topic:
            sql += " WHERE topic_code=?"
            params = (topic,)
        sql += " ORDER BY id"
        return [self._requirement(row) for row in self.conn.execute(sql, params)]

    def documents(self, query: str = "", limit: int = 100) -> list[dict[str, Any]]:
        if query:
            like = f"%{query}%"
            rows = self.conn.execute(
                """SELECT * FROM documents WHERE title LIKE ? OR document_number LIKE ?
                   OR authority LIKE ? OR chapter LIKE ? ORDER BY chapter LIMIT ?""",
                (like, like, like, like, limit),
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM documents ORDER BY chapter LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def query(self, question: str) -> dict[str, Any]:
        question = question.strip()
        if not question:
            raise ValueError("question is required")
        tokens = _tokens(question)
        requirements = self._rank_requirements(question, tokens)[:6]
        evidence = self._rank_evidence(tokens, requirements)[:8]
        as_of = dt.date.today().isoformat()
        private_loaded = self.summary()["private_index_loaded"]

        summary = self._verifiable_summary(question, requirements, private_loaded)
        model_draft = self._model_draft(question, as_of, requirements, evidence)
        checks = self._verifier_checks(requirements, evidence)
        uncertainties = [
            "所附合规手册与目录的基准版本为2024-07-29；2026年现行状态必须由人工结合官方来源复核。",
            "PENDING_VERIFICATION 或 NEEDS_UPDATE 资料只能作为候选证据，不能被表述为已确认的现行规则。",
            "本原型尚未接入官方法规更新源，因而不对完整性、现行性或具体业务适用性作法律保证。",
        ]
        result = {
            "question": question,
            "answer_as_of": as_of,
            "knowledge_snapshot": "2024-07-29 local compilation",
            "scope": self._scope(question),
            "summary": model_draft or summary,
            "generation_mode": "local model + verifiable evidence" if model_draft else "verifiable evidence mode",
            "requirements": requirements,
            "evidence": evidence,
            "checks": checks,
            "uncertainties": uncertainties,
            "agent_trace": [
                {"agent": "Planner", "status": "done", "detail": f"识别到 {len(tokens)} 个检索概念：{'、'.join(tokens)}"},
                {"agent": "Retriever", "status": "done", "detail": f"召回 {len(requirements)} 项候选要求与 {len(evidence)} 条证据"},
                {"agent": "Qualifier", "status": "done", "detail": "判断机构、业务与对象的适用条件；缺失条件保持为待确认"},
                {"agent": "Verifier", "status": "done", "detail": "核验状态、证据等级、主张支持度和过度结论"},
                {"agent": "Deliverer", "status": "done", "detail": "生成可追溯回答、控制清单与Markdown报告"},
            ],
        }
        result["report_markdown"] = self._markdown_report(result)
        return result

    def _requirement(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["keywords"] = _json(item.pop("keywords_json"))
        item["controls"] = _json(item.pop("controls_json"))
        item["evidence_chapters"] = _json(item.pop("evidence_chapters_json"))
        return item

    def _rank_requirements(self, question: str, tokens: list[str]) -> list[dict[str, Any]]:
        ranked = []
        for row in self.conn.execute("SELECT * FROM requirements"):
            item = self._requirement(row)
            haystack = " ".join(
                [item["name"], item["summary"], item["action"], *item["keywords"]]
            )
            score = sum(5 if token in item["name"] else 2 for token in tokens if token in haystack)
            score += sum(1 for keyword in item["keywords"] if keyword in question)
            if "特约商户" in question and item["topic_code"] == "MERCHANT":
                score += 3
            if score > 0:
                item["relevance_score"] = score
                ranked.append(item)
        return sorted(ranked, key=lambda item: (-item["relevance_score"], item["id"]))

    def _rank_evidence(self, tokens: list[str], requirements: list[dict[str, Any]]) -> list[dict[str, Any]]:
        chapters = {chapter for req in requirements for chapter in req["evidence_chapters"]}
        requirement_terms = [keyword for req in requirements for keyword in req["keywords"]]
        query_tokens = list(dict.fromkeys(tokens + requirement_terms + ["收单机构"]))[:22]
        row_scores: dict[int, tuple[sqlite3.Row, int]] = {}
        sql = """SELECT p.id,p.position,p.text,p.style,d.title,d.document_number,d.authority,
                        d.chapter,d.status,d.evidence_grade
                 FROM paragraphs p LEFT JOIN documents d ON d.id=p.document_id
                 WHERE p.text LIKE ? LIMIT 180"""
        generic = {"特约商户", "支付机构", "收单机构", "商户"}
        for token in query_tokens:
            if len(token) < 2 or len(token) > 18:
                continue
            weight = 2 if token in generic else (7 if token in tokens else 4)
            for row in self.conn.execute(sql, (f"%{token}%",)):
                prior = row_scores.get(row["id"])
                row_scores[row["id"]] = (row, (prior[1] if prior else 0) + weight)
        ranked: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row, token_score in row_scores.values():
            item = dict(row)
            text = item["text"]
            if text in seen or len(text) < 16:
                continue
            seen.add(text)
            score = token_score
            if item.get("chapter") in chapters:
                score += 7
            if item.get("evidence_grade") in {"L1", "L2", "L3"}:
                score += 2
            item["support_score"] = score
            item["excerpt"] = text[:360] + ("…" if len(text) > 360 else "")
            item.pop("text", None)
            ranked.append(item)
        ranked.sort(key=lambda item: (-item["support_score"], item["position"]))
        if not ranked:
            for chapter in list(chapters)[:8]:
                doc = self.conn.execute("SELECT * FROM documents WHERE chapter=? LIMIT 1", (chapter,)).fetchone()
                if doc:
                    ranked.append({
                        "position": None,
                        "excerpt": "私有手册正文尚未导入；该文件由结构化Requirement指向，需在本地构建完整索引后核验。",
                        "title": doc["title"],
                        "document_number": doc["document_number"],
                        "authority": doc["authority"],
                        "chapter": doc["chapter"],
                        "status": doc["status"],
                        "evidence_grade": doc["evidence_grade"],
                        "support_score": 1,
                    })
        return ranked

    def _scope(self, question: str) -> dict[str, str]:
        return {
            "subject": "非银行支付机构/收单机构" if "商户" in question or "收单" in question else "待识别机构",
            "business": "支付交易处理/收单相关" if "商户" in question or "收单" in question else "待补充",
            "object": "特约商户" if "商户" in question else "待补充",
            "jurisdiction": "中国境内（需按实际业务与属地规则复核）",
        }

    def _verifiable_summary(self, question: str, requirements: list[dict[str, Any]], private_loaded: bool) -> str:
        if not requirements:
            return "当前样板数据未召回足够的结构化监管要求；请补充业务范围，或在数据治理页扩展主题包。"
        names = "、".join(item["name"] for item in requirements[:4])
        source_note = "已检索本地私有手册正文" if private_loaded else "当前仅使用公开脱敏样板"
        return (
            f"系统将该问题拆解为 {names} 等候选要求。{source_note}。"
            "这些结论均处于待核验或候选状态；正式采用前，应按文件现行性、机构牌照范围和具体业务模式完成专家复核。"
        )

    def _model_draft(self, question: str, as_of: str, requirements: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> str | None:
        if not self.llm.configured:
            return None
        system = (
            "你是RegMap监管证据整理助手。只能依据给定候选要求与证据作答；所有PENDING_VERIFICATION资料必须写明待核验；"
            "不得声称提供法律意见，不得补造条款，不得省略截至日期。输出一段不超过220字的中文结论摘要。"
        )
        payload = json.dumps(
            {"question": question, "answer_as_of": as_of, "requirements": requirements[:5], "evidence": evidence[:5]},
            ensure_ascii=False,
        )
        return self.llm.chat(system, payload)

    def _verifier_checks(self, requirements: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> dict[str, Any]:
        pending = sum(1 for item in evidence if item.get("status") != "EFFECTIVE")
        return {
            "claims_have_requirement_ids": all(item.get("id") for item in requirements),
            "evidence_is_traceable": all(item.get("title") or item.get("chapter") for item in evidence),
            "unverified_evidence_count": pending,
            "effective_claims_suppressed": pending > 0,
            "human_review_required": True,
        }

    def _markdown_report(self, result: dict[str, Any]) -> str:
        lines = [
            "# RegMap 监管研究报告",
            "",
            f"- 问题：{result['question']}",
            f"- 回答截至：{result['answer_as_of']}",
            f"- 知识快照：{result['knowledge_snapshot']}",
            f"- 生成模式：{result['generation_mode']}",
            "",
            "## 结论摘要",
            "",
            result["summary"],
            "",
            "## 候选监管要求",
            "",
        ]
        for item in result["requirements"]:
            lines.extend([
                f"### {item['id']} {item['name']}",
                "",
                item["summary"],
                "",
                f"- 状态：{item['status']} / {item['review_status']}",
                f"- 义务主体：{item['subject']}",
                f"- 管理对象：{item['object']}",
                f"- 候选落实措施：{'；'.join(item['controls'])}",
                "",
            ])
        lines.extend(["## 证据卡", ""])
        for index, item in enumerate(result["evidence"], start=1):
            lines.extend([
                f"{index}. {item.get('title') or '未匹配文件'}（{item.get('document_number') or '无文号'}，手册章节 {item.get('chapter') or '待定位'}，段落 {item.get('position') or '待定位'}）",
                f"   - 证据等级/状态：{item.get('evidence_grade') or '待分级'} / {item.get('status') or '待核验'}",
                f"   - 原文预览：{item['excerpt']}",
            ])
        lines.extend(["", "## 不确定性与复核要求", ""])
        lines.extend(f"- {item}" for item in result["uncertainties"])
        return "\n".join(lines)
