#!/usr/bin/env python3
"""Тонкий переходник Antigravity Stop к общей проверке ответа стандарта."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def _find_checker(repo_root: Path) -> Path | None:
    for candidate in (
        repo_root / "docs" / "dev" / "standard" / "tools" / "check_agent_response.py",
        repo_root / "docs" / "dev" / "agent_project_standard" / "tools" / "check_agent_response.py",
    ):
        if candidate.is_file():
            return candidate
    return None


def _find_policy(repo_root: Path, default_policy: Path) -> Path:
    custom = repo_root / "docs" / "registry" / "agent_response_policy.json"
    if custom.is_file():
        return custom
    return default_policy


def _load_checker_module(checker_path: Path):
    spec = importlib.util.spec_from_file_location("check_agent_response", checker_path)
    assert spec and spec.loader
    sys.path.insert(0, str(checker_path.parent))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _extract_last_response(transcript_path: str) -> str | None:
    path = Path(transcript_path)
    if not path.is_file():
        return None
    last_content: str | None = None
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            entry = json.loads(raw_line)
        except json.JSONDecodeError:
            continue
        if entry.get("type") == "PLANNER_RESPONSE":
            content = entry.get("content")
            if isinstance(content, str) and content.strip():
                last_content = content
    return last_content


def _format_violations(result) -> str:
    lines = [
        "AGENT_RESPONSE_GATE_BLOCKED: ответ не прошёл обязательную проверку языка.",
        "Исправьте нарушения:",
    ]
    for item in result.violations:
        lines.append(
            f"- строка {item.line}, столбец {item.column}: "
            f"{item.term!r} → {item.replacement}."
        )
    lines.append("Перепишите только итоговый ответ и снова завершите ход.")
    return "\n".join(lines)


def main() -> int:
    raw_input = sys.stdin.read()
    try:
        event = json.loads(raw_input)
    except (json.JSONDecodeError, ValueError):
        print(json.dumps({}))
        return 0

    transcript_path = event.get("transcriptPath", "")
    if not transcript_path:
        print(json.dumps({}))
        return 0

    response_text = _extract_last_response(transcript_path)
    if not response_text:
        print(json.dumps({}))
        return 0

    repo_root = Path(__file__).resolve().parents[2]
    checker_path = _find_checker(repo_root)
    if checker_path is None:
        print(json.dumps({}))
        return 0

    try:
        checker = _load_checker_module(checker_path)
        policy_path = _find_policy(repo_root, checker.DEFAULT_POLICY_PATH)
        policy = checker.load_policy(policy_path)
        result = checker.evaluate_response(response_text, policy)
    except Exception:
        print(json.dumps({}))
        return 0

    if result.passed:
        print(json.dumps({}))
    else:
        print(json.dumps({
            "decision": "continue",
            "reason": _format_violations(result),
        }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
