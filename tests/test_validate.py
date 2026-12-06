"""每条校验规则一正一反：基准资料库通过；改动一处后恰好报出对应的代码。"""
import pytest

from cpc.cli import main
from cpc.validate import summary, validate


def test_base_repo_passes(ws):
    assert ws.issues() == []


def test_real_repo_passes():
    from conftest import ROOT
    assert [i.format() for i in validate(ROOT)[1]] == []


def test_empty_database_passes(ws):
    ws.records.clear()
    ws.write()
    repo, issues = validate(ws.root)
    assert issues == []
    assert "来源 0" in summary(repo)


def drop(rid, field):
    return lambda r: r[rid].pop(field)


def put(rid, field, value):
    def apply(r):
        target = r[rid]
        *parents, last = field.split(".")
        for p in parents:
            target = target[int(p)] if p.isdigit() else target[p]
        target[last] = value
    return apply


def both(*fns):
    return lambda r: [fn(r) for fn in fns]


MUTATIONS = {
    "S001 缺必填字段": ("S001", drop("num-a", "unit")),
    "S001 没有来源": ("S001", put("num-a", "sources", [])),
    "S002 未知字段": ("S002", put("num-a", "note", "x")),
    "S003 日期被补成不存在的日子": ("S003", put("src-doc", "published", "2025-02-30")),
    "S003 核对日期不能只到月": ("S003", put("num-a", "verification", {"verified_on": "2026-12", "method": "human"})),
    "S003 链接不是 http": ("S003", put("src-doc", "url", "javascript:alert(1)")),
    "S003 数值带单位": ("S003", put("num-a", "value", "1700亿")),
    "S004 取值不在允许范围": ("S004", put("pol-doc", "doc_status", "final")),
    "S004 状态记录不得用未披露": ("S004", put("sta-cn-gd-any", "scale_tier", "undisclosed")),
    "S004 状态记录不得用未判定": ("S004", put("sta-cn-gd-any", "scale_tier", "undetermined")),
    "S005 对账少于两个取值": ("S005", put("rec-dc", "numbers", ["num-a"])),
    "R010 引用不存在的来源": ("R010", put("num-a", "sources", ["src-missing"])),
    "R010 状态引用不存在的政策": ("R010", put("sta-cn-gd-any", "basis", [{"provision": "pol-none#p1"}])),
    "R011 引用已删除的记录": ("R011", put("src-doc", "tombstone", {"deleted_on": "2026-12-02", "reason": "重复"})),
    "R012 机制不在登记表": ("R012", put("sta-cn-gd-any", "mechanism", "made-up")),
    "R013 条文子编号不存在": ("R013", put("sta-cn-gd-any", "basis", [{"provision": "pol-doc#p9"}])),
    "R020 对账的取值不是同一指标": ("R020", put("num-b", "metric", "gdl-province-count")),
    "R030 同一格两条状态记录": ("R030", lambda r: r.update({"sta-dup": dict(r["sta-cn-gd-any"])})),
    "R031 状态没有已核对的依据": ("R031", both(drop("pol-doc", "verification"), put("pol-doc", "provisions.0.stated_scale_tiers", ["undetermined"]))),
    "R034 依据已核对还标初步": ("R034", put("sta-cn-gd-any", "judgment", "preliminary")),
    "R034 无明文标初步": ("R034", put("sta-cn-vpp-micro", "judgment", "preliminary")),
    "R032 无明文没有检索记录": ("R032", put("sta-cn-vpp-micro", "basis", [{"provision": "pol-doc#p1"}])),
    "R033 一项依据写了两种": ("R033", put("sta-cn-gd-any", "basis", [{"provision": "pol-doc#p1", "project": "prj-x"}])),
    "R040 没核对却填了规模档": ("R040", drop("pol-doc", "verification")),
    "R040 核对过仍是未判定": ("R040", put("pol-doc", "provisions.0.stated_scale_tiers", ["undetermined"])),
    "R030 场站类型相同才算同一格": ("R030", lambda r: r.update({
        "sta-a": {**r["sta-cn-gd-any"], "host_site_type": "substation"}, "sta-b": {**r["sta-cn-gd-any"], "host_site_type": "substation"}})),
    "R042 没核对却填了条文的场站类型": ("R042", both(drop("pol-doc", "verification"), put("pol-doc", "provisions.0.stated_scale_tiers", ["undetermined"]),
                                           put("pol-doc", "provisions.0.host_site_types", ["substation"]))),
    "R043 场站记录缺场站信息": ("R043", put("prj-x", "kind", "station")),
    "R043 算力项目填了场站信息": ("R043", put("prj-x", "station", {"category": "wind", "type_raw": "陆上风电", "capacity_raw": "100兆瓦", "location_raw": "某县"})),
    "S001 算力项目缺规模": ("S001", drop("prj-x", "scale")),
    "R012 场站类型不在登记表": ("R012", put("prj-x", "host_site_type", "base-station")),
    "R050 已核对的记录来源改成二手报道": ("R050", put("num-a", "sources", ["src-news"])),
    "R051 代理填了核对日期": ("R051", put("num-a", "verification", {"verified_on": "2026-12-01", "method": "agent"})),
    "R060 副本文件不存在": ("R060", put("src-doc", "archive.path", "archive/none.html")),
    "R061 不存副本没写原因": ("R061", put("src-news", "archive", {"kind": "link-only", "sha256": "0" * 64})),
    "R062 副本校验值不符": ("R062", put("src-doc", "archive.sha256", "1" * 64)),
    "R063 摘录不在副本里": ("R063", put("pol-doc", "provisions.0.quote", "原文两句")),
    "R070 文号重复（括号写法不同）": ("R070", lambda r: r.update({"pol-dup": {**r["pol-doc"], "doc_number": "某发[2025]1号"}})),
    "R080 给区间却没填上下限": ("R080", put("rec-dc", "conclusion_type", "range")),
    "R081 给推荐值但取值没核对够": ("R081", both(put("rec-dc", "conclusion_type", "recommended"), put("rec-dc", "recommended_value", "1700"),
                                          drop("num-b", "verification"))),
}


@pytest.mark.parametrize("name", MUTATIONS)
def test_rule_rejects(ws, name):
    code, mutate = MUTATIONS[name]
    mutate(ws.records)
    ws.write()
    assert code in ws.codes()


def test_id_must_match_filename(ws):
    ws.raw("num-a", "id: num-other\n")
    assert "R001" in ws.codes()


def test_duplicate_key_rejected(ws):
    ws.raw("src-news", "id: src-news\ntitle: 甲\ntitle: 乙\n")
    issue = next(i for i in ws.issues() if i.code == "L004")
    assert "第 3 行" in issue.actual and "title" in issue.actual


def test_broken_yaml_reports_line(ws):
    ws.raw("src-news", "id: src-news\ntitle: [未闭合\n")
    issue = next(i for i in ws.issues() if i.code == "L003")
    assert "行" in issue.actual and issue.path.endswith("src-news.yaml")


def test_non_utf8_rejected(ws):
    ws.raw("src-news", "id: src-news\ntitle: 某报道\n", encoding="gbk")
    assert "L001" in ws.codes()


def test_non_nfc_rejected(ws):
    ws.raw("src-news", "id: src-news\ntitle: café\n")
    assert "L002" in ws.codes()


def test_missing_data_dir_fails(ws):
    assert [i.code for i in validate(ws.root, "no-such-dir")[1]] == ["L007"]


def test_unquoted_date_stays_a_string(ws):
    """YAML 默认会把 2025-05-21 转成日期对象、把 2025 转成整数；这里必须原样读成字符串。"""
    ws.raw("num-a", (
        "id: num-a\ntitle: 取值甲\nmetric: dc-electricity-2025\nvalue: 1700\noriginal_text: 1700亿千瓦时\nunit: 亿千瓦时\n"
        "year: 2025\nscope_note: 算力中心\nsources: [src-doc]\nlocator: {where: 第 3 页, quote: 原文一句}\n"
        "verification: {verified_on: 2026-12-01, method: human}\n"))
    repo, issues = validate(ws.root)
    assert issues == []
    assert repo.records["num-a"].data["year"] == "2025"
    assert repo.records["num-a"].data["verification"]["verified_on"] == "2026-12-01"


@pytest.mark.parametrize("value", ["2025", "2026-07", "~2026-11", "2025-05-21"])
def test_date_precisions_accepted(ws, value):
    ws.records["src-doc"]["published"] = value
    ws.write()
    assert ws.issues() == []


def test_doc_number_not_found_in_original_is_allowed_twice(ws):
    ws.records["pol-doc"]["doc_number"] = "原文未见"
    ws.records["pol-two"] = {**ws.records["pol-doc"]}
    ws.write()
    assert "R070" not in ws.codes()


def test_qualified_number_like_over_10_percent(ws):
    ws.records["num-a"].update(value="10", qualifier="over", original_text="超10%", unit="%")
    ws.records["num-b"].update(unit="%")
    ws.write()
    assert ws.issues() == []


def test_error_message_is_actionable(ws, capsys):
    """故意提交一条没有来源的记录：报错里要有文件、字段、代码和修法，写到标准错误，非零退出。"""
    ws.records["num-a"]["sources"] = []
    ws.write()
    assert main(["--root", str(ws.root), "validate"]) == 1
    err = capsys.readouterr().err
    first = err.splitlines()[0]
    assert "data/numbers/num-a.yaml" in first and "[S001]" in first and "sources" in first and "修改：补上 sources" in first


def test_missing_ref_suggests_nearest(ws):
    ws.records["num-a"]["sources"] = ["src-dok"]
    ws.write()
    issue = next(i for i in ws.issues() if i.code == "R010")
    assert "src-doc" in issue.fix


def test_pass_prints_summary(ws, capsys):
    assert main(["--root", str(ws.root), "validate"]) == 0
    out = capsys.readouterr().out
    assert "数字 2" in out and "原件已核对" in out and "无副本的来源 1" in out


def test_new_creates_template_that_lists_required_fields(ws, capsys):
    assert main(["--root", str(ws.root), "new", "policy", "demo-2026"]) == 0
    text = (ws.root / "data/policies/pol-demo-2026.yaml").read_text(encoding="utf-8")
    assert "id: pol-demo-2026" in text and "doc_number" in text and "stated_scale_tiers" in text
    assert main(["--root", str(ws.root), "new", "policy", "demo-2026"]) == 2


STATION = {"title": "某风电场", "kind": "station", "region": "cn-15", "host_site_type": "new-energy-station", "owner_company": "ctg-renewables",
           "station": {"type_raw": "陆上风电", "category": "wind", "capacity_raw": "100兆瓦", "capacity_mw": "100", "location_raw": "某旗", "commissioned": "2023-12"},
           "progress": "已并网", "sources": ["src-doc"], "locator": {"where": "第 3 页", "quote": "原文一句"},
           "verification": {"method": "agent", "agent_read_on": "2026-12-06"}}


def test_station_record_and_site_type_cells_pass(ws):
    """场站记录不填算力规模；同一格换一个场站类型就是另一格；核对过的条文可以填场站类型。"""
    ws.records["prj-station"] = dict(STATION)
    ws.records["sta-cn-gd-any-substation"] = {**ws.records["sta-cn-gd-any"], "host_site_type": "substation"}
    ws.records["pol-doc"]["provisions"][0]["host_site_types"] = ["substation", "charging-station"]
    ws.write()
    assert ws.issues() == []


def test_expired_is_a_valid_document_status(ws):
    ws.records["pol-doc"]["doc_status"] = "expired"
    ws.write()
    assert ws.codes() == []
