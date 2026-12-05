"""结构校验：字段、必填、格式、允许取值。同时收集引用，交给规则层查存在性。"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass

from cpc.issues import Issue
from cpc.loader import Record

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^~?(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$")
FORMATS = {
    "decimal": (re.compile(r"^-?\d+(\.\d+)?$"), '十进制数字的字符串，例如 "1700" 或 "2.5"'),
    "url": (re.compile(r"^https?://\S+$"), "http 或 https 开头的链接"),
    "sha256": (re.compile(r"^[0-9a-f]{64}$"), "64 位小写十六进制的 SHA-256"),
}


@dataclass(frozen=True)
class Ref:
    record: Record
    field: str
    target: str  # 记录类型名，或 "registry:<名称>"
    value: str


def valid_date(value: str, need_day: bool) -> bool:
    m = DATE_RE.match(value)
    if not m or (need_day and (value.startswith("~") or not m.group(3))):
        return False
    y, mo, d = int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1)
    try:
        datetime.date(y, mo, d)
    except ValueError:
        return False
    return True


def check_record(record: Record, schema: dict) -> tuple[list[Issue], list[Ref]]:
    tdef = schema["types"][record.type]
    issues: list[Issue] = []
    refs: list[Ref] = []

    def add(code, field, actual, expected, fix):
        issues.append(Issue(code, record.path, record.id, field, actual, expected, fix))

    def walk(value, fdef, field):
        kind = fdef["type"]
        if kind == "object":
            if not isinstance(value, dict):
                return add("S003", field, f"{type(value).__name__}", "键值表", "按字段参考写成键值表")
            walk_fields(value, fdef["fields"], field + ".")
        elif kind == "list":
            if not isinstance(value, list):
                return add("S003", field, f"{type(value).__name__}", "列表", "写成以 - 开头的列表")
            if len(value) < int(fdef.get("min", 0)):
                add("S005", field, f"{len(value)} 项", f"至少 {fdef['min']} 项", "补足列表项")
            for i, item in enumerate(value):
                walk(item, fdef["of"], f"{field}[{i}]")
        elif not isinstance(value, str):
            add("S003", field, f"{type(value).__name__}", "一个字符串值", "写成单个值")
        elif kind == "enum":
            if value not in fdef["values"]:
                add("S004", field, value, "、".join(fdef["values"]) + " 之一", "改成允许的取值")
        elif kind in ("date", "day"):
            if not valid_date(value, need_day=kind == "day"):
                expected = "YYYY-MM-DD" if kind == "day" else 'YYYY、YYYY-MM 或 YYYY-MM-DD，"约"在前面加 ~'
                add("S003", field, value, expected, "按原文的精度填写，不补齐成具体日子")
        elif kind == "ref":
            refs.append(Ref(record, field, fdef["to"], value))
        elif kind in FORMATS:
            pattern, expected = FORMATS[kind]
            if not pattern.match(value):
                add("S003", field, value, expected, "改成要求的格式")
        elif kind == "string" and "pattern" in fdef and not re.match(fdef["pattern"], value):
            add("S003", field, value, f"匹配 {fdef['pattern']}", "改成要求的格式")

    def walk_fields(data, fields, prefix):
        for name in data:
            if name not in fields:
                add("S002", prefix + name, "未知字段", "字段参考里列出的字段", "删掉这个字段，或检查拼写")
        for name, fdef in fields.items():
            value = data.get(name)
            if value is None or value == "" or value == [] or value == {}:
                if fdef.get("required"):
                    add("S001", prefix + name, "缺失", f"必填的{fdef.get('label', name)}", f"补上 {prefix + name}")
                continue
            walk(value, fdef, prefix + name)

    fields = {"id": {"type": "string", "required": True, "label": "永久编号"}, **tdef["fields"], **schema["common"]}
    walk_fields(record.data, fields, "")

    stem = record.path.rsplit("/", 1)[-1].removesuffix(".yaml")
    if record.id != stem or not ID_RE.match(stem) or not stem.startswith(tdef["prefix"] + "-"):
        add("R001", "id", f"id={record.id or '缺失'}，文件名={stem}",
            f"id 与文件名相同，以 {tdef['prefix']}- 开头，只含小写字母、数字和连字符",
            f"把 id 和文件名都改成 {tdef['prefix']}-<短名>")
    return issues, refs
