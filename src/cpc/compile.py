"""汇编：把校验过的资料库变成一份数据集和一份构建清单。

网页、打印页、数据下载、资料库状况页都只读数据集。派生字段只在这里算一次。
"""
from __future__ import annotations

from collections import Counter

from cpc import derive
from cpc.loader import Repo

DATE_FIELDS = ("retrieved_on", "judged_on")
LEVELED = ("number", "policy", "project")


def _labels(schema: dict) -> dict:
    out = {}
    for tname, tdef in schema["types"].items():
        out[tname] = {name: f.get("labels", {}) for name, f in tdef["fields"].items() if f.get("labels")}
    return out


def _latest_date(record_data: dict) -> str:
    v = record_data.get("verification") or {}
    dates = [record_data.get(k) for k in DATE_FIELDS] + [v.get("verified_on"), v.get("agent_read_on")]
    return max((d for d in dates if d), default="")


def compile_dataset(repo: Repo, commit: str, built_at: str) -> tuple[dict, dict]:
    types = repo.schema["types"]
    records = {name: [] for name in types}
    for record in sorted(repo.records.values(), key=lambda r: r.id):
        item = {"id": record.id, "type": record.type, "type_label": types[record.type]["label"], **record.data}
        item["deleted"] = bool(record.data.get("tombstone"))
        if record.type in LEVELED:
            level = derive.evidence_level(record, repo)
            v = record.data.get("verification") or {}
            item["evidence_level"] = level
            item["evidence_label"] = derive.LEVEL_LABELS[level]
            item["agent_read"] = v.get("method") == "agent" and not v.get("verified_on")
        if record.type == "project":
            item["derived_scale"] = derive.project_scale_tier(record.data.get("scale") or {}, repo.config)
        records[record.type].append(item)

    live = [r for items in records.values() for r in items if not r["deleted"]]
    counts = {name: sum(1 for r in items if not r["deleted"]) for name, items in records.items()}
    levels = Counter(r["evidence_level"] for r in live if "evidence_level" in r)
    stats = {
        "counts": counts,
        "total": sum(counts.values()),
        "evidence_levels": [{"level": k, "label": derive.LEVEL_LABELS[k], "count": levels.get(k, 0)} for k in derive.LEVELS],
        "sources_without_copy": sum(1 for r in records["source"] if not r["deleted"] and (r.get("archive") or {}).get("kind") != "repo-copy"),
        "deleted": sum(1 for items in records.values() for r in items if r["deleted"]),
    }
    site = repo.config["site"]
    build = {
        "commit": commit,
        "built_at": built_at,
        "schema_version": repo.schema["version"],
        "counts": counts,
        "total": stats["total"],
    }
    dataset = {
        "schema_version": repo.schema["version"],
        "license": site["content_license"],
        "license_note": "报告内容和资料库数据采用 CC BY 4.0；archive/ 里的原文副本是第三方作品，不在此列。",
        "build": build,
        "data_cutoff": max((_latest_date(r) for r in live), default=""),
        "site": dict(site),
        "work_definition": dict(repo.config["work_definition"]),
        "stale_days": repo.config["thresholds"]["stale_days"],
        "type_labels": {name: t["label"] for name, t in types.items()},
        "value_labels": _labels(repo.schema),
        "registries": {name: list(rows.values()) for name, rows in repo.registries.items()},
        "records": records,
        "stats": stats,
        "changes": [],
    }
    return dataset, build
