"""校验入口：读取 → 结构校验 → 规则校验。校验和生成共用这一份读取逻辑。"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from cpc import derive, rules, schema
from cpc.issues import Issue
from cpc.loader import Repo, load_repo


def validate(root: Path, data_dir: str | None = None) -> tuple[Repo, list[Issue]]:
    repo, issues = load_repo(root, data_dir)
    if not repo.schema:
        return repo, issues
    refs = []
    for record in repo.records.values():
        errs, found = schema.check_record(record, repo.schema)
        issues += errs
        refs += found
    issues += rules.check_refs(repo, refs)
    if not any(i.code.startswith(("L", "S")) for i in issues):
        for rule in rules.ALL:
            issues += rule(repo)
    return repo, issues


def summary(repo: Repo) -> str:
    counts = Counter(r.type for r in repo.records.values())
    parts = [f"{tdef['label']} {counts.get(name, 0)}" for name, tdef in repo.schema["types"].items()]
    leveled = [r for r in repo.records.values() if r.type in ("number", "policy", "project")]
    levels = Counter(derive.evidence_level(r, repo) for r in leveled)
    level_parts = [f"{derive.LEVEL_LABELS[k]} {levels[k]}" for k in derive.LEVELS if levels[k]]
    no_copy = sum(1 for r in repo.of_type("source") if (r.data.get("archive") or {}).get("kind") != "repo-copy")
    return f"校验通过。记录：{'，'.join(parts)}。证据等级：{'，'.join(level_parts) or '无'}。无副本的来源 {no_copy}。"
