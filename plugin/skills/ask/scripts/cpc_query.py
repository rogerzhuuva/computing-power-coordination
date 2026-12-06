#!/usr/bin/env python3
"""查《算电协同可核查研究报告》的公开数据。只用标准库。

    cpc_query.py summary
    cpc_query.py search 词 [词 ...] [--type policy|number|project|source|status|reconciliation] [--limit N]
    cpc_query.py show 记录编号

默认从网站取数据文件；--file 指向本地的 dataset.json。
"""
import argparse
import json
import sys
import urllib.request

URL = "https://rogerzhuuva.github.io/computing-power-coordination/data/dataset.json"


def load(path):
    if path:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(URL, headers={"User-Agent": "cpc-query"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def records(ds):
    for kind, rows in ds["records"].items():
        for r in rows:
            if not r.get("deleted"):
                yield r


def page(ds, rid):
    return ds["site"]["public_url"].rstrip("/") + "/records/" + rid + "/"


def level(r):
    label = r.get("evidence_label") or ""
    if r.get("agent_read") and not r.get("checked_on"):
        label += "（AI 已读，未经人工核对）"
    return label


def text_of(value):
    return json.dumps(value, ensure_ascii=False)


def head(ds, r):
    line = "[%s] %s  %s" % (r.get("type_label", r["type"]), r["id"], r.get("title", ""))
    if level(r):
        line += "\n    证据等级：" + level(r)
    return line + "\n    记录页：" + page(ds, r["id"])


def cmd_summary(ds, args):
    b = ds["build"]
    print("《%s》" % ds["site"]["title"])
    print("网站：" + ds["site"]["public_url"])
    print("数据截止：%s　版本：%s　构建于：%s" % (ds.get("data_cutoff"), b["commit"][:7], b["built_at"]))
    print("各类记录条数：" + "，".join("%s %d" % (ds["type_labels"].get(k, k), len(v)) for k, v in ds["records"].items()))
    levels = {}
    for r in records(ds):
        if r.get("evidence_label"):
            levels[r["evidence_label"]] = levels.get(r["evidence_label"], 0) + 1
    print("证据等级：" + "，".join("%s %d" % kv for kv in sorted(levels.items())))
    print("许可：" + ds.get("license_note", ds.get("license", "")))


def cmd_search(ds, args):
    words = [w.lower() for w in args.words]
    hits = 0
    for r in records(ds):
        if args.type and r["type"] != args.type:
            continue
        if not all(w in text_of(r).lower() for w in words):
            continue
        hits += 1
        if hits > args.limit:
            continue
        print(head(ds, r))
        if r["type"] == "policy":
            meta = text_of({k: v for k, v in r.items() if k != "provisions"}).lower()
            for p in r.get("provisions", []):
                own = text_of(p).lower()
                if all(w in own or w in meta for w in words) and any(w in own for w in words):
                    print("    条文 %s#%s（%s）\n      “%s”" % (r["id"], p["key"], p.get("where", ""), p.get("quote", "")))
        elif r.get("locator"):
            print("    原句（%s）\n      “%s”" % (r["locator"].get("where", ""), r["locator"].get("quote", "")))
        if r["type"] == "number":
            print("    数值：%s %s（%s）" % (r.get("value"), r.get("unit", ""), r.get("year", "")))
        print()
    if hits == 0:
        print("没有命中。这只说明这份报告没有收录，不说明没有相关规定。")
    elif hits > args.limit:
        print("共命中 %d 条，只显示前 %d 条。加词缩小范围，或用 --limit 调大。" % (hits, args.limit))
    else:
        print("共命中 %d 条。" % hits)


def cmd_show(ds, args):
    by_id = {r["id"]: r for r in records(ds)}
    r = by_id.get(args.id)
    if not r:
        print("没有这条记录：" + args.id)
        return 1
    print(head(ds, r))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    for sid in r.get("sources", []):
        s = by_id.get(sid)
        if s:
            print("来源 %s：%s\n    原文链接：%s\n    来源类型：%s" % (sid, s.get("title"), s.get("url"), s.get("source_type")))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", help="本地的 dataset.json；不给就从网站取")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary")
    p = sub.add_parser("search")
    p.add_argument("words", nargs="+")
    p.add_argument("--type")
    p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("show")
    p.add_argument("id")
    args = ap.parse_args(argv)
    try:
        ds = load(args.file)
    except Exception as e:  # 取不到数据时说人话
        print("取不到数据文件：%s\n可以先下载 %s，再用 --file 指过去。" % (e, URL), file=sys.stderr)
        return 2
    return {"summary": cmd_summary, "search": cmd_search, "show": cmd_show}[args.cmd](ds, args) or 0


if __name__ == "__main__":
    sys.exit(main())
