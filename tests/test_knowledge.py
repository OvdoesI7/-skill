import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]


class KnowledgeTests(unittest.TestCase):
    def test_case_index_is_lossless(self):
        normalized = json.loads(
            (ROOT / "database" / "cases_normalized.json").read_text(encoding="utf-8")
        )
        source_total = sum(
            len(json.loads((ROOT / "database" / name).read_text(encoding="utf-8"))["cases"])
            for name in ("cases.json", "cases_mangpai.json")
        )
        self.assertEqual(54, source_total)
        self.assertEqual(source_total, normalized["total"])
        self.assertEqual(source_total, len(normalized["cases"]))

    def test_case_index_builder_is_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "cases_normalized.json"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "build_case_index.py"),
                 "--output", str(output)], capture_output=True, text=True)
            self.assertEqual(0, proc.returncode)
            generated = json.loads(output.read_text(encoding="utf-8"))
            committed = json.loads(
                (ROOT / "database" / "cases_normalized.json").read_text(encoding="utf-8"))
            self.assertEqual(committed, generated)

    def test_knowledge_validator(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "validate_knowledge.py")],
            capture_output=True, text=True)
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("54 cases preserved", proc.stdout)

    def test_verification_hooks(self):
        hooks = json.loads(
            (ROOT / "knowledge" / "verification_hooks.json").read_text(encoding="utf-8")
        )
        self.assertEqual({"A", "B", "C", "D"}, set(hooks["tiers"]))
        hooks_list = hooks["hooks"]
        self.assertGreaterEqual(len(hooks_list), 12)
        self.assertEqual(len({h["id"] for h in hooks_list}), len(hooks_list))
        self.assertEqual({"A", "B", "C", "D"}, {h["tier"] for h in hooks_list})
        questions = hooks["common_questions"]
        self.assertGreaterEqual(len(questions), 15)
        self.assertTrue(all(q.get("q") and q.get("answer_path") for q in questions))

    def test_life_stages(self):
        stages = json.loads(
            (ROOT / "knowledge" / "life_stages.json").read_text(encoding="utf-8")
        )
        stage_list = stages["stages"]
        self.assertGreaterEqual(len(stage_list), 8)
        self.assertEqual(len({s["id"] for s in stage_list}), len(stage_list))
        for s in stage_list:
            self.assertTrue(s.get("age_range") and s.get("theme"))
            self.assertGreaterEqual(len(s["event_types"]), 2)
            for ev in s["event_types"]:
                self.assertTrue(ev.get("event") and ev.get("template"))
                self.assertTrue(ev.get("hook_ref"))

    def test_case_intake_template(self):
        template = json.loads(
            (ROOT / "knowledge" / "case_intake_template.json").read_text(encoding="utf-8")
        )
        hooks = json.loads(
            (ROOT / "knowledge" / "verification_hooks.json").read_text(encoding="utf-8")
        )
        life = json.loads(
            (ROOT / "knowledge" / "life_stages.json").read_text(encoding="utf-8")
        )
        self.assertEqual({"full", "compact"}, set(template["modes"]))
        sections = template["sections"]
        hook_ids = {h["id"] for h in hooks["hooks"]}
        stage_ids = {s["id"] for s in life["stages"]}
        for mode, meta in template["modes"].items():
            for key in meta["sections"]:
                self.assertIn(key, sections)
        include = sections["verification"]["include"]
        for tier in include["full"]["tiers"]:
            self.assertIn(tier, hooks["tiers"])
        for hid in include["compact"]["hook_ids"]:
            self.assertIn(hid, hook_ids)
        for sid in sections["life_stages"]["include"]["full"]["stage_ids"]:
            self.assertIn(sid, stage_ids)
        self.assertIsInstance(
            sections["life_stages"]["include"]["compact"]["headline_only"], bool)
        self.assertLessEqual(
            sections["common"]["include"]["compact"]["max_items"],
            len(hooks["common_questions"]))
        birth_keys = {f["key"] for f in sections["birth"]["fields"]}
        self.assertEqual(
            {"solar_date", "lunar_date", "time", "sex", "birthplace", "alive", "path"},
            birth_keys)
        self.assertIn("feedback", template["columns"])
        self.assertIn("match", template["columns"])

    def test_case_intake_generator_renders_no_placeholders(self):
        analysis = ROOT / "tests" / "fixtures" / "analysis_synthetic.json"
        self.assertTrue(analysis.is_file(), "analysis fixture missing")
        for mode in ("full", "compact"):
            with self.subTest(mode=mode):
                with tempfile.TemporaryDirectory() as directory:
                    output = Path(directory) / f"intake-{mode}.md"
                    proc = subprocess.run(
                        [sys.executable,
                         str(ROOT / "scripts" / "generate_case_intake.py"),
                         "--analysis-json", str(analysis),
                         "--mode", mode, "--output", str(output)],
                        capture_output=True, text=True)
                    self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
                    content = output.read_text(encoding="utf-8")
                    self.assertIn("反馈 / 实际情况", content)
                    self.assertIn("吻合?", content)
                    self.assertNotRegex(content, r"[X]{3,}")
                    self.assertIn("| 阳历生日 | 2000-01-15 |", content)
                    self.assertIn("| 出生时辰 | 辰时 |", content)
                    self.assertIn("| 出生地 | 上海 |", content)

    def test_case_intake_html_generated(self):
        analysis = ROOT / "tests" / "fixtures" / "analysis_synthetic.json"
        self.assertTrue(analysis.is_file(), "analysis fixture missing")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "intake.html"
            proc = subprocess.run(
                [sys.executable,
                 str(ROOT / "scripts" / "generate_case_intake.py"),
                 "--analysis-json", str(analysis),
                 "--mode", "full", "--format", "html",
                 "--output", str(output)],
                capture_output=True, text=True)
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            content = output.read_text(encoding="utf-8")
            self.assertNotIn("__INTAKE_JSON__", content)
            self.assertIn("data-opt", content)      # match option buttons
            self.assertIn("复制填写结果", content)    # export affordance
            self.assertIn("下载 .md", content)
            self.assertNotRegex(content, r"[X]{3,}")
            self.assertIn("传统命理推演", content)   # disclaimer
            self.assertIn("2000-01-15", content)     # birth prefill

    def test_html_export_parses_back(self):
        """Web export produces md in the archive parser's exact row format."""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "archive_case_intake", ROOT / "scripts" / "archive_case_intake.py")
        archive = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(archive)
        markdown = (
            "# 案例积累提问表（完整版）\n"
            "> 案例编号：`user-2000-01-15-001` ｜ 生成时间：2026-08-09T00:00:00\n"
            "> 以上为传统命理推演，属文化解读范畴，不构成医学、法律或财务建议。\n"
            "\n"
            "## 出生资料（核对 / 补全）\n"
            "> 请核对以下出生信息，如有误请在右侧改正。\n"
            "| 项目 | 记录 | 如有误请改正 |\n"
            "|------|------|--------------|\n"
            "| 阳历生日 | 2000-01-15 |  |\n"
            "| 出生时辰 | 辰时 |  |\n"
            "| 出生地 | 上海 |  |\n"
            "\n"
            "## 核对清单（断语逐条反馈）\n"
            "> 请逐条核对\n"
            "### A档（秒验·硬事实）\n"
            "> 核对方式：照镜子/问父母/当场可查\n"
            "| 编号 | 断语 / 核对问题 | 反馈 / 实际情况 | 吻合? |\n"
            "|------|-----------------|-----------------|-------|\n"
            "| A01 | 不是独生，有兄弟姐妹 | 有一个妹妹 | 是 [x]　否 [ ]　不确定 [ ] |\n"
            "| A02 | 父母中爸爸说了算 | 妈妈说了算 | 是 [ ]　否 [x]　不确定 [ ] |\n"
            "| A03 | 小时候家境一般 | 记不清 | 是 [ ]　否 [ ]　不确定 [x] |\n"
            "\n"
            "## 开放式反馈\n"
            "> 按“年份：事件，结果”逐行填写\n"
            "| 项目 | 记录 | 如有误请改正 |\n"
            "|------|------|--------------|\n"
            "| 其他大事 / 反馈 | 2015年转学一次 |  |\n"
            "\n"
            "---\n"
            "> 填好后请原样发回；命理师将归档到 database/cases_user.json。\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "filled.md"
            path.write_text(markdown, encoding="utf-8")
            draft = archive.parse_filled_md(path)
        self.assertTrue(draft["_draft"])
        self.assertEqual("2000-01-15", draft["birth"]["阳历生日"])
        self.assertEqual("辰时", draft["birth"]["出生时辰"])
        self.assertEqual("上海", draft["birth"]["出生地"])
        by_id = {r["id"]: r for r in draft["rows"]}
        self.assertEqual("有一个妹妹", by_id["A01"]["feedback"])
        self.assertEqual("是", by_id["A01"]["match"])
        self.assertEqual("否", by_id["A02"]["match"])
        self.assertEqual("不确定", by_id["A03"]["match"])
        self.assertEqual("2015年转学一次", draft["open_feedback"])

    def test_cases_user_is_empty_or_valid(self):
        path = ROOT / "database" / "cases_user.json"
        if not path.is_file():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        protocol = json.loads(
            (ROOT / "knowledge" / "protocol.json").read_text(encoding="utf-8"))
        contract = protocol["case_contract"]
        vocab = protocol["vocabularies"]
        cases = data["cases"]
        ids = [case["id"] for case in cases]
        self.assertEqual(len(ids), len(set(ids)))
        for case in cases:
            self.assertTrue(set(contract["required"]) <= set(case))
            self.assertIn(case["method"], vocab["methods"])
            for claim in case["claims"]:
                self.assertTrue(set(contract["claim_required"]) <= set(claim))
                self.assertIn(claim["confidence"], vocab["confidence"])
                self.assertIn(claim["feedback_status"], vocab["feedback_status"])
                self.assertNotIn("反馈", claim["prediction_before_feedback"])


if __name__ == "__main__":
    unittest.main()
