import json
import shutil

from cpc.cli import main
from cpc.compile import compile_dataset
from cpc.render import check_site, render_site, show_date
from cpc.validate import validate
from conftest import ROOT


def build(ws, out="site"):
    repo, issues = validate(ws.root)
    assert issues == []
    dataset, manifest = compile_dataset(repo, "abc1234def", "2026-12-06T00:00:00Z")
    return dataset, manifest, ws.root / out


def test_site_builds_and_internal_links_resolve(ws):
    dataset, manifest, out = build(ws)
    pages = render_site(dataset, manifest, out)
    assert "index.html" in pages and "records/pol-doc/index.html" in pages
    assert check_site(out, dataset["site"]["base_path"]) == []
    assert json.loads((out / "build.json").read_text())["commit"] == "abc1234def"


def test_renderer_needs_only_the_dataset(ws):
    """模板不得直接读记录文件：删掉资料库目录后，凭数据集仍能渲染出同样的页面。"""
    dataset, manifest, out = build(ws)
    shutil.rmtree(ws.root / "data")
    render_site(json.loads(json.dumps(dataset)), manifest, out)
    assert "某通知" in (out / "records" / "pol-doc" / "index.html").read_text(encoding="utf-8")
    assert "import loader" not in (ROOT / "src/cpc/render.py").read_text() and "cpc.loader" not in (ROOT / "src/cpc/render.py").read_text()


def test_download_matches_database(ws):
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    published = json.loads((out / "data" / "dataset.json").read_text(encoding="utf-8"))
    ids = {r["id"] for items in published["records"].values() for r in items}
    assert ids == set(ws.records)
    assert published["license"] == "CC BY 4.0" and published["schema_version"] == "2"
    assert published["records"]["number"][0]["value"] == ws.records["num-a"]["value"]


def test_record_text_cannot_inject_markup_or_script_links(ws):
    dataset, manifest, out = build(ws)
    src = next(r for r in dataset["records"]["source"] if r["id"] == "src-doc")
    src["title"] = "<script>alert(1)</script>"
    src["url"] = "javascript:alert(1)"
    render_site(dataset, manifest, out)
    html = (out / "records" / "src-doc" / "index.html").read_text(encoding="utf-8")
    listing = (out / "records" / "num-a" / "index.html").read_text(encoding="utf-8")
    for page in (html, listing):
        assert "<script>alert(1)</script>" not in page
        assert 'href="javascript:' not in page
    assert "&lt;script&gt;" in html


def test_empty_database_shows_placeholder(ws):
    ws.records.clear()
    ws.write()
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    assert "暂无记录" in (out / "records" / "index.html").read_text(encoding="utf-8")
    assert check_site(out, dataset["site"]["base_path"]) == []


def test_deleted_record_keeps_a_page(ws):
    ws.records["prj-x"]["tombstone"] = {"deleted_on": "2026-12-02", "reason": "重复录入"}
    ws.write()
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    html = (out / "records" / "prj-x" / "index.html").read_text(encoding="utf-8")
    assert "已删除" in html and "重复录入" in html
    assert dataset["stats"]["counts"]["project"] == 0


def test_check_site_flags_external_assets_and_broken_links(tmp_path):
    (tmp_path / "index.html").write_text(
        '<script src="https://cdn.example.com/x.js"></script><a href="/base/missing/">x</a><a href="/other/">y</a>'
        '<a href="https://example.com/">外链可以</a>', encoding="utf-8")
    problems = check_site(tmp_path, "/base/")
    assert len(problems) == 3


def test_build_refuses_invalid_database(ws, capsys):
    ws.records["num-a"]["sources"] = []
    ws.write()
    assert main(["--root", str(ws.root), "build", "--out", str(ws.root / "site")]) == 1
    assert not (ws.root / "site").exists()
    assert "没有生成" in capsys.readouterr().err


def test_show_date_keeps_precision():
    assert show_date("2025") == "2025 年"
    assert show_date("2026-07") == "2026 年 7 月"
    assert show_date("~2026-11") == "约 2026 年 11 月"
    assert show_date("2025-05-21") == "2025 年 5 月 21 日"


GDL_LIST = """
official_count: num-count
official_cutoff: "2026-09-30"
national_policy: pol-doc
second_count_note: 两次口径不同。
search_method: 逐省检索。
exclude_policies: []
clues:
  - {region: cn-33, seen_at: 行业汇编, note: 没有找到官网原文}
searched_none:
  - {region: cn-54, searched_on: "2026-12-01"}
"""


def gdl_ws(ws):
    import copy
    prov = {**copy.deepcopy(ws.records["pol-doc"]), "level": "provincial"}
    ws.records["num-count"] = {**ws.records["num-a"], "metric": "gdl-province-count", "value": "24", "unit": "个"}
    ws.records["pol-sd"] = {**prov, "region": "cn-37", "title": "山东方案", "doc_number": "鲁〔2025〕1号", "published": "2025-09-28"}
    ws.records["pol-sd2"] = {**prov, "region": "cn-37", "title": "山东多用户方案", "doc_number": "鲁〔2026〕2号", "published": "2026-03"}
    ws.records["pol-js"] = {**prov, "region": "cn-32", "title": "江苏试点通知", "doc_number": "苏〔2025〕115号", "published": "2025-02"}
    ws.records["pol-gz"] = {**prov, "region": "cn-52", "title": "贵州通知", "doc_number": "原文未见", "published": "~2026-11", "doc_status": "trial"}
    ws.records["pol-hb"] = {**prov, "region": "cn-13", "title": "河北征求意见稿", "doc_number": "原文未见", "published": "2026-06", "doc_status": "draft"}
    ws.write()
    (ws.root / "data" / "lists").mkdir(exist_ok=True)
    (ws.root / "data" / "lists" / "gdl-overview.yaml").write_text(GDL_LIST, encoding="utf-8")
    return ws


def test_gdl_overview_counts_and_coverage(ws):
    dataset, manifest, out = build(gdl_ws(ws))
    g = dataset["gdl_overview"]
    states = {c["name"]: c["state"] for c in g["coverage"]}
    assert len(g["coverage"]) == 31 and all(c["state"] for c in g["coverage"])
    assert states["山东"] == "included" and states["河北"] == "draft-only" and states["浙江"] == "clue"
    assert states["西藏"] == "searched-none" and states["北京"] == "not-searched"
    s = g["summary"]
    assert (s["included_regions"], s["file_rows"], s["draft_rows"]) == (3, 4, 1)
    assert s["included_regions_by_cutoff"] == 2 and s["included_regions_after_cutoff_only"] == 1
    assert s["gap"] == 22 and s["official_count"] == "24"
    rows = {r["id"]: r for r in g["rows"]}
    assert rows["pol-js"]["before_national"] and not rows["pol-sd"]["before_national"]
    assert rows["pol-gz"]["after_cutoff"] and not rows["pol-sd2"]["after_cutoff"]
    assert [r["region"] for r in g["rows"]] == sorted(r["region"] for r in g["rows"])


def test_gdl_page_shows_official_count_and_every_region(ws):
    dataset, manifest, out = build(gdl_ws(ws))
    render_site(dataset, manifest, out)
    html = (out / "gdl" / "index.html").read_text(encoding="utf-8")
    assert "24 <small>个省份</small>" in html and "没有公布名单" in html and "两次口径不同" in html
    assert html.count("<li class=") == 31 and "未查" in html and "不计入收录数" in html
    assert "早于国家 650 号文" in html and "晚于官方截止日" in html
    assert check_site(out, dataset["site"]["base_path"]) == []


def test_gdl_list_with_unknown_region_fails(ws):
    gdl_ws(ws)
    path = ws.root / "data" / "lists" / "gdl-overview.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("cn-33", "cn-99"), encoding="utf-8")
    assert "R090" in ws.codes()
