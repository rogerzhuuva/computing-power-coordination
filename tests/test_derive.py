import pytest
import yaml

from conftest import ROOT
from cpc import derive
from cpc.validate import validate

CONFIG = yaml.load((ROOT / "config.yaml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


@pytest.mark.parametrize("scale,tier,flags", [
    ({"racks": "100"}, "micro", {"micro_segment": "above-split"}),          # 100 架 = 250 千瓦
    ({"racks": "64"}, "micro", {"micro_segment": "at-or-below-split"}),     # 64 架 = 160 千瓦
    ({"racks": "101"}, "small-medium", {}),
    ({"racks": "2999"}, "small-medium", {}),
    ({"racks": "3000"}, "large", {"boundary_unverified": True}),
    ({"racks": "10000"}, "large", {"boundary_unverified": True}),
    ({"racks": "10001"}, "hyperscale", {}),
    ({"kw": "250", "kw_kind": "it-load"}, "micro", {"converted": True}),
    ({"kw": "252.5", "kw_kind": "it-load"}, "small-medium", {"converted": True}),
    ({"kw": "250", "kw_kind": "grid-capacity"}, "undisclosed", {}),
    ({"kw": "250", "kw_kind": "unspecified"}, "undisclosed", {}),
    ({"raw": "一个 40 英尺集装箱"}, "undisclosed", {}),
])
def test_project_scale_tier(scale, tier, flags):
    out = derive.project_scale_tier({"raw": "x", **scale}, CONFIG)
    assert out["tier"] == tier
    for key, value in flags.items():
        assert out[key] == value


def level(ws, rid):
    repo, issues = validate(ws.root)
    assert issues == []
    return derive.evidence_level(repo.records[rid], repo)


def test_levels(ws):
    assert level(ws, "num-a") == "original-verified"
    ws.records["src-doc"]["source_type"] = "gov-repost"
    ws.write()
    assert level(ws, "num-a") == "repost-verified"
    ws.records["src-doc"]["source_type"] = "third-party-copy"
    ws.records["sta-cn-gd-any"]["basis"] = [{"search": {"terms": ["x"], "searched_on": "2026-12-01", "policies": ["pol-doc"]}}]
    ws.records["sta-cn-gd-any"]["value"] = "no-provision"
    ws.write()
    assert level(ws, "num-a") == "third-party-verified"


def test_agent_read_record_is_unverified(ws):
    ws.records["num-a"]["verification"] = {"method": "agent", "agent_read_on": "2026-12-01"}
    ws.write()
    assert level(ws, "num-a") == "unverified"


def test_secondary_report_level(ws):
    ws.records["num-a"]["sources"] = ["src-news"]
    ws.records["num-a"].pop("verification")
    ws.write()
    assert level(ws, "num-a") == "secondary-report"
