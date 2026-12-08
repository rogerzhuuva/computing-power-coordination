import json

from cpc.cli import guard_problems, main
from cpc.compile import compile_dataset, is_stale
from cpc.render import render_site
from cpc.validate import validate


def site(ws, built_at):
    repo, issues = validate(ws.root)
    assert issues == []
    dataset, manifest = compile_dataset(repo, "abc1234", built_at)
    render_site(dataset, manifest, ws.root / "site")
    return dataset


def test_stale_boundary():
    assert not is_stale("2026-01-01", "2026-06-30", 180)  # 正好 180 天
    assert is_stale("2026-01-01", "2026-07-01", 180)
    assert not is_stale("", "2026-07-01", 180)


def test_old_verification_date_shows_stale_tag(ws):
    ws.records["num-a"]["verification"] = {"verified_on": "2026-01-01", "method": "human"}
    ws.write()
    dataset = site(ws, "2026-12-06T00:00:00Z")
    by_id = {r["id"]: r for items in dataset["records"].values() for r in items}
    assert by_id["num-a"]["stale"] and not by_id["num-b"]["stale"]
    assert dataset["stats"]["stale"] == 1
    old = (ws.root / "site/records/num-a/index.html").read_text(encoding="utf-8")
    fresh = (ws.root / "site/records/num-b/index.html").read_text(encoding="utf-8")
    assert 'data-checked="2026-01-01">待复核' in old
    assert 'data-checked="2026-12-01" hidden>待复核' in fresh


def test_status_records_go_stale_by_judgement_date(ws):
    dataset = site(ws, "2027-12-06T00:00:00Z")
    by_id = {r["id"]: r for items in dataset["records"].values() for r in items}
    assert by_id["sta-cn-gd-any"]["stale"] and by_id["rec-dc"]["stale"] and not by_id["src-doc"]["stale"]
    page = (ws.root / "site/records/sta-cn-gd-any/index.html").read_text(encoding="utf-8")
    assert 'data-days="365">判断已超过一年' in page


def test_status_records_get_a_year_before_the_review_hint(ws):
    """判断日期 2026-12-01：过 200 天时对账记录已"待复核"，状态记录要满 365 天才提示。"""
    by_id = {r["id"]: r for items in site(ws, "2027-06-19T00:00:00Z")["records"].values() for r in items}
    assert by_id["rec-dc"]["stale"] and not by_id["sta-cn-gd-any"]["stale"]
    by_id = {r["id"]: r for items in site(ws, "2027-12-01T00:00:00Z")["records"].values() for r in items}
    assert not by_id["sta-cn-gd-any"]["stale"]  # 正好 365 天
    by_id = {r["id"]: r for items in site(ws, "2027-12-02T00:00:00Z")["records"].values() for r in items}
    assert by_id["sta-cn-gd-any"]["stale"]


def test_legend_page_and_page_citation(ws):
    site(ws, "2026-12-06T00:00:00Z")
    legend = (ws.root / "site/legend/index.html").read_text(encoding="utf-8")
    for mark in ("● 原件已核对", "○ 未核对", "∅ 无明文", "· 未查", "✕ 卡住", "待复核"):
        assert mark in legend
    assert "引用：" in legend and "版本 abc1234" in legend and "legend/" in legend


def test_guard_rules():
    prev = {"counts": {"source": 10, "policy": 5, "project": 0}, "total": 15}
    assert guard_problems(None, {"counts": {}, "total": 0}, 0.2) == []
    assert guard_problems(prev, {"counts": {"source": 10, "policy": 4, "project": 0}, "total": 14}, 0.2) == []
    assert len(guard_problems(prev, {"counts": {"source": 10, "policy": 0, "project": 0}, "total": 10}, 0.2)) == 2
    assert len(guard_problems(prev, {"counts": {"source": 7, "policy": 4, "project": 0}, "total": 11}, 0.2)) == 1


def test_guard_command(ws, capsys):
    site_dir = ws.root / "site"
    site(ws, "2026-12-06T00:00:00Z")
    prev = ws.root / "prev.json"
    args = ["--root", str(ws.root), "guard", "--site", str(site_dir), "--previous", str(prev)]
    assert main(args) == 0, "线上没有清单算通过"
    prev.write_text("<html>跳转页</html>", encoding="utf-8")
    assert main(args) == 1, "取到的不是清单时不放行"
    assert "不是一份构建清单" in capsys.readouterr().err
    prev.write_text(json.dumps({"counts": {"source": 2, "number": 2, "policy": 1, "project": 1, "status": 2, "reconciliation": 1}, "total": 9}))
    assert main(args) == 0
    prev.write_text(json.dumps({"counts": {"source": 50}, "total": 50}))
    capsys.readouterr()
    assert main(args) == 1
    err = capsys.readouterr().err
    assert "G001" in err and "Allow-Record-Drop: yes" in err


def test_archive_helper_with_local_file(ws, capsys):
    page = ws.root / "saved.html"
    page.write_bytes("<html>正文</html>".encode("utf-8"))
    assert main(["--root", str(ws.root), "archive", "src-news", "--file", str(page)]) == 0
    out = capsys.readouterr().out
    assert "link-only" in out and not (ws.root / "archive/src-news.html").exists()
    before = (ws.root / "archive/src-doc.html").read_bytes()
    assert main(["--root", str(ws.root), "archive", "src-doc", "--file", str(page), "--gov-document"]) == 1  # 已有内容不同的副本，不覆盖
    assert "没有覆盖" in capsys.readouterr().err and (ws.root / "archive/src-doc.html").read_bytes() == before
    assert main(["--root", str(ws.root), "archive", "src-doc", "--file", str(page), "--gov-document", "--replace"]) == 0
    out = capsys.readouterr().out
    assert "repo-copy" in out and "archive/src-doc.html" in out
    assert (ws.root / "archive/src-doc.html").read_bytes() == page.read_bytes()
    assert main(["--root", str(ws.root), "archive", "src-missing"]) == 2


def test_print_page_is_static_and_numbers_sources(ws):
    from cpc.render import render_print
    repo, _ = validate(ws.root)
    dataset, _manifest = compile_dataset(repo, "abc1234", "2026-12-06T00:00:00Z")
    html = render_print(dataset, "v0.1.0")
    assert '<html lang="zh-CN">' in html and "<script" not in html and "待复核" not in html
    assert "版本：v0.1.0" in html and "<svg" in html and "Noto Sans CJK SC" in html
    assert "来源表" in html and "[1]" in html and "（src-doc）" in html and "https://example.gov.cn/a.html" in html
    assert "口径对账：2025 年用电量" in html and "1700 亿千瓦时<sup>[1]</sup>" in html
    assert "核对于 2026 年 12 月 1 日" in html
    assert 'href="http' not in html and "src=" not in html, "打印页不引用任何外部地址"


def test_pdf_command_html_only(ws):
    out = ws.root / "dist" / "print.html"
    assert main(["--root", str(ws.root), "pdf", "--no-history", "--html-only", "--version", "试验版", "--out", str(out)]) == 0
    assert "版本：试验版" in out.read_text(encoding="utf-8")


def test_radical_codepoints_are_detected_in_tounicode():
    import zlib
    from cpc.pdfcheck import tounicode_radicals
    good = zlib.compress(b"1 beginbfchar\n<0001> <7EFF>\nendbfchar")
    bad = zlib.compress(b"1 beginbfchar\n<0001> <2F00>\nendbfchar\n1 beginbfrange\n<0002> <0003> <2E80>\nendbfrange")
    pdf = b"stream\n" + good + b"\nendstream\nstream\n" + bad + b"\nendstream\n"
    cmaps, found = tounicode_radicals(pdf)
    assert cmaps == 2 and found == {0x2F00, 0x2E80, 0x2E81}


def test_reconciliation_page_shows_values_side_by_side(ws):
    dataset = site(ws, "2026-12-06T00:00:00Z")
    view = dataset["reconciliations"][0]
    assert [(r["id"], r["diff"], r["diff_pct"]) for r in view["rows"]] == [("num-a", "0", "0"), ("num-b", "260", "15")]
    html = (ws.root / "site/reconcile/index.html").read_text(encoding="utf-8")
    for text in ("目前无法判定", "追不到原始报告", "最小值", "多 260 亿千瓦时（约 15%）", "约 1960 亿千瓦时", "口径不同", "● 原件已核对", "第 3 页"):
        assert text in html, text


def test_reconciliation_page_supports_recommended_and_range(ws):
    ws.records["rec-dc"].update({"conclusion_type": "recommended", "recommended_value": "1700"})
    ws.write()
    site(ws, "2026-12-06T00:00:00Z")
    assert "给推荐值：1700 亿千瓦时" in (ws.root / "site/reconcile/index.html").read_text(encoding="utf-8")
    del ws.records["rec-dc"]["recommended_value"]
    ws.records["rec-dc"].update({"conclusion_type": "range", "range_low": "1700", "range_high": "1960"})
    ws.write()
    site(ws, "2026-12-06T00:00:00Z")
    assert "给区间：1700 至 1960 亿千瓦时" in (ws.root / "site/reconcile/index.html").read_text(encoding="utf-8")


def test_no_reconciliation_means_no_page(ws):
    del ws.records["rec-dc"]
    ws.write()
    site(ws, "2026-12-06T00:00:00Z")
    assert not (ws.root / "site/reconcile").exists()
    assert "reconcile/" not in (ws.root / "site/index.html").read_text(encoding="utf-8")


def test_hidden_attribute_wins_over_tag_style():
    """.tag 设了 display，会盖过 hidden 属性；样式表里必须有一条强制隐藏的规则（2026-12-06 在浏览器里发现）。"""
    from conftest import ROOT
    css = (ROOT / "src/cpc/static/site.css").read_text(encoding="utf-8")
    assert "[hidden] { display: none !important; }" in css


def test_guard_fails_cleanly_when_site_was_not_built(ws, capsys):
    assert main(["--root", str(ws.root), "guard", "--site", str(ws.root / "nowhere"), "--previous", str(ws.root / "p.json")]) == 1
    assert "没有生成成功" in capsys.readouterr().err


def test_build_refuses_to_wipe_a_directory_that_is_not_a_site(ws):
    import pytest
    precious = ws.root / "precious"
    precious.mkdir()
    (precious / "notes.txt").write_text("别删我", encoding="utf-8")
    repo, _ = validate(ws.root)
    dataset, manifest = compile_dataset(repo, "abc1234", "2026-12-06T00:00:00Z")
    with pytest.raises(SystemExit):
        render_site(dataset, manifest, precious)
    assert (precious / "notes.txt").exists()
    render_site(dataset, manifest, ws.root / "site")
    render_site(dataset, manifest, ws.root / "site")  # 上一次的产物可以覆盖


def test_reconciliation_units_must_match(ws):
    assert "R082" not in ws.codes()
    ws.records["num-b"].update(value="0.196", unit="万亿千瓦时")
    ws.write()
    assert "R082" in ws.codes()


def test_reconciliation_minimum_with_trailing_zeros(ws):
    ws.records["num-a"]["value"] = "1700.0"
    ws.records["num-b"]["value"] = "1960.50"
    ws.write()
    dataset = site(ws, "2026-12-06T00:00:00Z")
    rows = dataset["reconciliations"][0]["rows"]
    assert [(r["is_min"], r["diff"]) for r in rows] == [(True, "0"), (False, "260.5")]
    assert "最小值" in (ws.root / "site/reconcile/index.html").read_text(encoding="utf-8")


def test_quote_check_tolerates_angle_brackets_and_other_sources(ws):
    (ws.root / "archive/src-doc.html").write_bytes("<html><p>接入电压<110千伏，容量>20兆瓦，原文一句</p></html>".encode("utf-8"))
    import hashlib
    ws.records["src-doc"]["archive"]["sha256"] = hashlib.sha256((ws.root / "archive/src-doc.html").read_bytes()).hexdigest()
    ws.records["num-a"]["locator"] = {"where": "正文", "quote": "接入电压<110千伏，容量>20兆瓦"}
    ws.write()
    assert "R063" not in ws.codes()
    ws.records["num-a"]["locator"]["quote"] = "副本里没有的话"
    ws.write()
    assert "R063" in ws.codes()
    ws.records["num-a"]["sources"] = ["src-doc", "src-news"]  # 多了一个查不了的来源，摘录可能出自它
    ws.write()
    assert "R063" not in ws.codes()


def test_archive_rejects_ids_that_escape_the_data_directory(ws):
    assert main(["--root", str(ws.root), "archive", "../../x"]) == 2
