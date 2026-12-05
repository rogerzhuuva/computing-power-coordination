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
    assert published["license"] == "CC BY 4.0" and published["schema_version"] == "1"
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
    assert "没有生成站点" in capsys.readouterr().err


def test_show_date_keeps_precision():
    assert show_date("2025") == "2025 年"
    assert show_date("2026-07") == "2026 年 7 月"
    assert show_date("~2026-11") == "约 2026 年 11 月"
    assert show_date("2025-05-21") == "2025 年 5 月 21 日"
