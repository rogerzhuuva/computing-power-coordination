import copy
import hashlib
import shutil
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DIRS = {"src": "sources", "num": "numbers", "pol": "policies", "prj": "projects", "sta": "statuses", "rec": "reconciliations", "scn": "scenarios"}
COPY = "<html><p>原文&nbsp;一句</p></html>".encode("utf-8")

HUMAN = {"verified_on": "2026-12-01", "method": "human"}
LOCATOR = {"where": "第 3 页", "quote": "原文一句"}

BASE = {
    "src-doc": {"title": "某通知", "source_type": "original", "publisher": "某委", "published": "2025-05-21",
                "url": "https://example.gov.cn/a.html", "retrieved_on": "2026-12-01",
                "archive": {"kind": "repo-copy", "path": "archive/src-doc.html", "sha256": hashlib.sha256(COPY).hexdigest()}},
    "src-news": {"title": "某报道", "source_type": "secondary-report", "publisher": "某报", "published": "2026-05",
                 "url": "https://example.com/n.html", "retrieved_on": "2026-12-01",
                 "archive": {"kind": "link-only", "sha256": "0" * 64, "reason": "因版权不存副本"}},
    "num-a": {"title": "取值甲", "metric": "dc-electricity-2025", "value": "1700", "original_text": "1700亿千瓦时", "unit": "亿千瓦时",
              "year": "2025", "scope_note": "算力中心", "sources": ["src-doc"], "locator": LOCATOR, "verification": HUMAN},
    "num-b": {"title": "取值乙", "metric": "dc-electricity-2025", "value": "1960", "qualifier": "approx", "original_text": "约1960亿千瓦时",
              "unit": "亿千瓦时", "year": "2025", "scope_note": "数据中心", "sources": ["src-doc"], "locator": LOCATOR, "verification": HUMAN},
    "pol-doc": {"title": "某通知", "doc_number": "某发〔2025〕1号", "level": "national", "region": "cn", "published": "2025-05-21",
                "doc_status": "in-force",
                "provisions": [{"key": "p1", "where": "（一）", "quote": "原文一句", "mechanisms": ["green-direct"], "stated_scale_tiers": ["any"]}],
                "sources": ["src-doc"], "verification": HUMAN},
    "prj-x": {"title": "某项目", "region": "cn-52", "scale": {"raw": "100 个标准机架", "racks": "100"}, "progress": "已投运",
              "sources": ["src-doc"], "locator": LOCATOR, "verification": HUMAN},
    "sta-cn-gd-any": {"title": "全国绿电直连", "region": "cn", "mechanism": "green-direct", "scale_tier": "any", "value": "feasible",
                      "basis": [{"provision": "pol-doc#p1", "threshold_note": "不超过220千伏"}], "judged_on": "2026-12-01", "rationale": "有明文"},
    "sta-cn-vpp-micro": {"title": "全国虚拟电厂微型", "region": "cn", "mechanism": "vpp-demand-response", "scale_tier": "micro",
                         "value": "no-provision",
                         "basis": [{"search": {"terms": ["微型", "边缘"], "searched_on": "2026-12-01", "policies": ["pol-doc"]}}],
                         "judged_on": "2026-12-01", "rationale": "检索无相关条文"},
    "rec-dc": {"title": "2025 年用电量", "metric": "dc-electricity-2025", "numbers": ["num-a", "num-b"], "breakdown": "口径不同",
               "conclusion_type": "undetermined", "rationale": "追不到原始报告", "judged_on": "2026-12-01"},
}


class Workspace:
    def __init__(self, root: Path):
        self.root = root
        self.records = copy.deepcopy(BASE)

    def write(self):
        data = self.root / "data"
        for folder in DIRS.values():
            shutil.rmtree(data / folder, ignore_errors=True)
            (data / folder).mkdir(parents=True)
        for rid, body in self.records.items():
            path = data / DIRS[rid.split("-")[0]] / f"{rid}.yaml"
            path.write_text(yaml.safe_dump({"id": rid, **body}, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return self

    def raw(self, rid: str, text: str, encoding="utf-8"):
        path = self.root / "data" / DIRS[rid.split("-")[0]] / f"{rid}.yaml"
        path.write_bytes(text.encode(encoding))

    def codes(self):
        from cpc.validate import validate
        return sorted({i.code for i in validate(self.root)[1]})

    def issues(self):
        from cpc.validate import validate
        return validate(self.root)[1]


@pytest.fixture
def ws(tmp_path):
    shutil.copytree(ROOT / "schema", tmp_path / "schema")
    shutil.copy(ROOT / "config.yaml", tmp_path / "config.yaml")
    shutil.copytree(ROOT / "data" / "registries", tmp_path / "data" / "registries")
    (tmp_path / "archive").mkdir()
    (tmp_path / "archive" / "src-doc.html").write_bytes(COPY)
    return Workspace(tmp_path).write()
