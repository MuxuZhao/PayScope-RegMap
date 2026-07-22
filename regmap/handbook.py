from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}
W = f"{{{W_NS}}}"


@dataclass(slots=True)
class HandbookParagraph:
    position: int
    style: str
    text: str
    document_id: int | None = None


def _styles(archive: zipfile.ZipFile) -> dict[str, str]:
    root = ET.fromstring(archive.read("word/styles.xml"))
    result: dict[str, str] = {}
    for style in root.findall("w:style", NS):
        style_id = style.attrib.get(f"{W}styleId", "")
        name = style.find("w:name", NS)
        result[style_id] = name.attrib.get(f"{W}val", style_id) if name is not None else style_id
    return result


def iter_paragraphs(path: str | Path) -> Iterable[HandbookParagraph]:
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        styles = _styles(archive)
        with archive.open("word/document.xml") as stream:
            position = 0
            for event, element in ET.iterparse(stream, events=("end",)):
                if element.tag != f"{W}p":
                    continue
                text = "".join(node.text or "" for node in element.iter(f"{W}t")).strip()
                if text:
                    style_node = element.find("w:pPr/w:pStyle", NS)
                    style_id = style_node.attrib.get(f"{W}val", "") if style_node is not None else ""
                    yield HandbookParagraph(position, styles.get(style_id, style_id), text)
                position += 1
                element.clear()


def normalize_title(text: str) -> str:
    normalized = re.sub(r"[^0-9A-Za-z\u3400-\u9fff]", "", text).lower()
    authority_prefixes = (
        "中华人民共和国国务院办公厅", "中华人民共和国国务院", "国务院办公厅", "国务院",
        "中国人民银行办公厅", "中国人民银行", "中国支付清算协会",
        "国家外汇管理局", "国家互联网信息办公室",
    )
    for prefix in authority_prefixes:
        compact = re.sub(r"[^0-9A-Za-z\u3400-\u9fff]", "", prefix).lower()
        if normalized.startswith(compact):
            normalized = normalized[len(compact):]
            break
    return normalized


def match_document_heading(text: str, style: str, candidates: list[tuple[int, str]]) -> int | None:
    lower_style = style.lower()
    if lower_style.startswith("toc") or len(text) > 180:
        return None
    if not (lower_style.startswith("heading") or "标题" in style):
        return None
    normalized = normalize_title(text)
    if len(normalized) < 7:
        return None
    best: tuple[int, int] | None = None
    for document_id, normalized_title in candidates:
        if len(normalized_title) < 7:
            continue
        if normalized_title in normalized or normalized in normalized_title:
            score = min(len(normalized_title), len(normalized))
            if best is None or score > best[0]:
                best = (score, document_id)
    return best[1] if best else None
