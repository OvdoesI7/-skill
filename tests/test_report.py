import json
import copy
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import generate_report

FULL_ANALYSIS = ROOT / "tests" / "fixtures" / "full_analysis.json"


class ReportTests(unittest.TestCase):
    def test_rule_engine_is_traceable_and_uses_expected_base(self):
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), years=10)
        self.assertEqual(10, len(value["annual"]))
        for item in value["annual"]:
            self.assertGreaterEqual(item["close"], 20)
            self.assertLessEqual(item["close"], 100)
            for rule in item["rules"]:
                self.assertIn(rule["id"], generate_report.RULE_WEIGHTS)
                self.assertEqual("rule", rule["evidence_type"])
                self.assertTrue(rule["source"])

    def test_no_relation_year_has_empty_evidence(self):
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), years=1)
        item = value["annual"][0]
        if not item["rules"]:
            self.assertEqual(20, item["close"])

    def test_analysis_override_requires_evidence_and_is_visible(self):
        analysis = {"method": "ziping", "annual_overrides": {
            "1990": {"close": 64, "confidence": "medium", "method": "ziping",
                      "evidence": [{"type": "rule", "ref": "liunian.json#伏吟"}]}
        }}
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)
        self.assertEqual(64, value["annual"][0]["close"])
        self.assertEqual(generate_report.score_year(1990, value["pillars"], None)["close"],
                         value["annual"][0]["default_close"])
        self.assertEqual("directional_rule_index", value["annual"][0]["metric"])

    def test_invalid_override_contract_is_rejected(self):
        bad = {"annual_overrides": {"1990": {
            "close": 64, "confidence": "certain", "method": "ziping",
            "evidence": [{"type": "case_derived", "ref": "case-1"}]
        }}}
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=bad, years=1)

    def test_conflicting_methods_remain_separate(self):
        one = {"close": 60, "confidence": "medium", "method": "ziping",
               "evidence": [{"type": "rule", "ref": "r1"}]}
        two = {"close": 42, "confidence": "low", "method": "mangpai",
               "evidence": [{"type": "rule", "ref": "r2"}]}
        value = generate_report.build_report(
            datetime(1990, 5, 15, 14, 30),
            analysis={"annual_overrides": {"1990": [one, two]}}, years=1)
        self.assertEqual(["ziping", "mangpai"],
                         [item["method"] for item in value["annual"][0]["overrides"]])
        self.assertEqual("conflicting_directional_indexes", value["annual"][0]["metric"])

    def test_cli_writes_standalone_html(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.html"
            subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_report.py"),
                            "1990-05-15T14:30:00", "--sex", "男", "--output", str(output)],
                           check=True, capture_output=True, text=True)
            text = output.read_text(encoding="utf-8")
            self.assertIn("四柱人生图谱", text)
            self.assertIn("life_stages", text)
            self.assertIn("activity_index", text)
            self.assertNotIn("__REPORT_JSON__", text)
            self.assertNotIn("https://", text)

    def test_v2_full_analysis_builds_weighted_life_trend(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        value = generate_report.build_report(
            datetime(1990, 5, 15, 14, 30), analysis=analysis, years=5)
        self.assertTrue(value["full_analysis"])
        self.assertIn("rule_activity", value)
        for item in value["annual"]:
            dimensions = item["dimensions"]
            expected = round(dimensions["wealth"] * .30 + dimensions["career"] * .25
                             + dimensions["relationship"] * .20 + dimensions["health"] * .25, 2)
            self.assertEqual(expected, item["close"])
            self.assertEqual(max(item["open"], item["close"], *dimensions.values()), item["high"])
            self.assertEqual(min(item["open"], item["close"], *dimensions.values()), item["low"])
            for rules in item["domain_rules"].values():
                for rule in rules:
                    self.assertIn(rule["method"], generate_report.VALID_METHODS)
                    self.assertTrue(rule["evidence"])

    def test_v2_contract_weights_sum_to_one(self):
        contract = json.loads(
            (ROOT / "knowledge" / "report_contract.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(1.0, sum(contract["dimension_weights"].values()))
        self.assertEqual({"wealth", "career", "relationship", "health"},
                         set(contract["dimension_weights"]))

    def test_v2_rejects_sex_mismatch_and_ai_scores(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30),
                                         sex="女", analysis=analysis, years=1)
        analysis["annual_notes"][0]["wealth_activity"] = 88
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30),
                                         analysis=analysis, years=1)

    def test_v2_empty_evidence_requires_missing_confidence(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["sections"]["wealth"][0]["evidence"] = []
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30),
                                         analysis=analysis, years=1)
        analysis["sections"]["wealth"][0]["confidence"] = "missing"
        analysis["sections"]["wealth"][0].pop("age_windows", None)
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30),
                                             analysis=analysis, years=1)
        self.assertTrue(value["full_analysis"])

    def test_peach_blossom_formula_is_parsed(self):
        mapping = generate_report.peach_blossom_branches()
        self.assertEqual("酉", mapping["申"])
        self.assertEqual("卯", mapping["午"])
        self.assertEqual("午", mapping["丑"])
        self.assertEqual("子", mapping["亥"])

    def test_mangpai_wealth_vault_has_two_sources_and_method(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["method"] = "mangpai"
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30),
                                             analysis=analysis, years=32)
        year_2021 = next(item for item in value["annual"] if item["year"] == 2021)
        vault = next(rule for rule in year_2021["domain_rules"]["wealth"]
                     if rule["id"] == "wealth.vault-activated")
        self.assertEqual("mangpai", vault["method"])
        refs = {item["ref"] for item in vault["evidence"]}
        self.assertIn("knowledge/mangpai_duanyu.json#muku_gaoji_yunyong.墓库区分", refs)
        self.assertIn("knowledge/caiyun.json#facai_yingqi", refs)

    def test_v2_cli_renders_all_reading_sections_and_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "full.html"
            subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_report.py"),
                            "1990-05-15T14:30:00", "--analysis-json", str(FULL_ANALYSIS),
                            "--years", "40", "--output", str(output)],
                           check=True, capture_output=True, text=True)
            text = output.read_text(encoding="utf-8")
            for expected in ("完整批命", "财富关系活跃度", "健康议题活跃度",
                             "传统命理规则可视化 · 非统计预测", "full_analysis"):
                self.assertIn(expected, text)

    def test_v21_accepts_legacy_v20_claims(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["schema_version"] = "2.0.0"
        optional = {"title", "why", "age_windows", "focus", "mechanism", "citations"}
        for claims in analysis["sections"].values():
            for claim in claims:
                for key in optional:
                    claim.pop(key, None)
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)
        self.assertTrue(value["full_analysis"])

    def test_v21_enriched_claim_is_preserved(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)
        health = value["analysis"]["sections"]["health"][0]
        self.assertEqual("筋骨与作息管理", health["title"])
        self.assertTrue(health["focus"])
        self.assertTrue(health["citations"])

    def test_v21_rejects_absolute_citation_path(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["sections"]["health"][0]["citations"][0]["source"] = "/tmp/book.txt"
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)

    def test_v21_rejects_traversal_or_missing_citation(self):
        for source in ("knowledge/../secret.txt", "knowledge/not-found.txt"):
            with self.subTest(source=source):
                analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
                analysis["sections"]["health"][0]["citations"][0]["source"] = source
                with self.assertRaises(ValueError):
                    generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)

    def test_v21_rejects_long_citation_quote(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["sections"]["health"][0]["citations"][0]["quote"] = "甲" * 121
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)

    def test_v21_rejects_invalid_citation_source_type(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["sections"]["health"][0]["citations"][0]["source_type"] = "web"
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)

    def test_v21_focus_and_age_windows_require_evidence(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        claim = analysis["sections"]["health"][0]
        claim["evidence"] = []
        claim["confidence"] = "missing"
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)

    def test_v21_rejects_prohibited_medical_language(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["sections"]["health"][0]["mechanism"] = "按此判断无需就医"
        with self.assertRaises(ValueError):
            generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)

    def test_v21_renders_three_methods_and_escapes_details(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        analysis["sections"]["appearance"][0]["title"] = "<script>alert(1)</script>"
        with tempfile.TemporaryDirectory() as directory:
            analysis_path = Path(directory) / "analysis.json"
            output = Path(directory) / "report.html"
            analysis_path.write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_report.py"),
                            "1990-05-15T14:30:00", "--analysis-json", str(analysis_path),
                            "--years", "2", "--output", str(output)], check=True)
            text = output.read_text(encoding="utf-8")
            for label in ("子平格局", "真宗子平", "盲派读象", "本流派未形成有依据的结论",
                          "本次未形成有依据的年龄窗口"):
                self.assertIn(label, text)
            self.assertIn("<script>alert(1)<\\/script>", text)
            self.assertNotIn("<script>alert(1)</script>", text)
            self.assertIn("'<' : '&lt;'".replace(" ", ""), text.replace(" ", ""))

    def test_guidance_covers_all_stages_and_template_events(self):
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), sex="男", years=1)
        stages = value["guidance"]["stage_questions"]
        self.assertEqual([f"S{index:02d}" for index in range(1, 10)],
                         [item["stage_id"] for item in stages])
        expected = sum(len(item["event_types"]) for item in value["life_stages"])
        self.assertEqual(expected, sum(len(item["questions"]) for item in stages))
        for stage in stages:
            for question in stage["questions"]:
                self.assertNotRegex(question["prompt"], r"X{1,4}|\{\{|__")

    def test_stage_template_has_two_neutral_layers(self):
        text = (ROOT / "assets" / "report_template.html").read_text(encoding="utf-8")
        self.assertIn("本命分析结论", text)
        self.assertIn("通用阶段核对框架 · 非本命断语", text)
        self.assertIn("模板事件，待核对", text)
        self.assertIn("${conclusion}${framework}", text)
        self.assertNotIn("类模板事件 · 待分析", text)

    def test_stages_without_verdict_do_not_gain_personal_claims(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=1)
        self.assertEqual({"S03", "S05"},
                         {item["stage_id"] for item in value["analysis"]["life_stages"]})
        self.assertEqual(9, len(value["guidance"]["stage_questions"]))
        self.assertNotIn("verdict", value["guidance"]["stage_questions"][0])

    def test_common_questions_come_from_knowledge_file(self):
        source = json.loads((ROOT / "knowledge" / "verification_hooks.json").read_text(encoding="utf-8"))
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), sex="男", years=1)
        actual = value["guidance"]["common_questions"]
        self.assertEqual(15, len(actual))
        self.assertEqual([(item["q"], item["answer_path"], item["tier"])
                          for item in source["common_questions"]],
                         [(item["question"], item["answer_path"], item["tier"])
                          for item in actual])

    def test_verification_guidance_covers_abcd_without_placeholders(self):
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), sex="男", years=1)
        questions = value["guidance"]["verification_questions"]
        self.assertEqual(26, len(questions))
        self.assertEqual({"A", "B", "C", "D"}, {item["tier"] for item in questions})
        for item in questions:
            self.assertNotRegex(item["prompt"], r"X{1,4}|\{\{|__")
            if item["tier"] == "C":
                self.assertIn(item["basis"], item["prompt"])
                self.assertIn(item["verification"], item["prompt"])
                self.assertIn("证伪点", item["prompt"])

    def test_case_guidance_is_anonymous_and_case_derived(self):
        fixture = {"cases": []}
        for index in range(2):
            fixture["cases"].append({
                "id": f"ziping-{index + 1:03d}", "method": "ziping",
                "chart": {"pillars": ["甲子", "乙巳", "庚申", "丁亥"]},
                "claims": [{"topic": "财旺", "prediction_before_feedback": "独特断语不能泄漏",
                            "feedback_after_prediction": ["张三反馈命中"], "event_years": [1999]}],
                "raw_record": {"姓名": "张三", "住址": "敏感地址"},
            })
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases_normalized.json"
            path.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(generate_report, "CASE_INDEX_PATH", path):
                value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), sex="男", years=1)
        encoded = json.dumps(value["guidance"]["case_questions"], ensure_ascii=False)
        self.assertIn("财富结构", encoded)
        self.assertIn("case_derived", encoded)
        for secret in ("张三", "敏感地址", "独特断语不能泄漏", "1999"):
            self.assertNotIn(secret, encoded)
        self.assertNotRegex(encoded, r"(?:ziping|mangpai)-\d{3}")

    def test_case_guidance_requires_anonymous_threshold_and_is_optional(self):
        fixture = {"cases": [{"id": "mangpai-001", "method": "mangpai",
                              "chart": {"pillars": ["甲子", "乙巳", "庚申", "丁亥"]},
                              "claims": [{"topic": "财旺"}]}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases_normalized.json"
            path.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(generate_report, "CASE_INDEX_PATH", path):
                one = generate_report.build_report(datetime(1990, 5, 15, 14, 30), sex="男", years=1)
            with mock.patch.object(generate_report, "CASE_INDEX_PATH", Path(directory) / "missing.json"):
                missing = generate_report.build_report(datetime(1990, 5, 15, 14, 30), sex="男", years=1)
        self.assertEqual([], one["guidance"]["case_questions"])
        self.assertEqual([], missing["guidance"]["case_questions"])

    def test_case_guidance_cannot_change_life_trend(self):
        analysis = json.loads(FULL_ANALYSIS.read_text(encoding="utf-8"))
        enabled = generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=90)
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(generate_report, "CASE_INDEX_PATH", Path(directory) / "missing.json"):
                disabled = generate_report.build_report(datetime(1990, 5, 15, 14, 30), analysis=analysis, years=90)
        fields = ("open", "high", "low", "close", "dimensions", "domain_rules")
        self.assertEqual([{key: item[key] for key in fields} for item in enabled["annual"]],
                         [{key: item[key] for key in fields} for item in disabled["annual"]])

    def test_copy_prompt_has_real_chart_and_no_placeholders(self):
        value = generate_report.build_report(datetime(1990, 5, 15, 14, 30), sex="男", years=1)
        prompt = value["guidance"]["copy_prompt"]
        self.assertIn("1990-05-15T14:30:00", prompt)
        self.assertIn(" ".join(value["pillars"]), prompt)
        self.assertIn("自行复制并粘贴到 Claude", prompt)
        self.assertIn("不联网补充命理资料", prompt)
        self.assertNotRegex(prompt, r"X{1,4}|\{\{|__|<[^>]+>")

    def test_guided_html_has_offline_copy_tools_and_no_case_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "guided.html"
            subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_report.py"),
                            "1990-05-15T14:30:00", "--analysis-json", str(FULL_ANALYSIS),
                            "--years", "2", "--output", str(output)], check=True, capture_output=True)
            text = output.read_text(encoding="utf-8")
        for expected in ("继续问 Claude", "复制完整模板", "navigator.clipboard",
                         "document.execCommand('copy')", "通用核对问题 · 非本命断语",
                         "case_derived"):
            self.assertIn(expected, text)
        self.assertNotRegex(text, r"(?:ziping|mangpai)-\d{3}")
        self.assertNotIn("https://", text)


if __name__ == "__main__":
    unittest.main()
