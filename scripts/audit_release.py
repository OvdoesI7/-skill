#!/usr/bin/env python3
"""Audit the public bazi-skill surface before publishing."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "SKILL.md", "README.md", "LICENSE", ".gitignore", "agents/openai.yaml",
    "scripts/chart.py", "tests/test_chart.py", "tests/test_vectors.json",
)
PUBLIC_DIRS = ("agents", "scripts", "tests", "assets", "references", "database")
PUBLIC_SUFFIXES = {".md", ".yaml", ".yml", ".py", ".json", ".html"}
SENSITIVE = {
    "Windows personal path": re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+", re.I),
    "Chinese mobile number": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "ID-card-like number": re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
}


def public_files() -> list[Path]:
    files = [ROOT / "SKILL.md", ROOT / "README.md", ROOT / "LICENSE", ROOT / ".gitignore"]
    for dirname in PUBLIC_DIRS:
        files.extend(path for path in (ROOT / dirname).rglob("*")
                     if path.is_file() and path.suffix.lower() in PUBLIC_SUFFIXES)
    files.extend((ROOT / "knowledge").glob("*.json"))
    return sorted(set(files))


def audit() -> list[str]:
    errors = []
    for relative in REQUIRED:
        if not (ROOT / relative).is_file():
            errors.append(f"missing required file: {relative}")

    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    if not skill.startswith("---\n") or "\nname: bazi\n" not in skill[:1000]:
        errors.append("SKILL.md frontmatter is missing or has the wrong name")

    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for rule in ("qtgs/", "/knowledge/*.txt", "/database/cases_user.json", "/reports/", "/_publish_drafts/"):
        if rule not in ignore:
            errors.append(f".gitignore lacks private-material rule: {rule}")

    for path in public_files():
        if path.stat().st_size > 2 * 1024 * 1024:
            errors.append(f"public file exceeds 2 MiB: {path.relative_to(ROOT)}")
        text = path.read_text(encoding="utf-8", errors="replace")
        for label, pattern in SENSITIVE.items():
            if pattern.search(text):
                errors.append(f"{label} found in {path.relative_to(ROOT)}")
        if path.suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"invalid JSON in {path.relative_to(ROOT)}: {exc}")
    return errors


def main() -> int:
    errors = audit()
    if errors:
        print("Release audit failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"Release audit passed: {len(public_files())} public files checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
