"""经济账的公式。公式是代码：情景记录只写公式编号和参数来历，记录里的文字不会被当作公式执行。

这里的每个公式在 static/economics.js 里有一份同样的 JavaScript 实现，两份用 tests/data/formula_samples.json
里的同一组样例核对，结果必须一致。改一处就要改另一处，并补样例。

只算用电成本，不算收入和回报（定稿第 6.4 节）。
"""
from __future__ import annotations

import math

HOURS_PER_YEAR = 8760

# 参数：名称、单位、允许范围。单位要和所引用的数字记录的单位一致（校验 R102）。
PARAMS = {
    "it_kw": {"label": "算力设备的用电功率", "unit": "千瓦", "min": 1, "max": 10000000},
    "pue": {"label": "电能利用效率（PUE，总用电量除以算力设备用电量）", "unit": "倍", "min": 1, "max": 3},
    "load_factor": {"label": "全年平均负载率", "unit": "%", "min": 1, "max": 100},
    "energy_price": {"label": "从公共电网买电的价格（代理购电价格或市场交易价）", "unit": "元/千瓦时", "min": 0, "max": 5},
    "market_price": {"label": "在电力市场上买电的成交价（不是代理购电价格）", "unit": "元/千瓦时", "min": 0, "max": 5},
    "loss_rate": {"label": "上网环节线损率", "unit": "%", "min": 0, "max": 20},
    "td_price": {"label": "输配电价（电量电价）", "unit": "元/千瓦时", "min": 0, "max": 2},
    "sys_fee": {"label": "系统运行费折价", "unit": "元/千瓦时", "min": -1, "max": 2},
    "fund": {"label": "政府性基金及附加", "unit": "元/千瓦时", "min": 0, "max": 1},
    "grec_share": {"label": "买绿证覆盖的电量比例", "unit": "%", "min": 0, "max": 100},
    "grec_price": {"label": "绿证价格（折到每千瓦时）", "unit": "元/千瓦时", "min": 0, "max": 1},
    "direct_share": {"label": "专线直供的电量占总用电量的比例", "unit": "%", "min": 0, "max": 100},
    "direct_price": {"label": "专线直供的电价（和发电方约定的价格，或自建电源摊到每度电的成本）", "unit": "元/千瓦时", "min": 0, "max": 5},
    "direct_fee": {"label": "直供电量另外要交的费用（输配电费、系统运行费等，折到每千瓦时）", "unit": "元/千瓦时", "min": 0, "max": 2},
    "td2_price": {"label": "两部制输配电价里的电量电价", "unit": "元/千瓦时", "min": 0, "max": 2},
    "xfmr_kva": {"label": "受电变压器容量", "unit": "千伏安", "min": 1, "max": 100000000},
    "grid_kva": {"label": "接入公共电网的容量（同时使用的受电变压器容量）", "unit": "千伏安", "min": 1, "max": 100000000},
    "cap_price": {"label": "现行容量电价（两部制，按变压器容量）", "unit": "元/千伏安·月", "min": 0, "max": 200},
    "td_energy_std": {"label": "所在电压等级现行的输配电量电价标准", "unit": "元/千瓦时", "min": 0, "max": 2},
    "avg_load_rate": {"label": "省里公布的平均负荷率", "unit": "%", "min": 0, "max": 100},
    "pv_kw": {"label": "光伏装机", "unit": "千瓦", "min": 0, "max": 10000000},
    "pv_hours": {"label": "光伏年利用小时", "unit": "小时", "min": 0, "max": 3000},
    "self_use_ratio": {"label": "光伏发电量里自己用掉的比例", "unit": "%", "min": 0, "max": 100},
    "pv_capex": {"label": "光伏造价", "unit": "元/千瓦", "min": 0, "max": 100000},
    "pv_life": {"label": "光伏折旧年限", "unit": "年", "min": 1, "max": 50},
    "storage_kwh": {"label": "储能容量", "unit": "千瓦时", "min": 0, "max": 100000000},
    "storage_capex": {"label": "储能造价", "unit": "元/千瓦时", "min": 0, "max": 100000},
    "storage_life": {"label": "储能折旧年限", "unit": "年", "min": 1, "max": 50},
    "site_price": {"label": "场站内的结算价", "unit": "元/千瓦时", "min": 0, "max": 5},
}

# 结果项：名称、单位、小数位。
OUTPUTS = {
    "annual_kwh": ("年用电量", "千瓦时", 0),
    "grid_kwh": ("其中从公共电网买的电量", "千瓦时", 0),
    "direct_kwh": ("其中专线直供的电量", "千瓦时", 0),
    "self_kwh": ("其中光伏自发自用的电量", "千瓦时", 0),
    "cost_energy": ("电量电费（公共电网部分）", "元", 2),
    "cost_loss": ("上网环节线损费用", "元", 2),
    "cost_td": ("输配电费", "元", 2),
    "cost_td_capacity": ("按容量缴的输配电费", "元", 2),
    "cost_capacity": ("容量电费", "元", 2),
    "cost_sys": ("系统运行费", "元", 2),
    "cost_fund": ("政府性基金及附加", "元", 2),
    "cost_grec": ("绿证费用", "元", 2),
    "cost_direct": ("专线直供的电费", "元", 2),
    "cost_direct_fee": ("直供电量另外要交的费用", "元", 2),
    "cost_pv": ("光伏摊到每年的成本", "元", 2),
    "cost_storage": ("储能摊到每年的成本", "元", 2),
    "cost_site": ("按场站内结算价算的电费", "元", 2),
    "total": ("年电费合计", "元", 2),
    "unit_cost": ("每度电的综合成本", "元/千瓦时", 4),
    "green_share": ("来自专线或自发自用的电量占比", "%", 1),
}

# 可以用"本项目的设定"作默认值的参数。这些不是事实，是算账时的设定，页面上照此说明。
DEFINITIONS = {
    "it_kw": "取本项目对微算力中心的工作定义的上限：标准机架数 × 每架千瓦数（config.yaml 的 work_definition）",
    "grec_share": "默认按不买绿证算",
    "grec_price": "默认按不买绿证算",
}

COMMON = ["it_kw", "pue", "load_factor"]
GRID = ["energy_price", "loss_rate", "td_price", "sys_fee", "fund"]


def _round(x: float, digits: int) -> float:
    """四舍五入。Python 自带的 round 是"四舍六入五成双"，和 JavaScript 的不一样，这里两边都用同一种算法。"""
    scale = 10 ** digits
    return math.floor(x * scale + 0.5) / scale


def _energy(p: dict) -> float:
    return p["it_kw"] * p["pue"] * (p["load_factor"] / 100) * HOURS_PER_YEAR


def _grid_items(p: dict, kwh: float) -> dict:
    loss = p["loss_rate"] / 100
    return {
        "cost_energy": kwh * p["energy_price"],
        "cost_loss": kwh * p["energy_price"] * loss / (1 - loss),
        "cost_td": kwh * p["td_price"],
        "cost_sys": kwh * p["sys_fee"],
        "cost_fund": kwh * p["fund"],
    }


def _finish(out: dict, energy: float, cost_keys: list[str]) -> dict:
    total = 0.0
    for key in cost_keys:
        total += out[key]
    out["total"] = total
    out["unit_cost"] = total / energy
    return {key: _round(value, OUTPUTS[key][2]) for key, value in out.items()}


def grid_only(p: dict) -> dict:
    energy = _energy(p)
    out = {"annual_kwh": energy, **_grid_items(p, energy)}
    out["cost_grec"] = energy * (p["grec_share"] / 100) * p["grec_price"]
    out["green_share"] = 0.0
    return _finish(out, energy, ["cost_energy", "cost_loss", "cost_td", "cost_sys", "cost_fund", "cost_grec"])


MONTHS_PER_YEAR = 12
HOURS_PER_MONTH = 730  # 发改价格〔2025〕1192号给的数


def grid_two_part(p: dict) -> dict:
    """全部从公共电网买电，执行两部制电价：输配电费分成按电量收的电量电价和按变压器容量收的容量电费。"""
    energy = _energy(p)
    loss = p["loss_rate"] / 100
    out = {"annual_kwh": energy, "cost_energy": energy * p["energy_price"], "cost_loss": energy * p["energy_price"] * loss / (1 - loss),
           "cost_td": energy * p["td2_price"], "cost_capacity": p["cap_price"] * p["xfmr_kva"] * MONTHS_PER_YEAR,
           "cost_sys": energy * p["sys_fee"], "cost_fund": energy * p["fund"],
           "cost_grec": energy * (p["grec_share"] / 100) * p["grec_price"], "green_share": 0.0}
    return _finish(out, energy, ["cost_energy", "cost_loss", "cost_td", "cost_capacity", "cost_sys", "cost_fund", "cost_grec"])


def direct_line_capacity(p: dict) -> dict:
    """绿电直连，输配电费按容量缴（发改价格〔2025〕1192号第二部分第一项）。下网电量不交输配环节的电量电费。"""
    energy = _energy(p)
    direct = energy * (p["direct_share"] / 100)
    grid = energy - direct
    loss = p["loss_rate"] / 100
    monthly = p["cap_price"] * p["grid_kva"] + p["td_energy_std"] * (p["avg_load_rate"] / 100) * HOURS_PER_MONTH * p["grid_kva"]
    out = {"annual_kwh": energy, "direct_kwh": direct, "grid_kwh": grid,
           "cost_direct": direct * p["direct_price"], "cost_direct_fee": direct * p["direct_fee"],
           "cost_energy": grid * p["market_price"], "cost_loss": grid * p["market_price"] * loss / (1 - loss),
           "cost_td_capacity": monthly * MONTHS_PER_YEAR, "cost_sys": grid * p["sys_fee"], "cost_fund": grid * p["fund"]}
    out["green_share"] = p["direct_share"]
    return _finish(out, energy, ["cost_direct", "cost_direct_fee", "cost_energy", "cost_loss", "cost_td_capacity", "cost_sys", "cost_fund"])


def onsite_pv_storage(p: dict) -> dict:
    energy = _energy(p)
    self_kwh = min(energy, p["pv_kw"] * p["pv_hours"] * (p["self_use_ratio"] / 100))
    grid = energy - self_kwh
    out = {"annual_kwh": energy, "self_kwh": self_kwh, "grid_kwh": grid,
           "cost_pv": p["pv_kw"] * p["pv_capex"] / p["pv_life"],
           "cost_storage": p["storage_kwh"] * p["storage_capex"] / p["storage_life"], **_grid_items(p, grid)}
    out["green_share"] = self_kwh / energy * 100
    return _finish(out, energy, ["cost_pv", "cost_storage", "cost_energy", "cost_loss", "cost_td", "cost_sys", "cost_fund"])


def flat_price(p: dict) -> dict:
    energy = _energy(p)
    out = {"annual_kwh": energy, "cost_site": energy * p["site_price"]}
    return _finish(out, energy, ["cost_site"])


# 标了 per_kwh 的公式，每度电的综合成本和绿电占比同用电规模无关：电量在分子分母里约掉了。
# 这几个公式在缺 it_kw、pue、load_factor 时，仍然可以用 compute_per_kwh 先给出每度电的数。
# 光伏加储能的那个不行：光伏发多少电是个绝对量，占比随用电量变。
PER_KWH_OUTPUTS = ["unit_cost", "green_share"]

FORMULAS = {
    "grid-only-v1": {
        "per_kwh": True,
        "fn": grid_only, "params": COMMON + GRID + ["grec_share", "grec_price"],
        "outputs": ["annual_kwh", "cost_energy", "cost_loss", "cost_td", "cost_sys", "cost_fund", "cost_grec", "total", "unit_cost", "green_share"],
        "assumptions": [
            "年用电量 = 算力设备用电功率 × PUE × 平均负载率 × 8760 小时。",
            "按单一制电价算，不算容量电费和需量电费；用电容量大到要执行两部制的，这里没有覆盖。",
            "上网环节线损费用 = 买电价格 × 线损率 ÷（1 − 线损率）× 电量。这是本项目采用的算法，电网企业公布的线损费用折价是按当月平均上网电价算的，比这里按买电价格算出来的略低，以当月公布的为准。",
            "不分峰谷时段，买电价格按全年一个平均数算。",
            "绿证只算费用，不算进“来自专线或自发自用的电量占比”。",
        ],
    },
    "grid-two-part-v1": {
        "fn": grid_two_part,
        "params": COMMON + ["xfmr_kva", "cap_price", "td2_price", "energy_price", "loss_rate", "sys_fee", "fund", "grec_share", "grec_price"],
        "outputs": ["annual_kwh", "cost_energy", "cost_loss", "cost_td", "cost_capacity", "cost_sys", "cost_fund", "cost_grec", "total", "unit_cost",
                    "green_share"],
        "assumptions": [
            "年用电量的算法同基准情景。",
            "输配电费分两块：电量电价 × 年用电量；容量电价 × 受电变压器容量 × 12 个月。",
            "只做了按变压器容量计费的一种，按最大需量计费的没有覆盖。",
            "用电容量多大必须执行两部制、多大可以自己选，由国家和各省的规定定，本项目没有录那一条，这里不替读者判断该用哪一种。",
            "买电价格、线损费用、系统运行费、基金及附加、绿证的算法同基准情景，不分峰谷时段。",
            "容量电费同用电量无关，所以每度电的综合成本随负载率变，缺用电规模时不能单独给出。",
        ],
    },
    "direct-line-v2": {
        "fn": direct_line_capacity,
        "params": COMMON + ["direct_share", "direct_price", "direct_fee", "grid_kva", "cap_price", "td_energy_std", "avg_load_rate",
                            "market_price", "loss_rate", "sys_fee", "fund"],
        "outputs": ["annual_kwh", "direct_kwh", "grid_kwh", "cost_direct", "cost_direct_fee", "cost_energy", "cost_loss", "cost_td_capacity",
                    "cost_sys", "cost_fund", "total", "unit_cost", "green_share"],
        "assumptions": [
            "年用电量的算法同基准情景。",
            "直供电量 = 年用电量 × 直供比例；其余的电从公共电网买（下网电量）。",
            "输配电费按容量缴，照发改价格〔2025〕1192号的算法：每月 = 现行容量电价 × 接入公共电网容量 + 所在电压等级电量电价标准 × 平均负荷率 × 730 小时 × 接入公共电网容量；一年按 12 个月算。下网电量不再交输配环节的电量电费。",
            "只做了按变压器容量计费的一种。按最大需量计费的，和文件里“可靠性要求高的项目可以继续按两部制缴费”的那种选法，这里没有覆盖。",
            "国家文件规定这类项目不得由电网企业代理购电，买电价格是项目自己在市场上成交的价，不设默认值；它和别的情景里的买电价格是两个输入项，互不带动。",
            "上网环节线损费用、系统运行费、政府性基金及附加都按下网电量算；线损费用的算法同基准情景。文件说系统运行费将来要改成按占用容量缴，现在暂按下网电量。",
            "输配电费同用电量无关，所以每度电的综合成本随负载率变，缺用电规模时不能单独给出。",
            "专线、电源、储能的投资不单独算，都折进“专线直供的电价”里，由读者填。不算余电上网的收入。",
        ],
    },
    "onsite-pv-storage-v1": {
        "fn": onsite_pv_storage, "params": COMMON + ["pv_kw", "pv_hours", "self_use_ratio", "pv_capex", "pv_life", "storage_kwh", "storage_capex",
                                                      "storage_life"] + GRID,
        "outputs": ["annual_kwh", "self_kwh", "grid_kwh", "cost_pv", "cost_storage", "cost_energy", "cost_loss", "cost_td", "cost_sys", "cost_fund",
                    "total", "unit_cost", "green_share"],
        "assumptions": [
            "年用电量的算法同基准情景。",
            "自发自用电量 = 光伏装机 × 年利用小时 × 自用比例，不超过年用电量；其余的电从公共电网买。",
            "光伏和储能的成本按造价除以折旧年限平摊到每年，不算资金成本、运维费和残值。",
            "储能只算成本。它能让自用比例提高多少，由读者体现在“自用比例”里，这里不模拟充放电。",
            "不算余电上网的收入。",
        ],
    },
    "flat-price-v1": {
        "per_kwh": True,
        "fn": flat_price, "params": COMMON + ["site_price"],
        "outputs": ["annual_kwh", "cost_site", "total", "unit_cost"],
        "assumptions": [
            "年用电量的算法同基准情景。",
            "全部用电按读者填的一个结算价算，不再加其他费用。",
        ],
    },
}


def per_kwh_params(formula: str) -> list[str]:
    """只算每度电的数时要用到的参数；公式不支持时返回空表。"""
    return [k for k in FORMULAS[formula]["params"] if k not in COMMON] if FORMULAS[formula].get("per_kwh") else []


def check_inputs(formula: str, values: dict, keys: list[str] | None = None) -> list[str]:
    """返回有问题的参数名：缺了、不是数，或超出允许范围。keys 不给时查这个公式的全部参数。"""
    bad = []
    for key in FORMULAS[formula]["params"] if keys is None else keys:
        value = values.get(key)
        spec = PARAMS[key]
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or not spec["min"] <= value <= spec["max"]:
            bad.append(key)
    if "loss_rate" in FORMULAS[formula]["params"] and "loss_rate" not in bad and values["loss_rate"] >= 100:
        bad.append("loss_rate")
    return bad


def compute(formula: str, values: dict) -> dict:
    bad = check_inputs(formula, values)
    if bad:
        raise ValueError("参数缺失或超出范围：" + "、".join(bad))
    return FORMULAS[formula]["fn"]({key: float(values[key]) for key in FORMULAS[formula]["params"]})


def compute_per_kwh(formula: str, values: dict) -> dict:
    """不知道用电规模时先算每度电的数：把规模取成 1 千瓦、PUE 1、负载率 100% 代进同一个公式，只取同规模无关的结果项。"""
    keys = per_kwh_params(formula)
    if not keys:
        raise ValueError("这个公式的每度电成本随用电规模变，不能单独算")
    bad = check_inputs(formula, values, keys)
    if bad:
        raise ValueError("参数缺失或超出范围：" + "、".join(bad))
    full = FORMULAS[formula]["fn"]({"it_kw": 1.0, "pue": 1.0, "load_factor": 100.0, **{key: float(values[key]) for key in keys}})
    return {key: full[key] for key in PER_KWH_OUTPUTS if key in full}


def spec_for_page() -> dict:
    """页面脚本要用的那部分：参数和结果项的名称、单位、范围，每个公式用哪些。函数本身不给出去。"""
    return {
        "params": PARAMS,
        "outputs": {key: {"label": label, "unit": unit, "digits": digits} for key, (label, unit, digits) in OUTPUTS.items()},
        "formulas": {name: {"params": f["params"], "outputs": f["outputs"], "per_kwh_params": per_kwh_params(name)} for name, f in FORMULAS.items()},
    }
