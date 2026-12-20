"""跨记录的校验规则。每条规则一个稳定的代码。不做任何联网请求。"""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from cpc import derive, formulas
from cpc.issues import Issue
from cpc.loader import Record, Repo
from cpc.schema import Ref

BRACKETS = str.maketrans({"[": "〔", "]": "〕", "【": "〔", "】": "〕", "（": "〔", "）": "〕", "(": "〔", ")": "〕", " ": None, "　": None})
NO_DOC_NUMBER = "原文未见"
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _issue(code, record: Record, field, actual, expected, fix) -> Issue:
    return Issue(code, record.path, record.id, field, actual, expected, fix)


def check_refs(repo: Repo, refs: list[Ref]) -> list[Issue]:
    out = []
    for ref in refs:
        if ref.target.startswith("registry:"):
            name = ref.target.split(":", 1)[1]
            if ref.value not in repo.registries.get(name, {}):
                out.append(_issue("R012", ref.record, ref.field, ref.value, f"{name} 登记表里的编号",
                                  f"改成 data/registries/{name}.yaml 里已有的编号，或先在登记表里加一项"))
            continue
        out += _check_record_ref(repo, ref.record, ref.field, ref.value, ref.target)
    return out


def _check_record_ref(repo, record, field, value, target_type) -> list[Issue]:
    target = repo.records.get(value)
    if target is None or target.type != target_type:
        near = sorted((r.id for r in repo.of_type(target_type)), key=lambda i: _distance(i, value))[:1]
        hint = "这里还是空的" if not value else f"最接近的现有编号是 {near[0]}" if near else f"库里还没有 {target_type} 记录"
        return [_issue("R010", record, field, value, f"一条存在的 {target_type} 记录的编号", f"改成已有的编号（{hint}），或先录入被引用的记录")]
    if target.data.get("tombstone") and not record.data.get("tombstone"):
        return [_issue("R011", record, field, f"{value} 已删除", "未被删除的记录", "改引其他记录，或先处理这条引用再删除对方")]
    return []


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def check_verification(repo: Repo) -> list[Issue]:
    out = []
    for r in repo.records.values():
        v = r.data.get("verification") or {}
        if not isinstance(v, dict) or not v.get("verified_on"):
            continue
        if v.get("method") != "human":
            out.append(_issue("R051", r, "verification.method", v.get("method") or "缺失", "human（核对日期只认人工对照）",
                              "由所有者本人对照原文后把 method 写成 human；代理读取的记录不填 verified_on，改填 agent_read_on"))
        if derive.best_source_type(r, repo) == "secondary-report":
            out.append(_issue("R050", r, "sources", "已有核对日期，但来源全是二手报道", "至少一条不是二手报道的来源",
                              "把来源改回原始文件，或重新对照原件后更新核对日期；清空 verified_on 也能通过，但会抹掉核对信息"))
    return out


def check_policies(repo: Repo) -> list[Issue]:
    out = []
    by_number = defaultdict(list)
    for r in repo.of_type("policy"):
        verified = derive.is_human_verified(r)
        keys = set()
        for i, p in enumerate(r.data.get("provisions") or []):
            if not isinstance(p, dict):
                continue
            field = f"provisions[{i}].stated_scale_tiers"
            tiers = p.get("stated_scale_tiers") or []
            if verified and "undetermined" in tiers:
                out.append(_issue("R040", r, field, "undetermined", "读过原文后的规模档（没区分规模写 any）", "对照条文原文填写规模档"))
            if not verified and tiers != ["undetermined"]:
                out.append(_issue("R040", r, field, "、".join(tiers) or "缺失", "undetermined（这条记录还没有人工核对）",
                                  "改成 [undetermined]；人工核对并填 verified_on 之后再填规模档"))
            if not verified and p.get("host_site_types"):
                out.append(_issue("R042", r, f"provisions[{i}].host_site_types", "、".join(map(str, p["host_site_types"])),
                                  "不填（这条记录还没有人工核对）", "删掉这个字段；人工核对并填 verified_on 之后再填条文写明的场站类型"))
            if p.get("key") in keys:
                out.append(_issue("R041", r, f"provisions[{i}].key", f"{p.get('key')} 重复", "记录内唯一的条文子编号", "改掉其中一个"))
            keys.add(p.get("key"))
        number = r.data.get("doc_number")
        if isinstance(number, str) and number and number != NO_DOC_NUMBER and not r.data.get("tombstone"):
            by_number[number.translate(BRACKETS)].append(r)
    for group in by_number.values():
        for r in group[1:]:
            out.append(_issue("R070", r, "doc_number", f"与 {group[0].id} 文号相同", "每个文号只对应一条政策记录", "合并两条记录，或更正文号"))
    return out


LOCALITY_SUFFIX = re.compile(r"(自治县|自治州|地区|市|县|区|旗|州|盟)$")


def check_localities(repo: Repo) -> list[Issue]:
    """市县登记表自身要成套；项目记录填的市县要在同一个省，并且地名出现在这条记录自己的原文摘录里。"""
    out = []
    rows = repo.registries.get("localities") or {}
    rel = "data/registries/localities.yaml"
    for rid, row in rows.items():
        def bad(field, actual, expected, fix):
            out.append(Issue("R045", rel, rid, field, str(actual), expected, fix))
        if row.get("level") not in ("city", "county"):
            bad("level", row.get("level"), "city（市、地、州、盟）或 county（县、市、区、旗）", "改成这两个之一")
        if row.get("region") not in repo.registries["regions"] or row.get("region") == "cn":
            bad("region", row.get("region"), "地区登记表里的省级编号", "改成所在省的编号")
        parent = row.get("parent")
        if parent is not None:
            up = rows.get(parent)
            if row.get("level") != "county" or not up or up.get("level") != "city" or up.get("region") != row.get("region"):
                bad("parent", parent, "同一个省里一个 level 为 city 的登记项，只有 county 可以填", "改成所属的市；原文没写所属的市就删掉 parent")
    for r in repo.of_type("project"):
        d = r.data
        row = rows.get(d.get("locality")) if isinstance(d.get("locality"), str) else None
        if not row:
            continue
        if row.get("region") != d.get("region"):
            out.append(_issue("R045", r, "locality", d["locality"], f"和 region（{d.get('region')}）在同一个省的市县", "改成这个省的市县，或改 region"))
        station = d.get("station") if isinstance(d.get("station"), dict) else {}
        quoted = "".join(str(x or "") for x in ((d.get("locator") or {}).get("quote"), (d.get("mode_basis") or {}).get("quote"),
                                                 (d.get("locality_basis") or {}).get("quote"), station.get("location_raw")))
        stem = LOCALITY_SUFFIX.sub("", row.get("name") or "") or (row.get("name") or "")
        if stem not in quoted:
            out.append(_issue("R045", r, "locality", row.get("name"), "地名出现在本记录的原文摘录里（locator、mode_basis、locality_basis 的 quote 或 station.location_raw）",
                              "已有摘录没写到市县、原文别处写了的，补一条 locality_basis；原文没写就删掉 locality。项目名字不算依据"))
    for r in repo.of_type("project"):
        if r.data.get("locality_basis") and not r.data.get("locality"):
            out.append(_issue("R045", r, "locality_basis", "填了依据却没有填市县", "locality_basis 只和 locality 一起填", "补上 locality，或删掉 locality_basis"))
    return out


def check_projects(repo: Repo) -> list[Issue]:
    """项目记录分两种：算力项目要有规模；场站要有场站信息和场站类型，不填算力规模。"""
    out = []
    for r in repo.of_type("project"):
        d = r.data
        if d.get("kind") == "station":
            for name, label in (("station", "场站信息"), ("host_site_type", "场站类型")):
                if not d.get(name):
                    out.append(_issue("R043", r, name, "缺失", f"场站记录必填的{label}", f"补上 {name}"))
            if d.get("region") == "cn":
                out.append(_issue("R043", r, "region", "cn", "场站所在的省级地区", "改成省级地区的编号"))
            mw = (d.get("station") or {}).get("capacity_mw") if isinstance(d.get("station"), dict) else None
            if mw is not None:
                try:
                    positive = Decimal(str(mw)) > 0
                except InvalidOperation:
                    positive = True
                if not positive:
                    out.append(_issue("R043", r, "station.capacity_mw", str(mw), "大于 0 的兆瓦数", "照原文换算；原文没有披露时删掉这一项"))
            for name in ("mode", "mode_basis", "mode_note", "also_modes", "practices", "power_supply", "stage"):
                if d.get(name):
                    out.append(_issue("R044", r, name, "场站记录填了模式字段", "模式、附加做法、电从哪来、进展阶段只用于算力项目", f"删掉 {name}"))
            if d.get("scale"):
                out.append(_issue("R043", r, "scale", "场站记录填了算力规模", "场站记录不填 scale", "删掉 scale；场站里的算力设施另建一条算力项目记录"))
        else:
            if not d.get("scale"):
                out.append(_issue("S001", r, "scale", "缺失", "必填的规模（未披露时 raw 写\"未披露\"）", "补上 scale"))
            mode = d.get("mode")
            if mode and mode != "unclear" and not d.get("mode_basis"):
                out.append(_issue("R044", r, "mode_basis", "缺失", "归类依据：一句原文和它的位置", "补上 mode_basis；原文里找不到依据就把 mode 改成 unclear"))
            if mode == "unclear" and d.get("mode_basis"):
                out.append(_issue("R044", r, "mode_basis", "归不了类却填了归类依据", "mode 为 unclear 时不填 mode_basis", "删掉 mode_basis，原因写进 mode_note"))
            if mode == "built-site" and not d.get("host_site_type"):
                out.append(_issue("R044", r, "host_site_type", "缺失", "\"放进已建成的场站\"要填场站类型", "补上 host_site_type"))
            if mode:
                for name, label in (("stage", "进展阶段"), ("power_supply", "电从哪来")):
                    if not d.get(name):
                        out.append(_issue("R044", r, name, "缺失", f"填了主模式的算力项目必填{label}", f"补上 {name}；原文没有披露时 power_supply 写\"未披露\"、stage 写 unknown"))
            also = d.get("also_modes") or []
            if also:
                order = list(repo.registries.get("modes") or {})
                if not mode or mode == "unclear":
                    out.append(_issue("R044", r, "also_modes", "没有主模式却填了也够得上的模式", "先有主模式，才谈还够得上哪一种", "先填 mode；归不了类就删掉 also_modes，写进 mode_note"))
                for x in also:
                    if x == "unclear" or x == mode or (mode in order and x in order and order.index(x) < order.index(mode)):
                        out.append(_issue("R044", r, "also_modes", x, "排在主模式后面的另一种模式", "主模式取登记表里靠前的一种；这一项要么删掉，要么它才是主模式"))
            if (d.get("practices") or d.get("mode_note")) and not mode:
                out.append(_issue("R044", r, "mode", "缺失", "填了附加做法或归类说明的记录要有主模式", "补上 mode"))
            if d.get("station"):
                out.append(_issue("R043", r, "station", "算力项目填了场站信息", "只有 kind 为 station 的记录才填 station", "删掉 station，或把 kind 改成 station"))
    return out


def check_statuses(repo: Repo) -> list[Issue]:
    out = []
    cells = {}
    for r in repo.of_type("status"):
        d = r.data
        if not d.get("tombstone"):
            cell = (d.get("region"), d.get("mechanism"), d.get("scale_tier"), d.get("host_site_type") or "")
            if cell in cells:
                out.append(_issue("R030", r, "region/mechanism/scale_tier/host_site_type", f"与 {cells[cell].id} 是同一格", "每个格子至多一条状态记录",
                                  "把依据并进已有的那条记录"))
            cells.setdefault(cell, r)
        verified = searched = 0
        for i, item in enumerate(d.get("basis") or []):
            if not isinstance(item, dict):
                continue
            field = f"basis[{i}]"
            kinds = [k for k in ("provision", "project", "search") if item.get(k)]
            if len(kinds) != 1:
                out.append(_issue("R033", r, field, "、".join(kinds) or "空", "provision、project、search 三者恰好一项", "一项依据只写一种"))
                continue
            target = None
            if kinds[0] == "provision" and isinstance(item["provision"], str) and "#" in item["provision"]:
                pol_id, key = item["provision"].split("#", 1)
                errs = _check_record_ref(repo, r, field + ".provision", pol_id, "policy")
                out += errs
                target = None if errs else repo.records[pol_id]
                if target and key not in {p.get("key") for p in target.data.get("provisions") or [] if isinstance(p, dict)}:
                    out.append(_issue("R013", r, field + ".provision", item["provision"], f"{pol_id} 里存在的条文子编号", "改成该政策记录 provisions 里的 key"))
            elif kinds[0] == "project":
                target = repo.records.get(item["project"])
                if target and target.data.get("kind") == "station":
                    out.append(_issue("R043", r, field + ".project", item["project"], "一条算力项目记录", "场站记录只说明场站存在，不能作状态的依据；换成算力项目或条文"))
                    target = None
            else:
                searched += 1
            if target and derive.evidence_level(target, repo) in derive.VERIFIED_LEVELS:
                verified += 1
        if d.get("value") == "no-provision":
            if not searched:
                out.append(_issue("R032", r, "basis", "没有检索记录", "无明文至少带一项检索记录（检索词、检索日期、检索过的政策）", "在 basis 里加一项 search"))
        elif not verified and d.get("judgment") != "preliminary":
            out.append(_issue("R031", r, "basis", "没有已核对的依据，也没有标初步判断", "至少一条原件已核对或转载件已核对的政策或项目记录；都没有核对时写 judgment: preliminary",
                              '先人工核对被引用的记录；还没核对就加一行 judgment: preliminary，页面会标“初步”。核对之后删掉这一行'))
        if d.get("judgment") == "preliminary" and (verified or d.get("value") == "no-provision"):
            out.append(_issue("R034", r, "judgment", "preliminary", "依据已有人工核对的，或取值是无明文的，不标初步判断",
                              "删掉 judgment 这一行"))
    return out


def check_reconciliations(repo: Repo) -> list[Issue]:
    out = []
    need = {"recommended": ["recommended_value"], "range": ["range_low", "range_high"], "undetermined": []}
    for r in repo.of_type("reconciliation"):
        d = r.data
        numbers = [repo.records[n] for n in d.get("numbers") or [] if isinstance(n, str) and n in repo.records]
        for n in numbers:
            if n.data.get("metric") != d.get("metric"):
                out.append(_issue("R020", r, "numbers", f"{n.id} 的指标是 {n.data.get('metric')}", f"与对账记录相同的指标 {d.get('metric')}",
                                  "换成同一指标的数字记录"))
        units = sorted({n.data.get("unit") for n in numbers if isinstance(n.data.get("unit"), str)})
        if len(units) > 1:
            out.append(_issue("R082", r, "numbers", "单位不一致：" + "、".join(units), "同一条对账记录里的取值单位相同",
                              "把各数字记录换算成同一个单位（原文写法照旧放在 original_text 里）"))
        for name in need.get(d.get("conclusion_type"), []):
            if not d.get(name):
                out.append(_issue("R080", r, name, "缺失", f"结论类型 {d.get('conclusion_type')} 要求填写", f"补上 {name}"))
        if d.get("conclusion_type") == "recommended":
            strong = [n for n in numbers if derive.evidence_level(n, repo) in derive.VERIFIED_LEVELS]
            if len(strong) < 2:
                out.append(_issue("R081", r, "conclusion_type", f"只有 {len(strong)} 个取值达到已核对等级", "给推荐值需要至少 2 个已核对的取值",
                                  "把结论类型改成 range 或 undetermined，或先人工核对所依据的数字记录"))
    return out


def check_archives(repo: Repo) -> list[Issue]:
    out = []
    limit = int(repo.config["thresholds"]["archive_copy_max_bytes"])
    for r in repo.of_type("source"):
        a = r.data.get("archive")
        if not isinstance(a, dict):
            continue
        if a.get("kind") == "link-only" and not a.get("reason"):
            out.append(_issue("R061", r, "archive.reason", "缺失", "不存副本的原因", "写明原因，例如：因版权不存副本"))
        if a.get("kind") != "repo-copy":
            continue
        rel = a.get("path") or ""
        path = repo.root / rel
        prefix = repo.config["paths"]["archive_copies"].rstrip("/") + "/"
        if not rel.startswith(prefix) or ".." in rel.split("/") or not path.is_file():
            out.append(_issue("R060", r, "archive.path", rel or "缺失", f"{prefix} 目录下一个存在的文件", "用 cpc archive 存副本，或把 kind 改成 link-only 并写原因"))
            continue
        size = path.stat().st_size
        if size > limit:
            out.append(_issue("R060", r, "archive.path", f"{size} 字节", f"不超过 {limit} 字节", "改成 link-only，或在 config.yaml 调整上限"))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != a.get("sha256"):
            out.append(_issue("R062", r, "archive.sha256", str(a.get("sha256")), f"副本文件的实际校验值 {digest}", "确认副本没有被改动后更新校验值"))
    return out


def _html_text(raw: bytes) -> str:
    for encoding in ("utf-8", "gb18030"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", text, flags=re.S | re.I)
    # 标签要求 < 后面跟字母、/ 或 !：正文里未转义的"<110千伏…>20兆瓦"不能被当成标签删掉
    text = html.unescape(re.sub(r"<[a-zA-Z/!][^>]*>", "", text))
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text))


def check_quotes(repo: Repo) -> list[Issue]:
    """原文摘录必须原样出现在来源的 html 副本里（忽略空白）。PDF、Word 副本和不存副本的来源不查。"""
    out = []
    cache: dict[str, str] = {}

    def copies(record: Record) -> list[str]:
        texts = []
        for sid in record.data.get("sources") or []:
            archive = (repo.records[sid].data.get("archive") or {}) if sid in repo.records else {}
            rel = archive.get("path") or ""
            if archive.get("kind") == "repo-copy" and rel.endswith((".html", ".htm")) and (repo.root / rel).is_file():
                if rel not in cache:
                    cache[rel] = _html_text((repo.root / rel).read_bytes())
                texts.append(cache[rel])
            else:
                return []  # 有一个来源查不了（PDF、Word 或不存副本），摘录可能出自它，整条记录不查
        return texts

    for r in repo.records.values():
        if r.type not in ("policy", "number", "project") or r.data.get("tombstone"):
            continue
        texts = copies(r)
        if not texts:
            continue
        quotes = [(f"provisions[{i}].quote", p.get("quote")) for i, p in enumerate(r.data.get("provisions") or []) if isinstance(p, dict)]
        if isinstance(r.data.get("locator"), dict):
            quotes.append(("locator.quote", r.data["locator"].get("quote")))
        for field, quote in quotes:
            if isinstance(quote, str) and not any(re.sub(r"\s+", "", quote) in t for t in texts):
                out.append(_issue("R063", r, field, quote[:30] + "…", "原样出现在来源副本里的一句连续文字",
                                  "从副本里重新复制这句话，不改字、不加省略号"))
    return out


def _provision_exists(repo: Repo, ref) -> bool:
    if not isinstance(ref, str) or "#" not in ref:
        return False
    pid, key = ref.split("#", 1)
    pol = repo.records.get(pid)
    return bool(pol and pol.type == "policy" and not pol.data.get("tombstone")
                and key in {p.get("key") for p in pol.data.get("provisions") or [] if isinstance(p, dict)})


def check_lists(repo: Repo) -> list[Issue]:
    """清单文件里引用的地区、登记项、记录和条文必须存在，页面要用的字段必须写了。"""
    out = []
    data_rel = repo.config["paths"]["data"]

    def checker(name):
        def bad(field, actual, expected, fix):
            out.append(Issue("R090", f"{data_rel}/lists/{name}.yaml", name, field, str(actual), expected, fix))
        return bad

    def record(bad, field, value, type_name):
        target = repo.records.get(value) if isinstance(value, str) else None
        if target is None or target.type != type_name or target.data.get("tombstone"):
            bad(field, value, f"一条存在的 {type_name} 记录的编号", "改成已有的编号")

    def rows(bad, doc, key):
        """清单里的一个列表；不是列表或某一项不是键值时报错，并只交回合格的项。"""
        value = doc.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            bad(key, type(value).__name__, "一个列表", "照已有清单文件的格式写")
            return []
        good = []
        for i, row in enumerate(value):
            if isinstance(row, dict):
                good.append((i, row))
            else:
                bad(f"{key}[{i}]", str(row), "一组键值", "照已有清单文件的格式写")
        return good

    def strings(bad, doc, key):
        value = doc.get(key)
        if value is not None and not (isinstance(value, list) and all(isinstance(x, str) and x for x in value)):
            bad(key, "不是文字列表", "每项一段文字的列表", "照已有清单文件的格式写")

    def day(bad, doc, key):
        value = doc.get(key)
        if value is not None and not (isinstance(value, str) and DAY_RE.match(value)):
            bad(key, str(value), "带引号的日期，如 \"2026-12-06\"", "改成 年-月-日 并加引号")

    def province(bad, field, value):
        if not isinstance(value, str) or value not in repo.registries["regions"] or value == "cn":
            bad(field, value, "地区登记表里的省级编号", "改成 data/registries/regions.yaml 里的编号")

    def text(bad, field, row, keys):
        for key in keys:
            if not (isinstance(row, dict) and isinstance(row.get(key), str) and row[key]):
                bad(f"{field}.{key}", "缺失", "一段文字", f"补上 {key}")

    def matters(bad, doc):
        for i, m in rows(bad, doc, "site_matters"):
            text(bad, f"site_matters[{i}]", m, ["label"])
            if m.get("mechanism") is not None and (not isinstance(m["mechanism"], str) or m["mechanism"] not in repo.registries["mechanisms"]):
                bad(f"site_matters[{i}].mechanism", m["mechanism"], "机制登记表里的编号", "改成已有的编号，或删掉这一项的 mechanism")
            if m.get("also") is not None and not (isinstance(m["also"], list) and all(isinstance(x, str) and x in repo.registries["mechanisms"] for x in m["also"])):
                bad(f"site_matters[{i}].also", m["also"], "机制登记表里的编号的列表", "改成已有的编号，或删掉 also")

    def no_repeat(bad, field, values):
        seen = set()
        for i, v in values:
            if isinstance(v, str) and v in seen:
                bad(f"{field}[{i}]", v, "每项只出现一次", "删掉重复的一项")
            seen.add(v if isinstance(v, str) else None)

    doc = repo.lists.get("gdl-overview")
    if doc is not None:
        bad = checker("gdl-overview")
        record(bad, "official_count", doc.get("official_count"), "number")
        record(bad, "national_policy", doc.get("national_policy"), "policy")
        for key, need in (("clues", ["note", "seen_at"]), ("searched_none", [])):
            for i, row in rows(bad, doc, key):
                province(bad, f"{key}[{i}].region", row.get("region"))
                text(bad, f"{key}[{i}]", row, need)
        for i, pid in enumerate(doc.get("exclude_policies") or []):
            if not isinstance(pid, str) or pid not in repo.records:
                bad(f"exclude_policies[{i}]", pid, "一条存在的政策记录的编号", "改成已有的编号或删掉")

    doc = repo.lists.get("modes")
    if doc is not None:
        bad = checker("modes")
        text(bad, "", doc, ["judged_on", "search_method"])
        day(bad, doc, "judged_on")
        for key, id_key, registry in (("modes", "mode", "modes"), ("practices", "practice", "practices")):
            got = rows(bad, doc, key)
            no_repeat(bad, key, [(i, row.get(id_key)) for i, row in got])
            for i, row in got:
                rid = row.get(id_key)
                if not isinstance(rid, str) or rid not in repo.registries[registry] or rid == "unclear":
                    bad(f"{key}[{i}].{id_key}", rid, f"{registry} 登记表里的编号（unclear 除外）", "改成已有的编号")
                mechs = row.get("mechanisms")
                if not (isinstance(mechs, list) and all(isinstance(x, str) and x in repo.registries["mechanisms"] for x in mechs)):
                    bad(f"{key}[{i}].mechanisms", mechs, "机制登记表里的编号的列表", "改成已有的编号")
                for j, c in rows(bad, row, "conditions"):
                    text(bad, f"{key}[{i}].conditions[{j}]", c, ["text", "provision"])
                    if isinstance(c.get("provision"), str) and not _provision_exists(repo, c["provision"]):
                        bad(f"{key}[{i}].conditions[{j}].provision", c["provision"], "\"政策编号#条文子编号\"，且条文存在", "改成已有的条文")
                if key == "modes":
                    text(bad, f"modes[{i}]", row, ["no_primary_note"])
                    if row.get("number") is not None:
                        record(bad, f"modes[{i}].number", row.get("number"), "number")
            if key == "modes":
                missing = sorted(set(repo.registries["modes"]) - {"unclear"} - {row.get("mode") for _, row in got})
                if missing:
                    bad("modes", "缺 " + "、".join(missing), "登记表里的每种主模式各一项", "补上缺的模式；没有条件时 conditions 写空列表")
        for i, row in rows(bad, doc, "clues"):
            text(bad, f"clues[{i}]", row, ["note", "seen_at"])

    doc = repo.lists.get("micro-compute")
    if doc is not None:
        bad = checker("micro-compute")
        text(bad, "", doc, ["conclusion", "judged_on"])
        day(bad, doc, "judged_on")
        matters(bad, doc)
        strings(bad, doc, "site_summary")
        refs = [("cleanup_provision", doc.get("cleanup_provision"))] if doc.get("cleanup_provision") else []
        for i, row in enumerate(doc.get("site_provisions") or [] if isinstance(doc.get("site_provisions"), list) else []):
            if isinstance(row, dict):
                refs.append((f"site_provisions[{i}].ref", row.get("ref")))
                if row.get("note") is not None:
                    text(bad, f"site_provisions[{i}]", row, ["note"])
            else:
                refs.append((f"site_provisions[{i}]", row))
        no_repeat(bad, "site_provisions", [(n, r) for n, (_, r) in enumerate(refs[1 if doc.get("cleanup_provision") else 0:])])
        for i, row in rows(bad, doc, "terms"):
            text(bad, f"terms[{i}]", row, ["term", "note"])
            if row.get("provision"):
                refs.append((f"terms[{i}].provision", row["provision"]))
            else:
                text(bad, f"terms[{i}]", row, ["seen_at"])
        for field, ref in refs:
            if not isinstance(ref, str) or not _provision_exists(repo, ref):
                bad(field, ref, "政策编号#条文子编号，两者都存在", "改成已有政策记录 provisions 里的 key")
        for i, row in rows(bad, doc, "site_clues"):
            text(bad, f"site_clues[{i}]", row, ["note", "seen_at"])
        for i, row in rows(bad, doc, "policies"):
            record(bad, f"policies[{i}].policy", row.get("policy"), "policy")
            text(bad, f"policies[{i}]", row, ["mentions", "not_mentions"])
        no_repeat(bad, "policies", [(i, row.get("policy")) for i, row in rows(lambda *a: None, doc, "policies")])

    doc = repo.lists.get("ctg-renewables")
    if doc is not None:
        bad = checker("ctg-renewables")
        if "gdl-overview" not in repo.lists:
            bad("", "没有 gdl-overview 清单", "企业对照页要用一览页的清单来判断各省有没有配套文件", "先补上 data/lists/gdl-overview.yaml")
        company = doc.get("company")
        if not isinstance(company, str) or company not in repo.registries["companies"]:
            bad("company", company, "企业登记表里的编号", "改成 data/registries/companies.yaml 里的编号")
        text(bad, "", doc, ["scope_note", "judged_on", "cutoff"])
        day(bad, doc, "judged_on")
        day(bad, doc, "cutoff")
        matters(bad, doc)
        strings(bad, doc, "missing")
        for i, row in rows(bad, doc, "official_totals"):
            text(bad, f"official_totals[{i}]", row, ["label"])
            record(bad, f"official_totals[{i}].number", row.get("number"), "number")
        if doc.get("compare_total") is not None:
            record(bad, "compare_total", doc.get("compare_total"), "number")
        disclosed = rows(bad, doc, "province_disclosed")
        for i, row in disclosed:
            province(bad, f"province_disclosed[{i}].region", row.get("region"))
            value = row.get("capacity_wan_kw")
            try:
                ok = isinstance(value, str) and Decimal(value) >= 0
            except InvalidOperation:
                ok = False
            if not ok:
                bad(f"province_disclosed[{i}].capacity_wan_kw", value, "带引号的数，单位万千瓦", "照原文写，如 \"204.06\"")
        no_repeat(bad, "province_disclosed", [(i, row.get("region")) for i, row in disclosed])
        if disclosed:
            record(bad, "province_source", doc.get("province_source"), "source")
            text(bad, "", doc, ["province_as_of"])
        for i, row in rows(bad, doc, "disclosures"):
            record(bad, f"disclosures[{i}].source", row.get("source"), "source")
            text(bad, f"disclosures[{i}]", row, ["summary", "where"])
        for i, row in rows(bad, doc, "clues"):
            text(bad, f"clues[{i}]", row, ["note", "seen_at"])
        notes = doc.get("station_notes")
        if notes is not None:
            if not isinstance(notes, dict):
                bad("station_notes", type(notes).__name__, "场站记录编号到说明文字的对照", "照已有格式写")
            else:
                for rid, note in notes.items():
                    target = repo.records.get(rid) if isinstance(rid, str) else None
                    if target is None or target.type != "project" or target.data.get("kind") != "station" or target.data.get("tombstone"):
                        bad(f"station_notes.{rid}", rid, "一条存在的场站记录的编号", "改成已有的编号或删掉")
                    if not (isinstance(note, str) and note):
                        bad(f"station_notes.{rid}", "缺失", "一段文字", "补上说明")
    return out


DEFAULT_SOURCE_TYPES = ("original", "gov-repost")  # 经济账默认参数的门槛（定稿第 6.4 节）


def check_scenarios(repo: Repo) -> list[Issue]:
    out = []
    codes: dict[str, Record] = {}
    baselines = []
    for r in repo.of_type("scenario"):
        d = r.data
        if d.get("tombstone"):
            continue
        if d.get("code") in codes:
            out.append(_issue("R105", r, "code", f"与 {codes[d['code']].id} 的编号相同", "每个情景一个编号", "改掉其中一个 code"))
        codes.setdefault(d.get("code"), r)
        if d.get("baseline"):
            baselines.append(r)
        spec = formulas.FORMULAS.get(d.get("formula"))
        if not spec:
            out.append(_issue("R100", r, "formula", d.get("formula") or "缺失", "、".join(formulas.FORMULAS) + " 之一",
                              "改成代码里登记过的公式编号；要新公式得先在 src/cpc/formulas.py 和 static/economics.js 里各写一份"))
            continue
        params = [p for p in d.get("params") or [] if isinstance(p, dict)]
        keys = [p.get("key") for p in params]
        missing = [k for k in spec["params"] if k not in keys]
        extra = sorted({k for k in keys if k not in spec["params"]} | {k for k in keys if keys.count(k) > 1})
        if missing or extra:
            out.append(_issue("R101", r, "params", "；".join(filter(None, [missing and "缺 " + "、".join(missing), extra and "多了或重复 " + "、".join(map(str, extra))])),
                              "公式要的参数各一项：" + "、".join(spec["params"]), "补上缺的参数，删掉公式不认识的和重复的"))
        for i, p in enumerate(params):
            field = f"params[{i}]"
            key, origin = p.get("key"), p.get("origin")
            unit = formulas.PARAMS.get(key, {}).get("unit")
            if origin == "reader" and not p.get("reason"):
                out.append(_issue("R104", r, field + ".reason", "缺失", "读者自己填的参数要写明为什么没有默认值", "补上 reason"))
            if origin == "definition" and key not in formulas.DEFINITIONS:
                out.append(_issue("R104", r, field + ".origin", f"{key} 没有本项目的设定值", "、".join(formulas.DEFINITIONS) + " 才能用 definition",
                                  "改成 number（引用数字记录）或 reader（读者自己填）"))
            if origin != "number":
                if p.get("numbers"):
                    out.append(_issue("R104", r, field + ".numbers", "不是 number 来历却引用了数字记录", "只作参考的数字记录写在 references 里", "把 numbers 改成 references"))
                continue
            if not p.get("numbers"):
                out.append(_issue("R102", r, field + ".numbers", "缺失", "至少一条数字记录", "补上数字记录，或把 origin 改成 reader 并写明原因"))
            regions = []
            for nid in p.get("numbers") or []:
                n = repo.records.get(nid)
                if not n or n.type != "number":
                    continue  # 引用不存在由 R010 报
                if n.data.get("tombstone"):
                    out.append(_issue("R102", r, field + ".numbers", f"{nid} 已删除", "一条现存的数字记录", "换一条数字记录"))
                if unit and n.data.get("unit") != unit:
                    out.append(_issue("R102", r, field + ".numbers", f"{nid} 的单位是 {n.data.get('unit')}", f"单位是 {unit} 的数字记录",
                                      "换一条单位对得上的数字记录；页面不做单位换算"))
                if n.data.get("qualifier"):
                    out.append(_issue("R102", r, field + ".numbers", f"{nid} 带限定词（约、不低于等）", "一个确定的数", "带限定词的数不能当默认值，放进 references"))
                if derive.best_source_type(n, repo) not in DEFAULT_SOURCE_TYPES:
                    out.append(_issue("R103", r, field + ".numbers", f"{nid} 的来源不是原始文件或政府网站转载的文件全文", "来源类型是 original 或 gov-repost 的数字记录",
                                      "二手报道和第三方转存的数字只作参考：放进 references，这个参数改成 reader"))
                regions.append(n.data.get("region") or "*")
            if len(regions) != len(set(regions)):
                out.append(_issue("R102", r, field + ".numbers", "同一个地区有两条数字记录", "每个地区至多一条（不分地区的至多一条）", "留一条"))
    if len(baselines) > 1:
        for r in baselines[1:]:
            out.append(_issue("R105", r, "baseline", f"{baselines[0].id} 已经是基准情景", "至多一个基准情景", "删掉这一条的 baseline"))
    return out


ALL = (check_verification, check_policies, check_projects, check_localities, check_statuses, check_reconciliations, check_archives, check_quotes, check_lists,
       check_scenarios)
