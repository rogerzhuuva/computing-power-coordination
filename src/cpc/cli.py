"""统一命令入口。子命令：validate、new、build、preview。archive、pdf 在后续各步加入。"""
from __future__ import annotations

import argparse
import datetime
import functools
import http.server
import os
import subprocess
import sys
from pathlib import Path

from cpc import history as hist
from cpc.compile import compile_dataset
from cpc.loader import read_yaml
from cpc.render import check_site, render_site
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


def cmd_build(args) -> int:
    root = Path(args.root)
    repo, issues = validate(root, args.data)
    if issues:
        for issue in issues:
            print(issue.format(), file=sys.stderr)
        print(f"校验失败：{len(issues)} 处问题，没有生成站点。", file=sys.stderr)
        return 1
    changes = None
    if not args.no_history:
        history, issues = hist.read_history(root, args.data or repo.config["paths"]["data"], repo.schema)
        if history is not None:
            issues = hist.check_history(repo, history)
            changes = history.changes
        if issues:
            for issue in issues:
                print(issue.format(), file=sys.stderr)
            print(f"提交历史检查失败：{len(issues)} 处问题，没有生成站点。", file=sys.stderr)
            return 1
    built_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dataset, build = compile_dataset(repo, _commit(root), built_at, changes)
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="cpc", description="算电协同资料库工具")
    parser.add_argument("--root", default=".", help="仓库根目录")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate", help="校验资料库（不联网）")
    p.add_argument("--data", help="资料库目录，默认取 config.yaml 的 paths.data")
    p.set_defaults(func=cmd_validate)
    p = sub.add_parser("new", help="新建一条记录的模板")
    p.add_argument("type", help="记录类型：source、number、policy、project、status、reconciliation")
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
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
