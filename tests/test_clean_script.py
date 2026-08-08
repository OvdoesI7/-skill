import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import clean_script


class CleanScriptTests(unittest.TestCase):
    def test_clean_text_removes_watermarks_and_page_numbers(self):
        raw = """
        正文第一行
        更多易学资料加微信：804407916 公众号：九鼎学堂
        正文第二行 加微信：804407916
        12 / 30
        - 18 -
        """
        self.assertEqual("正文第一行\n正文第二行", clean_script.clean_text(raw))

    def test_cli_uses_supplied_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            output = Path(tmp) / "output"
            source.mkdir()
            source_name = "242 -佚名 - 真宗子平格局法论述(1).txt"
            (source / source_name).write_text("正文\n1 / 2\n", encoding="utf-8")
            subprocess.run(
                [sys.executable, str(ROOT / "clean_script.py"),
                 "--source", str(source), "--output", str(output)],
                check=True, capture_output=True, text=True)
            target = output / "语料_真宗子平格局法论述.txt"
            self.assertEqual("正文", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
