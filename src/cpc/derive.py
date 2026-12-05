"""派生判定：证据等级和规模档。记录里只存原始事实，页面标注和校验规则都调用这里。

所有者对证据等级、存档规则、规模分段的调整只改这个文件和 config.yaml。
"""
from __future__ import annotations

from decimal import Decimal

from cpc.loader import Record, Repo

SOURCE_RANK = ["original", "gov-repost", "third-party-copy", "secondary-report"]
LEVELS = ["original-verified", "repost-verified", "third-party-verified", "secondary-report", "unverified"]
LEVEL_LABELS = {
    "original-verified": "原件已核对",
    "repost-verified": "转载件已核对",
    "third-party-verified": "第三方转存已核对",
    "secondary-report": "二手报道",
    "unverified": "未核对",
}
VERIFIED_LEVELS = {"original-verified", "repost-verified"}


def is_human_verified(record: Record) -> bool:
    return bool((record.data.get("verification") or {}).get("verified_on"))


def best_source_type(record: Record, repo: Repo) -> str | None:
    types = [repo.records[s].data.get("source_type") for s in record.data.get("sources") or [] if s in repo.records]
    types = [t for t in types if t in SOURCE_RANK]
    return min(types, key=SOURCE_RANK.index) if types else None


def evidence_level(record: Record, repo: Repo) -> str:
    """数字、政策、项目记录的证据等级。"""
    best = best_source_type(record, repo)
    if best == "secondary-report":
        return "secondary-report"
    if best is None or not is_human_verified(record):
        return "unverified"
    return {"original": "original-verified", "gov-repost": "repost-verified", "third-party-copy": "third-party-verified"}[best]


def project_scale_tier(scale: dict, config: dict) -> dict:
    """由披露的规模换算规模档。返回 tier、是否换算、边界是否未核实、微型档内的分段。"""
    wd = config["work_definition"]
    kw_per_rack = Decimal(wd["kw_per_rack"])
    out = {"tier": "undisclosed", "converted": False, "boundary_unverified": False, "micro_segment": None}
    racks = kw = None
    if scale.get("racks"):
        racks = Decimal(scale["racks"])
        kw = racks * kw_per_rack
    elif scale.get("kw") and scale.get("kw_kind") == "it-load":
        kw = Decimal(scale["kw"])
        racks = kw / kw_per_rack
        out["converted"] = True
    if racks is None:
        return out
    large, hyper = int(wd["large_min_racks"]), int(wd["hyperscale_min_racks"])
    if racks <= int(wd["micro_max_racks"]):
        out["tier"] = "micro"
        out["micro_segment"] = "at-or-below-split" if kw <= int(wd["micro_split_kw"]) else "above-split"
    elif racks < large:
        out["tier"] = "small-medium"
    elif racks <= hyper:
        out["tier"] = "large"
    else:
        out["tier"] = "hyperscale"
    out["boundary_unverified"] = racks in (large, hyper)
    return out
