"""由 schema 生成字段参考文档。docs/fields.md 是生成物，不手改；测试检查它与 schema 一致。"""
from __future__ import annotations

TYPE_NAMES = {
    "string": "文字", "date": "日期（年、月或日精度，可带 ~ 表示约）", "day": "日期（具体到日）", "decimal": "数字", "url": "网址",
    "sha256": "SHA-256 校验值", "enum": "选项", "ref": "引用", "list": "列表", "object": "一组字段",
}


def _kind(fdef: dict) -> str:
    t = fdef["type"]
    if t == "enum":
        labels = fdef.get("labels", {})
        return "选项：" + "；".join(f"`{v}`" + (f" {labels[v]}" if v in labels else "") for v in fdef["values"])
    if t == "ref":
        to = fdef["to"]
        return f"引用登记表 `{to.split(':')[1]}` 里的编号" if to.startswith("registry:") else f"引用一条 {to} 记录的编号"
    if t == "list":
        inner = fdef["of"]
        extra = f"，至少 {fdef['min']} 项" if fdef.get("min") else ""
        return f"列表{extra}，每项是{'一组字段（见下）' if inner['type'] == 'object' else _kind(inner)}"
    return TYPE_NAMES.get(t, t)


def _rows(fields: dict, prefix: str = "") -> list[str]:
    out = []
    for name, fdef in fields.items():
        need = "必填" if fdef.get("required") else "可空"
        out.append(f"| `{prefix}{name}` | {fdef.get('label', '')} | {need} | {_kind(fdef)} |")
        if fdef["type"] == "object":
            out += _rows(fdef["fields"], f"{prefix}{name}.")
        elif fdef["type"] == "list" and fdef["of"]["type"] == "object":
            out += _rows(fdef["of"]["fields"], f"{prefix}{name}[].")
    return out


def fields_doc(schema: dict) -> str:
    head = "| 字段 | 含义 | 必填 | 取值 |\n|---|---|---|---|"
    lines = [
        "# 字段参考", "",
        f"这份文档由 `schema/records.yaml`（版本 {schema['version']}）生成，命令是 `python -m cpc docs`。不要手改；改字段先改 schema。", "",
        "一条记录一个 YAML 文件，文件名就是编号。所有取值按文字读入，日期和数字建议加引号。每类记录的完整示例在 `docs/examples/`。", "",
        "网站提供的数据下载（`data/dataset.json`）里，每条记录除了下表的字段，还有汇编时算出的字段："
        "`type`、`type_label`、`deleted`、`checked_on`、`stale`，数字、政策、项目三类另有 `evidence_level`、`evidence_label`、`agent_read`，"
        "项目另有 `derived_scale`。", "",
    ]
    for name, tdef in schema["types"].items():
        lines += [f"## {tdef['label']}（`{name}`）", "",
                  f"目录 `data/{tdef['dir']}/`，编号以 `{tdef['prefix']}-` 开头。", "", head, "| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |"]
        lines += _rows(tdef["fields"]) + [""]
    lines += ["## 每类记录都可以带的字段", "", head] + _rows(schema["common"]) + [""]
    return "\n".join(lines)
