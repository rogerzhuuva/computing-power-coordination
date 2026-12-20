"""经济账：两份公式对同一组样例算出同样的结果；情景记录的规则；页面在有没有脚本时各显示什么。"""
import copy
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from cpc import formulas
from cpc.render import check_site, render_site
from conftest import HUMAN, LOCATOR
from test_build import build

HERE = Path(__file__).parent
SAMPLES = json.loads((HERE / "data" / "formula_samples.json").read_text(encoding="utf-8"))


def test_python_formulas_match_the_shared_samples():
    assert {s["formula"] for s in SAMPLES} == set(formulas.FORMULAS)  # 每个公式都有样例
    for s in SAMPLES:
        assert formulas.compute(s["formula"], s["inputs"]) == s["expected"], s["formula"]


def test_first_sample_agrees_with_hand_arithmetic():
    r = SAMPLES[0]["expected"]  # 250 千瓦 × 1.3 × 60% × 8760 小时
    assert r["annual_kwh"] == 1708200 and r["cost_energy"] == 512460.0 and r["cost_td"] == 220186.98
    assert r["total"] == 832873.45 and r["unit_cost"] == 0.4876


def test_capacity_fee_sample_agrees_with_hand_arithmetic():
    r = next(s for s in SAMPLES if s["formula"] == "direct-line-v2")["expected"]
    # 每月 22.6×400 + 0.0399×50%×730×400 = 9040 + 5825.4；一年 ×12
    assert r["cost_td_capacity"] == 178384.8 and r["grid_kwh"] == 1024920 and r["direct_kwh"] == 683280
    assert r["cost_direct"] == 170820.0 and r["cost_energy"] == 307476.0 and r["cost_sys"] == 20498.4 and r["cost_fund"] == 30747.6
    assert r["total"] == round(170820 + 307476 + r["cost_loss"] + 178384.8 + 20498.4 + 30747.6, 2) and "cost_td" not in r
    assert "energy_price" not in formulas.FORMULAS["direct-line-v2"]["params"]  # 不和基准情景共用买电价格，免得把代理购电价格带过来
    assert formulas.per_kwh_params("direct-line-v2") == []  # 输配电费同电量无关，每度电成本随规模变


def test_two_part_sample_agrees_with_hand_arithmetic():
    r = next(s for s in SAMPLES if s["formula"] == "grid-two-part-v1")["expected"]
    # 电量电价 1708200×0.0787；容量电费 20.5×400×12
    assert r["cost_td"] == 134435.34 and r["cost_capacity"] == 98400.0 and r["cost_energy"] == 517584.6
    assert r["total"] == round(517584.6 + r["cost_loss"] + 134435.34 + 98400 + r["cost_sys"] + r["cost_fund"], 2)
    assert formulas.per_kwh_params("grid-two-part-v1") == []


def test_javascript_formulas_match_the_same_samples():
    node = shutil.which("node")
    if not node:
        if os.environ.get("CI"):
            pytest.fail("自动流程里找不到 node，页面脚本的公式没有核对")
        pytest.skip("本机没有 node，页面脚本的公式没有核对")
    out = json.loads(subprocess.run([node, str(HERE / "run_formulas.cjs")], capture_output=True, text=True, check=True).stdout)
    assert out["full"] == [s["expected"] for s in SAMPLES]
    assert out["per_kwh"] == [s["per_kwh"] for s in SAMPLES]


def test_per_kwh_cost_needs_no_scale_and_agrees_with_the_full_result():
    seen = set()
    for s in SAMPLES:
        need = formulas.per_kwh_params(s["formula"])
        if not need:
            assert s["per_kwh"] is None
            with pytest.raises(ValueError):
                formulas.compute_per_kwh(s["formula"], s["inputs"])
            continue
        seen.add(s["formula"])
        assert not set(need) & {"it_kw", "pue", "load_factor"}
        got = formulas.compute_per_kwh(s["formula"], {k: s["inputs"][k] for k in need})  # 不给规模也能算
        assert got == s["per_kwh"] == {k: s["expected"][k] for k in got}  # 和填齐以后算出来的一样
    assert seen == {"grid-only-v1", "flat-price-v1"}
    with pytest.raises(ValueError):
        formulas.compute_per_kwh("grid-only-v1", {"energy_price": 0.3})


def test_every_formula_parameter_and_output_is_declared_on_both_sides():
    js = (HERE.parent / "src" / "cpc" / "static" / "economics.js").read_text(encoding="utf-8")
    for name, f in formulas.FORMULAS.items():
        assert f'"{name}"' in js
        assert set(f["params"]) <= set(formulas.PARAMS) and set(f["outputs"]) <= set(formulas.OUTPUTS)
    for key, (_, _, digits) in formulas.OUTPUTS.items():
        assert f"{key}: {digits}" in js  # 两边的小数位一致


def test_inputs_outside_the_range_are_refused():
    ok = dict(SAMPLES[0]["inputs"])
    assert formulas.check_inputs("grid-only-v1", ok) == []
    for key, bad in (("pue", 0.5), ("load_factor", 120), ("energy_price", float("nan")), ("it_kw", "250"), ("td_price", None)):
        assert formulas.check_inputs("grid-only-v1", {**ok, key: bad}) == [key]
    with pytest.raises(ValueError):
        formulas.compute("grid-only-v1", {**ok, "pue": 0})


def number(value, unit, region=None, sources=("src-doc",)):
    n = {"title": f"某数 {value}", "metric": "td-price-single-1-10kv", "value": value, "original_text": value, "unit": unit, "year": "2026-08-01",
         "scope_note": "测试", "sources": list(sources), "locator": LOCATOR, "verification": HUMAN}
    return {**n, "region": region} if region else n


def flat(ws, **over):
    """一个只有四个参数的情景；默认全部有来历，可以算出静态结果。"""
    ws.records["num-price-gd"] = number("0.2", "元/千瓦时", "cn-44")
    ws.records["num-price-xj"] = number("0.3", "元/千瓦时", "cn-65")
    ws.records["num-pue"] = number("1.3", "倍")
    ws.records["num-load"] = number("60", "%")
    ws.records["scn-flat"] = {"title": "按一个价算", "code": "S1", "mode": "built-site", "formula": "flat-price-v1", "baseline": "yes",
                              "summary": "说明", "note": "前提",
                              "params": [{"key": "it_kw", "origin": "definition"}, {"key": "pue", "origin": "number", "numbers": ["num-pue"]},
                                         {"key": "load_factor", "origin": "number", "numbers": ["num-load"]},
                                         {"key": "site_price", "origin": "number", "numbers": ["num-price-gd", "num-price-xj"]}], **over}
    return ws


def mutate(fn):
    def apply(ws):
        fn(ws.records)
        return ws.write().codes()
    return apply


@pytest.mark.parametrize("code,change", [
    ("R100", lambda r: r["scn-flat"].update(formula="eval(1+1)")),
    ("R101", lambda r: r["scn-flat"]["params"].pop()),
    ("R101", lambda r: r["scn-flat"]["params"].append({"key": "td_price", "origin": "reader", "reason": "x"})),
    ("R102", lambda r: r["num-pue"].update(unit="%")),
    ("R102", lambda r: r["num-pue"].update(qualifier="approx")),
    ("R102", lambda r: r["num-price-xj"].update(region="cn-44")),
    ("R102", lambda r: r["scn-flat"]["params"][1].update(numbers=[])),
    ("R103", lambda r: r["num-pue"].update(sources=["src-news"], verification={"method": "agent", "agent_read_on": "2026-12-01"})),
    ("R104", lambda r: r["scn-flat"]["params"].__setitem__(1, {"key": "pue", "origin": "reader"})),
    ("R104", lambda r: r["scn-flat"]["params"].__setitem__(1, {"key": "pue", "origin": "definition"})),
    ("R104", lambda r: r["scn-flat"]["params"].__setitem__(1, {"key": "pue", "origin": "reader", "reason": "x", "numbers": ["num-pue"]})),
    ("R105", lambda r: r.update({"scn-two": {**copy.deepcopy(r["scn-flat"]), "baseline": "yes"}})),
])
def test_scenario_rules(ws, code, change):
    assert flat(ws).write().codes() == []
    change(ws.records)
    assert code in ws.write().codes()


def test_page_shows_static_result_when_defaults_are_complete_and_says_what_is_missing_otherwise(ws):
    flat(ws)
    ws.records["scn-open"] = {**copy.deepcopy(ws.records["scn-flat"]), "code": "S2", "title": "缺一个数的情景"}
    del ws.records["scn-open"]["baseline"]
    ws.records["scn-open"]["params"][3] = {"key": "site_price", "origin": "reader", "reason": "规则没有定"}
    dataset, manifest, out = build(ws.write())
    eco = dataset["economics"]
    assert [r["name"] for r in eco["regions"]] == ["广东", "新疆"]
    done, missing = eco["scenarios"]
    assert [s["complete"] for s in done["static"]] == [True, True]
    assert done["static"][0]["result"] == formulas.compute("flat-price-v1", {"it_kw": 250, "pue": 1.3, "load_factor": 60, "site_price": 0.2})
    assert done["static"][1]["result"]["unit_cost"] == 0.3
    assert not missing["static"][0]["complete"] and missing["static"][0]["missing"] == ["场站内的结算价"] and missing["static"][0]["per_kwh"] is None
    assert "fn" not in json.dumps(eco["page_data"])  # 给页面的只有数据
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    page = (out / "economics" / "index.html").read_text(encoding="utf-8")
    assert "默认参数下的结果（广东）" in page and "341640.00 元" in page  # 250×1.3×0.6×8760×0.2
    assert "默认参数不全，无法给出年电费合计。还缺 1 个参数：场站内的结算价" in page and "规则没有定" in page
    assert "<noscript>" in page and 'id="economics-data"' in page and "assets/economics.js" in page
    assert (out / "assets" / "economics.js").is_file()
    assert 'href="/computing-power-coordination/economics/"' in (out / "index.html").read_text(encoding="utf-8")
    assert "在经济账页面上看这个情景" in (out / "records" / "scn-flat" / "index.html").read_text(encoding="utf-8")
    from cpc.render import render_print
    printed = render_print(dataset, "v0.3.0")  # PDF 快照里也有经济账，全静态
    assert "<h1>经济账</h1>" in printed and "广东：年电费合计 341640.00 元，每度电综合成本 0.2000 元/千瓦时" in printed
    assert "默认值最全的地区还缺 1 个参数：场站内的结算价。" in printed and "<script" not in printed and 'href="http' not in printed


def test_missing_scale_still_gives_the_per_kwh_cost_and_a_passed_month_is_flagged(ws):
    flat(ws)
    ws.records["num-price-gd"]["year"] = "2026-11"  # 按月公布的价格
    ws.records["scn-flat"]["params"][1] = {"key": "pue", "origin": "reader", "reason": "没有公开数字"}
    dataset, manifest, out = build(ws.write())
    gd, xj = dataset["economics"]["scenarios"][0]["static"]
    assert not gd["complete"] and gd["missing"] == [formulas.PARAMS["pue"]["label"]] and gd["per_kwh"] == {"unit_cost": 0.2}
    assert xj["per_kwh"] == {"unit_cost": 0.3} and "result" not in gd
    flags = {n["id"]: n["month_passed"] for n in dataset["economics"]["scenarios"][0]["params"][3]["numbers"]}
    assert flags == {"num-price-gd": dataset["build"]["built_at"][:7] > "2026-11", "num-price-xj": False}  # 写到日的不算按月的
    render_site(dataset, manifest, out)
    page = (out / "economics" / "index.html").read_text(encoding="utf-8")
    assert "无法给出年电费合计。还缺 1 个参数" in page and "广东：每度电的综合成本" in page and "0.2000 元/千瓦时" in page
    assert ('<span class="tag weak">这个月已过' in page) == flags["num-price-gd"]
    from cpc.render import render_print
    printed = render_print(dataset, "v0.3.0")
    assert "广东：每度电综合成本 0.2000 元/千瓦时；新疆：每度电综合成本 0.3000 元/千瓦时。年电费合计没有：默认值最全的地区还缺 1 个参数" in printed


def test_no_scenarios_means_no_page(ws):
    dataset, manifest, out = build(ws)
    assert dataset["economics"] is None
    assert "economics/index.html" not in render_site(dataset, manifest, out)
    assert "可重算的经济账 <span" in (out / "index.html").read_text(encoding="utf-8")


def test_text_in_a_scenario_record_is_never_run(ws):
    flat(ws, title="<script>alert(1)</script>", note="=cmd|'/c calc'!A1 </script><img src=x onerror=alert(2)> {{ 7*7 }} ${1+1}")
    dataset, manifest, out = build(ws.write())
    render_site(dataset, manifest, out)
    page = (out / "economics" / "index.html").read_text(encoding="utf-8")
    assert "<script>alert(1)" not in page and "<img src=x" not in page and "{{ 7*7 }}" in page and "49" not in page.split("economics-data")[0][-2000:]
    data = page.split('id="economics-data">')[1].split("</script>")[0]
    assert "<" not in data and json.loads(data)["scenarios"][0]["title"] == "<script>alert(1)</script>"


def test_result_wording_gives_no_verdict():
    js = (HERE.parent / "src" / "cpc" / "static" / "economics.js").read_text(encoding="utf-8")
    assert not [w for w in ("划算", "可行", "推荐", "回报率", "收益率", "更省", "更好") if w in js.split("只算用电成本")[1]]


def test_a_parameter_shared_by_scenarios_has_one_origin_in_the_real_records():
    """页面上同名参数在各情景之间共用一个输入框和一个默认值。
    一个情景说"读者自己填"、另一个情景给了默认值，页面就会把那个默认值带进前一个情景。"""
    import yaml
    seen = {}
    for path in sorted((HERE.parent / "data" / "scenarios").glob("*.yaml")):
        for p in yaml.safe_load(path.read_text(encoding="utf-8"))["params"]:
            origin = (p["origin"], tuple(p.get("numbers") or []))
            assert seen.setdefault(p["key"], origin) == origin, f"{path.name} 的 {p['key']} 和别的情景来历不同，要么统一，要么换一个参数名"
