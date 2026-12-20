"""汇编：把校验过的资料库变成一份数据集和一份构建清单。

网页、打印页、数据下载、资料库状况页都只读数据集。派生字段只在这里算一次。
"""
from __future__ import annotations

import datetime
import re
from collections import Counter

from cpc import derive, formulas
from cpc.loader import LIST_PAGES, Repo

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


STATUS_TIER_ORDER = ("micro", "any")


def _provision(repo: Repo, by_id: dict, ref: str) -> dict:
    """把"政策编号#条文子编号"展开成页面要用的几项。"""
    pid, key = ref.split("#", 1)
    pol = by_id[pid]
    prov = next(p for p in pol["provisions"] if p["key"] == key)
    return {"ref": ref, "policy": pid, "key": key, "title": pol["title"], "doc_number": pol["doc_number"], "published": pol["published"],
            "where": prov["where"], "quote": prov["quote"], "mechanisms": prov.get("mechanisms") or [],
            "evidence_level": pol["evidence_level"], "evidence_label": pol["evidence_label"], "agent_read": pol["agent_read"],
            "checked_on": pol["checked_on"], "stale": pol["stale"]}


def _case(p: dict) -> dict:
    tier = p["derived_scale"]["tier"]
    return {"id": p["id"], "title": p["title"], "region": p["region"], "scale_raw": p["scale"]["raw"], "tier": tier,
            "beyond_definition": tier not in ("micro", "undisclosed"), "progress": p["progress"],
            "original_terms": p.get("original_terms") or [], "host_site_type": p.get("host_site_type") or "",
            "evidence_level": p["evidence_level"], "evidence_label": p["evidence_label"], "agent_read": p["agent_read"],
            "checked_on": p["checked_on"], "stale": p["stale"]}


def _site_cell(statuses: list[dict], region: str, site_type: str, mechanism: str | None) -> dict | None:
    """场站表的一格：同一格有"微型"和"不分规模"两条时取微型那条。没有记录返回 None，页面显示"未查"。"""
    if not mechanism:
        return None
    found = [s for s in statuses if not s["deleted"] and s["region"] == region and s.get("host_site_type") == site_type
             and s["mechanism"] == mechanism and s["scale_tier"] in STATUS_TIER_ORDER]
    found.sort(key=lambda s: STATUS_TIER_ORDER.index(s["scale_tier"]))
    return {"id": found[0]["id"], "value": found[0]["value"], "scale_tier": found[0]["scale_tier"],
            "preliminary": found[0].get("judgment") == "preliminary"} if found else None


def micro_topic(repo: Repo, records: dict) -> dict | None:
    """微算力专题页的数据：术语对照、政策条文清单、案例核实表、"放进已建成的场站"一节。"""
    doc = repo.lists.get("micro-compute")
    if doc is None:
        return None
    by_id = {r["id"]: r for items in records.values() for r in items}
    terms = [{**t, "provision": _provision(repo, by_id, t["provision"]) if t.get("provision") else None} for t in doc.get("terms") or []]
    admit = {t["term"] for t in terms}
    compute = [p for p in records["project"] if not p["deleted"] and p.get("kind") != "station"]
    cases = [_case(p) for p in compute if admit & set(p.get("original_terms") or [])]
    site_types = repo.registries["site-types"]
    matters = doc.get("site_matters") or []
    grid = [{"site_type": st["id"], "name": st["name"], "includes": st.get("includes", ""),
             "cells": [_site_cell(records["status"], "cn", st["id"], m.get("mechanism")) for m in matters],
             "cases": [_case(p) for p in compute if p.get("host_site_type") == st["id"]]} for st in site_types.values()]
    site_provisions = []
    for row in doc.get("site_provisions") or []:
        ref, note = (row["ref"], row.get("note", "")) if isinstance(row, dict) else (row, "")
        site_provisions.append({**_provision(repo, by_id, ref), "note": note})
    known = {x for m in matters for x in [m.get("mechanism")] + (m.get("also") or []) if x}
    shown = set()
    by_matter = []
    for m in matters:
        items = []
        for p in site_provisions:
            if set([m.get("mechanism")] + (m.get("also") or [])) & set(p["mechanisms"]):
                items.append({**p, "repeat_of": next((x["label"] for x in by_matter if any(q["ref"] == p["ref"] for q in x["provisions"])), "")})
                shown.add(p["ref"])
        by_matter.append({"label": m["label"], "mechanism": m.get("mechanism"), "pending": m.get("pending", ""), "provisions": items})
    other = [p for p in site_provisions if not (known & set(p["mechanisms"]))]
    any_cell = any(c for row in grid for c in row["cells"])
    return {
        "conclusion": doc.get("conclusion", ""), "judged_on": doc.get("judged_on", ""),
        "cleanup_notice": _provision(repo, by_id, doc["cleanup_provision"]) if doc.get("cleanup_provision") else None,
        "terms": terms,
        "policies": [{**row, "title": by_id[row["policy"]]["title"], "doc_number": by_id[row["policy"]]["doc_number"],
                      "published": by_id[row["policy"]]["published"], "evidence_level": by_id[row["policy"]]["evidence_level"],
                      "evidence_label": by_id[row["policy"]]["evidence_label"], "agent_read": by_id[row["policy"]]["agent_read"],
                      "checked_on": by_id[row["policy"]]["checked_on"], "stale": by_id[row["policy"]]["stale"]}
                     for row in doc.get("policies") or []],
        "cases": cases, "site_matters": matters, "site_grid": grid, "site_by_matter": by_matter, "site_other": other,
        "site_any_cell": any_cell, "site_summary": doc.get("site_summary") or [],
        "search_method": doc.get("search_method", ""), "site_clues": doc.get("site_clues") or [],
    }


def company_page(repo: Repo, records: dict, gdl: dict | None, list_name: str) -> dict | None:
    """企业对照页的数据：公司披露的总数、按省对照表、场站表、按写明的规则分组。"""
    from decimal import Decimal

    doc = repo.lists.get(list_name)
    if doc is None:
        return None
    company = repo.registries["companies"][doc["company"]]
    by_id = {r["id"]: r for items in records.values() for r in items}
    regions = repo.registries["regions"]
    order = {r["id"]: r["code"] for r in regions.values()}
    stations = [p for p in records["project"] if not p["deleted"] and p.get("kind") == "station" and p.get("owner_company") == doc["company"]]
    stations.sort(key=lambda p: (order[p["region"]], p["id"]))
    coverage = {c["region"]: c["state"] for c in (gdl or {}).get("coverage", [])}
    gdl_rows = {}
    for r in (gdl or {}).get("rows", []):
        if not r["draft"]:
            gdl_rows.setdefault(r["region"], []).append({"id": r["id"], "title": r["title"]})
    matters = doc.get("site_matters") or []
    disclosed = {row["region"]: row for row in doc.get("province_disclosed") or []}
    province_ids = sorted({p["region"] for p in stations} | set(disclosed), key=lambda r: order[r])
    provinces = []
    for rid in province_ids:
        mine = [p for p in stations if p["region"] == rid]
        known = [Decimal(p["station"]["capacity_mw"]) for p in mine if p["station"].get("capacity_mw")]
        provinces.append({
            "region": rid, "name": regions[rid]["name"], "stations": len(mine),
            "capacity_mw": format(sum(known, Decimal(0)).normalize(), "f") if known else "", "capacity_unknown": len(mine) - len(known),
            "disclosed": disclosed.get(rid), "gdl_state": coverage.get(rid, "not-searched"), "gdl_policies": gdl_rows.get(rid, []),
            "cells": [_site_cell(records["status"], rid, "new-energy-station", m.get("mechanism")) for m in matters],
        })
    totals = [{**t, "number": by_id[t["number"]]} for t in doc.get("official_totals") or []]
    cat_labels = {"wind": "风电", "solar": "光伏", "other": "原文没有写电源种类", "storage": "储能电站"}
    by_category = []
    for cat, label in cat_labels.items():
        mine = [p for p in stations if p["station"].get("category") == cat]
        mw = [Decimal(p["station"]["capacity_mw"]) for p in mine if p["station"].get("capacity_mw")]
        if mine:
            by_category.append({"category": cat, "label": label, "count": len(mine), "capacity_unknown": len(mine) - len(mw),
                                "capacity_mw": format(sum(mw, Decimal(0)).normalize(), "f") if mw else ""})
    # 储能电站的功率不是发电装机，不进合计，也不进占比
    generating = [p for p in stations if p["station"].get("category") != "storage"]
    known_all = [Decimal(p["station"]["capacity_mw"]) for p in generating if p["station"].get("capacity_mw")]
    total_mw = sum(known_all, Decimal(0))
    compare = by_id.get(doc.get("compare_total") or "")
    share = after = None
    if compare and known_all and Decimal(compare["value"]) > 0 and compare["unit"] == "万千瓦":
        share = str((total_mw / 10 / Decimal(compare["value"]) * 100).quantize(Decimal("0.1")))
        after = sum(1 for p in stations if str(p["station"].get("commissioned", ""))[:4] > str(compare["year"])[:4])
    notes = doc.get("station_notes") or {}
    with_rule = [p for p in provinces if p["gdl_state"] == "included"]
    without = [p for p in provinces if p["gdl_state"] != "included"]
    summary = (gdl or {}).get("summary") or {}
    return {
        "company": company, "list": list_name, "cutoff": doc.get("cutoff", ""), "search_method": doc.get("search_method", ""),
        "scope_note": doc.get("scope_note", ""), "totals": totals, "province_note": doc.get("province_note", ""),
        "province_source": doc.get("province_source", ""), "province_as_of": doc.get("province_as_of", ""),
        "station_count": len(stations), "station_capacity_mw": format(total_mw.normalize(), "f") if known_all else "",
        "station_capacity_wan_kw": format((total_mw / 10).normalize(), "f") if known_all else "",
        "station_capacity_unknown": sum(1 for p in stations if not p["station"].get("capacity_mw")),
        "station_by_category": by_category,
        "compare_total": compare, "station_share_pct": share, "stations_after_compare": after,
        "provinces": provinces, "site_matters": matters, "any_cell": any(c for p in provinces for c in p["cells"]),
        "stations": [{"id": p["id"], "title": p["title"], "region": p["region"], **p["station"],
                      "evidence_level": p["evidence_level"], "evidence_label": p["evidence_label"], "agent_read": p["agent_read"],
                      "checked_on": p["checked_on"], "stale": p["stale"], "progress": p["progress"], "note": notes.get(p["id"], ""),
                      "sources": [{"id": s, "publisher": by_id[s]["publisher"], "published": by_id[s]["published"]} for s in p["sources"]]}
                     for p in stations],
        "disclosures": [{**d, "source": by_id[d["source"]]} for d in doc.get("disclosures") or []],
        "groups": {
            "with_rule": [{"region": p["region"], "name": p["name"]} for p in with_rule],
            "without_rule": [{"region": p["region"], "name": p["name"], "gdl_state": p["gdl_state"]} for p in without],
            "clue_count": sum(1 for p in without if p["gdl_state"] in ("clue", "draft-only")),
            "unsearched_count": sum(1 for p in without if p["gdl_state"] in ("not-searched", "searched-none")),
        },
        "gdl_official_count": summary.get("official_count", ""), "gdl_included_regions": summary.get("included_regions", ""),
        "missing": doc.get("missing") or [], "judged_on": doc.get("judged_on", ""), "clues": doc.get("clues") or [],
        "has_micro": "micro-compute" in repo.lists,
    }

SCALE_TIERS = (("hyperscale", "超大型"), ("large", "大型"), ("small-medium", "中小型"), ("micro", "微型"))


STAGES = ("operating", "under-construction", "approved", "signed-or-planned", "unknown")


def modes_map(repo: Repo, records: dict) -> dict | None:
    """案例与模式图谱：每种主模式的适用条件和案例；案例按有没有一手来源、进展阶段分开。"""
    doc = repo.lists.get("modes")
    if doc is None:
        return None
    by_id = {r["id"]: r for items in records.values() for r in items}
    stage_labels = _labels(repo.schema)["project"]["stage"]
    cases = [p for p in records["project"] if not p["deleted"] and p.get("kind") != "station" and p.get("mode")]

    def case(p: dict) -> dict:
        out = _case(p)
        out.update(mode=p["mode"], mode_name=repo.registries["modes"][p["mode"]]["name"], also_modes=p.get("also_modes") or [],
                   mode_basis=p.get("mode_basis"), mode_note=p.get("mode_note", ""), practices=p.get("practices") or [],
                   power_supply=p.get("power_supply", ""), stage=p.get("stage", "unknown"), stage_label=stage_labels[p.get("stage", "unknown")],
                   primary=p["evidence_level"] != "secondary-report")
        return out

    def conditions(row: dict) -> list[dict]:
        return [{"text": c["text"], **_provision(repo, by_id, c["provision"])} for c in row.get("conditions") or []]

    def order(c: dict):
        return (not c["primary"], STAGES.index(c["stage"]), c["title"])

    modes = []
    for row in doc.get("modes") or []:
        reg = repo.registries["modes"][row["mode"]]
        mine = sorted((case(p) for p in cases if p["mode"] == row["mode"]), key=order)
        modes.append({"id": row["mode"], "name": reg["name"], "summary": reg["summary"], "mechanisms": row["mechanisms"],
                      "conditions": conditions(row), "cases": mine, "primary_count": sum(c["primary"] for c in mine),
                      "also_cases": sorted((case(p) for p in cases if row["mode"] in (p.get("also_modes") or [])), key=order),
                      "no_primary_note": row["no_primary_note"], "number": by_id.get(row.get("number"))})
    rank = {name: i for i, name in enumerate(repo.registries["modes"])}
    modes.sort(key=lambda m: rank[m["id"]])
    practices = []
    for row in doc.get("practices") or []:
        reg = repo.registries["practices"][row["practice"]]
        practices.append({"id": row["practice"], "name": reg["name"], "summary": reg["summary"], "mechanisms": row["mechanisms"],
                          "conditions": conditions(row), "cases": sorted((case(p) for p in cases if row["practice"] in (p.get("practices") or [])), key=order)})
    unclear = sorted((case(p) for p in cases if p["mode"] == "unclear"), key=order)
    unsorted = [_case(p) for p in records["project"] if not p["deleted"] and p.get("kind") != "station" and not p.get("mode")]
    classified = [c for m in modes for c in m["cases"]]
    return {"judged_on": doc["judged_on"], "search_method": doc["search_method"], "modes": modes, "practices": practices,
            "unclear": unclear, "unsorted": unsorted, "clues": doc.get("clues") or [],
            "case_count": len(classified) + len(unclear), "classified_count": len(classified),
            "primary_count": sum(c["primary"] for c in classified), "empty_modes": [m["name"] for m in modes if not m["cases"]]}


def scale_filter(records: dict) -> dict:
    """按规模筛选页的数据：每个规模档一组"明确针对这一档的"，另有"不分规模""未披露""未判定"三组，各档共用。

    只收带规模信息的三类：政策条文（条文写明的规模档）、算力项目（由披露的规模换算）、状态记录。场站记录没有算力规模，不收。
    """
    policies = [r for r in records["policy"] if not r["deleted"]]
    by_id = {r["id"]: r for r in policies}
    projects = [r for r in records["project"] if not r["deleted"] and r.get("kind") != "station"]
    statuses = [r for r in records["status"] if not r["deleted"]]

    def provisions(tier: str) -> list[dict]:
        return [{**_provision(None, by_id, f"{pol['id']}#{pv['key']}"), "host_site_types": pv.get("host_site_types") or []}
                for pol in policies for pv in pol.get("provisions") or [] if tier in (pv.get("stated_scale_tiers") or [])]

    def status_rows(tier: str) -> list[dict]:
        return [{"id": s["id"], "title": s["title"], "region": s["region"], "mechanism": s["mechanism"], "value": s["value"],
                 "host_site_type": s.get("host_site_type") or ""} for s in statuses if s["scale_tier"] == tier]

    def cases(tier: str) -> list[dict]:
        return [_case(p) for p in projects if p["derived_scale"]["tier"] == tier]

    def group(tier: str, with_cases: bool = True) -> dict:
        g = {"provisions": provisions(tier), "projects": cases(tier) if with_cases else [], "statuses": status_rows(tier)}
        g["count"] = len(g["provisions"]) + len(g["projects"]) + len(g["statuses"])
        return g

    undetermined = provisions("undetermined")
    return {
        "tiers": [{"tier": tier, "label": label, "named": group(tier)} for tier, label in SCALE_TIERS],
        "any": group("any", with_cases=False),
        "undisclosed": cases("undisclosed"),
        "undetermined_count": len(undetermined),
        "undetermined_policies": len({p["policy"] for p in undetermined}),
        "station_count": sum(1 for r in records["project"] if not r["deleted"] and r.get("kind") == "station"),
    }


RADAR_VIEWS = (("any", "不分规模"),) + SCALE_TIERS


def radar(repo: Repo, records: dict, gdl: dict | None) -> dict:
    """卡点雷达：地区 × 机制的矩阵。只画不分场站的状态记录；带场站类型的在微算力专题页。

    每个规模档一张表。选了某一档时，格子先取这一档的记录，没有再取"不分规模"的那条。
    没有任何状态记录的省不出现在表里，只计数。
    """
    statuses = [s for s in records["status"] if not s["deleted"] and not s.get("host_site_type")]
    leveled = {r["id"]: r for kind in ("policy", "project") for r in records[kind]}
    mechanisms = list(repo.registries["mechanisms"].values())
    regions = list(repo.registries["regions"].values())
    index = {(s["region"], s["mechanism"], s["scale_tier"]): s for s in statuses}

    def cell(region: str, mechanism: str, tier: str) -> dict | None:
        s = index.get((region, mechanism, tier)) or index.get((region, mechanism, "any"))
        if not s:
            return None
        refs = [b.get("provision", "").split("#")[0] or b.get("project", "") for b in s["basis"]]
        return {"id": s["id"], "value": s["value"], "scale_tier": s["scale_tier"], "borrowed": s["scale_tier"] != tier,
                "thresholds": sum(1 for b in s["basis"] if b.get("threshold_note")),
                "preliminary": s.get("judgment") == "preliminary",
                "partly_unverified": any(leveled[r]["evidence_level"] not in derive.VERIFIED_LEVELS for r in refs if r in leveled),
                "type": "status", "checked_on": s["checked_on"], "stale": s["stale"]}

    searched = {s["region"] for s in statuses}
    shown = [r for r in regions if r["id"] in searched or r["id"] == "cn"]
    views = [{"tier": tier, "label": label,
              "rows": [{"region": r["id"], "name": r["name"], "cells": [cell(r["id"], m["id"], tier) for m in mechanisms]} for r in shown],
              "count": sum(1 for s in statuses if s["scale_tier"] == tier)} for tier, label in RADAR_VIEWS]
    included = [c for c in (gdl or {}).get("coverage") or [] if c["state"] == "included"]
    excluded = set((repo.config.get("radar") or {}).get("national_target_excludes") or [])
    national = [m for m in mechanisms if m["id"] not in excluded]
    target = [("cn", m["id"]) for m in national] + [(c["region"], "green-direct") for c in included]
    done = [t for t in target if (t[0], t[1], "any") in index]
    return {
        "mechanisms": mechanisms, "views": views, "status_count": len(statuses),
        "site_typed_count": sum(1 for s in records["status"] if not s["deleted"] and s.get("host_site_type")),
        "unsearched": [r["name"] for r in regions if r["id"] not in searched and r["id"] != "cn"],
        "preliminary_count": sum(1 for s in statuses if s.get("judgment") == "preliminary"),
        "target": {"total": len(target), "done": len(done), "national": len(national),
                   "preliminary": sum(1 for t in done if index[(t[0], t[1], "any")].get("judgment") == "preliminary"),
                   "missing_national": [m["name"] for m in national if ("cn", m["id"], "any") not in index],
                   "excluded": [m["name"] for m in mechanisms if m["id"] in excluded], "provinces": [c["name"] for c in included],
                   "missing_provinces": [c["name"] for c in included if (c["region"], "green-direct", "any") not in index]},
    }


def economics(repo: Repo, records: dict, built_at: str) -> dict | None:
    """经济账页面用的汇编结果：每个情景的参数来历、默认值和静态结果。没有情景记录时返回 None。"""
    scenarios = sorted((s for s in records["scenario"] if not s["deleted"] and s.get("formula") in formulas.FORMULAS), key=lambda s: s["code"])
    if not scenarios:
        return None
    numbers = {n["id"]: n for n in records["number"]}
    built = datetime.datetime.strptime(built_at, "%Y-%m-%dT%H:%M:%SZ") + datetime.timedelta(hours=8)  # 按北京时间算月份
    built_month = built.strftime("%Y-%m")
    region_names = {r["id"]: r["name"] for r in repo.registries["regions"].values()}
    mode_names = {m["id"]: m["name"] for m in repo.registries["modes"].values()}
    wd = repo.config["work_definition"]
    definitions = {"it_kw": format(float(wd["micro_max_racks"]) * float(wd["kw_per_rack"]), "g"), "grec_share": "0", "grec_price": "0"}

    def number_view(nid: str) -> dict:
        n = numbers[nid]
        return {"id": nid, "title": n["title"], "value": n["value"], "unit": n["unit"], "region": n.get("region") or "*",
                "region_name": region_names.get(n.get("region") or "", "不分地区"), "year": n.get("year", ""),
                "evidence_level": n.get("evidence_level"), "evidence_label": n.get("evidence_label"), "agent_read": n.get("agent_read", False),
                "checked_on": n.get("checked_on", ""), "stale": n.get("stale", False), "type": "number",
                # 按月公布的价格：记录写到月，构建时已经过了那个月，页面上要提醒
                "month_passed": bool(re.fullmatch(r"\d{4}-\d{2}", n.get("year", ""))) and built_month > n["year"]}

    out = []
    regions: list[str] = []
    for s in scenarios:
        spec = formulas.FORMULAS[s["formula"]]
        by_key = {p["key"]: p for p in s["params"]}
        params = []
        for key in spec["params"]:
            p = by_key[key]
            item = {"key": key, **formulas.PARAMS[key], "origin": p["origin"], "reason": p.get("reason", ""),
                    "references": [number_view(n) for n in p.get("references") or [] if n in numbers and not numbers[n]["deleted"]]}
            if p["origin"] == "definition":
                item["default"] = definitions[key]
                item["definition"] = formulas.DEFINITIONS[key]
            elif p["origin"] == "number":
                item["numbers"] = [number_view(n) for n in p.get("numbers") or [] if n in numbers and not numbers[n]["deleted"]]
                item["by_region"] = {n["region"]: n["value"] for n in item["numbers"]}
                regions += [r for r in item["by_region"] if r != "*" and r not in regions]
            params.append(item)
        out.append({"id": s["id"], "code": s["code"], "title": s["title"], "mode": s["mode"], "mode_name": mode_names.get(s["mode"], s["mode"]),
                    "formula": s["formula"], "baseline": bool(s.get("baseline")), "summary": s["summary"], "note": s["note"],
                    "assumptions": spec["assumptions"], "params": params,
                    "outputs": [{"key": k, "label": formulas.OUTPUTS[k][0], "unit": formulas.OUTPUTS[k][1], "digits": formulas.OUTPUTS[k][2]} for k in spec["outputs"]]})
    order = [r for r in region_names if r in regions]

    def static(s: dict, region: str) -> dict:
        """禁用脚本时显示的默认结果。只要有一个参数没有默认值，就不给结果，列出缺的参数。"""
        values, missing = {}, []
        for p in s["params"]:
            raw = p.get("default") if p["origin"] == "definition" else (p.get("by_region") or {}).get(region, (p.get("by_region") or {}).get("*"))
            if raw is None:
                missing.append(p["label"])
            else:
                values[p["key"]] = float(raw)
        if missing or formulas.check_inputs(s["formula"], values):
            need = formulas.per_kwh_params(s["formula"])  # 只差用电规模那几个数时，先给每度电的数
            per_kwh = formulas.compute_per_kwh(s["formula"], values) if need and not formulas.check_inputs(s["formula"], values, need) else None
            return {"region": region, "region_name": region_names.get(region, ""), "complete": False, "missing": missing, "per_kwh": per_kwh}
        return {"region": region, "region_name": region_names.get(region, ""), "complete": True, "missing": [], "per_kwh": None,
                "result": formulas.compute(s["formula"], values)}

    for s in out:
        s["static"] = [static(s, r) for r in (order or ["*"])]
    page_scenarios = [{"id": s["id"], "code": s["code"], "title": s["title"], "formula": s["formula"], "baseline": s["baseline"],
                       "params": [{"key": p["key"], "origin": p["origin"], "default": p.get("default"), "by_region": p.get("by_region") or {}} for p in s["params"]]}
                      for s in out]
    return {"scenarios": out, "regions": [{"id": r, "name": region_names[r]} for r in order],
            "page_data": {"spec": formulas.spec_for_page(), "scenarios": page_scenarios}}


# 选址与接入指引的四列（定稿第 6.3 节）。"电价"一列不下判断：所有者 2026-12-06 定过，它不是一件可以申请去办的事，
# 判定标准套不上，所以这一列只列条文。
GUIDE_MATTERS = (("grid-connection", "接入电压与报装", True), ("tariff-capacity-charge", "电价", False),
                 ("green-direct", "绿电直连", True), ("vpp-demand-response", "虚拟电厂与需求响应", True))


def guide(repo: Repo, records: dict) -> dict | None:
    """选址与接入指引：每个地区一张表，行是规模档，列是四个事项。先做全国一张表，各省只列已有判断的格子。

    格子取这一档的状态记录，没有再取"不分规模"的那条；门槛原句直接显示。没有状态记录时返回 None。
    """
    statuses = [s for s in records["status"] if not s["deleted"] and not s.get("host_site_type")]
    wanted = {m for m, _, judged in GUIDE_MATTERS if judged}
    if not any(s["mechanism"] in wanted for s in statuses):
        return None
    by_id = {r["id"]: r for items in records.values() for r in items}
    index = {(s["region"], s["mechanism"], s["scale_tier"]): s for s in statuses}
    regions = list(repo.registries["regions"].values())

    def view(s: dict, tier: str) -> dict:
        thresholds = []
        for b in s["basis"]:
            if b.get("threshold_note"):
                ref = b.get("provision")
                pid = ref.split("#")[0] if ref else b.get("project", "")
                thresholds.append({"note": b["threshold_note"], "record": pid, "anchor": ref.split("#")[1] if ref else "",
                                   "title": by_id[pid]["title"] if pid in by_id else pid})
        return {"id": s["id"], "value": s["value"], "scale_tier": s["scale_tier"], "borrowed": s["scale_tier"] != tier,
                "preliminary": s.get("judgment") == "preliminary", "thresholds": thresholds, "rationale": s.get("rationale", ""),
                "type": "status", "checked_on": s["checked_on"], "stale": s["stale"]}

    def cell(region: str, mechanism: str, tier: str) -> dict | None:
        s = index.get((region, mechanism, tier)) or index.get((region, mechanism, "any"))
        return view(s, tier) if s else None

    def provisions(region: str, mechanism: str) -> list[dict]:
        out = []
        for pol in records["policy"]:
            if pol["deleted"] or pol["region"] != region or pol.get("doc_status") in ("expired", "repealed", "draft"):
                continue
            out += [_provision(repo, by_id, f"{pol['id']}#{p['key']}") for p in pol["provisions"] if mechanism in (p.get("mechanisms") or [])]
        return out

    def table(region: dict) -> dict:
        rid = region["id"]
        columns = []
        for mech, name, judged in GUIDE_MATTERS:
            col = {"mechanism": mech, "name": name, "judged": judged}
            if judged:
                col["any"] = cell(rid, mech, "any")
                col["tiers"] = [{"tier": t, "label": label, "cell": index.get((rid, mech, t)) and view(index[(rid, mech, t)], t)} for t, label in SCALE_TIERS]
            else:
                col["provisions"] = provisions(rid, mech)
            columns.append(col)
        rows = [{"tier": t, "label": label,
                 "cells": [{"own": c["tiers"][i]["cell"], "any": c["any"]} if c["judged"] else {"provisions": len(c["provisions"])} for c in columns]}
                for i, (t, label) in enumerate(SCALE_TIERS)]
        filled = sum(1 for c in columns if (c.get("any") or any(x["cell"] for x in c.get("tiers", []))) or c.get("provisions"))
        return {"region": rid, "name": region["name"], "columns": columns, "rows": rows, "filled": filled,
                "tier_specific": sum(1 for c in columns for x in c.get("tiers", []) if x["cell"])}

    tables = [table(r) for r in regions]
    national = next((t for t in tables if t["region"] == "cn"), None)
    provinces = [t for t in tables if t["region"] != "cn" and t["filled"]]
    return {"matters": [{"mechanism": m, "name": n, "judged": j} for m, n, j in GUIDE_MATTERS], "national": national, "provinces": provinces,
            "unsearched": [t["name"] for t in tables if t["region"] != "cn" and not t["filled"]],
            "preliminary_count": sum(1 for s in statuses if s["mechanism"] in wanted and s.get("judgment") == "preliminary")}


# 方块示意图：每个省级地区一个方块，按大致方位排在 9 列 8 行的格子里。不画边界，不是地图。
# 台湾、香港、澳门也各占一格，标"本报告未涉及"，不参与统计。
TILE_GRID = {
    "cn-23": (8, 0),
    "cn-15": (5, 1), "cn-21": (7, 1), "cn-22": (8, 1),
    "cn-65": (0, 2), "cn-62": (2, 2), "cn-64": (3, 2), "cn-14": (4, 2), "cn-13": (5, 2), "cn-11": (6, 2), "cn-12": (7, 2),
    "cn-54": (0, 3), "cn-63": (1, 3), "cn-61": (3, 3), "cn-41": (4, 3), "cn-37": (5, 3), "cn-32": (6, 3),
    "cn-51": (2, 4), "cn-50": (3, 4), "cn-42": (4, 4), "cn-34": (5, 4), "cn-31": (6, 4),
    "cn-53": (2, 5), "cn-52": (3, 5), "cn-43": (4, 5), "cn-36": (5, 5), "cn-33": (6, 5),
    "cn-45": (3, 6), "cn-44": (4, 6), "cn-35": (5, 6),
    "cn-46": (3, 7),
}
TILE_OUT_OF_SCOPE = [("台湾", 6, 6), ("澳门", 4, 7), ("香港", 5, 7)]
ATLAS_LAYERS = [("gdl", "绿电直连", "有没有配套文件、能不能做"), ("policy", "政策文件", "库里录了几份"),
                ("project", "案例和场站", "库里录了几个"), ("number", "数字", "电价等数字录了几条")]


def atlas(repo: Repo, records: dict, gdl: dict | None) -> dict:
    """按地区归集：每个地区名下有哪些状态判断、政策文件、案例和场站、数字。首页的方块示意图和地区面板都从这里读。

    记录只到省一级，所以面板也只到省；市、县两级要等项目和场站记录有了所在市县的字段。
    """
    regions = list(repo.registries["regions"].values())
    mechanisms = {m["id"]: m["name"] for m in repo.registries["mechanisms"].values()}
    sites = {s["id"]: s["name"] for s in repo.registries["site-types"].values()}
    coverage = {c["region"]: c["state"] for c in (gdl or {}).get("coverage") or []}
    live = {kind: [r for r in records[kind] if not r["deleted"]] for kind in ("status", "policy", "project", "number")}
    places = repo.registries.get("localities") or {}

    def drill(projects: list[dict]) -> dict:
        """省以下：按市、县把项目和场站分组。只用记录里填了的市县；原文只写到县的县直接挂在省下。"""
        def item(p):
            return {"id": p["id"], "title": p["title"], "station": p.get("kind") == "station"}
        cities: dict[str, dict] = {}
        loose: dict[str, dict] = {}
        unplaced = []
        for p in projects:
            row = places.get(p.get("locality") or "")
            if not row:
                unplaced.append(item(p))
                continue
            parent = row.get("parent") if row["level"] == "county" else None
            city_id = parent or (row["id"] if row["level"] == "city" else None)
            if city_id:
                city = cities.setdefault(city_id, {"id": city_id, "name": places[city_id]["name"], "items": [], "counties": {}, "count": 0})
                city["count"] += 1
                if row["level"] == "county":
                    city["counties"].setdefault(row["id"], {"id": row["id"], "name": row["name"], "items": []})["items"].append(item(p))
                else:
                    city["items"].append(item(p))
            else:
                loose.setdefault(row["id"], {"id": row["id"], "name": row["name"], "items": []})["items"].append(item(p))
        order = list(places)
        by_order = lambda rows: sorted(rows, key=lambda x: order.index(x["id"]))
        city_rows = [{**c, "counties": by_order(c["counties"].values())} for c in by_order(cities.values())]
        return {"cities": city_rows, "counties": by_order(loose.values()), "unplaced": unplaced,
                "placed": len(projects) - len(unplaced),
                "county_count": len(loose) + sum(len(c["counties"]) for c in city_rows)}

    def panel(region: dict) -> dict:
        rid = region["id"]
        statuses = [{"id": s["id"], "value": s["value"], "mechanism": mechanisms.get(s["mechanism"], s["mechanism"]),
                     "site": sites.get(s.get("host_site_type") or "", ""), "scale_tier": s["scale_tier"],
                     "preliminary": s.get("judgment") == "preliminary", "type": "status", "checked_on": s["checked_on"], "stale": s["stale"]}
                    for s in live["status"] if s.get("region") == rid]
        projects = [p for p in live["project"] if p.get("region") == rid]
        brief = lambda items: [{"id": r["id"], "title": r["title"]} for r in items]
        green = next((s for s in live["status"] if s.get("region") == rid and s["mechanism"] == "green-direct"
                      and s["scale_tier"] == "any" and not s.get("host_site_type")), None)
        counts = {"gdl": 1 if green else 0, "policy": sum(1 for p in live["policy"] if p.get("region") == rid),
                  "project": len(projects), "number": sum(1 for n in live["number"] if n.get("region") == rid)}
        return {"id": rid, "name": region["name"], "counts": counts, "statuses": statuses,
                "gdl": {"id": green["id"], "value": green["value"], "preliminary": green.get("judgment") == "preliminary"} if green else None,
                "gdl_state": coverage.get(rid, ""),
                "policies": [{"id": p["id"], "title": p["title"], "doc_number": p.get("doc_number", "")} for p in live["policy"] if p.get("region") == rid],
                "cases": brief(p for p in projects if p.get("kind") != "station"),
                "stations": brief(p for p in projects if p.get("kind") == "station"),
                "numbers": brief(n for n in live["number"] if n.get("region") == rid),
                "drill": drill(projects),
                "empty": not statuses and not any(counts.values())}

    panels = {r["id"]: panel(r) for r in regions}
    tops = {key: max((p["counts"][key] for rid, p in panels.items() if rid != "cn"), default=0) for key, _, _ in ATLAS_LAYERS}

    def level(key: str, n: int) -> int:
        """0 是没有；有的按最多的那个省分成三档，只用来定方块颜色的深浅。"""
        return 0 if not n else min(3, 1 + (3 * (n - 1)) // max(tops[key], 1))

    tiles = [{"id": rid, "name": panels[rid]["name"], "col": col + 1, "row": row + 1,
              "levels": {key: level(key, panels[rid]["counts"][key]) for key, _, _ in ATLAS_LAYERS}}
             for rid, (col, row) in TILE_GRID.items() if rid in panels]
    provinces = [p for rid, p in panels.items() if rid != "cn"]
    return {"layers": [{"key": k, "name": n, "hint": h} for k, n, h in ATLAS_LAYERS], "tiles": tiles,
            "out_of_scope": [{"name": n, "col": c + 1, "row": r + 1} for n, c, r in TILE_OUT_OF_SCOPE],
            "national": panels.get("cn"), "provinces": provinces,
            "with_records": sum(1 for p in provinces if not p["empty"]), "province_count": len(provinces),
            "placed": sum(p["drill"]["placed"] for p in provinces), "project_total": sum(p["counts"]["project"] for p in provinces),
            "city_count": sum(len(p["drill"]["cities"]) for p in provinces), "county_count": sum(p["drill"]["county_count"] for p in provinces),
            "missing_tiles": [p["name"] for p in provinces if p["id"] not in TILE_GRID]}


def compile_dataset(repo: Repo, commit: str, built_at: str, changes: list | None = None) -> tuple[dict, dict]:
    """changes 是提交历史算出的近期变化；None 表示这次构建没有读历史。"""
    types = repo.schema["types"]
    records = {name: [] for name in types}
    stale_days = int(repo.config["thresholds"]["stale_days"])
    status_review_days = int(repo.config["thresholds"]["status_review_days"])
    for record in sorted(repo.records.values(), key=lambda r: r.id):
        item = {"id": record.id, "type": record.type, "type_label": types[record.type]["label"], **record.data}
        item["deleted"] = bool(record.data.get("tombstone"))
        item["checked_on"] = checked_on(record.type, record.data)
        item["stale_days"] = status_review_days if record.type == "status" else stale_days
        item["stale"] = not item["deleted"] and is_stale(item["checked_on"], built_at[:10], item["stale_days"])
        if record.type in LEVELED:
            level = derive.evidence_level(record, repo)
            v = record.data.get("verification") or {}
            item["evidence_level"] = level
            item["evidence_label"] = derive.LEVEL_LABELS[level]
            item["agent_read"] = v.get("method") == "agent" and not v.get("verified_on")
        if record.type == "project" and record.data.get("kind") != "station":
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
    gdl = gdl_overview(repo, records)
    # 清单文件里的判断日期和记录一样会过期：超过阈值就在页面的判断块和资料库状况页上提示。
    list_pages = [{"name": name, "title": LIST_PAGES[name][0], "href": LIST_PAGES[name][1], "checked_on": str(doc.get("judged_on") or ""),
                   "stale": is_stale(str(doc.get("judged_on") or ""), built_at[:10], stale_days)}
                  for name, doc in sorted(repo.lists.items())]
    stats["stale_lists"] = [p for p in list_pages if p["stale"]]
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
        "status_review_days": status_review_days,
        "type_labels": {name: t["label"] for name, t in types.items()},
        "value_labels": _labels(repo.schema),
        "registries": {name: list(rows.values()) for name, rows in repo.registries.items()},
        "records": records,
        "stats": stats,
        "gdl_overview": gdl,
        "micro_topic": micro_topic(repo, records),
        "ctg": company_page(repo, records, gdl, "ctg-renewables"),
        "modes_map": modes_map(repo, records),
        "lists": list_pages,
        "scale_filter": scale_filter(records),
        "radar": radar(repo, records, gdl),
        "guide": guide(repo, records),
        "atlas": atlas(repo, records, gdl),
        "economics": economics(repo, records, built_at),
        "reconciliations": reconciliation_views(records),
        "changes": changes or [],
        "changes_available": changes is not None,
    }
    return dataset, build
