"""汇编：把校验过的资料库变成一份数据集和一份构建清单。

网页、打印页、数据下载、资料库状况页都只读数据集。派生字段只在这里算一次。
"""
from __future__ import annotations

import datetime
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


def _on_or_before(date: str, cutoff: str) -> bool:
    return date.lstrip("~") <= cutoff


def _clearly_before(date: str, ref: str) -> bool:
    """只在精度足够时才判定"早于"：只有年份的日期不下结论。"""
    d = date.lstrip("~")
    return (len(d) == 10 and d < ref) or (len(d) == 7 and d < ref[:7])


def checked_on(record_type: str, data: dict) -> str:
    """过期提示按哪个日期算：状态和对账记录按判断日期，其余按人工核对日期。来源记录不算。"""
    if record_type in ("status", "reconciliation"):
        return data.get("judged_on") or ""
    if record_type == "source":
        return ""
    return (data.get("verification") or {}).get("verified_on") or ""


def is_stale(date: str, today: str, stale_days: int) -> bool:
    if not date:
        return False
    return (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(date)).days > stale_days


def gdl_overview(repo: Repo, records: dict) -> dict | None:
    """绿电直连一览页的数据：文件表、31 个省级地区的覆盖情况、汇总。"""
    doc = repo.lists.get("gdl-overview")
    if doc is None:
        return None
    excluded = set(doc.get("exclude_policies") or [])
    cutoff = doc["official_cutoff"]
    national = repo.records[doc["national_policy"]].data["published"]
    regions = [r for r in repo.registries["regions"].values() if r["id"] != "cn"]
    order = {r["id"]: i for i, r in enumerate(sorted(regions, key=lambda r: r["code"]))}

    rows = []
    for p in records["policy"]:
        if p["deleted"] or p["level"] != "provincial" or p["id"] in excluded:
            continue
        if not any("green-direct" in (prov.get("mechanisms") or []) for prov in p["provisions"]):
            continue
        rows.append({
            "id": p["id"], "region": p["region"], "title": p["title"], "doc_number": p["doc_number"], "published": p["published"],
            "doc_status": p["doc_status"], "draft": p["doc_status"] == "draft",
            "before_national": _clearly_before(p["published"], national),
            "after_cutoff": not _on_or_before(p["published"], cutoff),
            "evidence_level": p["evidence_level"], "evidence_label": p["evidence_label"], "agent_read": p["agent_read"],
            "checked_on": p["checked_on"], "stale": p["stale"],
            "source_urls": [repo.records[s].data["url"] for s in p["sources"]],
        })
    rows.sort(key=lambda r: (order[r["region"]], r["published"].lstrip("~"), r["id"]))

    clues = {c["region"]: c for c in doc.get("clues") or []}
    none = {c["region"]: c for c in doc.get("searched_none") or []}
    coverage = []
    for region in sorted(regions, key=lambda r: r["code"]):
        mine = [r for r in rows if r["region"] == region["id"]]
        final = [r for r in mine if not r["draft"]]
        if final:
            state, detail = "included", f"{len(final)} 份"
        elif mine:
            state, detail = "draft-only", ""
        elif region["id"] in clues:
            state, detail = "clue", ""
        elif region["id"] in none:
            state, detail = "searched-none", none[region["id"]].get("searched_on", "")
        else:
            state, detail = "not-searched", ""
        coverage.append({"region": region["id"], "name": region["name"], "state": state, "detail": detail})

    final_rows = [r for r in rows if not r["draft"]]
    by_cutoff = {r["region"] for r in final_rows if not r["after_cutoff"]}
    official = repo.records[doc["official_count"]].data
    summary = {
        "official_count": official["value"],
        "official_number_id": doc["official_count"],
        "official_cutoff": cutoff,
        "included_regions": len({r["region"] for r in final_rows}),
        "included_regions_by_cutoff": len(by_cutoff),
        "included_regions_after_cutoff_only": len({r["region"] for r in final_rows} - by_cutoff),
        "file_rows": len(final_rows),
        "draft_rows": len(rows) - len(final_rows),
        "clue_regions": sum(1 for c in coverage if c["state"] == "clue"),
        "not_searched": sum(1 for c in coverage if c["state"] == "not-searched"),
        "gap": int(official["value"]) - len(by_cutoff),
    }
    names = {r["id"]: r["name"] for r in regions}
    return {
        "rows": rows, "coverage": coverage, "summary": summary,
        "national_policy": doc["national_policy"],
        "clues": [{**c, "name": names[c["region"]]} for c in sorted(clues.values(), key=lambda c: order[c["region"]])],
        "search_method": doc.get("search_method", ""), "second_count_note": doc.get("second_count_note", ""),
    }


def reconciliation_views(records: dict) -> list[dict]:
    """口径对账页的数据：各取值并排，差额相对最小的取值计算。"""
    from decimal import Decimal

    numbers = {n["id"]: n for n in records["number"]}
    out = []
    for rec in records["reconciliation"]:
        if rec["deleted"]:
            continue
        picked = [numbers[i] for i in rec["numbers"]]
        low = min(Decimal(n["value"]) for n in picked)
        rows = []
        for n in sorted(picked, key=lambda n: Decimal(n["value"])):
            diff = Decimal(n["value"]) - low
            rows.append({"id": n["id"], "is_min": diff == 0, "diff": format(diff.normalize(), "f"),
                         "diff_pct": str((diff / low * 100).quantize(Decimal("1"))) if low > 0 else ""})
        units = {n["unit"] for n in picked}
        out.append({"id": rec["id"], "rows": rows, "unit": units.pop() if len(units) == 1 else "",
                    "sources": sorted({s for n in picked for s in n["sources"]})})
    return out


def compile_dataset(repo: Repo, commit: str, built_at: str, changes: list | None = None) -> tuple[dict, dict]:
    """changes 是提交历史算出的近期变化；None 表示这次构建没有读历史。"""
    types = repo.schema["types"]
    records = {name: [] for name in types}
    stale_days = int(repo.config["thresholds"]["stale_days"])
    for record in sorted(repo.records.values(), key=lambda r: r.id):
        item = {"id": record.id, "type": record.type, "type_label": types[record.type]["label"], **record.data}
        item["deleted"] = bool(record.data.get("tombstone"))
        item["checked_on"] = checked_on(record.type, record.data)
        item["stale"] = not item["deleted"] and is_stale(item["checked_on"], built_at[:10], stale_days)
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
        "stale": sum(1 for r in live if r["stale"]),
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
        "stale_days": stale_days,
        "type_labels": {name: t["label"] for name, t in types.items()},
        "value_labels": _labels(repo.schema),
        "registries": {name: list(rows.values()) for name, rows in repo.registries.items()},
        "records": records,
        "stats": stats,
        "gdl_overview": gdl_overview(repo, records),
        "reconciliations": reconciliation_views(records),
        "changes": changes or [],
        "changes_available": changes is not None,
    }
    return dataset, build
