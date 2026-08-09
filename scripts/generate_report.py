#!/usr/bin/env python3
"""Generate an offline, self-contained HTML bazi report."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path, PurePosixPath

import chart

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "assets" / "report_template.html"
JIE_PATH = ROOT / "knowledge" / "tiangan_dizhi.json"
LIFE_PATH = ROOT / "knowledge" / "life_stages.json"
HOOK_PATH = ROOT / "knowledge" / "verification_hooks.json"
REPORT_CONTRACT_PATH = ROOT / "knowledge" / "report_contract.json"
SHENSHA_PATH = ROOT / "knowledge" / "shensha.json"
CASE_INDEX_PATH = ROOT / "database" / "cases_normalized.json"

RULE_SOURCES = {
    "annual.branch.clash": "tiangan_dizhi.json#ganzhi_hexing.dizhi_liuchong",
    "annual.branch.combine": "tiangan_dizhi.json#ganzhi_hexing.dizhi_liuhe",
    "annual.branch.harm": "tiangan_dizhi.json#ganzhi_hexing.dizhi_xianghai",
    "annual.branch.repeat": "liunian.json#伏吟",
    "annual.stem.repeat": "liunian.json#伏吟",
    "annual.pillar.repeat": "liunian.json#伏吟",
    "annual.branch.self-punish": "tiangan_dizhi.json#ganzhi_hexing.dizhi_xiangxing.自刑",
    "palace.day.activated": "liuqin.json#liuqin_gongwei.日柱",
    "palace.month.activated": "liuqin.json#liuqin_gongwei.月柱",
    "luck.pillar.same": "liunian.json#岁运并临",
    "luck.branch.clash": "liunian.json#岁运合冲",
    "luck.branch.combine": "liunian.json#岁运合冲",
}
RULE_WEIGHTS = {
    "annual.branch.clash": 18, "annual.branch.combine": 10,
    "annual.branch.harm": 8, "annual.branch.repeat": 12,
    "annual.stem.repeat": 6, "annual.pillar.repeat": 8,
    "annual.branch.self-punish": 6, "palace.day.activated": 4,
    "palace.month.activated": 3, "luck.pillar.same": 16,
    "luck.branch.clash": 8, "luck.branch.combine": 5,
}
VALID_CONFIDENCE = {"high", "medium", "low", "missing"}
VALID_METHODS = {"ziping", "zhenzong", "mangpai"}
VALID_EVIDENCE_TYPES = {"rule", "chart_relation", "case", "classical_text",
                        "modern_text", "community_summary", "case_derived"}
VALID_FEEDBACK = {"no_feedback", "reported_match", "reported_mismatch", "unresolved"}
DOMAIN_KEYS = ("wealth", "career", "relationship", "health")

CASE_TOPIC_CATEGORIES = (
    ("财富结构", ("财", "富", "钱", "破财")),
    ("婚恋关系", ("婚", "妻", "夫", "嫁", "桃花")),
    ("学业与资质", ("学", "考试", "学历", "印绶", "印星")),
    ("六亲与家庭", ("父", "母", "兄弟", "姐妹", "子女", "头胎", "送养")),
    ("健康关注", ("病", "伤", "残", "灾", "手术", "寿")),
    ("迁移与环境变化", ("迁", "远走", "离家", "搬")),
    ("事业与权责", ("事业", "工作", "升职", "官", "杀", "贵")),
    ("格局与旺衰", ("格", "旺", "弱", "从", "刃", "禄", "纯", "专")),
)


def stage_question(stage: dict, event: dict) -> str:
    return (f"请结合当前命盘分析【{stage['age_range']}·{stage['stage']}】的“{event['event']}”是否有命局与岁运依据；"
            "如有，请给出年龄或年份、推导规则、流派和置信度；如无，请明确证据不足，不要套用模板。")


def verification_question(hook: dict) -> str:
    basis = hook.get("evidence", {}).get("basis", "本地知识库规则")
    verification = hook.get("verification", "由用户核对")
    if hook.get("tier") == "C":
        return (f"请依据“{basis}”分析{hook.get('category', '相关事项')}的应期窗口，并说明推导规则；"
                f"证伪点按“{verification}”记录，未到窗口或无法核对时保持 unresolved。")
    return (f"请依据“{basis}”分析{hook.get('category', '相关事项')}是否有本命证据，并给出流派和置信度；"
            f"核对方式为“{verification}”，对不上时记录 unresolved，不要硬套。")


def classify_case_topic(topic: str) -> str | None:
    for category, keywords in CASE_TOPIC_CATEGORIES:
        if any(keyword in topic for keyword in keywords):
            return category
    return None


def build_case_guidance(pillars: list[str]) -> list[dict]:
    """Read only structural/topic fields and emit anonymous questions, never claims."""
    if not CASE_INDEX_PATH.is_file():
        return []
    data = json.loads(CASE_INDEX_PATH.read_text(encoding="utf-8"))
    categories = Counter()
    for case in data.get("cases", []):
        case_pillars = case.get("chart", {}).get("pillars")
        if (not isinstance(case_pillars, list) or len(case_pillars) != 4
                or any(not isinstance(item, str) or len(item) < 2 for item in case_pillars)):
            continue
        similarity = 2 * (case_pillars[2][0] == pillars[2][0])
        similarity += case_pillars[1][1] == pillars[1][1]
        similarity += case_pillars[2][1] == pillars[2][1]
        if similarity < 2:
            continue
        seen = set()
        for claim in case.get("claims", []):
            category = classify_case_topic(str(claim.get("topic", "")))
            if category:
                seen.add(category)
        categories.update(seen)
    result = []
    for category, count in sorted(categories.items(), key=lambda item: (-item[1], item[0])):
        if count < 2 or len(result) >= 6:
            continue
        result.append({
            "category": category,
            "prompt": (f"请核对当前命盘是否具备与“{category}”相关的结构：先列支持与不支持的命局证据，"
                       "再分别标注流派和置信度；案例只能用于提出方向，不得直接套断。"),
            "evidence_type": "case_derived",
            "source": "database/cases_normalized.json#anonymous-aggregate",
            "notice": "案例只用于启发提问，不证明本命具有同一结论。",
        })
    return result


def build_guidance(life: list[dict], hook_data: dict, pillars: list[str], value: dict,
                   analysis: dict | None, dt: datetime, sex: str | None) -> dict:
    stages = [{
        "stage_id": stage["id"],
        "questions": [{"event": event["event"], "watch": event["watch"],
                       "prompt": stage_question(stage, event)}
                      for event in stage["event_types"]],
    } for stage in life]
    verification = [{
        "id": hook["id"], "tier": hook["tier"], "category": hook["category"],
        "basis": hook.get("evidence", {}).get("basis", ""),
        "verification": hook.get("verification", ""),
        "prompt": verification_question(hook),
    } for hook in hook_data.get("hooks", [])]
    common = [{"question": item["q"], "answer_path": item["answer_path"],
               "tier": item["tier"],
               "prompt": (f"请回答“{item['q']}”，按“{item['answer_path']}”查找依据；"
                          "逐条标注流派、置信度和证据，依据不足时明确说明。")}
              for item in hook_data.get("common_questions", [])]
    summary = (analysis or {}).get("summary", {}).get("overall") or "当前报告未提供完整分析摘要。"
    default_question = "请先逐段分析九阶段中有证据的重点，并列出需要我核对的过去事件。"
    prompt = "\n".join((
        "请使用本地 bazi Skill，基于以下已排命盘继续分析。",
        f"出生资料：{dt.isoformat(timespec='seconds')}，性别：{sex or '未提供'}。",
        f"四柱：{' '.join(pillars)}。",
        f"真太阳时：{value.get('true_solar_time') or '未启用或未提供经度'}。",
        f"当前报告摘要：{summary}",
        f"我想继续问：{default_question}",
        "",
        "要求：",
        "1. 子平、真宗子平、盲派分别标注，不静默合并冲突。",
        "2. 每条结论给出 method、confidence、evidence；没有依据就明确缺失。",
        "3. 九阶段逐段核对，模板事件不能当作已发生事实。",
        "4. 案例只能作 case_derived 启发，不能单独证明结论或提高置信度。",
        "5. 预测与反馈分离，不用我的事后反馈改写原断语。",
        "6. 只使用本报告与本地 Skill 知识库，不联网补充命理资料。",
        "7. 健康内容只作传统文化提示，不替代医学意见。",
        "",
        "此网页不会自动发送内容。请由用户自行复制并粘贴到 Claude 继续提问。",
    ))
    return {"stage_questions": stages, "verification_questions": verification,
            "common_questions": common, "case_questions": build_case_guidance(pillars),
            "copy_prompt": prompt}


def validate_evidence(evidence: object, confidence: str, context: str) -> list[dict]:
    if confidence not in VALID_CONFIDENCE:
        raise ValueError(f"{context} has invalid confidence")
    if not isinstance(evidence, list):
        raise ValueError(f"{context} evidence must be a list")
    if not evidence:
        if confidence != "missing":
            raise ValueError(f"{context} empty evidence requires confidence=missing")
        return []
    for item in evidence:
        if not isinstance(item, dict) or item.get("type") not in VALID_EVIDENCE_TYPES:
            raise ValueError(f"{context} has invalid evidence type")
        if not item.get("ref"):
            raise ValueError(f"{context} evidence requires ref")
    return evidence


def validate_claim(claim: object, context: str) -> None:
    if not isinstance(claim, dict) or not isinstance(claim.get("text"), str) or not claim["text"].strip():
        raise ValueError(f"{context} requires non-empty text")
    if claim.get("method") not in VALID_METHODS:
        raise ValueError(f"{context} has invalid method")
    evidence = validate_evidence(claim.get("evidence"), claim.get("confidence"), context)
    for key in ("title", "why", "mechanism"):
        if key in claim and not isinstance(claim[key], str):
            raise ValueError(f"{context} {key} must be a string")
    if "focus" in claim:
        if not isinstance(claim["focus"], list) or not all(isinstance(item, str) for item in claim["focus"]):
            raise ValueError(f"{context} focus must be a string list")
        if claim["focus"] and not evidence:
            raise ValueError(f"{context} focus requires evidence")
    if "age_windows" in claim:
        if not isinstance(claim["age_windows"], list):
            raise ValueError(f"{context} age_windows must be a list")
        if claim["age_windows"] and not evidence:
            raise ValueError(f"{context} age_windows requires evidence")
        for index, window in enumerate(claim["age_windows"]):
            if not isinstance(window, dict):
                raise ValueError(f"{context} age_windows[{index}] must be an object")
            for key in ("ages", "years", "reason"):
                if key in window and not isinstance(window[key], str):
                    raise ValueError(f"{context} age_windows[{index}].{key} must be a string")
    mechanism = claim.get("mechanism", "")
    for word in report_contract()["medical_language_blacklist"]:
        if word in mechanism:
            raise ValueError(f"{context} mechanism contains prohibited medical language: {word}")
    validate_citations(claim.get("citations", []), context)


def validate_citations(citations: object, context: str) -> None:
    rules = report_contract()["citation"]
    if not isinstance(citations, list) or len(citations) > rules["max_per_claim"]:
        raise ValueError(f"{context} has invalid citation count")
    for index, citation in enumerate(citations):
        if not isinstance(citation, dict):
            raise ValueError(f"{context} citation[{index}] must be an object")
        source = citation.get("source")
        if not isinstance(source, str):
            raise ValueError(f"{context} citation[{index}] requires source")
        pure = PurePosixPath(source)
        if pure.is_absolute() or ".." in pure.parts or not pure.parts or pure.parts[0] != "knowledge":
            raise ValueError(f"{context} citation[{index}] source must stay under knowledge/")
        path = ROOT.joinpath(*pure.parts)
        if path.suffix not in rules["allowed_suffixes"] or not path.is_file():
            raise ValueError(f"{context} citation[{index}] source is unavailable")
        if citation.get("source_type") not in rules["allowed_source_types"]:
            raise ValueError(f"{context} citation[{index}] has invalid source_type")
        quote = citation.get("quote")
        if not isinstance(quote, str) or not quote.strip() or len(quote) > rules["max_quote_chars"]:
            raise ValueError(f"{context} citation[{index}] quote is invalid")
        if "locator" in citation and not isinstance(citation["locator"], str):
            raise ValueError(f"{context} citation[{index}] locator must be a string")


def validate_full_analysis(analysis: dict, sex: str | None) -> dict:
    contract = report_contract()
    if analysis.get("schema_version") not in contract["compatible_versions"]:
        raise ValueError("full analysis has incompatible schema_version")
    if analysis.get("method") not in VALID_METHODS:
        raise ValueError("full analysis has invalid method")
    subject = analysis.get("subject")
    if not isinstance(subject, dict) or subject.get("sex") not in {"男", "女"}:
        raise ValueError("full analysis requires subject.sex 男/女")
    if sex is not None and subject["sex"] != sex:
        raise ValueError("subject.sex differs from chart sex")
    summary = analysis.get("summary")
    if not isinstance(summary, dict) or not isinstance(summary.get("overall"), str):
        raise ValueError("full analysis requires summary.overall")
    if summary.get("method") not in VALID_METHODS:
        raise ValueError("summary has invalid method")
    validate_evidence(summary.get("evidence"), summary.get("confidence"), "summary")
    sections = analysis.get("sections")
    if not isinstance(sections, dict):
        raise ValueError("full analysis requires sections")
    missing = set(contract["required_sections"]) - set(sections)
    if missing:
        raise ValueError(f"full analysis missing sections: {sorted(missing)}")
    for name in contract["required_sections"]:
        if not isinstance(sections[name], list):
            raise ValueError(f"section {name} must be a list")
        for index, claim in enumerate(sections[name]):
            validate_claim(claim, f"section {name}[{index}]")
            if "反馈" in claim["text"]:
                raise ValueError(f"section {name}[{index}] leaks feedback")
    for index, item in enumerate(analysis.get("verification", [])):
        if item.get("method") not in VALID_METHODS:
            raise ValueError(f"verification[{index}] has invalid method")
        if item.get("feedback_status") not in VALID_FEEDBACK:
            raise ValueError(f"verification[{index}] has invalid feedback_status")
        if "反馈" in str(item.get("claim", "")):
            raise ValueError(f"verification[{index}] leaks feedback into claim")
        validate_evidence(item.get("evidence"), item.get("confidence"), f"verification[{index}]")
    valid_stages = {f"S{index:02d}" for index in range(1, 10)}
    for index, item in enumerate(analysis.get("life_stages", [])):
        if item.get("stage_id") not in valid_stages or not isinstance(item.get("verdict"), str):
            raise ValueError(f"life_stages[{index}] has invalid stage")
        validate_claim({"text": item["verdict"], **item}, f"life_stages[{index}]")
        for event_index, event in enumerate(item.get("events", [])):
            validate_claim(event, f"life_stages[{index}].events[{event_index}]")
    for index, item in enumerate(analysis.get("annual_notes", [])):
        validate_claim(item, f"annual_notes[{index}]")
        if not isinstance(item.get("year"), int):
            raise ValueError(f"annual_notes[{index}] requires integer year")
        forbidden = {"wealth_activity", "career_activity", "relationship_activity",
                     "health_activity", "open", "high", "low", "close"}
        if forbidden & set(item):
            raise ValueError("AI analysis cannot provide quantitative trend fields")
    validate_structural_facts(analysis.get("structural_facts", {}))
    return contract


def validate_structural_facts(facts: object) -> None:
    if not isinstance(facts, dict):
        raise ValueError("structural_facts must be an object")
    strength = facts.get("day_strength")
    if strength is not None:
        if strength.get("value") not in {"身旺", "身弱", "中和"}:
            raise ValueError("day_strength has invalid value")
        validate_claim({"text": strength["value"], **strength}, "day_strength")
    for key in ("weak_elements", "excessive_elements"):
        values = facts.get(key, [])
        if not isinstance(values, list):
            raise ValueError(f"{key} must be a list")
        for index, item in enumerate(values):
            if item.get("element") not in set(chart.ELEMENTS):
                raise ValueError(f"{key}[{index}] has invalid element")
            validate_claim({"text": item["element"], **item}, f"{key}[{index}]")


@lru_cache(maxsize=1)
def relation_maps() -> tuple[dict[str, str], dict[str, str], dict[str, str], set[str]]:
    data = json.loads(JIE_PATH.read_text(encoding="utf-8"))["ganzhi_hexing"]
    def pairs(key: str) -> dict[str, str]:
        result = {}
        for raw in data[key]:
            chars = re.sub(r"冲|合|害", "", raw)
            if len(chars) == 2:
                result[chars[0]] = chars[1]
                result[chars[1]] = chars[0]
        return result
    self_punish = set(data["dizhi_xiangxing"]["自刑"])
    return pairs("dizhi_liuchong"), pairs("dizhi_liuhe"), pairs("dizhi_xianghai"), self_punish


def annual_pillar(year: int) -> str:
    return chart.JIAZI[(year - 4) % 60]


def dayun_for_year(value: dict, year: int, birth_year: int) -> str | None:
    luck = value.get("dayun")
    if not luck:
        return None
    start = birth_year + luck["start_age"]["decimal_years"]
    index = int((year - start) // 10)
    return luck["pillars"][index] if 0 <= index < len(luck["pillars"]) else None


def score_year(year: int, natal: list[str], dayun: str | None) -> dict:
    clash, combine, harm, self_punish = relation_maps()
    pillar = annual_pillar(year)
    ys, yb = pillar
    rules: list[dict] = []
    score = 20
    day_hit = month_hit = False
    positions = ("年", "月", "日", "时")
    def add(rule_id: str, effect: int, detail: str) -> None:
        nonlocal score
        score += effect
        rules.append({"id": rule_id, "effect": effect, "detail": detail,
                      "source": RULE_SOURCES[rule_id], "evidence_type": "rule"})
    for i, item in enumerate(natal):
        ns, nb = item
        hit = False
        if clash.get(yb) == nb:
            add("annual.branch.clash", 18, f"流年支冲{positions[i]}支{nb}"); hit = True
        if combine.get(yb) == nb:
            add("annual.branch.combine", 10, f"流年支合{positions[i]}支{nb}"); hit = True
        if harm.get(yb) == nb:
            add("annual.branch.harm", 8, f"流年支害{positions[i]}支{nb}"); hit = True
        if yb == nb:
            add("annual.branch.repeat", 12, f"{positions[i]}支伏吟"); hit = True
            if yb in self_punish:
                add("annual.branch.self-punish", 6, f"{yb}自刑")
        if ys == ns:
            add("annual.stem.repeat", 6, f"{positions[i]}干伏吟")
        if pillar == item:
            add("annual.pillar.repeat", 8, f"{positions[i]}柱完全伏吟")
        if hit and i == 2: day_hit = True
        if hit and i == 1: month_hit = True
    if day_hit: add("palace.day.activated", 4, "日柱宫位被引动")
    if month_hit: add("palace.month.activated", 3, "月柱宫位被引动")
    if dayun:
        if pillar == dayun: add("luck.pillar.same", 16, "岁运并临")
        if clash.get(yb) == dayun[1]: add("luck.branch.clash", 8, f"流年支冲大运支{dayun[1]}")
        if combine.get(yb) == dayun[1]: add("luck.branch.combine", 5, f"流年支合大运支{dayun[1]}")
    score = max(0, min(100, score))
    return {"year": year, "age": year, "pillar": pillar, "dayun": dayun,
            "open": None, "close": score, "high": score, "low": score,
            "rules": rules, "metric": "activity_index", "confidence": "medium"}


@lru_cache(maxsize=1)
def punishment_pairs() -> set[tuple[str, str]]:
    data = json.loads(JIE_PATH.read_text(encoding="utf-8"))["ganzhi_hexing"]["dizhi_xiangxing"]
    result = set()
    for values in data.values():
        for raw in values:
            chars = [char for char in raw if char in chart.ZHI]
            if len(chars) == 1:
                result.add((chars[0], chars[0]))
            elif len(chars) >= 2:
                result.add((chars[0], chars[-1]))
    return result


@lru_cache(maxsize=1)
def peach_blossom_branches() -> dict[str, str]:
    formula = json.loads(SHENSHA_PATH.read_text(encoding="utf-8"))["xiongshen"]["咸池（桃花）"]["口诀"]
    result = {}
    for group, target in re.findall(r"([子丑寅卯辰巳午未申酉戌亥]{3})在([子丑寅卯辰巳午未申酉戌亥])", formula):
        for branch in group:
            result[branch] = target
    return result


@lru_cache(maxsize=12)
def branch_element(branch: str) -> str:
    data = json.loads(JIE_PATH.read_text(encoding="utf-8"))["dizhi"]["wuxing"]
    return next(element for element, branches in data.items() if branch in branches)


def stem_element(stem: str) -> str:
    return chart.ELEMENTS[chart.GAN.index(stem) // 2]


@lru_cache(maxsize=1)
def report_contract() -> dict:
    return json.loads(REPORT_CONTRACT_PATH.read_text(encoding="utf-8"))


def analysis_methods(analysis: dict) -> set[str]:
    methods = {analysis["method"]}
    for claims in analysis.get("sections", {}).values():
        methods.update(claim.get("method") for claim in claims)
    return {method for method in methods if method in VALID_METHODS}


def score_life_domains(year: int, value: dict, analysis: dict, birth_year: int) -> dict:
    pillar = annual_pillar(year)
    ys, yb = pillar
    natal = [value[key] for key in ("year", "month", "day", "hour")]
    day_stem = value["day"][0]
    ten_god = chart.ten_god(day_stem, ys)
    dayun = dayun_for_year(value, year, birth_year)
    clash, combine, harm, _ = relation_maps()
    punish = punishment_pairs()
    methods = analysis_methods(analysis)
    scores = {key: 20 for key in DOMAIN_KEYS}
    rules = {key: [] for key in DOMAIN_KEYS}
    seen = set()

    def add(domain: str, rule_id: str, effect: int, detail: str, sources: list[str],
            method: str = "ziping", target: str = "annual") -> None:
        token = (domain, rule_id, target)
        if token in seen:
            return
        seen.add(token)
        scores[domain] = min(100, scores[domain] + effect)
        rules[domain].append({"id": rule_id, "effect": effect, "detail": detail,
                              "target": target, "method": method,
                              "evidence": ([{"type": "rule", "ref": source} for source in sources]
                                           + [{"type": "chart_relation", "ref": detail}])})

    if ten_god in {"正财", "偏财"}:
        add("wealth", "wealth.wealth-star", 18, f"流年天干为{ten_god}",
            ["knowledge/shishen.json#definition"])
    if ten_god in {"食神", "伤官"}:
        add("wealth", "wealth.output-star", 10, f"流年天干为{ten_god}",
            ["knowledge/shishen.json#shishen_shengke"])
        add("career", "career.output-star", 8, f"流年天干为{ten_god}",
            ["knowledge/shishen.json#shishen_xinxi"])
    if ten_god in {"比肩", "劫财"}:
        add("wealth", "wealth.peer-star", 8, f"流年天干为{ten_god}",
            ["knowledge/caiyun.json#caiyun_duanyu"])
    if ten_god in {"正官", "七杀"}:
        add("career", "career.official-star", 18, f"流年天干为{ten_god}",
            ["knowledge/shishen.json#definition"])
    if ten_god in {"正印", "偏印"}:
        add("career", "career.resource-star", 10, f"流年天干为{ten_god}",
            ["knowledge/shishen.json#definition"])

    spouse_gods = {"正财", "偏财"} if analysis["subject"]["sex"] == "男" else {"正官", "七杀"}
    if ten_god in spouse_gods:
        add("relationship", "relationship.spouse-star", 18, f"流年天干引动配偶星{ten_god}",
            ["knowledge/liuqin.json#liuqin_xingwei"])

    def relations(branch: str, natal_branch: str) -> set[str]:
        found = set()
        if clash.get(branch) == natal_branch: found.add("冲")
        if combine.get(branch) == natal_branch: found.add("合")
        if harm.get(branch) == natal_branch: found.add("害")
        if (branch, natal_branch) in punish or (natal_branch, branch) in punish: found.add("刑")
        if branch == natal_branch: found.add("伏吟")
        return found

    month_rel = relations(yb, value["month"][1])
    if month_rel:
        add("career", "career.month-palace", 15, f"流年支与月支发生{'/'.join(sorted(month_rel))}",
            ["knowledge/liuqin.json#liuqin_gongwei"], target="month")
    day_rel = relations(yb, value["day"][1])
    if day_rel:
        add("relationship", "relationship.day-palace", 18, f"流年支与日支发生{'/'.join(sorted(day_rel))}",
            ["knowledge/liuqin.json#liuqin_gongwei"], target="day")

    peach = peach_blossom_branches()
    peach_targets = {peach.get(value["year"][1]), peach.get(value["day"][1])} - {None}
    if yb in peach_targets:
        add("relationship", "relationship.peach-blossom", 10, f"流年支{yb}引动桃花",
            ["knowledge/shensha.json#xiongshen.咸池（桃花）"])

    for position, natal_pillar in zip(("year", "month", "day", "hour"), natal):
        nb = natal_pillar[1]
        if clash.get(yb) == nb:
            add("health", "health.clash", 10, f"流年支冲{position}支{nb}",
                ["knowledge/tiangan_dizhi.json#ganzhi_hexing.dizhi_liuchong"], target=position)
        if harm.get(yb) == nb:
            add("health", "health.harm", 6, f"流年支害{position}支{nb}",
                ["knowledge/tiangan_dizhi.json#ganzhi_hexing.dizhi_xianghai"], target=position)
        if (yb, nb) in punish or (nb, yb) in punish:
            add("health", "health.punishment", 8, f"流年支与{position}支构成刑",
                ["knowledge/tiangan_dizhi.json#ganzhi_hexing.dizhi_xiangxing"], target=position)
        if position in {"day", "hour"} and pillar == natal_pillar:
            add("health", "health.repeat", 10, f"流年与{position}柱伏吟",
                ["knowledge/liunian.json#liunian_koujue"], target=position)

    facts = analysis.get("structural_facts", {})
    weak = {item["element"] for item in facts.get("weak_elements", []) if item.get("confidence") != "missing"}
    excessive = {item["element"] for item in facts.get("excessive_elements", []) if item.get("confidence") != "missing"}
    annual_elements = {stem_element(ys), branch_element(yb)}
    overcomes = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
    aggravated = excessive & annual_elements
    aggravated |= {element for element in weak if any(overcomes[a] == element for a in annual_elements)}
    if aggravated:
        refs = ["knowledge/jiankang.json#wuxing_xiangsheng_taiwang"] if aggravated & excessive else []
        if aggravated & weak: refs.append("knowledge/jiankang.json#wuxing_sijue_jibing")
        add("health", "health.element-extreme", 12, f"岁运加剧结构元素：{'/'.join(sorted(aggravated))}", refs)

    wealth_element = chart.ELEMENTS[(chart.GAN.index(day_stem) // 2 + 2) % 5]
    vault = {"水": "辰", "土": "辰", "火": "戌", "金": "丑", "木": "未"}[wealth_element]
    if "mangpai" in methods and any(item[1] == vault for item in natal):
        luck_branch = dayun[1] if dayun else None
        activated = clash.get(yb) == vault or combine.get(yb) == vault
        activated = activated or (luck_branch and (clash.get(luck_branch) == vault or combine.get(luck_branch) == vault))
        if activated:
            add("wealth", "wealth.vault-activated", 16, f"盲派财库{vault}被岁运冲合",
                ["knowledge/mangpai_duanyu.json#muku_gaoji_yunyong.墓库区分",
                 "knowledge/caiyun.json#facai_yingqi"], method="mangpai", target=vault)

    if dayun:
        luck_god = chart.ten_god(day_stem, dayun[0])
        overlap_ref = ["knowledge/liunian.json#dayun_ganzhi_guanxi",
                       "knowledge/liunian.json#liunian_hexing_zongze"]
        if scores["wealth"] > 20 and luck_god in {"正财", "偏财", "食神", "伤官"}:
            add("wealth", "wealth.luck-overlap", 8, f"大运{luck_god}与流年财富规则共同引动", overlap_ref, target=dayun)
        if scores["career"] > 20 and luck_god in {"正官", "七杀", "正印", "偏印", "食神", "伤官"}:
            add("career", "career.luck-overlap", 8, f"大运{luck_god}与流年事业规则共同引动", overlap_ref, target=dayun)
        if scores["relationship"] > 20 and (luck_god in spouse_gods or relations(dayun[1], value["day"][1])):
            add("relationship", "relationship.luck-overlap", 10, "大运再次引动配偶星或夫妻宫",
                ["knowledge/liunian.json#liunian_hexing_zongze",
                 "knowledge/hunyin.json#nanming_liqi" if analysis["subject"]["sex"] == "男" else "knowledge/hunyin.json#nvming_lifu"],
                target=dayun)

    weights = report_contract()["dimension_weights"]
    close = round(sum(scores[key] * weights[key] for key in DOMAIN_KEYS), 2)
    return {"year": year, "pillar": pillar, "dayun": dayun, "dimensions": scores,
            "domain_rules": rules, "close": close, "metric": "life_domain_activity",
            "confidence": "medium"}


def build_life_trend(value: dict, analysis: dict, birth_year: int, years: int) -> list[dict]:
    notes = {item["year"]: item for item in analysis.get("annual_notes", [])}
    result = []
    previous = None
    for year in range(birth_year, birth_year + years):
        item = score_life_domains(year, value, analysis, birth_year)
        item["age"] = year - birth_year
        item["open"] = item["close"] if previous is None else previous
        item["high"] = max(item["open"], item["close"], *item["dimensions"].values())
        item["low"] = min(item["open"], item["close"], *item["dimensions"].values())
        item["summary"] = notes.get(year)
        previous = item["close"]
        result.append(item)
    return result


def build_report(dt: datetime, *, offset: int = 8, longitude: float | None = None,
                 sex: str | None = None, direction: str | None = None,
                 analysis: dict | None = None, years: int = 90) -> dict:
    full_contract = None
    effective_sex = sex
    if analysis and analysis.get("schema_version") in report_contract()["compatible_versions"]:
        full_contract = validate_full_analysis(analysis, sex)
        effective_sex = analysis["subject"]["sex"]
    value = chart.chart(dt, offset=offset, longitude=longitude, sex=effective_sex, direction=direction)
    pillars = [value[k] for k in ("year", "month", "day", "hour")]
    element_counts = {element: 0.0 for element in chart.ELEMENTS}
    for pillar in pillars:
        element_counts[chart.ELEMENTS[chart.GAN.index(pillar[0]) // 2]] += 1
        for stem in chart.HIDDEN_STEMS[pillar[1]]:
            element_counts[chart.ELEMENTS[chart.GAN.index(stem) // 2]] += 0.5
    luck_rows = []
    if value.get("dayun"):
        luck = value["dayun"]
        start = luck["start_age"]["decimal_years"]
        for i, pillar in enumerate(luck["pillars"]):
            luck_rows.append({"pillar": pillar, "start_age": round(start + i * 10, 2),
                              "end_age": round(start + (i + 1) * 10, 2),
                              "start_year": round(dt.year + start + i * 10),
                              "end_year": round(dt.year + start + (i + 1) * 10),
                              "direction": luck["direction"], "evidence_type": "chart_relation"})
    annual = []
    previous = None
    for year in range(dt.year, dt.year + years):
        item = score_year(year, pillars, dayun_for_year(value, year, dt.year))
        item["age"] = year - dt.year
        item["open"] = previous if previous is not None else item["close"]
        span = min(12, len(item["rules"]) * 2)
        item["high"] = min(100, max(item["open"], item["close"]) + span)
        item["low"] = max(0, min(item["open"], item["close"]) - span)
        previous = item["close"]
        annual.append(item)
    life = json.loads(LIFE_PATH.read_text(encoding="utf-8"))["stages"]
    hook_data = json.loads(HOOK_PATH.read_text(encoding="utf-8"))
    hooks = hook_data["hooks"]
    guidance = build_guidance(life, hook_data, pillars, value, analysis, dt, effective_sex)
    report = {"generated_at": datetime.now().isoformat(timespec="seconds"),
              "input": {"datetime": dt.isoformat(timespec="seconds"), "utc_offset": offset,
                        "longitude": longitude, "sex": effective_sex, "direction": direction},
              "chart": value, "pillars": pillars, "element_counts": element_counts,
              "dayun": luck_rows, "life_stages": life, "verification_hooks": hooks,
              "guidance": guidance,
              "annual": annual, "analysis": analysis or {},
              "full_analysis": full_contract is not None,
              "disclaimer": "以上为传统命理规则可视化，属文化解读范畴，不构成医学、法律或财务建议，不代表对未来的确定性预测。"}
    if full_contract:
        report["rule_activity"] = report["annual"]
        report["annual"] = build_life_trend(value, analysis, dt.year, years)
        report["section_labels"] = full_contract["section_labels"]
        report["dimension_weights"] = full_contract["dimension_weights"]
        report["method_labels"] = full_contract["method_labels"]
        return report
    overrides = (analysis or {}).get("annual_overrides", {})
    for item in report["annual"]:
        override = overrides.get(str(item["year"]))
        if isinstance(override, list):
            for candidate in override:
                validate_override(candidate)
            item["overrides"] = override
            item["metric"] = "conflicting_directional_indexes"
            continue
        if override is not None:
            validate_override(override)
            item["default_close"] = item["close"]
            item["close"] = max(0, min(100, int(override["close"])))
            item["metric"] = override.get("metric", "directional_rule_index")
            item["confidence"] = override.get("confidence", "missing")
            item["override"] = override
            span = min(12, len(item["rules"]) * 2)
            item["high"] = min(100, max(item["open"], item["close"]) + span)
            item["low"] = max(0, min(item["open"], item["close"]) - span)
    return report


def validate_override(override: dict) -> None:
    if not isinstance(override, dict):
        raise ValueError("annual override must be an object")
    if not isinstance(override.get("close"), (int, float)):
        raise ValueError("annual override requires numeric close")
    if override.get("confidence") not in VALID_CONFIDENCE:
        raise ValueError("annual override has invalid confidence")
    if override.get("method") not in VALID_METHODS:
        raise ValueError("annual override has invalid method")
    evidence = override.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("annual override requires non-empty evidence")
    types = {item.get("type") for item in evidence}
    if not types <= VALID_EVIDENCE_TYPES:
        raise ValueError("annual override has invalid evidence type")
    if types <= {"case", "case_derived"}:
        raise ValueError("case evidence cannot solely create a directional index")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("datetime", help="本地时间，例如 1990-05-15T14:30:00")
    parser.add_argument("--utc-offset", type=int, default=8)
    parser.add_argument("--longitude", type=float)
    parser.add_argument("--sex", choices=("男", "女"))
    parser.add_argument("--direction", choices=("顺", "逆"))
    parser.add_argument("--analysis-json", type=Path)
    parser.add_argument("--years", type=int, default=90)
    parser.add_argument("--output", type=Path, default=Path("report.html"))
    args = parser.parse_args()
    if args.years < 1 or args.years > 120:
        parser.error("years must be between 1 and 120")
    dt = datetime.fromisoformat(args.datetime)
    analysis = json.loads(args.analysis_json.read_text(encoding="utf-8")) if args.analysis_json else None
    report = build_report(dt, offset=args.utc_offset, longitude=args.longitude, sex=args.sex,
                          direction=args.direction, analysis=analysis, years=args.years)
    template = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    output = template.replace("__REPORT_JSON__", payload)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(output, encoding="utf-8")
    print(f"Report written: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
