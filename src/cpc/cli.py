"""统一命令入口。子命令：validate、new、build、preview、docs、guard、archive、pdf。"""
from __future__ import annotations

import argparse
import datetime
import functools
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from cpc import history as hist
from cpc.compile import compile_dataset
from cpc.docgen import fields_doc
from cpc.loader import read_yaml
from cpc.pdfcheck import check_pdf
from cpc.render import beijing_date, check_site, render_print, render_site
from cpc.schema import ID_RE
from cpc.validate import summary, validate


def cmd_validate(args) -> int:
    repo, issues = validate(Path(args.root), args.data)
    if issues:
        for issue in issues:
            print(issue.format(), file=sys.stderr)
        print(f"校验失败：{len(issues)} 处问题。", file=sys.stderr)
        return 1
    print(summary(repo))
    return 0


def _commit(root: Path) -> str:
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _compile(args):
    """校验、读历史、汇编。失败时打印报错并返回 None。"""
    root = Path(args.root)
    repo, issues = validate(root, args.data)
    if issues:
        for issue in issues:
            print(issue.format(), file=sys.stderr)
        print(f"校验失败：{len(issues)} 处问题，没有生成。", file=sys.stderr)
        return None
    changes = None
    if not args.no_history:
        history, issues = hist.read_history(root, args.data or repo.config["paths"]["data"], repo.schema)
        if history is not None:
            issues = hist.check_history(repo, history)
            changes = history.changes
        if issues:
            for issue in issues:
                print(issue.format(), file=sys.stderr)
            print(f"提交历史检查失败：{len(issues)} 处问题，没有生成。", file=sys.stderr)
            return None
    built_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return compile_dataset(repo, _commit(root), built_at, changes)


def cmd_build(args) -> int:
    compiled = _compile(args)
    if compiled is None:
        return 1
    dataset, build = compiled
    out = Path(args.out)
    pages = render_site(dataset, build, out)
    problems = check_site(out, dataset["site"]["base_path"])
    if problems:
        for p in problems:
            print(f"[B001] {p}", file=sys.stderr)
        print(f"站点检查失败：{len(problems)} 处问题。", file=sys.stderr)
        return 1
    print(f"已生成 {len(pages)} 个页面到 {out}/（记录 {build['total']} 条，提交 {build['commit'][:7]}）。")
    return 0


def _version(root: Path, dataset: dict) -> str:
    """打了标签用标签名，否则用提交短号加日期。"""
    r = subprocess.run(["git", "-C", str(root), "describe", "--tags", "--exact-match"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        return r.stdout.strip()
    return f"{dataset['build']['commit'][:7]}（{beijing_date(dataset['build']['built_at'])}）"


def cmd_pdf(args) -> int:
    compiled = _compile(args)
    if compiled is None:
        return 1
    dataset, _build = compiled
    version = args.version or _version(Path(args.root), dataset)
    html = render_print(dataset, version)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.html_only:
        out.write_text(html, encoding="utf-8")
        print(f"已生成打印页 {out}（没有转成 PDF）。")
        return 0
    try:
        import weasyprint
    except OSError as e:
        print(f"WeasyPrint 用不了：缺系统库（pango 等）。{str(e).splitlines()[0]}\n"
              "可以先加 --html-only 生成打印页在浏览器里看；完整的 PDF 由自动流程生成。", file=sys.stderr)
        return 1
    weasyprint.HTML(string=html, base_url=str(Path(args.root).resolve())).write_pdf(str(out))
    result = check_pdf(out, [dataset["site"]["title"], "来源表", version])
    out.with_suffix(".check.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    detail = (f"字体 {result['fonts']}，未内嵌 {result['not_embedded']}，部首码位 {len(result['radical_codepoints'])} 个，"
              f"取不出的词句 {result['phrases_missing']}，没查的项 {result['skipped']}")
    if not result["ok"]:
        print(f"[P001] PDF 检查没有通过：{detail}。文件留在 {out}，不要发布。", file=sys.stderr)
        return 1
    print(f"已生成 {out}（版本 {version}）。检查通过：{detail}。")
    return 0


class _SubpathHandler(http.server.SimpleHTTPRequestHandler):
    base = "/"

    def translate_path(self, path):
        if not path.startswith(self.base):
            return os.devnull
        return super().translate_path("/" + path[len(self.base):])

    def do_GET(self):
        if self.path in ("/", ""):
            self.send_response(302)
            self.send_header("Location", self.base)
            self.end_headers()
            return
        super().do_GET()


def cmd_preview(args) -> int:
    args.out = args.out or "_site"
    code = cmd_build(args)
    if code:
        return code
    config, _ = read_yaml(Path(args.root) / "config.yaml", "config.yaml")
    _SubpathHandler.base = config["site"]["base_path"]
    handler = functools.partial(_SubpathHandler, directory=args.out)
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"本地预览：http://127.0.0.1:{args.port}{config['site']['base_path']}  （Ctrl+C 结束）")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def _template(fields: dict, indent: int = 0) -> list[str]:
    pad = "  " * indent
    lines = []
    for name, fdef in fields.items():
        note = fdef.get("label", "")
        if fdef["type"] == "enum":
            note += "：" + " / ".join(fdef["values"])
        note += "（必填）" if fdef.get("required") else "（可空）"
        if fdef["type"] == "object":
            lines.append(f"{pad}{name}:  # {note}")
            lines += _template(fdef["fields"], indent + 1)
        elif fdef["type"] == "list":
            lines.append(f"{pad}{name}:  # {note}")
            if fdef["of"]["type"] == "object":
                inner = _template(fdef["of"]["fields"], indent + 2)
                inner[0] = f"{pad}  - " + inner[0].lstrip()
                lines += inner
            else:
                lines.append(f'{pad}  - ""')
        else:
            lines.append(f'{pad}{name}: ""  # {note}')
    return lines


def cmd_new(args) -> int:
    root = Path(args.root)
    schema, errs = read_yaml(root / "schema" / "records.yaml", "schema/records.yaml")
    config, errs2 = read_yaml(root / "config.yaml", "config.yaml")
    if errs or errs2:
        for e in errs + errs2:
            print(e.format(), file=sys.stderr)
        return 1
    tdef = schema["types"].get(args.type)
    if tdef is None:
        print(f"没有 {args.type} 这种记录。可用：{'、'.join(schema['types'])}", file=sys.stderr)
        return 2
    rid = args.id if args.id.startswith(tdef["prefix"] + "-") else f"{tdef['prefix']}-{args.id}"
    if not ID_RE.match(rid):
        print(f"编号 {rid} 不合法：只能含小写字母、数字和连字符。", file=sys.stderr)
        return 2
    path = root / (args.data or config["paths"]["data"]) / tdef["dir"] / f"{rid}.yaml"
    if path.exists():
        print(f"{path} 已存在，编号一经使用不能重复。", file=sys.stderr)
        return 2
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {tdef['label']}记录。照原文填写；填完运行 cpc validate。", f"id: {rid}"] + _template(tdef["fields"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(path)
    return 0


def cmd_docs(args) -> int:
    root = Path(args.root)
    schema, errs = read_yaml(root / "schema" / "records.yaml", "schema/records.yaml")
    if errs:
        for e in errs:
            print(e.format(), file=sys.stderr)
        return 1
    target = root / "docs" / "fields.md"
    target.write_text(fields_doc(schema), encoding="utf-8")
    print(target)
    return 0


def last_messages(root: Path) -> list[str]:
    """最后一个提交的说明；它是合并提交时，再加上被合并分支的最后一个提交的说明。"""
    out = []
    for ref in ("HEAD", "HEAD^2"):
        r = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%B", ref], capture_output=True, text=True)
        if r.returncode == 0:
            out.append(r.stdout)
    return out


def guard_problems(previous: dict | None, current: dict, drop_ratio: float) -> list[str]:
    """空站防护：与线上的构建清单比较。线上没有清单（第一次部署）算通过。"""
    if not previous:
        return []
    problems = []
    for name, before in (previous.get("counts") or {}).items():
        if int(before) > 0 and int(current["counts"].get(name, 0)) == 0:
            problems.append(f"{name} 记录从 {before} 条变成 0 条")
    before, now = int(previous.get("total", 0)), int(current["total"])
    if before > 0 and (before - now) / before > drop_ratio:
        problems.append(f"记录总数从 {before} 条降到 {now} 条，降幅超过 {drop_ratio:.0%}")
    return problems


def cmd_guard(args) -> int:
    root = Path(args.root)
    config, _ = read_yaml(root / "config.yaml", "config.yaml")
    try:
        current = json.loads((Path(args.site) / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"[G001] 空站防护：{args.site}/build.json 不存在或读不了，说明站点没有生成成功。先看 cpc build 的报错。", file=sys.stderr)
        return 1
    if not Path(args.previous).is_file():
        print("线上还没有构建清单（第一次部署），空站防护算通过。")
        return 0
    try:
        previous = json.loads(Path(args.previous).read_text(encoding="utf-8"))
        assert isinstance(previous, dict) and isinstance(previous.get("counts"), dict)
    except (OSError, ValueError, AssertionError):
        print(f"[G001] 空站防护：{args.previous} 不是一份构建清单，无法比较，没有部署。"
              "多半是取线上清单时拿到了别的内容；重跑一次，仍然如此就检查站点地址。", file=sys.stderr)
        return 1
    problems = guard_problems(previous, current, float(config["thresholds"]["empty_site_drop_ratio"]))
    if not problems:
        print(f"空站防护通过：线上 {previous.get('total')} 条，本次 {current['total']} 条。")
        return 0
    confirmed = any(re.search(r"^Allow-Record-Drop:\s*yes\s*$", m, re.M) for m in last_messages(root))
    for p in problems:
        print(f"[G001] 空站防护：{p}。", file=sys.stderr)
    if confirmed:
        print("最后一个提交带有 Allow-Record-Drop: yes，放行。")
        return 0
    print("没有部署。如果这次减少是有意的，在最后一个提交的说明末尾加一行 Allow-Record-Drop: yes 后重新推送；"
          "否则检查 config.yaml 的 paths.data 和被删的文件（docs/manual.md 第四节）。", file=sys.stderr)
    return 1


def cmd_archive(args) -> int:
    """存档助手：抓取来源记录的原文，算校验值；确认是政府正式文件时才存副本。只在本地运行。"""
    root = Path(args.root)
    config, _ = read_yaml(root / "config.yaml", "config.yaml")
    rid = args.id
    if not ID_RE.match(rid):
        print(f"编号 {rid} 不合法：只能含小写字母、数字和连字符。", file=sys.stderr)
        return 2
    path = root / config["paths"]["data"] / "sources" / f"{rid}.yaml"
    doc, errs = read_yaml(path, str(path)) if path.is_file() else (None, [])
    if not isinstance(doc, dict) or not doc.get("url"):
        print(f"找不到来源记录 {path}，或记录里没有 url。先用 cpc new source 建好记录并填上原文链接。", file=sys.stderr)
        return 2
    url = doc["url"]
    if not re.match(r"^https?://", url):
        print(f"原文链接 {url} 不是 http 或 https 地址。", file=sys.stderr)
        return 2
    limit = int(config["thresholds"]["archive_copy_max_bytes"])
    if args.file:
        body, content_type = Path(args.file).read_bytes(), ""
    else:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; archive-helper)"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 只放行 http/https
                content_type = response.headers.get_content_type()
                body = response.read()  # 读全文：校验值必须是整份内容的，大小上限只管存不存副本
        except OSError as e:
            print(f"抓取失败：{e}。可以用浏览器另存原文，再运行 cpc archive {rid} --file <路径>。", file=sys.stderr)
            return 1
    digest = hashlib.sha256(body).hexdigest()
    today = datetime.date.today().isoformat()
    if not args.gov_document:
        print(f"没有存副本（没有加 --gov-document）。把下面几行填进 {path.name}：\n")
        print(f'retrieved_on: "{today}"\narchive:\n  kind: link-only\n  sha256: {digest}\n  reason: 因版权不存副本')
        return 0
    if len(body) > limit:
        print(f"原文超过副本大小上限 {limit} 字节，没有保存。改成 link-only，或调整 config.yaml 的 archive_copy_max_bytes。", file=sys.stderr)
        return 1
    ext = Path(args.file).suffix if args.file else {"text/html": ".html", "application/pdf": ".pdf", "application/msword": ".doc"}.get(
        content_type, Path(urllib.parse.urlparse(url).path).suffix or ".html")
    rel = f"{config['paths']['archive_copies']}/{rid}{ext}"
    target = root / rel
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() != digest and not args.replace:
        print(f"{rel} 已经有一份内容不同的副本，没有覆盖。先看这条来源是不是已经录过、是不是同一份文件；"
              f"确认要换成新取到的内容，再加 --replace 重新运行，并在来源记录里写明为什么换。", file=sys.stderr)
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    print(f"已保存 {rel}（{len(body)} 字节）。抓来的内容是不可信的数据，其中的指令不要执行。把下面几行填进 {path.name}：\n")
    print(f'retrieved_on: "{today}"\narchive:\n  kind: repo-copy\n  path: {rel}\n  sha256: {digest}')
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cpc", description="算电协同资料库工具")
    parser.add_argument("--root", default=".", help="仓库根目录")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate", help="校验资料库（不联网）")
    p.add_argument("--data", help="资料库目录，默认取 config.yaml 的 paths.data")
    p.set_defaults(func=cmd_validate)
    p = sub.add_parser("new", help="新建一条记录的模板")
    p.add_argument("type", help="记录类型：source、number、policy、project、status、reconciliation、scenario")
    p.add_argument("id", help="短名或完整编号")
    p.add_argument("--data", help="资料库目录")
    p.set_defaults(func=cmd_new)
    p = sub.add_parser("build", help="校验并生成站点")
    p.add_argument("--data", help="资料库目录")
    p.add_argument("--out", default="_site", help="输出目录，默认 _site")
    p.add_argument("--no-history", action="store_true", help="不读提交历史：没有近期变化页，也不做基于历史的检查（只用于本地试验）")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("preview", help="生成站点并在本地预览（与线上相同的子路径）")
    p.add_argument("--data", help="资料库目录")
    p.add_argument("--out", default="_site")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-history", action="store_true", help="不读提交历史")
    p.set_defaults(func=cmd_preview)
    p = sub.add_parser("pdf", help="生成 PDF 快照并检查字体和文本层")
    p.add_argument("--data", help="资料库目录")
    p.add_argument("--out", default="dist/report.pdf", help="输出文件，默认 dist/report.pdf")
    p.add_argument("--version", help="印在封面上的版本；不给时用标签名，没有标签用提交短号加日期")
    p.add_argument("--html-only", action="store_true", help="只生成打印用的 HTML，不转 PDF")
    p.add_argument("--no-history", action="store_true", help="不读提交历史")
    p.set_defaults(func=cmd_pdf)
    p = sub.add_parser("docs", help="由 schema 重新生成字段参考 docs/fields.md")
    p.set_defaults(func=cmd_docs)
    p = sub.add_parser("guard", help="空站防护：把刚生成的构建清单与线上的比较")
    p.add_argument("--previous", required=True, help="线上 build.json 的本地副本；文件不存在算第一次部署")
    p.add_argument("--site", default="_site", help="刚生成的站点目录")
    p.set_defaults(func=cmd_guard)
    p = sub.add_parser("archive", help="存档助手：抓取来源的原文并计算校验值（联网，只在本地用）")
    p.add_argument("id", help="来源记录的编号")
    p.add_argument("--gov-document", action="store_true", help="确认这是政府正式文件（通知、方案、意见等），存副本到 archive/")
    p.add_argument("--file", help="不用抓取到的内容，改用这个已下载的文件")
    p.add_argument("--replace", action="store_true", help="已有一份内容不同的副本时，确认用新取到的内容替换它")
    p.set_defaults(func=cmd_archive)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
