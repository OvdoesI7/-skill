#!/usr/bin/env python3
"""Build a lossless, normalized index without modifying source case files."""
from __future__ import annotations

import argparse
import json
import re
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    ("ziping", ROOT / "database" / "cases.json"),
    ("mangpai", ROOT / "database" / "cases_mangpai.json"),
)
FEEDBACK = re.compile(r"[（(]反馈[:：](.*?)[）)]")
YEAR = re.compile(r"(?<!\d)(?:1[89]|20)\d{2}(?!\d)")


def split_feedback(text: str) -> tuple[str, list[str], str]:
    feedback = [item.strip() for item in FEEDBACK.findall(text)]
    prediction = FEEDBACK.sub("", text).strip()
    if not feedback:
        return prediction, [], "no_feedback"
    mismatch_words = ("不对", "不准", "不是", "未应", "没有")
    status = "reported_mismatch" if any(
        word in item for item in feedback for word in mismatch_words
    ) else "reported_match"
    return prediction, feedback, status


def split_triggers(case: dict) -> list[str]:
    text = case.get("盲派要点") or case.get("分析") or ""
    return [part.strip() for part in re.split(r"[;；]", text) if part.strip()]


def normalize_case(method: str, dataset: str, case: dict) -> dict:
    raw_claim = case.get("关键断语") or case.get("结论") or ""
    prediction, feedback, status = split_feedback(raw_claim)
    pillars = str(case.get("八字", "")).split()
    source_type = "classical_text" if "渊海子平" in str(case.get("来源", "")) else "modern_text"
    evidence_type = source_type if method == "ziping" else "case_derived"
    return {
        "id": f"{method}-{int(case['id']):03d}",
        "schema_version": "1.0.0",
        "source": {
            "dataset": dataset,
            "label": case.get("来源", "来源未注明"),
            "source_type": source_type,
        },
        "chart": {
            "pillars": pillars,
            "sex": case.get("性别"),
            "dayun_raw": case.get("大运"),
            "xunkong_raw": case.get("空亡"),
        },
        "method": method,
        "claims": [{
            "topic": case.get("类别", "综合"),
            "prediction_before_feedback": prediction,
            "feedback_after_prediction": feedback,
            "feedback_status": status,
            "triggers": split_triggers(case),
            "event_years": sorted(set(YEAR.findall(raw_claim))),
            "evidence": [{"type": evidence_type, "ref": case.get("来源", dataset)}],
            "confidence": "low" if evidence_type == "case_derived" else "medium",
        }],
        "raw_record": deepcopy(case),
    }


def build() -> dict:
    cases = []
    source_counts = {}
    for method, path in SOURCES:
        data = json.loads(path.read_text(encoding="utf-8"))
        source_counts[path.name] = len(data["cases"])
        cases.extend(normalize_case(method, path.name, case) for case in data["cases"])
    return {
        "name": "八字命例无损规范化索引",
        "schema_version": "1.0.0",
        "source_counts": source_counts,
        "total": len(cases),
        "cases": cases,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "database" / "cases_normalized.json")
    args = parser.parse_args()
    value = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    print(f"Built {value['total']} normalized cases: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
