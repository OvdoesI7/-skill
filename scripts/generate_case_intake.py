#!/usr/bin/env python3
"""Generate a standalone fill-in case-intake questionnaire (Markdown) from a
completed bazi analysis (or a raw chart), for a client to fill in and return.

Full mode: all 26 verification hooks (A/B/C/D) + all 9 life stages + birth
block + open feedback. Compact mode: curated hooks + common questions + stage
headlines + open feedback. All template rows are neutralized — never render
the raw X/XXXX placeholder verdicts as facts.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import chart
import generate_report

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = ROOT / "knowledge" / "case_intake_template.json"
HOOK_PATH = ROOT / "knowledge" / "verification_hooks.json"
LIFE_PATH = ROOT / "knowledge" / "life_stages.json"

DISCLAIMER = "以上为传统命理推演，属文化解读范畴，不构成医学、法律或财务建议，不代表对未来的确定性预测。"

# Keyword bridge between analysis.verification claims and the 26 hooks. The
# analysis items carry no hook ids, so a keyword match decides whether a hook
# is already covered by a natal claim (dedup), or must be rendered as a
# neutral question.
HOOK_TERMS = {
    "A01": ["兄弟姐妹", "排行", "独生"],
    "A02": ["爸", "妈", "当家", "说了算", "拿主意"],
    "A03": ["家境", "家里条件", "不宽裕", "小时候"],
    "A04": ["身体弱", "慢性病", "身体不好", "父母身体", "部位"],
    "A05": ["搬", "离乡", "离家", "外跑", "迁移"],
    "A06": ["疤", "破相", "伤"],
    "A07": ["视力", "近视", "眼睛"],
    "A08": ["学历", "本科", "大专", "高中", "考"],
    "B01": ["中考", "高考", "关键考", "考试"],
    "B02": ["成绩", "起伏", "滑坡", "突飞"],
    "B03": ["搬家", "转学", "换校"],
    "B04": ["破财", "经济", "家庭财", "家里经济"],
    "B05": ["伤", "病", "住院", "手术"],
    "B06": ["父母", "变故", "分开", "离异"],
    "B07": ["惊险", "落水", "车祸", "大病"],
    "C01": ["换大运", "起运", "运势进入"],
    "C02": ["结婚", "婚龄", "婚期", "机会年"],
    "C03": ["头胎", "子女", "儿", "女"],
    "C04": ["财运转", "发财", "破财", "关键年"],
    "C05": ["离家", "外出", "升学", "迁徙", "外地"],
    "C06": ["健康", "部位", "应期"],
    "D01": ["表面", "老实", "心里门清", "心里有数"],
    "D02": ["认准", "劝不动", "拧"],
    "D03": ["大手大脚", "仗义", "存不住"],
    "D04": ["吃软不吃硬", "要面子", "服软"],
    "D05": ["心事", "往外说", "自己扛"],
}

# Non-exhaustive keyword bridge for stage event_types → analysis.life_stages
# event rows. If a natal event's text mentions the event label, the neutral
# framework row for that event is suppressed (already covered).
STAGE_EVENT_TERMS = {
    "重病/大灾/破相": ["病", "灾", "疤", "破相", "伤"],
    "父母变故（离异/分居/一方常年不在）": ["父母", "离异", "分居", "变故"],
    "搬家/环境变动": ["搬家", "搬", "环境变动", "迁移"],
    "兄弟姐妹增减": ["兄弟", "姐妹", "少了一个", "多了一个"],
    "成绩起伏": ["成绩", "起伏", "滑坡"],
    "关键考试（小升初）": ["考试", "中考", "高考", "升学"],
    "搬家/转学": ["搬", "转学"],
    "离家寄宿": ["住校", "离家", "寄宿"],
    "伤病/童年惊险": ["伤", "病", "惊险"],
    "中考/高考结果": ["中考", "高考", "考试", "学历"],
    "初次离家": ["离家", "外地", "离乡"],
    "恋爱萌芽": ["情愫", "恋爱", "感情"],
    "家运变化": ["家", "父母", "经济"],
    "毕业/择业": ["毕业", "择业", "工作"],
    "恋爱": ["恋爱", "感情", "对象"],
    "离家/异地": ["离家", "外地", "异地"],
    "经济独立/破财": ["赚钱", "破财", "经济"],
    "结婚": ["结婚", "婚"],
    "事业定型": ["事业", "定型", "工作"],
    "置业": ["买房", "置业", "房"],
    "头胎": ["头胎", "儿", "女", "子"],
    "发/破财": ["发财", "破财", "财"],
    "事业升迁/平台": ["升职", "平台", "创业", "转折"],
    "财运高峰或大破": ["财运", "旺", "破财", "大破"],
    "父母病变": ["父母", "病"],
    "健康首坎": ["健康", "坎", "身体"],
    "迁移升级": ["迁居", "城市", "迁移"],
    "财富收成/转折": ["财运", "收", "投资", "转折"],
    "子女升学/婚嫁": ["子女", "升学", "成家"],
    "健康/手术": ["手术", "住院", "健康"],
    "事业换轨道": ["事业", "转行", "二线"],
    "健康大事": ["健康", "坎", "体检", "养护"],
    "子女成家": ["子女", "结婚"],
    "财运回收": ["钱", "置产", "财"],
    "迁徙归乡": ["搬", "老家", "养老"],
    "寿元关口": ["寿元", "关口"],
    "子孙大事": ["子孙", "添孙"],
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def neutral_hook_question(hook: dict) -> str:
    """Client-facing neutral fill-in, never the raw X/XXXX template."""
    category = hook.get("category", "相关事项")
    if hook.get("tier") == "C":
        basis = hook.get("evidence", {}).get("basis", "本地知识库规则")
        verification = hook.get("verification", "由用户核对")
        return (f"请核对窗口“{basis}”，证伪点“{verification}”；"
                "未到窗口可留空，到点后回填。")
    prompt = re.sub(r"X+", "（具体）", hook.get("prompt", ""))
    return f"请核对填写【{category}】：{prompt}"


def neutral_stage_event_question(stage: dict, event: dict) -> str:
    return (f"请核对填写：【{stage['age_range']}·{stage['stage']}】是否发生过"
            f"“{event['event']}”？如有请填年份与经过。")


def claim_covers_hook(claim: str, hook_id: str) -> int:
    """Return number of keyword hits; 0 means no coverage."""
    terms = HOOK_TERMS.get(hook_id, [])
    return sum(1 for term in terms if term in claim)


def natal_event_covers_stage_event(natal_texts: list[str], event_label: str) -> bool:
    terms = STAGE_EVENT_TERMS.get(event_label, [event_label])
    return any(term in text for text in natal_texts for term in terms)


def hour_label(civil_time: str) -> str:
    """'1990-05-15T14:30:00' -> '巳时' (two-hour branch name, 23-24 counts 子)."""
    try:
        hour = int(civil_time[11:13])
    except (ValueError, IndexError):
        return ""
    branches = "子丑寅卯辰巳午未申酉戌亥"
    return branches[(hour + 1) // 2 % 12] + "时"


def birth_values(analysis: dict | None, chart_value: dict | None, args) -> dict:
    values = {
        "solar_date": "", "lunar_date": "", "time": "", "sex": "",
        "birthplace": "", "alive": "在世", "path": "",
    }
    method = (analysis or {}).get("method") or (chart_value or {}).get("_method")
    values["path"] = method if method in {"ziping", "zhenzong", "mangpai"} else ""
    sex = None
    if chart_value is not None:
        values["solar_date"] = chart_value.get("input_civil_time", "")[:10]
        values["time"] = hour_label(chart_value.get("input_civil_time", ""))
        sex = chart_value.get("sex")
    if analysis is not None:
        subject = analysis.get("subject") or {}
        values["sex"] = subject.get("sex", "") or values["sex"]
        sex = subject.get("sex") or sex
        # best-effort: 命主（男·1990-05-15 巳时·北京）
        match = re.search(r"（([男女])·(\d{4}-\d{2}-\d{2})\s*([^·]+?)·([^）]+)）",
                          str(subject.get("name", "")))
        if match:
            sex, solar, time, place = match.groups()
            values["sex"] = sex
            values["solar_date"] = values["solar_date"] or solar
            values["time"] = values["time"] or time.strip()
            values["birthplace"] = place
    if args.datetime and not values["solar_date"]:
        values["solar_date"] = args.datetime[:10]
    if args.sex:
        values["sex"] = args.sex
    if args.birthplace:
        values["birthplace"] = args.birthplace
    values["time"] = values["time"] or ""
    return values


def birth_field_value(field: dict, bv: dict) -> str:
    """Prefill value for one birth field; shared by the Markdown renderer and
    the HTML payload so both stay in sync."""
    source = field.get("prefill_from")
    if source == "input.datetime" and field["key"] == "solar_date":
        return bv["solar_date"]
    if source == "input.datetime":
        return bv["time"]
    if source == "input.sex":
        return bv["sex"]
    if source == "input.birthplace":
        return bv["birthplace"]
    if source == "analysis.method":
        return bv["path"]
    if field["key"] == "lunar_date":
        return "（留空 / 待确认）"
    if field["key"] == "alive":
        return bv["alive"]
    return ""


def verification_rows(analysis: dict | None, hooks: list[dict], include: dict,
                      columns: list[str]) -> list[dict]:
    """Rows for the verification section, grouped by tier (full) or a curated
    hook list (compact). Natal claims render first; uncovered hooks render as
    neutral questions."""
    claims_by_tier: dict[str, list[str]] = {}
    if analysis is not None:
        for item in analysis.get("verification", []):
            claims_by_tier.setdefault(item.get("tier"), []).append(str(item.get("claim", "")))

    tiers = include.get("tiers") or []
    hook_ids = include.get("hook_ids") or []
    if tiers:
        selected = [h for h in hooks if h.get("tier") in tiers]
    elif hook_ids:
        selected = [h for h in hooks if h.get("id") in hook_ids]
    else:
        selected = []

    rows: list[dict] = []
    claimed_used: set[str] = set()
    for hook in selected:
        tier = hook.get("tier")
        candidates = [c for c in claims_by_tier.get(tier, []) if c not in claimed_used]
        best_claim = ""
        best_hits = 0
        for claim in candidates:
            hits = claim_covers_hook(claim, hook["id"])
            if hits > best_hits:
                best_claim, best_hits = claim, hits
        if best_hits > 0:
            claimed_used.add(best_claim)
            rows.append({"id": hook["id"], "tier": tier, "text": best_claim, "natal": True})
        else:
            rows.append({"id": hook["id"], "tier": tier,
                         "text": neutral_hook_question(hook), "natal": False})
    # leftover natal claims that no hook covers
    counter = 1
    for tier in sorted(claims_by_tier, key="ABCD".index):
        for claim in claims_by_tier[tier]:
            if claim in claimed_used:
                continue
            rows.append({"id": f"V-{counter}", "tier": tier, "text": claim, "natal": True})
            counter += 1
    return rows


def stage_rows(analysis: dict | None, stages: list[dict], include: dict) -> list[dict]:
    """Rows for the nine-stage section. Natal verdict/events render first;
    full mode appends neutral framework rows for uncovered event_types;
    compact (headline_only) renders only natal verdicts."""
    natal_by_stage: dict[str, dict] = {}
    if analysis is not None:
        for item in analysis.get("life_stages", []):
            natal_by_stage[item.get("stage_id")] = item

    stage_ids = include.get("stage_ids") or []
    headline_only = bool(include.get("headline_only"))
    if stage_ids:
        selected = [s for s in stages if s.get("id") in stage_ids]
    elif headline_only:
        selected = [s for s in stages if s.get("id") in natal_by_stage]
    else:
        selected = stages

    rows: list[dict] = []
    for stage in selected:
        sid = stage["id"]
        natal = natal_by_stage.get(sid)
        if natal is not None:
            rows.append({"id": f"{sid}-verdict", "stage_id": sid,
                         "text": str(natal.get("verdict", "")), "natal": True})
            if headline_only:
                continue
            natal_texts = [str(natal.get("verdict", ""))]
            for index, event in enumerate(natal.get("events", [])):
                text = str(event.get("text", ""))
                rows.append({"id": f"{sid}-event-{index + 1}", "stage_id": sid,
                             "text": text, "natal": True})
                natal_texts.append(text)
            for event in stage.get("event_types", []):
                if natal_event_covers_stage_event(natal_texts, event.get("event", "")):
                    continue
                rows.append({"id": f"{sid}-fw-{event.get('hook_ref', 'x')}", "stage_id": sid,
                             "text": neutral_stage_event_question(stage, event), "natal": False})
        else:
            for event in stage.get("event_types", []):
                rows.append({"id": f"{sid}-fw-{event.get('hook_ref', 'x')}", "stage_id": sid,
                             "text": neutral_stage_event_question(stage, event), "natal": False})
    return rows


def common_rows(hook_data: dict, include: dict) -> list[dict]:
    max_items = include.get("max_items")
    questions = hook_data.get("common_questions", [])
    if max_items:
        questions = questions[:max_items]
    return [{"id": f"CQ-{index + 1}", "text": f"请补充反馈：{q['q']}",
             "natal": False} for index, q in enumerate(questions)]


def row_to_table(row: dict, columns: list[str]) -> str:
    match = "是 [ ]　否 [ ]　不确定 [ ]"
    feedback_cell = ""
    feedback = columns[0] if columns else "feedback"
    match_cell = match if "match" in columns else ""
    return (f"| {row['id']} | {row['text']} | {feedback_cell} | {match_cell} |")


def render(template: dict, mode: str, analysis: dict | None, chart_value: dict | None,
           hooks: list[dict], stages: list[dict], hook_data: dict, args) -> str:
    mode_meta = template["modes"][mode]
    columns_cfg = template["columns"]
    sections = template["sections"]
    out: list[str] = []
    out.append(f"# 案例积累提问表（{mode_meta['label']}）")
    out.append(f"> 案例编号：`{args.case_id or '（待归档）'}` ｜ "
               f"生成时间：{datetime.now().isoformat(timespec='seconds')} ｜ "
               "生成脚本：scripts/generate_case_intake.py")
    out.append(f"> {DISCLAIMER}")
    out.append("")
    out.append("## 填写说明")
    out.append("1. 本表由命理师完成分析后生成，请在“反馈 / 实际情况”列如实填写真实情况；不清楚写“不确定”。")
    out.append("2. 每条勾选“吻合?：是 / 否 / 不确定”。")
    out.append("3. 过去事件按记忆核对；C档未来应期可先留空、到点后回填。")
    out.append("4. 反馈只作案例记录，不会改动已给出的断语，也不作为准确率宣传。")
    out.append("5. 健康类内容仅作传统文化提示，不替代医学意见。")
    out.append("6. 出生资料如有误请直接改正。")
    out.append("")

    bv = birth_values(analysis, chart_value, args)

    for section_key in mode_meta["sections"]:
        section = sections[section_key]
        out.append(f"## {section['title']}")
        out.append(f"> {section['instruction']}")
        if section["type"] == "fields":
            out.append("| 项目 | 记录 | 如有误请改正 |")
            out.append("|------|------|--------------|")
            for field in section["fields"]:
                value = birth_field_value(field, bv)
                out.append(f"| {field['label']} | {value or '（待补）'} |  |")
        elif section["type"] == "hooks":
            columns = section.get("columns", ["feedback", "match"])
            rows = verification_rows(analysis, hooks, section["include"][mode], columns)
            by_tier = {}
            for row in rows:
                by_tier.setdefault(row["tier"], []).append(row)
            for index, tier in enumerate(sorted(by_tier, key="ABCD".index)):
                tier_meta = hook_data["tiers"].get(tier, {})
                out.append(f"### 核对清单 · {tier}档（{tier_meta.get('name', tier)}）")
                out.append(f"> 核对方式：{tier_meta.get('verification', '')}")
                out.append("| 编号 | 断语 / 核对问题 | 反馈 / 实际情况 | 吻合? |")
                out.append("|------|-----------------|-----------------|-------|")
                for row in by_tier[tier]:
                    out.append(row_to_table(row, columns))
        elif section["type"] == "common_questions":
            rows = common_rows(hook_data, section["include"][mode])
            out.append("| 编号 | 问题 | 反馈 / 实际情况 | 吻合? |")
            out.append("|------|------|-----------------|-------|")
            for row in rows:
                out.append(row_to_table(row, ["feedback", "match"]))
        elif section["type"] == "stages":
            columns = section.get("columns", ["feedback", "match"])
            rows = stage_rows(analysis, stages, section["include"][mode])
            by_stage = {}
            for row in rows:
                by_stage.setdefault(row["stage_id"], []).append(row)
            stage_map = {s["id"]: s for s in stages}
            out.append("| 编号 | 断语 / 核对问题 | 反馈 / 实际情况 | 吻合? |")
            out.append("|------|-----------------|-----------------|-------|")
            for sid in sorted(by_stage, key=lambda x: int(x[1:])):
                for row in by_stage[sid]:
                    out.append(row_to_table(row, columns))
                stage = stage_map.get(sid)
                if stage is not None and stage.get("note"):
                    out.append(f"| _注_ | {stage['note']} |  |  |")
        out.append("")

    out.append("---")
    out.append("> 填好后请原样发回；命理师将归档到 database/cases_user.json"
               "（独立数据集，不影响既有案例库）。")
    return "\n".join(out) + "\n"


INSTRUCTIONS = [
    "本表由命理师完成分析后生成，请在“反馈 / 实际情况”列如实填写真实情况；不清楚写“不确定”。",
    "每条勾选“吻合?：是 / 否 / 不确定”。",
    "过去事件按记忆核对；C档未来应期可先留空、到点后回填。",
    "反馈只作案例记录，不会改动已给出的断语，也不作为准确率宣传。",
    "健康类内容仅作传统文化提示，不替代医学意见。",
    "出生资料如有误请直接改正。",
]


def build_payload(template: dict, mode: str, analysis: dict | None, chart_value: dict | None,
                  hooks: list[dict], stages: list[dict], hook_data: dict, args) -> dict:
    """Bundle the rendered rows (same data as the Markdown renderer) into the
    JSON payload consumed by assets/intake_template.html."""
    mode_meta = template["modes"][mode]
    sections = template["sections"]
    columns = template["columns"]
    bv = birth_values(analysis, chart_value, args)
    stage_map = {s["id"]: s for s in stages}

    payload_sections: list[dict] = []
    for key in mode_meta["sections"]:
        section = sections[key]
        stype = section["type"]
        if stype == "fields":
            continue  # birth / open rendered separately
        entry: dict = {"title": section["title"], "instruction": section["instruction"]}
        if stype == "hooks":
            include = section["include"][mode]
            rows = verification_rows(analysis, hooks, include, section.get("columns", ["feedback", "match"]))
            by_tier: dict[str, list[dict]] = {}
            for row in rows:
                by_tier.setdefault(row["tier"], []).append(row)
            entry["groups"] = []
            for tier in sorted(by_tier, key="ABCD".index):
                meta = hook_data["tiers"].get(tier, {})
                entry["groups"].append({
                    "header": f"核对清单 · {tier}档（{meta.get('name', tier)}）",
                    "hint": meta.get("verification", ""),
                    "rows": [{"id": r["id"], "text": r["text"], "natal": bool(r.get("natal"))}
                             for r in by_tier[tier]],
                })
        elif stype == "common_questions":
            rows = common_rows(hook_data, section["include"][mode])
            entry["rows"] = [{"id": r["id"], "text": r["text"], "natal": False} for r in rows]
        elif stype == "stages":
            include = section["include"][mode]
            rows = stage_rows(analysis, stages, include)
            by_stage: dict[str, list[dict]] = {}
            for row in rows:
                by_stage.setdefault(row["stage_id"], []).append(row)
            entry["groups"] = []
            for sid in sorted(by_stage, key=lambda x: int(x[1:])):
                stage = stage_map.get(sid) or {}
                entry["groups"].append({
                    "header": f"{sid} · {stage.get('age_range', '')}·{stage.get('stage', '')}",
                    "rows": [{"id": r["id"], "text": r["text"], "natal": bool(r.get("natal"))}
                             for r in by_stage[sid]],
                    "note": stage.get("note", ""),
                })
        payload_sections.append(entry)

    return {
        "meta": {
            "case_id": args.case_id or "（待归档）",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "mode_label": mode_meta["label"],
            "disclaimer": DISCLAIMER,
            "instructions": INSTRUCTIONS,
        },
        "birth": {
            "title": sections["birth"]["title"],
            "instruction": sections["birth"]["instruction"],
            "fields": [{"key": f["key"], "label": f["label"], "value": birth_field_value(f, bv)}
                       for f in sections["birth"]["fields"]],
        },
        "columns": {
            "feedback_label": columns["feedback"]["label"],
            "match_label": columns["match"]["label"],
            "match_options": columns["match"]["options"],
        },
        "sections": payload_sections,
        "open": {
            "title": sections["open"]["title"],
            "instruction": sections["open"]["instruction"],
            "label": sections["open"]["fields"][0]["label"],
        },
    }


def render_html(payload: dict) -> str:
    template = (ROOT / "assets" / "intake_template.html").read_text(encoding="utf-8")
    injected = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return template.replace("__INTAKE_JSON__", injected)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis-json", type=Path, help="已完成的 v2.1 分析 JSON")
    parser.add_argument("--mode", required=True, choices=["full", "compact"])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--datetime", help="本地时间，例如 1990-05-15T14:30:00")
    parser.add_argument("--utc-offset", type=int, default=8)
    parser.add_argument("--longitude", type=float, help="出生地经度；提供后校正真太阳时")
    parser.add_argument("--sex", choices=["男", "女"])
    parser.add_argument("--birthplace", help="出生地省份城市")
    parser.add_argument("--title", help="自定义标题")
    parser.add_argument("--case-id", help="案例编号，如 user-1990-05-15-001")
    parser.add_argument("--format", choices=["md", "html"],
                        help="输出格式；默认按 --output 后缀判断（.html→html，否则 md）")
    args = parser.parse_args()

    if args.analysis_json is None and args.datetime is None:
        parser.error("either --analysis-json or --datetime is required")
    if args.analysis_json is not None and not args.analysis_json.is_file():
        parser.error(f"analysis JSON not found: {args.analysis_json}")

    template = load_json(TEMPLATE_PATH)
    hook_data = load_json(HOOK_PATH)
    life_data = load_json(LIFE_PATH)
    if args.mode not in template["modes"]:
        parser.error(f"unknown mode: {args.mode}")

    analysis = None
    chart_value = None
    if args.analysis_json is not None:
        analysis = json.loads(args.analysis_json.read_text(encoding="utf-8"))
        subject_sex = (analysis.get("subject") or {}).get("sex")
        generate_report.validate_full_analysis(analysis, subject_sex)
        if args.datetime:
            dt = datetime.fromisoformat(args.datetime)
            chart_value = chart.chart(dt, offset=args.utc_offset, longitude=args.longitude,
                                      sex=args.sex or subject_sex)
            chart_value["sex"] = args.sex or subject_sex
            chart_value["_method"] = analysis.get("method")
    else:
        dt = datetime.fromisoformat(args.datetime)
        chart_value = chart.chart(dt, offset=args.utc_offset, longitude=args.longitude, sex=args.sex)
        chart_value["sex"] = args.sex
        chart_value["_method"] = None

    hooks = hook_data.get("hooks", [])
    stages = life_data.get("stages", [])
    if args.format is None:
        args.format = "html" if args.output and str(args.output).endswith(".html") else "md"
    if args.format == "html":
        payload = build_payload(template, args.mode, analysis, chart_value,
                                hooks, stages, hook_data, args)
        text = render_html(payload)
    else:
        text = render(template, args.mode, analysis, chart_value, hooks, stages, hook_data, args)

    if args.output is None:
        stem = chart_value["input_civil_time"][:10] if chart_value else "case"
        output = ROOT / "intake" / f"{stem}-{args.mode}.{args.format}"
    else:
        output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    print(f"Intake questionnaire written: {output} ({args.format})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
