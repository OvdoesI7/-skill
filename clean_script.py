# -*- coding: utf-8 -*-
"""清洗 bazi 语料 txt:去水印、去页码、去空行, 输出到 skill knowledge 目录"""
import argparse
import re
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parent

# 要纳入的源文件 -> 输出文件名
FILES = {
    "242 -佚名 - 真宗子平格局法论述(1).txt": "语料_真宗子平格局法论述.txt",
    "290- 盲派初级命理学(1).txt": "语料_盲派初级命理学.txt",
    "288- 03.txt": "语料_盲派婚姻篇.txt",
    "293 -盲派技法总集(1).txt": "语料_盲派技法总集.txt",
    "237 -佚名 - 四柱预测讲义(1).txt": "语料_四柱预测讲义.txt",
    "简版渊海子平.txt": "语料_简版渊海子平.txt",
}

# 行内含这些关键词 -> 整行删除(水印/广告行)
WATERMARK_KEYWORDS = [
    "更多易学资料", "九鼎学堂", "jdyx6", "阳阳易经书店", "易灵购书网",
    "10zys", "yyyjsd", "804407916", "QQ群", "微信公众号",
]

# 行内要删除的水印子串(正则)
WATERMARK_SUB = [
    re.compile(r"\s*加?微信\s*[:：]?\s*804407916\s*"),
    re.compile(r"\s*公众号\s*[:：]?\s*九鼎学堂\s*"),
    re.compile(r"\s*九鼎易学网站\s*[:：]?\s*jdyx6\.\s*com\s*"),
    re.compile(r"\s*jdyx6\.\s*com\s*"),
    re.compile(r"\s*易灵购书网\s*http[:：]?//m\.10zys\.com/\s*"),
    re.compile(r"\s*阳阳易经书店\s*www\.yyyjsd\.\s*com\s*"),
    re.compile(r"\s*电话\s*[:：]?\s*1\d{10}\s*"),
    re.compile(r"\s*-\s*\d+\s*-"),
    re.compile(r"\s*第\s*\d+\s*页\s*共\s*\d+\s*页"),
]

# 只含这些字符的行 -> 删除(页码/目录点线残留)
JUNK_ONLY = re.compile(r"^[\s\d.,;:()\-—/\\|\u3000·.、。:：]+$")
PAGE_NUM = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")

def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out_lines = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        # 整行水印/广告 -> 跳过
        if any(k in line for k in WATERMARK_KEYWORDS):
            # 但如果行内还有正文(水印插在正文中间), 先删子串再判断
            reduced = line
            for p in WATERMARK_SUB:
                reduced = p.sub("", reduced)
            reduced = reduced.strip()
            if reduced and not any(k in reduced for k in WATERMARK_KEYWORDS):
                line = reduced
            else:
                continue
        # 行内删水印子串
        for p in WATERMARK_SUB:
            line = p.sub("", line)
        line = line.strip()
        if not line:
            continue
        if PAGE_NUM.match(line):
            continue
        if JUNK_ONLY.match(line):
            continue
        out_lines.append(line)
    return "\n".join(out_lines)

def main() -> int:
    parser = argparse.ArgumentParser(description="清洗八字语料中的水印、页码和空行")
    parser.add_argument("--source", type=Path, default=DEFAULT_ROOT,
                        help="原始 TXT 所在目录，默认是本脚本所在目录")
    parser.add_argument("--output", type=Path, default=DEFAULT_ROOT / "knowledge",
                        help="清洗后 TXT 输出目录，默认是 skill/knowledge")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    for src, dst in FILES.items():
        src_path = args.source / src
        if not src_path.is_file():
            print(f"[SKIP] 不存在: {src}")
            continue
        raw = src_path.read_text(encoding="utf-8", errors="replace")
        cleaned = clean_text(raw)
        dst_path = args.output / dst
        dst_path.write_text(cleaned, encoding="utf-8")
        print(f"[OK] {src} -> {dst}  {len(raw)//1024}KB -> {len(cleaned)//1024}KB, {cleaned.count(chr(10))+1}行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
