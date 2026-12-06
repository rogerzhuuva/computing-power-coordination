"""用脚本生成一个样例仓库，覆盖近期变化的各种情况和三项基于历史的检查。"""
import os
import subprocess

import pytest

from cpc import history as hist
from cpc.cli import main
from cpc.loader import load_repo
from cpc.render import group_changes

AGENT = {"method": "agent", "agent_read_on": "2026-12-01"}
VERIFIED = "\n\nVerified-by: 测试者"


class Git:
    def __init__(self, ws):
        self.ws, self.root, self.day = ws, ws.root, 0
        self("init", "-q", "-b", "main")

    def __call__(self, *args, date=None):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
        return subprocess.run(["git", "-C", str(self.root), *args], env=env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message, write=True):
        """每次提交往后推一天，时间取 UTC 17 点，北京时间已是次日。"""
        if write:
            self.ws.write()
        self.day += 1
        self("add", "-A")
        self("commit", "-q", "-m", message, date=f"2026-01-{self.day:02d}T17:00:00+00:00")
        return self("rev-parse", "HEAD")


@pytest.fixture
def repo(ws):
    """七步历史。返回 (工作区, git, 各步提交号)。"""
    r = ws.records
    r["pol-doc"]["verification"] = dict(AGENT)
    r["pol-doc"]["provisions"][0]["stated_scale_tiers"] = ["undetermined"]
    git = Git(ws)
    shas = {}
    shas["initial"] = git.commit("初始录入\n\nChange-Type: initial-import" + VERIFIED.strip("\n").join(["\n", ""]))

    r["num-c"] = {**r["num-a"], "title": "取值丙", "value": "1800"}
    r["src-news"]["title"] = "某报道（改了标题）"
    r["num-b"]["value"] = "2000"
    r["num-b"]["corrections"] = [{"date": "2026-01-02", "field": "value", "old_value": "1960", "reason": "原文是 2000"}]
    shas["second"] = git.commit("新增、修改、更正" + VERIFIED)

    r["num-c"]["tombstone"] = {"deleted_on": "2026-01-03", "reason": "重复录入"}
    r["num-a"]["verification"] = {"verified_on": "2026-12-02", "method": "human"}
    r["pol-doc"]["verification"] = {"verified_on": "2026-12-02", "method": "human"}
    r["pol-doc"]["provisions"][0]["stated_scale_tiers"] = ["any"]
    shas["third"] = git.commit("删除、只改核对日期、核对日期从空到有" + VERIFIED)

    r["src-press"] = r.pop("src-news")
    r["src-press"]["publisher"] = "某报社"
    shas["rename"] = git.commit("来源改名\n\nChange-Type: mechanical")

    git("checkout", "-q", "-b", "work")
    r["num-d"] = {**r["num-a"], "title": "取值丁", "value": "1900"}
    git.commit("分支上新增" + VERIFIED)
    git("checkout", "-q", "main")
    git.day += 1
    git("merge", "-q", "--no-ff", "-m", "Merge pull request #1", "work", date=f"2026-01-{git.day:02d}T17:00:00+00:00")
    shas["merge"] = git("rev-parse", "HEAD")

    ws.raw("num-d", "id: num-d\ntitle: [坏了\n")
    shas["broken"] = git.commit("写坏了一个文件", write=False)
    shas["fixed"] = git.commit("修好")
    return ws, git, shas


def read(ws):
    schema = load_repo(ws.root)[0].schema
    history, issues = hist.read_history(ws.root, "data", schema)
    assert issues == []
    return history


def entries(history, rid):
    return [(c["kind"], c["date"]) for c in history.changes if c["id"] == rid]


def test_change_kinds(repo):
    ws, git, shas = repo
    history = read(ws)
    assert entries(history, "num-c") == [("deleted", "2026-01-04"), ("added", "2026-01-03")]
    assert entries(history, "num-b") == [("corrected", "2026-01-03"), ("added", "2026-01-02")]
    assert entries(history, "num-a") == [("added", "2026-01-02")], "只改核对日期不产生条目"
    pol = [c for c in history.changes if c["id"] == "pol-doc" and c["kind"] == "modified"]
    assert len(pol) == 1 and "核对信息" in pol[0]["fields"], "核对日期从空到有算修改"
    news = [c for c in history.changes if c["id"] == "src-news"]
    assert [(c["kind"], c["substantive"], c["fields"]) for c in news] == [("modified", False, ["标题"]), ("added", True, [])]


def test_dates_are_beijing_dates(repo):
    ws, git, shas = repo
    first = [c for c in read(ws).changes if c["commit"] == shas["initial"]]
    assert first and {c["date"] for c in first} == {"2026-01-02"}


def test_initial_import_and_mechanical_markers(repo):
    ws, git, shas = repo
    history = read(ws)
    assert all(c["initial"] for c in history.changes if c["commit"] == shas["initial"])
    renamed = [c for c in history.changes if c["commit"] == shas["rename"]]
    assert [(c["id"], c["kind"], c["mechanical"]) for c in renamed] == [("src-press", "modified", True)]
    days = {d["date"]: d for d in group_changes(history.changes)}
    assert days["2026-01-02"]["main"] == [] and len(days["2026-01-02"]["initial"]) == len(ws.records) - 2
    assert days["2026-01-05"]["main"] == [] and days["2026-01-05"]["meta"] == [] and len(days["2026-01-05"]["mechanical"]) == 1


def test_rename_keeps_one_record(repo):
    ws, git, shas = repo
    history = read(ws)
    assert "src-press" in history.ever and "src-news" not in history.ever
    assert not any(c["kind"] in ("added", "deleted") and c["commit"] == shas["rename"] for c in history.changes)


def test_merge_commit_is_one_step_with_branch_markers(repo):
    ws, git, shas = repo
    history = read(ws)
    added = [c for c in history.changes if c["id"] == "num-d" and c["kind"] == "added"]
    assert [c["commit"] for c in added] == [shas["merge"]]
    assert history.verified["num-d"][1] is True, "核对人标记取自被合并进来的提交"


def test_unparseable_old_version_is_a_plain_modification(repo, capsys):
    ws, git, shas = repo
    history = read(ws)
    kinds = [(c["kind"], c["commit"]) for c in history.changes if c["id"] == "num-d"][:2]
    assert kinds == [("modified", shas["fixed"]), ("modified", shas["broken"])]
    assert len(history.warnings) == 2 and "无法解析" in capsys.readouterr().err


def check(ws):
    repo_, _ = load_repo(ws.root)
    return sorted({i.code for i in hist.check_history(repo_, read(ws))})


def test_clean_history_passes(repo):
    assert check(repo[0]) == []


def test_correction_old_value_must_exist_in_history(repo):
    ws, git, shas = repo
    ws.records["num-b"]["corrections"][0]["old_value"] = "1234"
    ws.write()
    assert check(ws) == ["H002"]
    ws.records["num-b"]["corrections"][0]["old_value"] = "2000"
    ws.write()
    assert check(ws) == ["H002"], "原值与现值相同不算更正"


def test_deleting_a_record_file_fails(repo):
    ws, git, shas = repo
    del ws.records["num-a"]
    ws.write()
    assert check(ws) == ["H003"]


def test_verified_on_needs_verified_by(repo):
    ws, git, shas = repo
    ws.records["prj-x"]["verification"] = {"verified_on": "2026-12-09", "method": "human"}
    git.commit("没有标记行就填了核对日期")
    assert check(ws) == ["H004"]
    ws.records["prj-x"]["verification"] = dict(AGENT)
    git.commit("清空")
    ws.records["prj-x"]["verification"] = {"verified_on": "2026-12-09", "method": "human"}
    git.commit("重新核对" + VERIFIED)
    assert check(ws) == []


def test_no_git_repository_fails_with_h001(ws):
    schema = load_repo(ws.root)[0].schema
    history, issues = hist.read_history(ws.root, "data", schema)
    assert history is None and [i.code for i in issues] == ["H001"]
    assert main(["--root", str(ws.root), "build", "--out", str(ws.root / "site")]) == 1
    assert main(["--root", str(ws.root), "build", "--out", str(ws.root / "site"), "--no-history"]) == 0
    assert not (ws.root / "site" / "changes").exists()


def test_shallow_clone_fails_with_h001(repo, tmp_path_factory):
    ws, git, shas = repo
    clone = tmp_path_factory.mktemp("shallow") / "c"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{ws.root}", str(clone)], check=True, capture_output=True)
    history, issues = hist.read_history(clone, "data", load_repo(ws.root)[0].schema)
    assert history is None and issues[0].code == "H001" and "fetch-depth" in issues[0].fix


def test_config_change_lists_retiered_projects(repo):
    ws, git, shas = repo
    cfg = ws.root / "config.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("micro_max_racks: 100", "micro_max_racks: 50"), encoding="utf-8")
    git.commit("改工作定义", write=False)
    top = read(ws).changes[0]
    assert top["kind"] == "config" and "1 条" in top["note"]


def test_build_writes_changes_page(repo):
    ws, git, shas = repo
    out = ws.root.parent / "site-out"
    assert main(["--root", str(ws.root), "build", "--out", str(out)]) == 0
    html = (out / "changes" / "index.html").read_text(encoding="utf-8")
    assert "更正" in html and "初始录入" in html and "机械性改动" in html and "取值丙" in html


def test_non_mechanical_rename_counts_as_delete_plus_add(repo):
    """git 只按内容相似度判断改名。不带机械性标记的改名不豁免 H003，核对状态也不跟着走。"""
    ws, git, shas = repo
    ws.records["prj-y"] = ws.records.pop("prj-x")
    ws.records["prj-y"]["title"] = "另一个项目"
    sha = git.commit("删一条、加一条相似的")
    history = read(ws)
    assert "prj-x" in history.ever and history.verified["prj-y"][1] is False
    assert [(c["id"], c["kind"]) for c in history.changes if c["commit"] == sha] == [("prj-y", "added"), ("prj-x", "deleted")]
    assert check(ws) == ["H003", "H004"]


def test_home_page_survives_a_rename(repo):
    ws, git, shas = repo
    ws.records["num-z"] = {**ws.records["num-a"], "title": "取值壬"}
    git.commit("新增" + VERIFIED)
    ws.records["num-w"] = ws.records.pop("num-z")
    git.commit("改名\n\nChange-Type: mechanical")
    assert main(["--root", str(ws.root), "build", "--out", str(ws.root.parent / "site-rename")]) == 0


def test_correction_can_address_a_provision(repo):
    ws, git, shas = repo
    ws.records["pol-doc"]["provisions"][0]["where"] = "（二）"
    ws.records["pol-doc"]["corrections"] = [{"date": "2026-01-09", "field": "provisions[p1].where", "old_value": "（一）", "reason": "看错了"}]
    git.commit("更正条文定位")
    assert check(ws) == []
    ws.records["pol-doc"]["corrections"][0]["field"] = "provisions[0].where"
    ws.write()
    assert check(ws) == []
    ws.records["pol-doc"]["corrections"][0]["old_value"] = "（九）"
    ws.write()
    assert check(ws) == ["H002"]


def test_verified_by_must_be_on_the_commit_that_filled_the_date(repo):
    ws, git, shas = repo
    git("checkout", "-q", "-b", "sneaky")
    ws.records["prj-x"]["verification"] = {"verified_on": "2026-12-20", "method": "human"}
    git.commit("顺手填了核对日期")
    ws.records["src-doc"]["title"] = "某通知（改标题）"
    git.commit("别的改动" + VERIFIED)
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "Merge pull request #2", "sneaky", date="2026-01-20T17:00:00+00:00")
    assert check(ws) == ["H004"]


def test_verified_by_is_case_insensitive_and_needs_a_name():
    assert hist.VERIFIED_BY_RE.search("改\n\nVerified-By: Roger")
    assert not hist.VERIFIED_BY_RE.search("改\n\nVerified-by:\n别的文字")


def test_list_file_changes_show_up_as_substantive(repo):
    ws, git, shas = repo
    path = ws.root / "data" / "lists" / "micro-compute.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("judged_on: '2026-12-01'\nconclusion: 甲\n", encoding="utf-8")
    git.commit("加清单", write=False)
    path.write_text("judged_on: '2026-12-01'\nconclusion: 乙\n", encoding="utf-8")
    git.commit("改清单的判断", write=False)
    changed, added = read(ws).changes[:2]
    assert (changed["kind"], changed["fields"], changed["substantive"], changed["href"]) == ("list", ["conclusion"], True, "micro/")
    assert added["note"] == "新建清单" and added["title"] == "微算力中心专题"
