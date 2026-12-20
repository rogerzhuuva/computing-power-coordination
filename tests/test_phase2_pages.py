"""二期两个页面：微算力专题页和企业对照页。清单文件写错时校验要先拦住，不能留到构建时崩溃。"""
import copy

import pytest
import yaml

from cpc.render import check_site, render_site
from test_build import build, gdl_ws
from test_validate import STATION
from conftest import ROOT as ROOT_DIR
from cpc.validate import validate

MICRO = {
    "judged_on": "2026-12-06",
    "conclusion": "没有专门条文。",
    "search_method": "全文检索。",
    "cleanup_provision": "pol-doc#p1",
    "terms": [{"term": "边缘数据中心", "provision": "pol-doc#p1", "note": "有数量定义。"},
              {"term": "微算力中心", "note": "没有官方定义。", "seen_at": "未见"}],
    "policies": [{"policy": "pol-doc", "mentions": "提到绿电直连。", "not_mentions": "没有提到微型。"}],
    "site_matters": [{"label": "用地与产权", "mechanism": "land-use"}, {"label": "安全与消防", "pending": "机制清单里还没有对应的项。"}],
    "site_provisions": [{"ref": "pol-doc#p1", "note": "只管光伏。"}],
    "site_summary": ["没有一份文件写到站内布置。"],
    "site_clues": [{"note": "某企业自述。", "seen_at": "某网站"}],
}

CTG = {
    "company": "ctg-renewables", "cutoff": "2026-12-06", "judged_on": "2026-12-06",
    "scope_note": "公司没有披露场站总数。", "search_method": "读年报。",
    "official_totals": [{"label": "累计装机", "number": "num-a"}],
    "province_as_of": "2025 年末", "station_notes": {"prj-ctg-sd-storage": "储能电站，不发电。"},
    "province_source": "src-doc", "province_note": "出自年报分省表。",
    "province_disclosed": [{"region": "cn-37", "capacity_wan_kw": "298.78"}, {"region": "cn-13", "capacity_wan_kw": "177.41"},
                           {"region": "cn-11", "capacity_wan_kw": "1.00"}],
    "site_matters": MICRO["site_matters"],
    "disclosures": [{"source": "src-doc", "summary": "只有探索一类的表述。", "where": "第 38 页"}],
    "missing": ["每个场站的弃电量。"],
    "clues": [{"note": "某项目归属不清。", "seen_at": "报道"}],
}


def write_list(ws, name, doc):
    folder = ws.root / "data" / "lists"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return ws


def phase2_ws(ws):
    gdl_ws(ws)
    ws.records["prj-ctg-sd"] = {**copy.deepcopy(STATION), "region": "cn-37", "title": "山东某风电场"}
    ws.records["prj-ctg-sd-storage"] = {**copy.deepcopy(STATION), "region": "cn-37", "title": "山东某储能电站",
                                         "station": {"category": "storage", "type_raw": "独立储能", "capacity_raw": "未披露", "location_raw": "未披露"}}
    ws.records["prj-other-owner"] = {k: v for k, v in copy.deepcopy(STATION).items() if k != "owner_company"}
    ws.records["prj-in-substation"] = {**copy.deepcopy(ws.records["prj-x"]), "host_site_type": "substation", "title": "变电站里的机柜"}
    ws.records["prj-termed"] = {**copy.deepcopy(ws.records["prj-x"]), "original_terms": ["边缘数据中心"], "title": "带原文用词的项目"}
    ws.write()
    write_list(ws, "micro-compute", MICRO)
    write_list(ws, "ctg-renewables", CTG)
    return ws


def test_phase2_lists_pass_and_pages_render(ws):
    dataset, manifest, out = build(phase2_ws(ws))
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    micro = (out / "micro" / "index.html").read_text(encoding="utf-8")
    assert "没有专门条文" in micro and "安全与消防" in micro and "没有判断不代表没有限制" in micro and "录入者注" in micro and "变电站里的机柜" in micro and "带原文用词的项目" in micro
    ctg = (out / "ctg" / "index.html").read_text(encoding="utf-8")
    assert "不是投资建议" in ctg and "600905" in ctg and "山东某风电场" in ctg and "298.78" in ctg
    assert "有规则可走" not in ctg and "本项目已收录到绿电直连配套文件的省份（1 个）" in ctg and "储能电站，不发电" in ctg
    assert "用地与产权</th>" not in ctg, "各省都没有记录时不画那几列"


def test_company_page_groups_by_the_written_rule_only(ws):
    dataset, _, _ = build(phase2_ws(ws))
    c = dataset["ctg"]
    assert c["station_count"] == 2 and c["station_capacity_mw"] == "100" and c["station_capacity_unknown"] == 1
    assert [s["title"] for s in c["stations"]] == ["山东某风电场", "山东某储能电站"]
    provinces = {p["name"]: p for p in c["provinces"]}
    assert list(provinces) == ["北京", "河北", "山东"]
    assert provinces["山东"]["stations"] == 2 and provinces["山东"]["disclosed"]["capacity_wan_kw"] == "298.78"
    assert provinces["河北"]["gdl_state"] == "draft-only" and provinces["北京"]["gdl_state"] == "not-searched"
    assert [g["name"] for g in c["groups"]["with_rule"]] == ["山东"]
    assert [g["name"] for g in c["groups"]["without_rule"]] == ["北京", "河北"]
    assert all(cell is None for p in c["provinces"] for cell in p["cells"])


def test_micro_topic_puts_cases_under_their_site_type(ws):
    dataset, _, _ = build(phase2_ws(ws))
    m = dataset["micro_topic"]
    assert [t["term"] for t in m["terms"]] == ["边缘数据中心", "微算力中心"]
    assert [c["title"] for c in m["cases"]] == ["带原文用词的项目"]
    grid = {row["site_type"]: row for row in m["site_grid"]}
    assert [c["title"] for c in grid["substation"]["cases"]] == ["变电站里的机柜"]
    assert grid["new-energy-station"]["cases"] == [] and all(cell is None for row in m["site_grid"] for cell in row["cells"])
    assert [x["provisions"][0]["ref"] if x["provisions"] else None for x in m["site_by_matter"]] == [None, None]


def test_site_cell_prefers_the_micro_tier_record(ws):
    phase2_ws(ws)
    base = {**ws.records["sta-cn-gd-any"], "mechanism": "land-use", "host_site_type": "substation"}
    ws.records["sta-site-any"] = {**base, "scale_tier": "any", "value": "feasible"}
    ws.records["sta-site-micro"] = {**base, "scale_tier": "micro", "value": "blocked"}
    ws.write()
    dataset, _, _ = build(ws)
    grid = {row["site_type"]: row for row in dataset["micro_topic"]["site_grid"]}
    assert grid["substation"]["cells"][0] == {"id": "sta-site-micro", "value": "blocked", "scale_tier": "micro", "preliminary": False}
    assert grid["substation"]["cells"][1] is None and grid["charging-station"]["cells"][0] is None


def test_pages_absent_without_their_lists(ws):
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    assert dataset["micro_topic"] is None and dataset["ctg"] is None
    assert check_site(out, dataset["site"]["base_path"]) == []


def change(doc, path, value):
    doc = copy.deepcopy(doc)
    target = doc
    *parents, last = path
    for p in parents:
        target = target[p]
    if value is None:
        target.pop(last)
    else:
        target[last] = value
    return doc


BAD_LISTS = {
    "微算力：条文引用不存在": ("micro-compute", MICRO, ["site_provisions", 0, "ref"], "pol-doc#p9"),
    "微算力：小散整治条文不存在": ("micro-compute", MICRO, ["cleanup_provision"], "pol-none#p1"),
    "微算力：术语引用的条文不存在": ("micro-compute", MICRO, ["terms", 0, "provision"], "pol-doc#zz"),
    "微算力：政策记录不存在": ("micro-compute", MICRO, ["policies", 0, "policy"], "pol-none"),
    "微算力：缺一句结论": ("micro-compute", MICRO, ["conclusion"], None),
    "微算力：事项的机制不在登记表": ("micro-compute", MICRO, ["site_matters", 0, "mechanism"], "made-up"),
    "微算力：线索缺出处": ("micro-compute", MICRO, ["site_clues", 0, "seen_at"], None),
    "企业：企业不在登记表": ("ctg-renewables", CTG, ["company"], "nobody"),
    "企业：合计数引用的不是数字记录": ("ctg-renewables", CTG, ["official_totals", 0, "number"], "pol-doc"),
    "企业：分省表的地区不存在": ("ctg-renewables", CTG, ["province_disclosed", 0, "region"], "cn-99"),
    "企业：分省表缺装机": ("ctg-renewables", CTG, ["province_disclosed", 0, "capacity_wan_kw"], None),
    "企业：分省表没有来源": ("ctg-renewables", CTG, ["province_source"], None),
    "企业：表述的来源不存在": ("ctg-renewables", CTG, ["disclosures", 0, "source"], "src-none"),
    "企业：缺范围说明": ("ctg-renewables", CTG, ["scope_note"], None),
    "企业：线索缺说明": ("ctg-renewables", CTG, ["clues", 0, "note"], None),
    "企业：企业写成了列表": ("ctg-renewables", CTG, ["company"], ["ctg-renewables"]),
    "企业：地区写成了列表": ("ctg-renewables", CTG, ["province_disclosed", 0, "region"], ["cn-37"]),
    "企业：同一个省写了两行": ("ctg-renewables", CTG, ["province_disclosed", 1, "region"], "cn-37"),
    "企业：装机不是数": ("ctg-renewables", CTG, ["province_disclosed", 0, "capacity_wan_kw"], "约三百"),
    "企业：缺的信息不是文字列表": ("ctg-renewables", CTG, ["missing"], [{"a": 1}]),
    "企业：截止日写成了月份": ("ctg-renewables", CTG, ["cutoff"], "2026-12"),
    "企业：说明挂在不是场站的记录上": ("ctg-renewables", CTG, ["station_notes"], {"prj-x": "不是场站"}),
    "企业：对比用的合计不是数字记录": ("ctg-renewables", CTG, ["compare_total"], "src-doc"),
    "微算力：术语没有出处": ("micro-compute", MICRO, ["terms", 1, "seen_at"], None),
    "微算力：同一条条文列了两次": ("micro-compute", MICRO, ["site_provisions"], [{"ref": "pol-doc#p1"}, {"ref": "pol-doc#p1"}]),
    "微算力：概括不是文字列表": ("micro-compute", MICRO, ["site_summary"], "一句话"),
}


@pytest.mark.parametrize("name", BAD_LISTS)
def test_bad_list_is_caught_by_validate(ws, name):
    list_name, doc, path, value = BAD_LISTS[name]
    phase2_ws(ws)
    write_list(ws, list_name, change(doc, path, value))
    assert ws.codes() == ["R090"]


def test_company_list_needs_the_gdl_list(ws):
    phase2_ws(ws)
    (ws.root / "data" / "lists" / "gdl-overview.yaml").unlink()
    assert ws.codes() == ["R090"]


@pytest.mark.parametrize("name,text", [("ctg-renewable", "company: ctg-renewables\n"), ("micro-compute", ""), ("micro-compute", "- a\n- b\n")])
def test_misnamed_or_empty_list_file_is_reported_not_dropped(ws, name, text):
    """文件名写错、文件为空或顶层写成列表时，页面不能悄悄消失。"""
    phase2_ws(ws)
    (ws.root / "data" / "lists" / "micro-compute.yaml").unlink()
    (ws.root / "data" / "lists" / f"{name}.yaml").write_text(text, encoding="utf-8")
    assert "R090" in ws.codes()


def test_registry_row_without_name_fails_validation(ws):
    path = ws.root / "data" / "registries" / "companies.yaml"
    path.write_text('- {id: ctg-renewables, name: 三峡能源}\n', encoding="utf-8")
    assert "R002" in ws.codes()


def test_station_share_is_computed_not_written(ws):
    phase2_ws(ws)
    ws.records["num-total"] = {**ws.records["num-a"], "metric": "ctg-capacity-total", "value": "100", "unit": "万千瓦", "year": "2023"}
    ws.records["prj-ctg-sd"]["station"]["commissioned"] = "2024-05-01"
    ws.write()
    write_list(ws, "ctg-renewables", {**CTG, "compare_total": "num-total"})
    c = build(ws)[0]["ctg"]
    assert (c["station_capacity_wan_kw"], c["station_share_pct"], c["stations_after_compare"]) == ("10", "10.0", 1)


STATION_RULES = {
    "场站记录不能作状态的依据": lambda r: r["sta-cn-gd-any"].update(basis=[{"project": "prj-ctg-sd"}]),
    "场站的地区不能是全国": lambda r: r["prj-ctg-sd"].update(region="cn"),
    "场站容量不能是负数": lambda r: r["prj-ctg-sd"]["station"].update(capacity_mw="-5"),
}


@pytest.mark.parametrize("name", STATION_RULES)
def test_station_rules(ws, name):
    phase2_ws(ws)
    ws.records["prj-ctg-sd"]["verification"] = {"verified_on": "2026-12-01", "method": "human"}
    STATION_RULES[name](ws.records)
    ws.write()
    assert "R043" in ws.codes()


def test_scale_filter_groups_records_by_tier(ws):
    ws.records["pol-doc"]["provisions"].append(
        {"key": "p2", "where": "（二）", "quote": "原文一句", "mechanisms": [], "stated_scale_tiers": ["micro", "large"]})
    ws.records["pol-unread"] = {**copy.deepcopy(ws.records["pol-doc"]), "doc_number": "某发〔2025〕2号", "verification": {"method": "agent", "agent_read_on": "2026-12-01"}}
    for p in ws.records["pol-unread"]["provisions"]:
        p["stated_scale_tiers"] = ["undetermined"]
    ws.records["prj-unknown"] = {**copy.deepcopy(ws.records["prj-x"]), "scale": {"raw": "一个集装箱"}}
    ws.records["prj-station"] = copy.deepcopy(STATION)
    ws.write()
    assert ws.codes() == []
    f = build(ws)[0]["scale_filter"]
    tiers = {e["tier"]: e["named"] for e in f["tiers"]}
    assert [p["ref"] for p in tiers["micro"]["provisions"]] == ["pol-doc#p2"]
    assert [p["id"] for p in tiers["micro"]["projects"]] == ["prj-x"]
    assert [s["id"] for s in tiers["micro"]["statuses"]] == ["sta-cn-vpp-micro"]
    assert tiers["micro"]["count"] == 3
    assert [p["ref"] for p in tiers["large"]["provisions"]] == ["pol-doc#p2"] and tiers["hyperscale"]["count"] == 0
    assert [p["ref"] for p in f["any"]["provisions"]] == ["pol-doc#p1"] and [s["id"] for s in f["any"]["statuses"]] == ["sta-cn-gd-any"]
    assert [p["id"] for p in f["undisclosed"]] == ["prj-unknown"]
    assert (f["undetermined_count"], f["undetermined_policies"], f["station_count"]) == (2, 1, 1)


def test_scale_pages_render_and_state_the_empty_finding(ws):
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    micro = (out / "scale" / "micro" / "index.html").read_text(encoding="utf-8")
    assert "明确针对微型的" in micro and '<div class="label">发现</div>' not in micro
    large = (out / "scale" / "large" / "index.html").read_text(encoding="utf-8")
    assert '<div class="label">发现</div>' in large and "没有一条明确针对大型的" in large
    assert "各档有多少条记录" in (out / "scale" / "index.html").read_text(encoding="utf-8")


def test_criteria_page_is_always_rendered_and_says_no_status_yet(ws):
    for rid in [r for r in ws.records if r.startswith("sta-")]:
        del ws.records[rid]
    dataset, manifest, out = build(ws.write())
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    page = (out / "criteria" / "index.html").read_text(encoding="utf-8")
    assert "资料库里现在还没有状态记录" in page and "超过 365 天" in page and "至少要查完这 8 格" in page


def test_radar_cells_thresholds_and_tier_fallback(ws):
    ws.records["pol-unread"] = {**copy.deepcopy(ws.records["pol-doc"]), "doc_number": "某发〔2025〕2号",
                                "verification": {"method": "agent", "agent_read_on": "2026-12-01"}}
    ws.records["pol-unread"]["provisions"][0]["stated_scale_tiers"] = ["undetermined"]
    ws.records["sta-cn-gd-any"]["basis"].append({"provision": "pol-unread#p1"})
    dataset, manifest, out = build(ws.write())
    assert ws.codes() == []
    r = dataset["radar"]
    names = [m["id"] for m in r["mechanisms"]]
    views = {v["tier"]: v for v in r["views"]}
    row = lambda tier: dict(zip(names, views[tier]["rows"][0]["cells"]))
    assert [x["region"] for x in views["any"]["rows"]] == ["cn"] and len(r["unsearched"]) == 31
    gd = row("any")["green-direct"]
    assert (gd["value"], gd["thresholds"], gd["partly_unverified"], gd["borrowed"]) == ("feasible", 1, True, False)
    assert row("any")["vpp-demand-response"] is None  # 微型的记录不出现在"不分规模"一张表里
    micro = row("micro")
    assert micro["vpp-demand-response"]["value"] == "no-provision" and not micro["vpp-demand-response"]["borrowed"]
    assert micro["green-direct"]["borrowed"] and micro["spot-market"] is None
    t = r["target"]
    assert len(t["excluded"]) == 4 and t["national"] == len(names) - 4 == t["total"] and t["done"] == 1 and t["provinces"] == []
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    page = (out / "radar" / "index.html").read_text(encoding="utf-8")
    assert "✓ 可做" in page and "有门槛" in page and "部分依据未核实" in page and "· 未查" in page
    assert "不分规模</span>" in (out / "radar" / "micro" / "index.html").read_text(encoding="utf-8")


def test_guide_page_shows_thresholds_tier_fallback_and_lists_tariff_provisions_without_a_verdict(ws):
    ws.records["pol-doc"]["provisions"].append({"key": "p2", "where": "（二）", "quote": "原文一句", "mechanisms": ["tariff-capacity-charge"],
                                                "stated_scale_tiers": ["any"]})
    dataset, manifest, out = build(ws.write())
    assert ws.codes() == []
    g = dataset["guide"]
    assert [x["name"] for x in g["matters"]] == ["接入电压与报装", "电价", "绿电直连", "虚拟电厂与需求响应"]
    cols = {c["mechanism"]: c for c in g["national"]["columns"]}
    gd = cols["green-direct"]
    assert gd["any"]["value"] == "feasible" and len(gd["any"]["thresholds"]) == 1 and gd["any"]["thresholds"][0]["record"] == "pol-doc"
    assert cols["grid-connection"]["any"] is None
    vpp = {x["tier"]: x["cell"] for x in cols["vpp-demand-response"]["tiers"]}
    assert cols["vpp-demand-response"]["any"] is None and vpp["micro"]["value"] == "no-provision" and vpp["large"] is None
    tariff = cols["tariff-capacity-charge"]
    assert not tariff["judged"] and [p["key"] for p in tariff["provisions"]] == ["p2"] and "any" not in tariff
    assert g["national"]["tier_specific"] == 1 and g["provinces"] == [] and len(g["unsearched"]) == 31
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    page = (out / "guide" / "index.html").read_text(encoding="utf-8")
    assert "不下判断，只列条文" in page and "读到 1 条" in page and "不分规模，同上" in page and "有门槛（1 条）" in page
    assert "表里有 1 格是专门针对某一档的判断" in page and "各省的格子都还没有查" in page
    assert 'href="/computing-power-coordination/guide/"' in (out / "index.html").read_text(encoding="utf-8")
    from cpc.render import render_print
    printed = render_print(dataset, "v0.3.0")
    assert "<h1>按地区看</h1>" in printed and "<th>标了市县</th>" in printed
    assert "<h1>选址与接入指引</h1>" in printed and "<th>电价</th><td>不下判断</td>" in printed and "另有 1 格是专门针对某个规模档的判断" in printed


def test_no_statuses_for_the_guide_columns_means_no_guide_page(ws):
    for rid in [r for r in ws.records if r.startswith("sta-")]:
        del ws.records[rid]
    dataset, manifest, out = build(ws.write())
    assert dataset["guide"] is None
    assert "guide/index.html" not in render_site(dataset, manifest, out)
    assert "选址与接入指引 <span" in (out / "index.html").read_text(encoding="utf-8")


def test_radar_target_counts_every_included_province_and_empty_table_says_so(ws):
    w = gdl_ws(ws)
    for rid in [r for r in w.records if r.startswith("sta-")]:
        del w.records[rid]
    dataset, manifest, out = build(w.write())
    t = dataset["radar"]["target"]
    included = [c["name"] for c in dataset["gdl_overview"]["coverage"] if c["state"] == "included"]
    assert included and t["provinces"] == included and t["total"] == t["national"] + len(included) and t["done"] == 0
    render_site(dataset, manifest, out)
    assert "现在整张表都是" in (out / "radar" / "index.html").read_text(encoding="utf-8")


def test_radar_target_follows_the_config_exclusions(ws):
    cfg = yaml.safe_load((ws.root / "config.yaml").read_text(encoding="utf-8"))
    cfg["radar"]["national_target_excludes"] = []
    (ws.root / "config.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    t = build(ws)[0]["radar"]["target"]
    assert t["excluded"] == [] and t["national"] == t["total"] == 12


def test_home_page_has_background_primer_and_theme_toggle(ws):
    """首页有给新读者的背景介绍；每页有亮暗切换按钮，暗色变量两处都在（所有者 2026-12-06 要求）。"""
    from conftest import ROOT
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="primer"' in home and "不是研究结论" in home and 'id="questions"' in home
    assert 'id="theme-toggle"' in home and "cpc-theme" in home
    css = (ROOT / "src/cpc/static/site.css").read_text(encoding="utf-8")
    assert css.count("--paper: #262624") == 2 and "prefers-color-scheme: dark" in css


def test_structure_diagrams_on_long_pages(ws):
    """首页有思维导图，判定标准页有判断顺序图，专题页有结构导图和折叠块（所有者 2026-12-06 要求减少大段文字）。"""
    dataset, manifest, out = build(phase2_ws(ws))
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    read = lambda p: (out / p / "index.html").read_text(encoding="utf-8") if p else (out / "index.html").read_text(encoding="utf-8")
    assert 'class="mind"' in read("") and "这份报告回答" in read("")
    assert 'class="flow"' in read("criteria") and "∅ 无明文" in read("criteria")
    micro = read("micro")
    assert 'class="mind"' in micro and '<details class="fold">' in micro and 'id="site-provisions"' in micro
    assert 'class="mind"' in read("ctg") and "不是投资建议" in read("ctg")


def modes_ws(ws):
    ws = phase2_ws(ws)
    shutil_copy = (ROOT_DIR / "data/lists/modes.yaml").read_text(encoding="utf-8")
    doc = yaml.safe_load(shutil_copy)
    for row in doc["modes"] + doc["practices"]:
        row["conditions"] = [{"text": "有一条门槛", "provision": "pol-doc#p1"}] if row.get("mode") == "green-direct" else []
        row.pop("number", None)
    (ws.root / "data/lists/modes.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    ws.records["prj-x"].update(mode="green-direct", mode_basis={"where": "第 3 页", "quote": "原文一句"}, power_supply="专线", stage="operating",
                               practices=["grid-flexibility"])
    ws.records["prj-news"] = {"title": "只有报道的项目", "region": "cn-15", "scale": {"raw": "未披露"}, "progress": "报道称签约",
                              "sources": ["src-news"], "locator": {"where": "正文", "quote": "一句"}, "verification": {"method": "agent", "agent_read_on": "2026-12-06"},
                              "mode": "unclear", "mode_note": "没写电怎么接", "power_supply": "未披露", "stage": "signed-or-planned"}
    return ws.write()


def test_modes_map_groups_cases_by_mode_and_source(ws):
    dataset, manifest, out = build(modes_ws(ws))
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    g = dataset["modes_map"]
    gd = next(m for m in g["modes"] if m["id"] == "green-direct")
    assert [c["id"] for c in gd["cases"]] == ["prj-x"] and gd["primary_count"] == 1 and gd["conditions"][0]["policy"] == "pol-doc"
    assert [c["id"] for c in g["unclear"]] == ["prj-news"] and g["case_count"] == 2 and g["classified_count"] == 1
    assert [c["id"] for c in g["practices"][0]["cases"]] == ["prj-x"]
    page = (out / "modes" / "index.html").read_text(encoding="utf-8")
    assert "有一手来源的（1 个）" in page and "原文没有说清的（1 个）" in page and "还没有开工，可能不会建" in page
    assert "modes/" in (out / "index.html").read_text(encoding="utf-8")
    assert 'id="tier-filter" hidden' in page and "data-tier=" in page
    assert "主模式（本项目归类）" in (out / "records/prj-x/index.html").read_text(encoding="utf-8")


def test_cases_are_cross_listed_under_modes_they_also_fit(ws):
    modes_ws(ws)
    ws.records["prj-x"]["also_modes"] = ["source-grid-load-storage"]
    ws.write()
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    sgls = next(m for m in dataset["modes_map"]["modes"] if m["id"] == "source-grid-load-storage")
    assert sgls["cases"] == [] and [c["id"] for c in sgls["also_cases"]] == ["prj-x"]
    page = (out / "modes" / "index.html").read_text(encoding="utf-8")
    assert 'id="also-source-grid-load-storage"' in page and "主模式归在别处的（1 个）" in page
    assert "也够得上" in (out / "records/prj-x/index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("change, field", [
    (lambda r: r.pop("mode_basis"), "mode_basis"),
    (lambda r: r.pop("stage"), "stage"),
    (lambda r: r.update(mode="built-site"), "host_site_type"),
    (lambda r: (r.pop("mode"), r.pop("mode_basis")), "mode"),
    (lambda r: r.update(also_modes=["built-site"]), "also_modes"),  # 排在主模式前面的不能是"也够得上"
    (lambda r: r.update(also_modes=["green-direct"]), "also_modes"),  # 不能是主模式自己
])
def test_mode_fields_must_hang_together(ws, change, field):
    ws = modes_ws(ws)
    change(ws.records["prj-x"])
    ws.write()
    _, issues = validate(ws.root)
    assert [(i.code, i.field) for i in issues] == [("R044", field)]


def test_modes_list_must_cover_every_mode_and_point_at_real_provisions(ws):
    ws = modes_ws(ws)
    path = ws.root / "data/lists/modes.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc["modes"] = [m for m in doc["modes"] if m["mode"] != "built-site"]
    doc["modes"][0]["conditions"] = [{"text": "写错的", "provision": "pol-doc#nope"}]
    path.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    _, issues = validate(ws.root)
    assert {i.code for i in issues} == {"R090"} and len(issues) == 2


def test_list_judgment_dates_go_stale_like_records(ws):
    phase2_ws(ws)
    write_list(ws, "micro-compute", {**MICRO, "judged_on": "2020-01-01"})
    dataset, manifest, site = build(ws)
    render_site(dataset, manifest, site)
    assert [p["name"] for p in dataset["stats"]["stale_lists"]] == ["micro-compute"]
    assert "微算力中心专题</a>（2020" in (site / "status" / "index.html").read_text(encoding="utf-8")
    assert 'data-checked="2020-01-01">待复核' in (site / "micro" / "index.html").read_text(encoding="utf-8")


def test_print_page_carries_micro_topic_and_radar(ws):
    from cpc.render import render_print
    dataset, _, _ = build(phase2_ws(ws))
    html = render_print(dataset, "v0.2.0")
    assert "<h1>微算力中心专题</h1>" in html and "<h1>卡点雷达</h1>" in html
    assert "<script" not in html and 'href="http' not in html and "三峡能源" not in html.split("<h1>来源表</h1>")[0]


def test_layout_marks_current_section_and_home_panels(ws):
    dataset, manifest, out = build(phase2_ws(ws))
    render_site(dataset, manifest, out)
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="hero-top"' in home and 'id="atlas"' in home and 'class="panel" id="questions"' in home and 'class="three"' in home
    assert home.count('aria-current="page"') == 1
    micro = (out / "micro" / "index.html").read_text(encoding="utf-8")
    assert 'micro/" aria-current="page"' in micro and micro.count('aria-current="page"') == 1
    assert '<main class="wrap narrow">' in (out / "status" / "index.html").read_text(encoding="utf-8")


def test_home_has_a_visible_entry_to_the_company_page(ws):
    dataset, manifest, out = build(phase2_ws(ws))
    render_site(dataset, manifest, out)
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'class="spot" href="/' in home and home.count("ctg/") >= 2


def test_preliminary_status_is_allowed_without_verified_basis_and_marked_on_pages(ws):
    """依据都没有人工核对时，状态记录只能标"初步"录入；页面上要说清楚它是什么。"""
    ws.records["pol-doc"]["verification"] = {"method": "agent", "agent_read_on": "2026-12-01"}
    ws.records["pol-doc"]["provisions"][0]["stated_scale_tiers"] = ["undetermined"]
    assert "R031" in ws.write().codes()
    ws.records["sta-cn-gd-any"]["judgment"] = "preliminary"
    dataset, manifest, out = build(ws.write())
    assert ws.codes() == []
    r = dataset["radar"]
    cell = next(c for c in r["views"][0]["rows"][0]["cells"] if c)
    assert cell["preliminary"] and r["preliminary_count"] == 1 and r["target"]["preliminary"] == 1
    assert "绿电直连" not in r["target"]["missing_national"] and "辅助服务" in r["target"]["missing_national"]
    render_site(dataset, manifest, out)
    page = (out / "radar" / "index.html").read_text(encoding="utf-8")
    assert '<span class="tag weak">初步</span>' in page and "1 格是初步判断" in page and "部分依据未核实</span>" not in page
    record = (out / "records" / "sta-cn-gd-any" / "index.html").read_text(encoding="utf-8")
    assert "这是初步判断" in record and "本项目初步判断" in record
    assert "1 条是初步判断" in (out / "criteria" / "index.html").read_text(encoding="utf-8")


def test_atlas_groups_records_by_region_and_home_shows_tiles_without_a_boundary_map(ws):
    from cpc.compile import TILE_GRID, TILE_OUT_OF_SCOPE
    dataset, manifest, out = build(phase2_ws(ws))
    a = dataset["atlas"]
    provinces = [r["id"] for r in dataset["registries"]["regions"] if r["id"] != "cn"]
    # 每个登记的省级地区都有一个方块，位置不重叠。
    assert sorted(TILE_GRID) == sorted(provinces) and a["missing_tiles"] == []
    cells = list(TILE_GRID.values()) + [(c, r) for _, c, r in TILE_OUT_OF_SCOPE]
    assert len(set(cells)) == len(cells) == 34
    # 面板里的个数和记录对得上。
    live = lambda kind: [r for r in dataset["records"][kind] if not r["deleted"]]
    for p in a["provinces"] + [a["national"]]:
        assert p["counts"]["policy"] == len(p["policies"]) == sum(1 for r in live("policy") if r.get("region") == p["id"])
        assert p["counts"]["project"] == len(p["cases"]) + len(p["stations"]) == sum(1 for r in live("project") if r.get("region") == p["id"])
        assert len(p["statuses"]) == sum(1 for r in live("status") if r["region"] == p["id"])
    assert a["with_records"] == sum(1 for p in a["provinces"] if not p["empty"]) and 0 < a["with_records"] < 31
    render_site(dataset, manifest, out)
    assert check_site(out, dataset["site"]["base_path"]) == []
    home = (out / "index.html").read_text(encoding="utf-8")
    assert home.count('<a class="tile"') == 31 and home.count('class="tile out"') == 3 and home.count('class="atlas-panel"') == 32
    assert "这是方块示意图，不是地图" in home and "不表示当地没有" in home and "<svg" not in home.split('id="atlas"')[1].split('id="questions"')[0]
    assert (out / "assets" / "atlas.js").exists() and 'assets/atlas.js' in home


def test_locality_must_be_in_the_same_province_and_named_in_the_records_own_quotes(ws):
    import yaml
    ws = phase2_ws(ws)
    (ws.root / "data" / "registries" / "localities.yaml").write_text(yaml.safe_dump([
        {"id": "cn-37-a", "name": "甲市", "level": "city", "region": "cn-37"},
        {"id": "cn-37-a-b", "name": "乙县", "level": "county", "region": "cn-37", "parent": "cn-37-a"},
        {"id": "cn-44-c", "name": "丙县", "level": "county", "region": "cn-44", "parent": "cn-37-a"}], allow_unicode=True), encoding="utf-8")
    station = ws.records["prj-ctg-sd"]
    station["station"]["location_raw"] = "山东省甲市乙县"
    station["locality"] = "cn-37-a-b"
    ws.write()
    found = [(i.code, i.field) for i in ws.issues()]
    assert ("R045", "parent") in found and ("R045", "locality") not in found   # 丙县的 parent 不在同一个省
    dataset, manifest, out = build_any(ws)
    drill = next(p for p in dataset["atlas"]["provinces"] if p["id"] == "cn-37")["drill"]
    assert drill["placed"] == 1 and drill["cities"][0]["name"] == "甲市" and drill["cities"][0]["counties"][0]["name"] == "乙县"
    station["station"]["location_raw"] = "山东省（只写到省）"
    ws.write()
    assert ("R045", "locality") in [(i.code, i.field) for i in ws.issues()]


def build_any(ws):
    from cpc.compile import compile_dataset
    from cpc.validate import validate
    repo, _ = validate(ws.root)
    dataset, manifest = compile_dataset(repo, "0" * 40, "2026-12-20T00:00:00Z")
    return dataset, manifest, ws.root / "site"


def test_real_data_drills_from_province_to_city_and_county():
    from pathlib import Path
    from cpc.compile import compile_dataset
    from cpc.validate import validate
    repo, issues = validate(Path(__file__).resolve().parents[1])
    assert issues == []
    a = compile_dataset(repo, "0" * 40, "2026-12-20T00:00:00Z")[0]["atlas"]
    yn = next(p for p in a["provinces"] if p["id"] == "cn-53")["drill"]
    lijiang = next(c for c in yn["cities"] if c["name"] == "丽江市")
    assert lijiang["count"] == 4 and [k["name"] for k in lijiang["counties"]] == ["永胜县"] and len(lijiang["counties"][0]["items"]) == 4
    assert [k["name"] for k in yn["counties"]] == ["师宗县"]          # 原文只写到县，不补所属的市
    assert a["placed"] == 34 and a["placed"] + sum(len(p["drill"]["unplaced"]) for p in a["provinces"]) == a["project_total"]

