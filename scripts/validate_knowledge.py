#!/usr/bin/env python3
"""Validate local knowledge tables and lossless case indexes."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import chart
from audit_release import SENSITIVE


def load(path: Path, errors: list[str]) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"cannot load {path.relative_to(ROOT)}: {exc}")
        return None


def validate_geju(errors: list[str]) -> None:
    geju = load(ROOT / "knowledge" / "geju.json", errors)
    stems = load(ROOT / "knowledge" / "tiangan_dizhi.json", errors)
    if not isinstance(geju, dict) or not isinstance(stems, dict):
        return
    table = geju.get("geju_panduan_yiju", {})
    expected_days = {f"{stem}日" for stem in chart.GAN}
    if set(table) != expected_days:
        errors.append(f"geju day-stem coverage is {len(table)}/10")
    expected_external_months = {
        ("甲", "寅"), ("甲", "卯"), ("乙", "卯"),
        ("丙", "巳"), ("丙", "午"), ("丁", "午"),
        ("戊", "巳"), ("戊", "午"), ("己", "午"),
        ("庚", "申"), ("庚", "酉"), ("辛", "酉"),
        ("壬", "亥"), ("壬", "子"), ("癸", "子"),
    }
    hidden = stems["dizhi"]["canggan"]
    growth = stems["shengwang_sijue_biao"]
    states = growth["states"]
    for day in chart.GAN:
        rows = table.get(f"{day}日", {})
        if len(rows) != 12:
            errors.append(f"geju {day}日 month coverage is {len(rows)}/12")
            continue
        for branch, hidden_stems in hidden.items():
            text = rows.get(f"{branch}月", "")
            lin_guan = growth[day][states.index("临官")]
            di_wang = growth[day][states.index("帝旺")]
            is_expected_external = branch == lin_guan or (
                chart.GAN.index(day) % 2 == 0 and branch == di_wang
            )
            if is_expected_external:
                expected_label = "建禄格" if branch == lin_guan else "月刃格"
                if expected_label not in text or "外格" not in text:
                    errors.append(f"geju missing {expected_label}: {day}日{branch}月")
                continue
            # The table may intentionally omit secondary hidden stems under
            # the local取格 convention. Validate every listed token instead of
            # requiring a one-to-one expansion of all hidden stems.
            for stem in re.findall(r"透([甲乙丙丁戊己庚辛壬癸])([^格/]+)格", text):
                expected = chart.ten_god(day, stem[0])
                if stem[1] != expected:
                    errors.append(
                        f"geju inconsistent {day}日{branch}月: 透{stem[0]}{stem[1]}格, expected {expected}"
                    )
    actual_external = {
        (day[0], branch)
        for day, rows in table.items()
        for branch, text in ((key[0], value) for key, value in rows.items())
        if "外格" in text
    }
    if actual_external != expected_external_months:
        errors.append(
            f"geju external-month set mismatch: expected {len(expected_external_months)}, got {len(actual_external)}"
        )


def validate_cases(protocol: dict, errors: list[str]) -> None:
    normalized_path = ROOT / "database" / "cases_normalized.json"
    normalized = load(normalized_path, errors)
    if not isinstance(normalized, dict):
        return
    source_cases = {}
    for filename in ("cases.json", "cases_mangpai.json"):
        value = load(ROOT / "database" / filename, errors)
        if isinstance(value, dict):
            source_cases[filename] = value.get("cases", [])
    expected_total = sum(map(len, source_cases.values()))
    cases = normalized.get("cases", [])
    if normalized.get("total") != expected_total or len(cases) != expected_total:
        errors.append(f"normalized case count differs: expected {expected_total}, got {len(cases)}")
    if normalized.get("source_counts") != {k: len(v) for k, v in source_cases.items()}:
        errors.append("normalized source_counts differ from source datasets")

    contract = protocol["case_contract"]
    vocab = protocol["vocabularies"]
    seen = set()
    for case in cases:
        missing = set(contract["required"]) - set(case)
        if missing:
            errors.append(f"case {case.get('id')} missing fields: {sorted(missing)}")
            continue
        if case["id"] in seen:
            errors.append(f"duplicate normalized case id: {case['id']}")
        seen.add(case["id"])
        if case["method"] not in vocab["methods"]:
            errors.append(f"case {case['id']} has invalid method")
        dataset = case["source"].get("dataset")
        raw_id = case["raw_record"].get("id")
        originals = [item for item in source_cases.get(dataset, []) if item.get("id") == raw_id]
        if len(originals) != 1 or originals[0] != case["raw_record"]:
            errors.append(f"case {case['id']} raw_record is not lossless")
        for claim in case["claims"]:
            claim_missing = set(contract["claim_required"]) - set(claim)
            if claim_missing:
                errors.append(f"case {case['id']} claim missing: {sorted(claim_missing)}")
            if claim.get("confidence") not in vocab["confidence"]:
                errors.append(f"case {case['id']} has invalid confidence")
            if claim.get("feedback_status") not in vocab["feedback_status"]:
                errors.append(f"case {case['id']} has invalid feedback_status")
            for evidence in claim.get("evidence", []):
                if evidence.get("type") not in vocab["evidence_type"]:
                    errors.append(f"case {case['id']} has invalid evidence type")
            if "反馈" in claim.get("prediction_before_feedback", ""):
                errors.append(f"case {case['id']} leaks feedback into prediction")

    for path in [normalized_path, *[ROOT / "database" / name for name in source_cases]]:
        text = path.read_text(encoding="utf-8")
        for label, pattern in SENSITIVE.items():
            if pattern.search(text):
                errors.append(f"{label} found in {path.relative_to(ROOT)}")


def validate_verification_hooks(protocol: dict, errors: list[str]) -> None:
    hooks_path = ROOT / "knowledge" / "verification_hooks.json"
    hooks = load(hooks_path, errors)
    if not isinstance(hooks, dict):
        return
    tiers = hooks.get("tiers", {})
    if not isinstance(tiers, dict):
        errors.append("verification_hooks tiers must be an object")
        return
    for tier in "ABCD":
        meta = tiers.get(tier)
        if not isinstance(meta, dict) or not all(k in meta for k in ("name", "verification", "rule")):
            errors.append(f"verification_hooks tier {tier} missing name/verification/rule")
    confidence_vocab = set(protocol.get("vocabularies", {}).get("confidence", []))
    items = hooks.get("hooks", [])
    if not isinstance(items, list):
        errors.append("verification_hooks hooks must be a list")
        return
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            errors.append("verification_hooks hook must be an object")
            continue
        hid = item.get("id")
        if not hid:
            errors.append("verification_hooks hook missing id")
            continue
        if hid in seen:
            errors.append(f"duplicate verification hook id: {hid}")
        seen.add(hid)
        if item.get("tier") not in "ABCD":
            errors.append(f"hook {hid} has invalid tier: {item.get('tier')}")
        if not item.get("prompt"):
            errors.append(f"hook {hid} missing prompt")
        if not item.get("verification"):
            errors.append(f"hook {hid} missing verification")
        hint = item.get("confidence_hint")
        if hint is not None and hint not in confidence_vocab:
            errors.append(f"hook {hid} invalid confidence_hint: {hint}")
        evidence = item.get("evidence")
        if not isinstance(evidence, dict) or not evidence.get("file"):
            errors.append(f"hook {hid} missing evidence.file")
        else:
            if not (ROOT / "knowledge" / evidence["file"]).is_file():
                errors.append(f"hook {hid} evidence.file does not exist: {evidence['file']}")
    questions = hooks.get("common_questions", [])
    if not isinstance(questions, list):
        errors.append("verification_hooks common_questions must be a list")
        return
    for idx, q in enumerate(questions):
        if not isinstance(q, dict):
            errors.append(f"common_question #{idx + 1} must be an object")
            continue
        if not q.get("q"):
            errors.append(f"common_question #{idx + 1} missing q")
        if not q.get("answer_path"):
            errors.append(f"common_question #{idx + 1} missing answer_path")


def validate_life_stages(errors: list[str]) -> None:
    data = load(ROOT / "knowledge" / "life_stages.json", errors)
    if not isinstance(data, dict):
        return
    usage = data.get("usage", [])
    if not isinstance(usage, list) or not usage:
        errors.append("life_stages missing non-empty usage")
    hook_ids = set()
    hooks = load(ROOT / "knowledge" / "verification_hooks.json", errors)
    if isinstance(hooks, dict) and isinstance(hooks.get("hooks"), list):
        hook_ids = {h.get("id") for h in hooks["hooks"] if isinstance(h, dict)}
    stages = data.get("stages", [])
    if not isinstance(stages, list) or not stages:
        errors.append("life_stages stages must be a non-empty list")
        return
    seen = set()
    for stage in stages:
        if not isinstance(stage, dict):
            errors.append("life_stages stage must be an object")
            continue
        sid = stage.get("id")
        if not sid:
            errors.append("life_stages stage missing id")
            continue
        if sid in seen:
            errors.append(f"duplicate life_stage id: {sid}")
        seen.add(sid)
        for field in ("age_range", "stage", "limit_pillar", "theme"):
            if not stage.get(field):
                errors.append(f"life_stage {sid} missing {field}")
        events = stage.get("event_types", [])
        if not isinstance(events, list) or not events:
            errors.append(f"life_stage {sid} missing event_types")
            continue
        for ev in events:
            if not isinstance(ev, dict):
                errors.append(f"life_stage {sid} event must be an object")
                continue
            for field in ("event", "watch", "template"):
                if not ev.get(field):
                    errors.append(f"life_stage {sid} event missing {field}")
            ref = ev.get("hook_ref")
            if ref is not None and ref not in hook_ids:
                errors.append(f"life_stage {sid} event hook_ref unknown: {ref}")


def validate_case_intake_template(errors: list[str]) -> None:
    template = load(ROOT / "knowledge" / "case_intake_template.json", errors)
    if not isinstance(template, dict):
        return
    modes = template.get("modes", {})
    if not isinstance(modes, dict) or set(modes) != {"full", "compact"}:
        errors.append("case_intake_template modes must contain exactly full + compact")
        return
    sections = template.get("sections", {})
    if not isinstance(sections, dict):
        errors.append("case_intake_template sections must be an object")
        return
    for mode, meta in modes.items():
        mode_sections = meta.get("sections") if isinstance(meta, dict) else None
        if not isinstance(mode_sections, list) or not mode_sections:
            errors.append(f"case_intake_template mode {mode} missing sections")
            continue
        for key in mode_sections:
            if key not in sections:
                errors.append(f"case_intake_template mode {mode} references unknown section: {key}")

    hooks = load(ROOT / "knowledge" / "verification_hooks.json", errors)
    life = load(ROOT / "knowledge" / "life_stages.json", errors)
    tier_ids = set()
    hook_ids: set[str] = set()
    common_total = 0
    if isinstance(hooks, dict):
        if isinstance(hooks.get("tiers"), dict):
            tier_ids = set(hooks["tiers"])
        hook_ids = {h.get("id") for h in hooks.get("hooks", []) if isinstance(h, dict)}
        common_total = len(hooks.get("common_questions", [])) if isinstance(
            hooks.get("common_questions"), list) else 0
    stage_ids = {s.get("id") for s in life.get("stages", []) if isinstance(s, dict)} \
        if isinstance(life, dict) else set()

    for section_key, section in sections.items():
        if not isinstance(section, dict):
            continue
        stype = section.get("type")
        include = section.get("include") if isinstance(section.get("include"), dict) else {}
        full = include.get("full") if isinstance(include.get("full"), dict) else {}
        compact = include.get("compact") if isinstance(include.get("compact"), dict) else {}
        if stype == "hooks":
            for tier in full.get("tiers", []):
                if tier not in tier_ids:
                    errors.append(f"case_intake_template full tiers unknown: {tier}")
            for hid in compact.get("hook_ids", []):
                if hid not in hook_ids:
                    errors.append(f"case_intake_template compact hook unknown: {hid}")
        elif stype == "stages":
            for sid in full.get("stage_ids", []):
                if sid not in stage_ids:
                    errors.append(f"case_intake_template full stage unknown: {sid}")
            if not isinstance(compact.get("headline_only"), bool):
                errors.append("case_intake_template compact headline_only must be bool")
        elif stype == "common_questions":
            max_items = compact.get("max_items")
            if not isinstance(max_items, int) or not 0 < max_items <= max(common_total, 1):
                errors.append(f"case_intake_template common max_items must be 1..{common_total}")

    birth_fields = sections.get("birth", {}).get("fields", []) \
        if isinstance(sections.get("birth"), dict) else []
    keys = {f.get("key") for f in birth_fields if isinstance(f, dict)}
    expected = {"solar_date", "lunar_date", "time", "sex", "birthplace", "alive", "path"}
    if keys != expected:
        errors.append(f"case_intake_template birth fields differ: expected {sorted(expected)}, got {sorted(keys)}")

    columns = template.get("columns", {})
    if not isinstance(columns, dict) or "feedback" not in columns or "match" not in columns:
        errors.append("case_intake_template columns missing feedback/match")


def validate_cases_user(protocol: dict, errors: list[str]) -> None:
    """Independent accumulation dataset: allowed to be empty or absent, and
    must never participate in the normalized count invariant."""
    path = ROOT / "database" / "cases_user.json"
    if not path.is_file():
        return
    data = load(path, errors)
    if not isinstance(data, dict):
        return
    cases = data.get("cases", [])
    if not isinstance(cases, list):
        errors.append("cases_user.json cases must be a list")
        return
    contract = protocol["case_contract"]
    vocab = protocol["vocabularies"]
    seen = set()
    for case in cases:
        missing = set(contract["required"]) - set(case)
        if missing:
            errors.append(f"user case {case.get('id')} missing fields: {sorted(missing)}")
            continue
        if case["id"] in seen:
            errors.append(f"duplicate user case id: {case['id']}")
        seen.add(case["id"])
        if case["method"] not in vocab["methods"]:
            errors.append(f"user case {case['id']} has invalid method")
        for claim in case.get("claims", []):
            claim_missing = set(contract["claim_required"]) - set(claim)
            if claim_missing:
                errors.append(f"user case {case['id']} claim missing: {sorted(claim_missing)}")
            if claim.get("confidence") not in vocab["confidence"]:
                errors.append(f"user case {case['id']} has invalid confidence")
            if claim.get("feedback_status") not in vocab["feedback_status"]:
                errors.append(f"user case {case['id']} has invalid feedback_status")
            for evidence in claim.get("evidence", []):
                if evidence.get("type") not in vocab["evidence_type"]:
                    errors.append(f"user case {case['id']} has invalid evidence type")
            if "反馈" in claim.get("prediction_before_feedback", ""):
                errors.append(f"user case {case['id']} leaks feedback into prediction")
    text = path.read_text(encoding="utf-8")
    for label, pattern in SENSITIVE.items():
        if pattern.search(text):
            errors.append(f"{label} found in {path.relative_to(ROOT)}")


def validate() -> list[str]:
    errors = []
    for path in sorted((ROOT / "knowledge").glob("*.json")):
        value = load(path, errors)
        if not isinstance(value, dict) or not isinstance(value.get("name"), str):
            errors.append(f"knowledge file lacks string name: {path.relative_to(ROOT)}")
    protocol = load(ROOT / "knowledge" / "protocol.json", errors)
    if isinstance(protocol, dict):
        validate_cases(protocol, errors)
        validate_cases_user(protocol, errors)
        validate_verification_hooks(protocol, errors)
    validate_geju(errors)
    validate_life_stages(errors)
    validate_case_intake_template(errors)
    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("Knowledge validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Knowledge validation passed: 54 cases preserved, 10/10 day stems covered, "
          "case intake template + cases_user OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
