from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Iterable


MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"m": MAIN_NS, "r": REL_NS}


def _excel_date(value: Any) -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        try:
            numeric = float(value)
        except ValueError:
            return value
    else:
        numeric = float(value)
    if numeric < 1000:
        return str(value)
    date = dt.datetime(1899, 12, 30) + dt.timedelta(days=numeric)
    return date.date().isoformat()


def _column_index(reference: str) -> int:
    letters = re.match(r"[A-Z]+", reference).group(0)
    value = 0
    for char in letters:
        value = value * 26 + ord(char) - 64
    return value - 1


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return ["".join(node.itertext()) for node in root.findall("m:si", NS)]


def _sheet_targets(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {
        rel.attrib["Id"]: rel.attrib["Target"].lstrip("/")
        for rel in rels.findall(f"{{{PKG_REL_NS}}}Relationship")
    }
    output = []
    for sheet in workbook.find("m:sheets", NS):
        rel_id = sheet.attrib[f"{{{REL_NS}}}id"]
        target = targets[rel_id]
        if not target.startswith("xl/"):
            target = f"xl/{target}"
        output.append((sheet.attrib["name"], target))
    return output


def _cell_value(cell: ET.Element, shared: list[str]) -> Any:
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        inline = cell.find("m:is", NS)
        return "".join(inline.itertext()) if inline is not None else ""
    value_node = cell.find("m:v", NS)
    if value_node is None:
        return None
    raw = value_node.text or ""
    if cell_type == "s":
        return shared[int(raw)]
    if cell_type in {"str", "e"}:
        return raw
    try:
        number = float(raw)
        return int(number) if number.is_integer() else number
    except ValueError:
        return raw


def read_catalog(path: str | Path) -> list[dict[str, Any]]:
    """Read the supplied regulatory catalog with the Python standard library."""
    path = Path(path)
    records: list[dict[str, Any]] = []
    with zipfile.ZipFile(path) as archive:
        shared = _shared_strings(archive)
        for sheet_name, target in _sheet_targets(archive):
            root = ET.fromstring(archive.read(target))
            rows = root.findall(".//m:sheetData/m:row", NS)
            if not rows:
                continue
            grid: list[list[Any]] = []
            for row in rows:
                values: list[Any] = []
                for cell in row.findall("m:c", NS):
                    index = _column_index(cell.attrib["r"])
                    while len(values) <= index:
                        values.append(None)
                    values[index] = _cell_value(cell, shared)
                grid.append(values)
            headers = [str(value).strip() if value is not None else "" for value in grid[0]]
            for row_number, row in enumerate(grid[1:], start=2):
                if not any(value not in (None, "") for value in row):
                    continue
                item = {headers[i]: row[i] if i < len(row) else None for i in range(len(headers)) if headers[i]}
                title = str(item.get("名称") or "").strip()
                if not title:
                    continue
                note = str(item.get("备注") or "").strip()
                if "废止" in note:
                    status = "REPEALED"
                elif "修订" in note:
                    status = "NEEDS_UPDATE"
                else:
                    status = "PENDING_VERIFICATION"
                records.append(
                    {
                        "sheet_name": sheet_name,
                        "source_row": row_number,
                        "document_number": str(item.get("文号") or "").strip(),
                        "title": title,
                        "authority": str(item.get("发文部门") or "").strip(),
                        "publish_date": _excel_date(item.get("发布时间")),
                        "effective_date": _excel_date(item.get("生效时间")),
                        "chapter": str(item.get("章节号") or "").strip(),
                        "note": note,
                        "status": status,
                    }
                )
    return records


def evidence_grade(sheet_name: str) -> str:
    if sheet_name.startswith(("1", "2", "3")):
        return "L1"
    if sheet_name.startswith(("4", "5")):
        return "L2"
    if sheet_name.startswith("7"):
        return "L3"
    if sheet_name.startswith("8"):
        return "L5"
    return "L4"

