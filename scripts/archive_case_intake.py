#!/usr/bin/env python3
"""Archive a filled-in case-intake record into the independent cases_user.json.

The skill drafts a structured single-case JSON (intake/<date>.record.json) from
the returned questionnaire; this script does the mechanical, testable part:
schema check against protocol.json, id dedup, sensitive scan, append, sort,
atomic write. It never touches cases.json / cases_mangpai.json /
cases_normalized.json — only the --output file.

Optional --filled-md does a best-effort parse of the returned Markdown and
prints a DRAFT record (still requires the skill to verify before archiving).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from audit_release import SENSITIVE  # noqa: E402

MISMATCH_WORDS = ("不对", "不准", "不是", "未应", "没有")
MARK_RE = r"(?:[xX√✓]|[是][xX√✓]?)"
BIRTH_KEYS = {"solar_date": "阳历生日", "time": "出生时辰", "sex": "性别",
              "birthplace": "出生地", "alive": "在世状态", "path": "采用路径"}


def load_protocol() -> dict:
    path = ROOT / "knowledge" / "protocol.json"
    return json.loads(path.read_text(encoding="utf-8"))


def derive_status(feedback: list[str]) -> str:
    """Reuse build_case_index mismatch-word logic."""
    if not feedback:
        return "no_feedback"
    if any(word in item for item in feedback for word in MISMATCH_WORDS):
        return "reported_mismatch"
    return "reported_match"


def scan_sensitive(record: dict) -> list[str]:
    text = json.dumps(record, ensure_ascii=False)
    return [label for label, pattern in SENSITIVE.items() if pattern.search(text)]


def validate(record: dict, existing_ids: set[str], protocol: dict) -> list[str]:
    errors: list[str] = []
    contract = protocol["case_contract"]
    vocab = protocol["vocabularies"]
    for key in contract["required"]:
        if key not in record:
            errors.append(f"missing case_contract field: {key}")
    if "source" in record:
        for key in contract["source_required"]:
            if key not in record["source"]:
                errors.append(f"missing source field: {key}")
    if "chart" in record:
        for key in contract["chart_required"]:
            if key not in record["chart"]:
                errors.append(f"missing chart field: {key}")
    cid = record.get("id")
    if cid in existing_ids:
        errors.append(f"duplicate case id: {cid}")
    if record.get("method") not in vocab["methods"]:
        errors.append(f"method not in vocab: {record.get('method')}")
    for i, claim in enumerate(record.get("claims", [])):
        for key in contract["claim_required"]:
            if key not in claim:
                errors.append(f"claim[{i}] missing: {key}")
        if claim.get("confidence") not in vocab["confidence"]:
            errors.append(f"claim[{i}] confidence not in vocab: {claim.get('confidence')}")
        if claim.get("feedback_status") not in vocab["feedback_status"]:
            errors.append(f"claim[{i}] feedback_status not in vocab")
        if "反馈" in claim.get("prediction_before_feedback", ""):
            errors.append(f"claim[{i}] prediction_before_feedback contains 反馈")
        for ev in claim.get("evidence", []):
            if ev.get("type") not in vocab["evidence_type"]:
                errors.append(f"claim[{i}] evidence.type not in vocab: {ev.get('type')}")
    for label in scan_sensitive(record):
        errors.append(f"SENSITIVE: {label}")
    return errors


def atomic_write(value: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _parse_cells(row: str) -> list[str]:
    """Split a markdown table row; drop the leading/trailing pipes but keep
    interior empty columns so column positions stay aligned."""
    parts = [part.strip() for part in row.split("|")]
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return parts


def parse_filled_md(path: Path) -> dict:
    """Best-effort parse of a returned questionnaire. DRAFT only."""
    birth: dict[str, str] = {}
    rows: list[dict] = []
    open_feedback = ""
    section = ""
    marks = ("x", "X", "√", "✓")
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            section = stripped.lstrip("# ").strip()
            continue
        if not stripped.startswith("|"):
            continue
        cells = _parse_cells(stripped)
        if not cells:
            continue
        if section.startswith("出生资料"):
            if cells[0] in BIRTH_KEYS.values():
                value = cells[1] if len(cells) > 1 else ""
                if value not in ("（待补）", ""):
                    birth[cells[0]] = value
        elif section.startswith("开放式反馈"):
            if cells[0] == "其他大事 / 反馈" and len(cells) > 1:
                open_feedback = cells[1]
        else:  # 核对清单 / 九阶段大事核对 / 常问问题补充反馈
            cid, question = cells[0], cells[1]
            if cid.startswith("_") or cid == "编号" or set(cid) == {"-"}:
                continue
            feedback = cells[2] if len(cells) > 2 else ""
            match_col = cells[3] if len(cells) > 3 else ""
            match = next((opt for opt in ("是", "否", "不确定")
                          if any(f"{opt} [{m}]" in match_col for m in marks)), "")
            if feedback or match:
                rows.append({"id": cid, "question": question,
                             "feedback": feedback, "match": match})
    return {"_draft": True, "birth": birth, "rows": rows, "open_feedback": open_feedback}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path,
                        help="结构化单例记录 JSON（skill 起草）")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "database" / "cases_user.json",
                        help="独立积累数据集（默认 database/cases_user.json）")
    parser.add_argument("--filled-md", type=Path, default=None,
                        help="客户回传的填写表 Markdown：只做 DRAFT 解析并打印，不写库")
    args = parser.parse_args()

    if args.filled_md is not None:
        draft = parse_filled_md(args.filled_md)
        print("DRAFT（仅解析打印，归档前须 skill 复核整理为 record.json）:")
        print(json.dumps(draft, ensure_ascii=False, indent=2))
        return 0

    if args.record is None:
        parser.error("需要 --record 或 --filled-md")

    protocol = load_protocol()
    record = json.loads(args.record.read_text(encoding="utf-8"))

    existing: dict = {"name": "用户反馈案例积累（独立数据集）",
                      "schema_version": "1.0.0", "cases": []}
    if args.output.is_file():
        existing = json.loads(args.output.read_text(encoding="utf-8"))
    existing_ids = {case.get("id") for case in existing.get("cases", [])}

    errors = validate(record, existing_ids, protocol)
    if errors:
        print("Archive refused:")
        for error in errors:
            print(f"- {error}")
        return 1

    existing["cases"].append(record)
    existing["cases"].sort(key=lambda case: case["id"])
    atomic_write(existing, args.output)
    print(f"Archived {record['id']} -> {args.output} "
          f"({len(existing['cases'])} user cases total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
