"""严格读取资料库：UTF-8、NFC、安全加载、拒绝重复键、标量一律按字符串读入。"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from cpc.issues import Issue


class _DuplicateKey(Exception):
    def __init__(self, key, line):
        self.key, self.line = key, line


class _StrictLoader(yaml.BaseLoader):
    """BaseLoader 不做类型推断：日期、数字、布尔都保持原样的字符串。"""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if key in seen:
                raise _DuplicateKey(key, key_node.start_mark.line + 1)
            seen.add(key)
        return super().construct_mapping(node, deep)


def read_yaml(path: Path, rel: str) -> tuple[object, list[Issue]]:
    def issue(code, actual, expected, fix):
        return None, [Issue(code, rel, "", "", actual, expected, fix)]

    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return issue("L001", f"第 {e.start} 字节不是 UTF-8", "UTF-8 编码的文件", "把文件另存为 UTF-8")
    if not unicodedata.is_normalized("NFC", text):
        return issue("L002", "含有非 NFC 规范形式的字符", "NFC 规范形式", "用编辑器或 unicodedata.normalize('NFC', …) 规范化后保存")
    try:
        return yaml.load(text, Loader=_StrictLoader), []  # noqa: S506 自定义加载器基于 BaseLoader，不构造任意对象
    except _DuplicateKey as e:
        return issue("L004", f"第 {e.line} 行重复的键 {e.key}", "每个键只出现一次", f"删掉或合并重复的 {e.key}")
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f"第 {mark.line + 1} 行第 {mark.column + 1} 列" if mark else "位置不明"
        return issue("L003", f"{where}：{getattr(e, 'problem', e)}", "合法的 YAML", "照解析器指出的位置修正缩进、引号或冒号")


@dataclass
class Record:
    id: str
    type: str
    path: str
    data: dict


@dataclass
class Repo:
    root: Path
    schema: dict
    config: dict
    registries: dict[str, dict[str, dict]] = field(default_factory=dict)
    records: dict[str, Record] = field(default_factory=dict)
    lists: dict[str, dict] = field(default_factory=dict)

    def of_type(self, type_name: str) -> list[Record]:
        return [r for r in self.records.values() if r.type == type_name]


REGISTRIES = ("mechanisms", "metrics", "regions", "site-types", "companies", "modes", "practices", "localities")
OPTIONAL_REGISTRIES = ("localities",)  # 没有这份文件就当空表
REGISTRY_FIELDS = {"companies": ("name", "full_name", "stock_code"), "modes": ("name", "summary"), "practices": ("name", "summary"),
                   "localities": ("name", "level", "region")}
LISTS = ("gdl-overview", "micro-compute", "ctg-renewables", "modes")
# 清单文件 → (挂它的页面叫什么, 页面地址)。近期变化页和待复核提示用。
LIST_PAGES = {"gdl-overview": ("各省绿电直连配套文件一览", "gdl/"), "micro-compute": ("微算力中心专题", "micro/"),
              "ctg-renewables": ("三峡能源对照页", "ctg/"), "modes": ("案例与模式图谱", "modes/")}


def load_repo(root: Path, data_dir: str | None = None) -> tuple[Repo, list[Issue]]:
    root = Path(root)
    issues: list[Issue] = []
    schema, errs = read_yaml(root / "schema" / "records.yaml", "schema/records.yaml")
    issues += errs
    config, errs = read_yaml(root / "config.yaml", "config.yaml")
    issues += errs
    if issues:
        return Repo(root, {}, {}), issues
    data_rel = data_dir or config["paths"]["data"]
    data = root / data_rel
    repo = Repo(root, schema, config)
    if not data.is_dir():
        issues.append(Issue("L007", data_rel, "", "", "目录不存在", "资料库目录", "检查 config.yaml 的 paths.data 或 --data 参数"))
        return repo, issues

    for name in REGISTRIES:
        rel = f"{data_rel}/registries/{name}.yaml"
        if name in OPTIONAL_REGISTRIES and not (data / "registries" / f"{name}.yaml").is_file():
            repo.registries[name] = {}
            continue
        rows, errs = read_yaml(data / "registries" / f"{name}.yaml", rel) if (data / "registries" / f"{name}.yaml").is_file() else (
            None, [Issue("L007", rel, "", "", "文件不存在", "登记表文件", "补上这份登记表")])
        issues += errs
        repo.registries[name] = {}
        need = REGISTRY_FIELDS.get(name, ("name",))
        for i, row in enumerate(rows if isinstance(rows, list) else []):
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                issues.append(Issue("R002", rel, f"第 {i + 1} 行", "id", "缺编号", "每一行有 id", "补上 id"))
                continue
            for key in need:
                if not (isinstance(row.get(key), str) and row[key]):
                    issues.append(Issue("R002", rel, row["id"], key, "缺失", f"登记项必填的 {key}（文字）", f"补上 {key}"))
            if row["id"] in repo.registries[name]:
                issues.append(Issue("R002", rel, row["id"], "id", "编号重复", "登记表内编号唯一", "改掉其中一个编号"))
            repo.registries[name][row["id"]] = row

    lists_dir = data / "lists"
    for path in sorted(lists_dir.glob("*.yaml")) if lists_dir.is_dir() else []:
        doc, errs = read_yaml(path, f"{data_rel}/lists/{path.name}")
        issues += errs
        if errs:
            continue
        rel = f"{data_rel}/lists/{path.name}"
        if path.stem not in LISTS:
            issues.append(Issue("R090", rel, path.stem, "", "不认识的清单文件名", "、".join(LISTS), "改成其中一个文件名；页面只读这几份清单"))
        elif not isinstance(doc, dict) or not doc:
            issues.append(Issue("R090", rel, path.stem, "", "文件是空的或顶层不是键值", "一份带键值的清单", "照已有清单文件的格式写；不需要这一页时删掉文件"))
        else:
            repo.lists[path.stem] = doc

    for type_name, tdef in schema["types"].items():
        folder = data / tdef["dir"]
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.yaml")):
            rel = f"{data_rel}/{tdef['dir']}/{path.name}"
            doc, errs = read_yaml(path, rel)
            issues += errs
            if errs:
                continue
            if not isinstance(doc, dict):
                issues.append(Issue("L005", rel, "", "", "顶层不是键值表", "一条记录一个键值表", "用 cpc new 生成模板后照填"))
                continue
            rid = doc.get("id", "")
            if rid in repo.records:
                issues.append(Issue("R002", rel, rid, "id", f"与 {repo.records[rid].path} 编号重复", "全库唯一的编号", "改掉其中一个编号"))
                continue
            repo.records[rid or rel] = Record(rid, type_name, rel, doc)
    return repo, issues
