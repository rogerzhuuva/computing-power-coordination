"""提交历史：一趟遍历同时产出"近期变化"和三项基于历史的检查所需的材料。

只沿第一父提交走。合并提交与它的第一父提交比较，标记行取自被合并进来的各个提交。
历史版本用宽容的解析器：解析不了的旧版本只把那次变化记为"修改"，不让构建失败。
"""
from __future__ import annotations

import datetime
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from cpc import derive
from cpc.issues import Issue
from cpc.loader import LIST_PAGES, Repo

BEIJING = datetime.timezone(datetime.timedelta(hours=8))
KIND_LABELS = {"added": "新增", "modified": "修改", "corrected": "更正", "deleted": "删除", "config": "配置变化", "list": "清单改动"}
# 实质变化：数值、状态取值、文件性质。其余字段的改动算元数据变化，页面上默认折叠。
SUBSTANTIVE_FIELDS = {"value", "doc_status", "source_type", "conclusion_type", "recommended_value", "range_low", "range_high"}
MECHANICAL_RE = re.compile(r"^Change-Type:\s*mechanical\s*$", re.M)
INITIAL_RE = re.compile(r"^Change-Type:\s*initial-import\s*$", re.M)
VERIFIED_BY_RE = re.compile(r"^Verified-by:[ \t]*\S", re.M | re.I)  # 大小写都认；冒号后同一行必须有名字
FIX_SHALLOW = "工作流须取完整历史：actions/checkout 设 fetch-depth: 0；本地运行 git fetch --unshallow"


@dataclass
class History:
    changes: list[dict] = field(default_factory=list)  # 新的在前
    values: dict[str, dict[str, set[str]]] = field(default_factory=dict)  # 记录 → 字段 → 历史上出现过的值
    ever: dict[str, str] = field(default_factory=dict)  # 历史上存在过的记录编号 → 最后所在路径
    committed: dict[str, dict | None] = field(default_factory=dict)  # 最后一次提交里的记录内容
    verified: dict[str, tuple[str, bool, str]] = field(default_factory=dict)  # 记录 → (核对日期, 带核对人标记, 提交号)
    warnings: list[str] = field(default_factory=list)


class _Git:
    def __init__(self, root: Path):
        self.root = str(root)
        self._cat = None

    def run(self, *args: str) -> str:
        return subprocess.run(["git", "-C", self.root, "-c", "core.quotepath=off", *args],
                              capture_output=True, check=True).stdout.decode("utf-8", "replace")

    def blob(self, spec: str) -> bytes | None:
        if self._cat is None:
            self._cat = subprocess.Popen(["git", "-C", self.root, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._cat.stdin.write(spec.encode("utf-8") + b"\n")
        self._cat.stdin.flush()
        header = self._cat.stdout.readline().split()
        if len(header) != 3 or header[1] != b"blob":
            if len(header) == 3:  # 不是文件（例如目录），把内容读掉
                self._cat.stdout.read(int(header[2]) + 1)
            return None
        data = self._cat.stdout.read(int(header[2]))
        self._cat.stdout.read(1)
        return data

    def close(self):
        if self._cat is not None:
            self._cat.stdin.close()
            self._cat.wait()


def _parse(raw: bytes | None) -> dict | None:
    """宽容解析：不查编码规范、不查重复键；解析不了就返回 None。"""
    if raw is None:
        return None
    try:
        doc = yaml.load(raw.decode("utf-8", "replace"), Loader=yaml.BaseLoader)  # noqa: S506 BaseLoader 不构造任意对象
    except yaml.YAMLError:
        return None
    return doc if isinstance(doc, dict) else None


PART_RE = re.compile(r"^([^\[\]]+)(?:\[([^\]]+)\])?$")


def lookup(data: dict, path: str):
    """按路径取值。键值表用点号（scale.racks）；列表项用方括号，写下标或该项的 key（provisions[p1].quote）。取不到返回 None。"""
    cur = data
    for part in path.split("."):
        m = PART_RE.match(part)
        if not m or not isinstance(cur, dict) or m.group(1) not in cur:
            return None
        cur = cur[m.group(1)]
        if m.group(2) is not None:
            if not isinstance(cur, list):
                return None
            sel = m.group(2)
            hit = [x for x in cur if isinstance(x, dict) and x.get("key") == sel]
            if hit:
                cur = hit[0]
            elif sel.isdigit() and int(sel) < len(cur):
                cur = cur[int(sel)]
            else:
                return None
    return cur


def _flat(value) -> str:
    return value if isinstance(value, str) else yaml.safe_dump(value, allow_unicode=True, sort_keys=True).strip()


def _remember(history: History, rid: str, data: dict | None):
    if not data:
        return
    seen = history.values.setdefault(rid, {})

    def note(name, value):
        seen.setdefault(name, set()).add(_flat(value))
        if isinstance(value, dict):
            for key, inner in value.items():
                note(f"{name}.{key}", inner)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                note(f"{name}[{i}]", item)
                if isinstance(item, dict) and isinstance(item.get("key"), str):
                    note(f"{name}[{item['key']}]", item)

    for key, value in data.items():
        note(key, value)


def _verified_on(data: dict | None) -> str:
    v = (data or {}).get("verification")
    return (v.get("verified_on") or "") if isinstance(v, dict) else ""


def _labels(schema: dict, type_name: str, names: list[str]) -> list[str]:
    fields = {**schema.get("common", {}), **schema["types"][type_name]["fields"]}
    return [fields.get(n, {}).get("label", n) for n in names]


def _classify(old: dict | None, new: dict | None, parsed_ok: bool) -> tuple[str | None, list[str], str]:
    """返回 (变化类型, 改动的字段, 备注)。类型为 None 表示不产生条目。"""
    if not parsed_ok:
        return "modified", [], "旧版本或新版本无法解析，只记为修改"
    changed = sorted(k for k in (set(old) | set(new)) - {"id"} if old.get(k) != new.get(k))
    if not changed:
        return None, [], ""
    if len(new.get("corrections") or []) > len(old.get("corrections") or []):
        return "corrected", [c for c in changed if c != "corrections"], ""
    if new.get("tombstone") and not old.get("tombstone"):
        return "deleted", [], (new["tombstone"].get("reason", "") if isinstance(new["tombstone"], dict) else "")
    if changed == ["verification"]:
        if _verified_on(new) and not _verified_on(old):
            return "modified", changed, "完成人工核对"
        return None, [], ""
    return "modified", changed, ""


def read_history(root: Path, data_rel: str, schema: dict) -> tuple[History | None, list[Issue]]:
    def fail(actual):
        return None, [Issue("H001", ".git", "", "", actual, "完整的提交历史", FIX_SHALLOW)]

    git = _Git(Path(root))
    try:
        if git.run("rev-parse", "--is-shallow-repository").strip() == "true":
            return fail("仓库是浅克隆，取不到完整提交历史")
        prefix = git.run("rev-parse", "--show-prefix").strip()
        git.run("rev-parse", "--verify", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        return fail("这里不是 git 仓库，或还没有任何提交")

    dirs = {tdef["dir"]: name for name, tdef in schema["types"].items()}

    def record_of(path: str) -> tuple[str, str] | None:
        parts = Path(path).parts
        base = Path(data_rel).parts
        if parts[:len(base)] == base and len(parts) == len(base) + 2 and parts[-2] in dirs and path.endswith(".yaml"):
            return dirs[parts[-2]], Path(path).stem
        return None

    def list_of(path: str) -> str | None:
        parts, base = Path(path).parts, Path(data_rel).parts
        if parts[:len(base)] == base and len(parts) == len(base) + 2 and parts[-2] == "lists" and Path(path).stem in LIST_PAGES and path.endswith(".yaml"):
            return Path(path).stem
        return None

    lists_now: dict[str, dict] = {}
    log = git.run("log", "--first-parent", "--reverse", "--diff-merges=first-parent", "--name-status", "-M", "--root", "--relative",
                  "--format=%x01%H%x00%P%x00%cI%x00%B%x02", "--", data_rel, "config.yaml")
    history = History()
    state: dict[str, tuple[str, dict | None]] = {}  # 路径 → (记录类型, 内容)
    config_now: dict | None = None
    try:
        for chunk in log.split("\x01")[1:]:
            head, _, body = chunk.partition("\x02")
            sha, parents, when, message = head.split("\x00", 3)
            parents = parents.split()
            date = datetime.datetime.fromisoformat(when).astimezone(BEIJING).date().isoformat()
            messages = [message]
            if len(parents) > 1:
                merged = git.run("log", "--no-merges", "--format=%B%x02", f"{parents[0]}..{sha}", "--relative", "--", data_rel, "config.yaml")
                messages = [m for m in merged.split("\x02") if m.strip()] or [message]
            mechanical = all(MECHANICAL_RE.search(m) for m in messages)
            initial = all(INITIAL_RE.search(m) for m in messages)
            verified_by = any(VERIFIED_BY_RE.search(m) for m in messages)

            def entry(kind, rid, type_name, title, fields=(), note="", substantive=None, href=""):
                history.changes.append({
                    "date": date, "commit": sha, "kind": kind, "kind_label": KIND_LABELS[kind], "id": rid, "type": type_name,
                    "type_label": schema["types"][type_name]["label"] if type_name else "清单" if kind == "list" else "配置",
                    "title": title, "href": href, "fields": _labels(schema, type_name, list(fields)) if type_name else list(fields), "note": note,
                    "substantive": kind != "modified" if substantive is None else substantive,
                    "mechanical": mechanical, "initial": initial and not mechanical,
                })

            def signed(path, value, sha=sha, parents=parents, verified_by=verified_by):
                """填上这个核对日期的那个提交有没有核对人标记。合并进来的一串提交里，只看真正改了这条记录核对日期的那一个。"""
                if len(parents) < 2 or not value:
                    return verified_by
                for c in git.run("log", "--no-merges", "--format=%H", f"{parents[0]}..{sha}", "--relative", "--", path).split():
                    if _verified_on(_parse(git.blob(f"{c}:{prefix}{path}"))) == value and _verified_on(_parse(git.blob(f"{c}^:{prefix}{path}"))) != value:
                        return bool(VERIFIED_BY_RE.search(git.run("log", "-1", "--format=%B", c)))
                return verified_by

            for line in body.strip().splitlines():
                cols = line.split("\t")
                status, path = cols[0][0], cols[-1]
                old_path = cols[1] if status == "R" else path
                if path == "config.yaml":
                    new_cfg = _parse(git.blob(f"{sha}:{prefix}config.yaml"))
                    if config_now and new_cfg and config_now.get("work_definition") != new_cfg.get("work_definition"):
                        moved = 0
                        for type_name, data in state.values():
                            if type_name == "project" and data and not data.get("tombstone"):
                                try:
                                    scale = data.get("scale") or {}
                                    moved += derive.project_scale_tier(scale, config_now) != derive.project_scale_tier(scale, new_cfg)
                                except Exception:  # noqa: BLE001 旧配置或旧记录不完整时不计数
                                    pass
                        entry("config", "", "", "工作定义或换算系数变化", note=f"重新分档的项目记录 {moved} 条")
                    config_now = new_cfg or config_now
                    continue
                target = record_of(path)
                if target is None:
                    name = list_of(path)
                    if name:
                        # 清单文件决定页面上摆什么、判断怎么写，改动同样要让读者看得到。只报改了哪几个顶层键。
                        new_doc = None if status == "D" else _parse(git.blob(f"{sha}:{prefix}{path}"))
                        old_doc = lists_now.pop(old_path, None)
                        if new_doc is not None:
                            lists_now[path] = new_doc
                        keys = sorted(k for k in {*(old_doc or {}), *(new_doc or {})} if (old_doc or {}).get(k) != (new_doc or {}).get(k))
                        title, href = LIST_PAGES[name]
                        note = "清单文件被删除" if status == "D" else "新建清单" if old_doc is None else ""
                        if keys or note:
                            entry("list", "", "", title, [] if old_doc is None else keys, note, substantive=True, href=href)
                    continue
                type_name, rid = target
                if status == "D":
                    _, old = state.pop(path, (type_name, None))
                    history.committed.pop(rid, None)
                    entry("deleted", rid, type_name, (old or {}).get("title", rid), note="记录文件被直接删除")
                    continue
                new = _parse(git.blob(f"{sha}:{prefix}{path}"))
                old_entry = state.pop(old_path, None)
                if status == "R" and record_of(old_path):
                    old_rid = Path(old_path).stem
                    history.committed.pop(old_rid, None)
                    if mechanical:
                        # 只有带机械性标记的改名才算同一条记录；历史值和核对状态跟着走
                        history.ever.pop(old_rid, None)
                        history.values[rid] = history.values.pop(old_rid, {})
                        if old_rid in history.verified:
                            history.verified[rid] = history.verified.pop(old_rid)
                    else:
                        # 否则按"删掉一条、加了一条"处理：旧编号留在 ever 里（H003），新编号的核对日期算新填写（H004）。
                        # git 的改名判断只看内容相似度，两条不相干的记录也可能被配成一对。
                        old = old_entry[1] if old_entry else None
                        entry("deleted", old_rid, record_of(old_path)[0], (old or {}).get("title", old_rid), note="记录文件被改名或删除，旧编号没有保留")
                        old_entry = None
                state[path] = (type_name, new)
                history.ever[rid] = path
                history.committed[rid] = new
                title = (new or (old_entry[1] if old_entry else None) or {}).get("title", rid)
                # 解析不了的版本不改变已知的核对状态，否则"写坏再修好"会被当成重新填写核对日期
                if new is not None and _verified_on(new) != (history.verified.get(rid) or ("", False, ""))[0]:
                    history.verified[rid] = (_verified_on(new), signed(path, _verified_on(new)), sha)
                if old_entry is None:
                    entry("added", rid, type_name, title)
                else:
                    old = old_entry[1]
                    kind, fields, note = _classify(old, new, old is not None and new is not None)
                    if new is None or old is None:
                        history.warnings.append(f"提交 {sha[:7]} 的 {path} 有一个版本无法解析，这次变化只记为修改")
                    if kind:
                        entry(kind, rid, type_name, title, fields, note,
                              substantive=None if kind != "modified" else bool(SUBSTANTIVE_FIELDS & set(fields)))
                _remember(history, rid, new)
    finally:
        git.close()
    history.changes.reverse()
    for w in history.warnings:
        print(f"提示：{w}", file=sys.stderr)
    return history, []


def check_history(repo: Repo, history: History) -> list[Issue]:
    """三项要靠历史才能查的规则。比较的是当前工作区的记录与已提交的历史。"""
    out = []
    for rid, path in sorted(history.ever.items()):
        if rid not in repo.records:
            out.append(Issue("H003", path, rid, "", "记录文件已不存在", "文件保留并填写墓碑",
                             f"恢复 {path}（git checkout <旧提交> -- {path}），再用 tombstone 字段说明删除日期和原因"))
    for record in sorted(repo.records.values(), key=lambda r: r.id):
        seen = history.values.get(record.id, {})
        for i, c in enumerate(record.data.get("corrections") or []):
            if not isinstance(c, dict):
                continue
            name, old = c.get("field", ""), c.get("old_value", "")
            current = lookup(record.data, name)
            if old not in seen.get(name, set()) or (current is not None and _flat(current) == old):
                out.append(Issue("H002", record.path, record.id, f"corrections[{i}].old_value", old,
                                 f"字段 {name} 在提交历史里出现过、且不同于现值的一个值",
                                 "照旧提交里的值原样填写原值；如果这个字段其实没改过，删掉这条更正说明"))
        on = _verified_on(record.data)
        if on and on == _verified_on(history.committed.get(record.id)):
            value, ok, sha = history.verified.get(record.id, ("", False, ""))
            if value == on and not ok:
                out.append(Issue("H004", record.path, record.id, "verification.verified_on", f"{on}（提交 {sha[:7]} 没有核对人标记）",
                                 "填写核对日期的提交说明里有一行 Verified-by: <名字>",
                                 "由所有者本人清空核对日期提交一次，对照原文后重新填写，并在提交说明末尾加 Verified-by: 一行"))
    return out
