"""技能包：清单文件能解析，每个技能有名字和说明，读者查询脚本能对着构建出的数据文件工作。"""
import json
import subprocess
import sys

from cpc.render import render_site
from conftest import ROOT
from test_build import build

SKILLS = ["ask", "add-record", "checklist", "status-candidates"]
QUERY = ROOT / "plugin/skills/ask/scripts/cpc_query.py"


def test_plugin_manifests_and_skill_frontmatter():
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    plugin = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
    assert market["plugins"][0]["name"] == plugin["name"] == "cpc"
    assert (ROOT / market["plugins"][0]["source"]).is_dir()
    assert sorted(p.name for p in (ROOT / "plugin/skills").iterdir() if p.is_dir()) == sorted(SKILLS)
    for name in SKILLS:
        text = (ROOT / "plugin/skills" / name / "SKILL.md").read_text(encoding="utf-8")
        head = text.split("---")[1]
        assert f"name: {name}\n" in head and "description: " in head


def run(*args):
    return subprocess.run([sys.executable, str(QUERY), *args], capture_output=True, text=True)


def test_reader_query_script_answers_from_the_dataset(ws):
    dataset, manifest, out = build(ws)
    render_site(dataset, manifest, out)
    data = str(out / "data" / "dataset.json")
    summary = run("--file", data, "summary")
    assert summary.returncode == 0 and "数据截止" in summary.stdout and "证据等级" in summary.stdout
    shown = run("--file", data, "show", "pol-doc")
    assert shown.returncode == 0 and "records/pol-doc/" in shown.stdout and "某通知" in shown.stdout
    hit = run("--file", data, "search", "某通知")
    assert "pol-doc" in hit.stdout and "共命中" in hit.stdout
    miss = run("--file", data, "search", "根本不存在的词")
    assert "没有收录" in miss.stdout
    assert run("--file", data, "show", "no-such").returncode == 1
    assert run("--file", str(out / "nowhere.json"), "summary").returncode == 2
