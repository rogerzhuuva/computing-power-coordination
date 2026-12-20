"""渲染：只读数据集，不读记录文件。站内链接全部经由 url() 生成。"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import quote, urlencode

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

DATE_RE = re.compile(r"^(~?)(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")
STATIC = Path(__file__).parent / "static"
BULK_ADDED = 10


def show_date(value) -> str:
    """按记录的精度显示日期：2025 → 2025 年；~2026-11 → 约 2026 年 11 月。"""
    m = DATE_RE.match(value or "")
    if not m:
        return value or ""
    approx, y, mo, d = m.groups()
    text = f"{int(y)} 年" + (f" {int(mo)} 月" if mo else "") + (f" {int(d)} 日" if d else "")
    return ("约 " if approx else "") + text


def safe_link(value) -> str:
    """只放行 http 和 https 的链接，其余一律不生成链接。"""
    return value if isinstance(value, str) and re.match(r"^https?://", value) else ""


def make_env(dataset: dict) -> Environment:
    base = dataset["site"]["base_path"]
    repo_url = dataset["site"]["repo_url"]
    env = Environment(
        loader=PackageLoader("cpc", "templates"),
        autoescape=select_autoescape(default=True, default_for_string=True),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    by_id = {r["id"]: r for items in dataset["records"].values() for r in items}

    def url(path: str = "") -> str:
        return base + quote(path.lstrip("/"))

    def record_url(record_id: str) -> str:
        return url(f"records/{record_id}/")

    def report_url(record_id: str) -> str:
        query = urlencode({"title": f"[报错] {record_id}", "body": f"记录编号：{record_id}\n\n哪里有误：\n\n依据（原文链接或页码）：\n"})
        return f"{repo_url}/issues/new?{query}"

    def blob_url(path: str) -> str:
        return f"{repo_url}/blob/main/{quote(path)}"

    registries = {name: {row["id"]: row for row in rows} for name, rows in dataset["registries"].items()}

    def reg_name(registry: str, item_id: str) -> str:
        return registries.get(registry, {}).get(item_id, {}).get("name", item_id)

    def vlabel(type_name: str, field: str, value: str) -> str:
        return dataset["value_labels"].get(type_name, {}).get(field, {}).get(value, value)

    env.globals.update(url=url, record_url=record_url, report_url=report_url, blob_url=blob_url, by_id=by_id, ds=dataset, by_locality={r["id"]: r for r in dataset["registries"].get("localities") or []},
                       reg_name=reg_name, vlabel=vlabel)
    env.filters.update(show_date=show_date, safe_link=safe_link)
    return env


def group_changes(changes: list[dict]) -> list[dict]:
    """按日合并。每天分四组：实质变化、元数据变化、初始录入、机械性改动。"""
    days: dict[str, dict] = {}
    for c in changes:
        day = days.setdefault(c["date"], {"date": c["date"], "main": [], "meta": [], "initial": [], "mechanical": []})
        group = "mechanical" if c["mechanical"] else "initial" if c["initial"] else "main" if c["substantive"] else "meta"
        day[group].append(c)
    for day in days.values():  # 一天里新增很多条时折起来；更正、删除、修改始终直接显示
        added = [c for c in day["main"] if c["kind"] == "added"]
        day["added_bulk"] = added if len(added) > BULK_ADDED else []
        if day["added_bulk"]:
            day["main"] = [c for c in day["main"] if c["kind"] != "added"]
    return list(days.values())


def render_site(dataset: dict, build: dict, out: Path) -> list[str]:
    """把数据集渲染成站点目录。返回生成的页面相对路径。"""
    out = Path(out)
    if out.is_dir() and any(out.iterdir()) and not (out / "build.json").is_file():
        raise SystemExit(f"输出目录 {out} 已有内容，而且不是上一次生成的站点（没有 build.json）。为免误删，没有动它；换一个目录，或先手工清空。")
    shutil.rmtree(out, ignore_errors=True)
    (out / "assets").mkdir(parents=True)
    (out / "data").mkdir()
    for f in STATIC.iterdir():
        shutil.copy(f, out / "assets" / f.name)
    (out / "build.json").write_text(json.dumps(build, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "data" / "dataset.json").write_text(json.dumps(dataset, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    env = make_env(dataset)
    pages = []

    def page(template: str, rel: str, **ctx):
        target = out / rel / "index.html" if rel else out / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(env.get_template(template).render(page_path=f"{rel}/" if rel else "", **ctx), encoding="utf-8")
        pages.append(str(target.relative_to(out)))

    page("index.html", "")
    page("status.html", "status", page_title="资料库状况")
    page("legend.html", "legend", page_title="图例")
    page("criteria.html", "criteria", page_title="状态取值的判定标准")
    page("records.html", "records", page_title="全部记录")
    if dataset.get("reconciliations"):
        page("reconcile.html", "reconcile", page_title="口径对账")
    if dataset.get("changes_available"):
        page("changes.html", "changes", page_title="近期变化", days=group_changes(dataset["changes"]))
    if dataset.get("gdl_overview"):
        page("gdl.html", "gdl", page_title="各省绿电直连配套文件一览")
    if dataset.get("micro_topic"):
        page("micro.html", "micro", page_title="微算力中心专题")
    if dataset.get("ctg"):
        page("company.html", "ctg", page_title=f"{dataset['ctg']['company']['name']}：场站与算电协同规则对照")
    if dataset.get("modes_map"):
        page("modes.html", "modes", page_title="案例与模式图谱")
    if dataset.get("economics"):
        page("economics.html", "economics", page_title="可重算的经济账")
    if dataset.get("radar"):
        for view in dataset["radar"]["views"]:
            rel = "radar" if view["tier"] == "any" else f"radar/{view['tier']}"
            page("radar.html", rel, page_title="卡点雷达" if view["tier"] == "any" else f"卡点雷达：{view['label']}", view=view)
    if dataset.get("guide"):
        page("guide.html", "guide", page_title="选址与接入指引")
    if dataset.get("scale_filter"):
        page("scale.html", "scale", page_title="按规模筛选", chosen=None)
        for entry in dataset["scale_filter"]["tiers"]:
            page("scale.html", f"scale/{entry['tier']}", page_title=f"按规模筛选：{entry['label']}", chosen=entry)
    for items in dataset["records"].values():
        for record in items:
            page("record.html", f"records/{record['id']}", r=record)
    (out / "404.html").write_text(env.get_template("404.html").render(), encoding="utf-8")
    return pages


def beijing_date(built_at: str) -> str:
    import datetime
    utc = datetime.datetime.strptime(built_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    return utc.astimezone(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()


def render_print(dataset: dict, version: str) -> str:
    """打印页：单独的全静态模板，不带脚本，不印过期提示。来源表按记录编号排序并编号。"""
    import io

    import segno
    from markupsafe import Markup

    env = make_env(dataset)
    sources = [s for s in dataset["records"]["source"] if not s["deleted"]]
    source_no = {s["id"]: i for i, s in enumerate(sources, 1)}
    buf = io.BytesIO()
    segno.make(dataset["site"]["public_url"], error="m").save(buf, kind="svg", xmldecl=False, svgns=True, scale=4, border=2)
    return env.get_template("print.html").render(version=version, snapshot_date=beijing_date(dataset["build"]["built_at"]), sources=sources, source_no=source_no, qr_svg=Markup(buf.getvalue().decode("utf-8")))


LINK_RE = re.compile(r"""<(a|link|script|img|source|iframe)\b[^>]*?\b(href|src)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)


def check_site(out: Path, base_path: str) -> list[str]:
    """检查生成目录：站内链接都指向存在的文件；不引用任何外部的脚本、样式、图片。"""
    out = Path(out)
    problems = []
    for html in sorted(out.rglob("*.html")):
        rel = html.relative_to(out)
        for tag, _attr, a, b in LINK_RE.findall(html.read_text(encoding="utf-8")):
            link = a or b
            tag = tag.lower()
            if re.match(r"^(https?:)?//", link):
                if tag != "a":
                    problems.append(f"{rel}: <{tag}> 引用了外部地址 {link}")
                continue
            if link.startswith(("#", "mailto:")):
                continue
            if not link.startswith(base_path):
                problems.append(f"{rel}: 站内链接 {link} 没有经过 url()，不以 {base_path} 开头")
                continue
            target = out / link[len(base_path):].split("#")[0].split("?")[0]
            if target.is_dir():
                target = target / "index.html"
            if not target.is_file():
                problems.append(f"{rel}: 站内链接 {link} 指向的文件不存在")
    return problems
