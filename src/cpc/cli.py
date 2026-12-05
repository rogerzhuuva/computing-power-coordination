"""统一命令入口。子命令：validate、new。build、preview、archive、pdf 在后续各步加入。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cpc.loader import read_yaml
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
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
