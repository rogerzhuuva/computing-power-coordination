// 经济账：公式和页面上的即时重算。
// 这里的公式和 src/cpc/formulas.py 是同一套，两份用 tests/data/formula_samples.json 里的同一组样例核对。
// 改一处就要改另一处，并补样例。只算用电成本，不算收入和回报。
(function (root) {
  "use strict";
  var HOURS_PER_YEAR = 8760;

  function round(x, digits) {
    var scale = Math.pow(10, digits);
    return Math.floor(x * scale + 0.5) / scale;
  }
  function energy(p) { return p.it_kw * p.pue * (p.load_factor / 100) * HOURS_PER_YEAR; }
  function gridItems(p, kwh) {
    var loss = p.loss_rate / 100;
    return {
      cost_energy: kwh * p.energy_price,
      cost_loss: kwh * p.energy_price * loss / (1 - loss),
      cost_td: kwh * p.td_price,
      cost_sys: kwh * p.sys_fee,
      cost_fund: kwh * p.fund
    };
  }
  function assign(target, source) { Object.keys(source).forEach(function (k) { target[k] = source[k]; }); return target; }
  function finish(out, e, costKeys, digits) {
    var total = 0;
    costKeys.forEach(function (k) { total += out[k]; });
    out.total = total;
    out.unit_cost = total / e;
    var rounded = {};
    Object.keys(out).forEach(function (k) { rounded[k] = round(out[k], digits[k]); });
    return rounded;
  }
  var DIGITS = {
    annual_kwh: 0, grid_kwh: 0, direct_kwh: 0, self_kwh: 0, cost_energy: 2, cost_loss: 2, cost_td: 2, cost_td_capacity: 2, cost_capacity: 2, cost_sys: 2, cost_fund: 2, cost_grec: 2,
    cost_direct: 2, cost_direct_fee: 2, cost_pv: 2, cost_storage: 2, cost_site: 2, total: 2, unit_cost: 4, green_share: 1
  };
  var FORMULAS = {
    "grid-only-v1": function (p) {
      var e = energy(p);
      var out = assign({ annual_kwh: e }, gridItems(p, e));
      out.cost_grec = e * (p.grec_share / 100) * p.grec_price;
      out.green_share = 0;
      return finish(out, e, ["cost_energy", "cost_loss", "cost_td", "cost_sys", "cost_fund", "cost_grec"], DIGITS);
    },
    // 全部从公共电网买电，两部制：输配电费 = 电量电价 × 电量 + 容量电价 × 变压器容量 × 12。
    "grid-two-part-v1": function (p) {
      var e = energy(p);
      var loss = p.loss_rate / 100;
      var out = { annual_kwh: e, cost_energy: e * p.energy_price, cost_loss: e * p.energy_price * loss / (1 - loss),
        cost_td: e * p.td2_price, cost_capacity: p.cap_price * p.xfmr_kva * 12, cost_sys: e * p.sys_fee, cost_fund: e * p.fund,
        cost_grec: e * (p.grec_share / 100) * p.grec_price, green_share: 0 };
      return finish(out, e, ["cost_energy", "cost_loss", "cost_td", "cost_capacity", "cost_sys", "cost_fund", "cost_grec"], DIGITS);
    },
    // 绿电直连，输配电费按容量缴（发改价格〔2025〕1192号）：每月 = 容量电价 × 接入容量 + 电量电价标准 × 平均负荷率 × 730 × 接入容量。
    "direct-line-v2": function (p) {
      var e = energy(p);
      var direct = e * (p.direct_share / 100);
      var grid = e - direct;
      var loss = p.loss_rate / 100;
      var monthly = p.cap_price * p.grid_kva + p.td_energy_std * (p.avg_load_rate / 100) * 730 * p.grid_kva;
      var out = { annual_kwh: e, direct_kwh: direct, grid_kwh: grid, cost_direct: direct * p.direct_price, cost_direct_fee: direct * p.direct_fee,
        cost_energy: grid * p.market_price, cost_loss: grid * p.market_price * loss / (1 - loss),
        cost_td_capacity: monthly * 12, cost_sys: grid * p.sys_fee, cost_fund: grid * p.fund };
      out.green_share = p.direct_share;
      return finish(out, e, ["cost_direct", "cost_direct_fee", "cost_energy", "cost_loss", "cost_td_capacity", "cost_sys", "cost_fund"], DIGITS);
    },
    "onsite-pv-storage-v1": function (p) {
      var e = energy(p);
      var self = Math.min(e, p.pv_kw * p.pv_hours * (p.self_use_ratio / 100));
      var grid = e - self;
      var out = assign({ annual_kwh: e, self_kwh: self, grid_kwh: grid, cost_pv: p.pv_kw * p.pv_capex / p.pv_life,
        cost_storage: p.storage_kwh * p.storage_capex / p.storage_life }, gridItems(p, grid));
      out.green_share = self / e * 100;
      return finish(out, e, ["cost_pv", "cost_storage", "cost_energy", "cost_loss", "cost_td", "cost_sys", "cost_fund"], DIGITS);
    },
    "flat-price-v1": function (p) {
      var e = energy(p);
      return finish({ annual_kwh: e, cost_site: e * p.site_price }, e, ["cost_site"], DIGITS);
    }
  };

  // 每度电的综合成本和绿电占比同用电规模无关的公式（电量在分子分母里约掉了）。和 formulas.py 里标 per_kwh 的是同一批。
  // 不知道规模时：把规模取成 1 千瓦、PUE 1、负载率 100% 代进同一个公式，只取这两项。
  var PER_KWH = { "grid-only-v1": true, "flat-price-v1": true };
  function perKwh(formula, p) {
    if (!PER_KWH[formula]) return null;
    var full = FORMULAS[formula](assign(assign({}, p), { it_kw: 1, pue: 1, load_factor: 100 }));
    var out = { unit_cost: full.unit_cost };
    if (full.green_share != null) out.green_share = full.green_share;
    return out;
  }

  // 输入框里的文字 → 数。只认十进制数字，不认科学计数法、不认多余的字符。
  function parse(text) {
    var t = String(text == null ? "" : text).trim();
    if (t === "") return { empty: true };
    if (!/^-?\d+(\.\d+)?$/.test(t)) return { error: "请填一个数字，例如 0.35" };
    return { value: Number(t) };
  }
  function format(value, digits) {
    var parts = value.toFixed(digits).split(".");
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return parts.join(".");
  }

  var api = { FORMULAS: FORMULAS, perKwh: perKwh, round: round, parse: parse, format: format };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }
  root.CpcEconomics = api;
  if (typeof document === "undefined") return;

  var holder = document.getElementById("economics-data");
  if (!holder) return;
  var data = JSON.parse(holder.textContent);
  var spec = data.spec;
  document.documentElement.classList.add("eco-js");

  var regionSelect = document.getElementById("eco-region");
  var values = {};   // 参数名 → 输入框里现在的文字。同名参数在各情景之间共用。
  var touched = {};  // 读者改过的参数。换地区时不覆盖它们。

  function paramDefs() {
    var defs = {};
    data.scenarios.forEach(function (s) { s.params.forEach(function (p) { if (!defs[p.key]) defs[p.key] = p; }); });
    return defs;
  }
  var defs = paramDefs();
  function defaultOf(key) {
    var p = defs[key];
    if (!p) return "";
    if (p.origin === "definition") return p.default;
    if (p.origin === "number") {
      var region = regionSelect ? regionSelect.value : "";
      if (p.by_region[region] != null) return p.by_region[region];
      if (p.by_region["*"] != null) return p.by_region["*"];
    }
    return "";
  }
  function loadDefaults(all) {
    Object.keys(defs).forEach(function (key) { if (all || !touched[key]) values[key] = defaultOf(key); });
    if (all) touched = {};
  }
  function inputsFor(key) { return document.querySelectorAll('input[data-key="' + key + '"]'); }
  function paint() {
    Object.keys(defs).forEach(function (key) {
      inputsFor(key).forEach(function (el) { if (el.value !== values[key]) el.value = values[key]; });
    });
    var results = {};
    data.scenarios.forEach(function (s) { results[s.id] = evaluate(s); });
    data.scenarios.forEach(function (s) { show(s, results[s.id], results); });
  }
  function evaluate(s) {
    var keys = spec.formulas[s.formula].params;
    var p = {}, missing = [], invalid = {}, own = [];
    keys.forEach(function (key) {
      var parsed = parse(values[key]);
      var range = spec.params[key];
      if (parsed.empty) { missing.push(key); return; }
      if (parsed.error) { invalid[key] = parsed.error; return; }
      if (parsed.value < range.min || parsed.value > range.max || (key === "loss_rate" && parsed.value >= 100)) {
        invalid[key] = "要在 " + range.min + " 到 " + range.max + " 之间"; return;
      }
      p[key] = parsed.value;
      if (values[key] !== defaultOf(key) || defs[key].origin === "reader") own.push(key);
    });
    var ok = !missing.length && !Object.keys(invalid).length;
    // 合计算不出来时，看看是不是只差用电规模那几个数；是的话先给每度电的数。
    var need = spec.formulas[s.formula].per_kwh_params;
    var partial = !ok && need.length && need.every(function (key) { return p[key] != null; }) ? perKwh(s.formula, p) : null;
    var ownPartial = own.filter(function (key) { return need.indexOf(key) >= 0; });
    return { ok: ok, missing: missing, invalid: invalid, own: own, result: ok ? FORMULAS[s.formula](p) : null, partial: partial, ownPartial: ownPartial };
  }
  function el(tag, text, cls) { var n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; }
  function show(s, r, all) {
    var section = document.querySelector('[data-scenario="' + s.id + '"]');
    if (!section) return;
    spec.formulas[s.formula].params.forEach(function (key) {
      var input = section.querySelector('input[data-key="' + key + '"]');
      var note = section.querySelector('[data-err-for="' + key + '"]');
      var message = r.invalid[key] || "";
      if (input) { if (message) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid"); }
      if (note) { note.textContent = message; note.hidden = !message; }
    });
    var box = section.querySelector("[data-result]");
    box.textContent = "";
    if (!r.ok) {
      var names = r.missing.map(function (k) { return spec.params[k].label; });
      var lines = [];
      if (names.length) lines.push("还缺 " + names.length + " 个参数，" + (r.partial ? "填了才有年用电量和年电费合计：" : "填了才能算：") + names.join("；") + "。");
      if (Object.keys(r.invalid).length) lines.push("有 " + Object.keys(r.invalid).length + " 个参数填得不对，见输入框下面的提示。");
      lines.forEach(function (t) { box.appendChild(el("p", t)); });
      if (r.partial) {
        box.appendChild(outTable(["unit_cost", "green_share"].filter(function (k) { return r.partial[k] != null && spec.formulas[s.formula].outputs.indexOf(k) >= 0; }), r.partial));
        box.appendChild(el("p", "每度电的数同用电规模无关，设备功率、PUE、平均负载率没填好也不影响它，所以先列出来。", "soft"));
        ownNote(box, r.ownPartial);
        baseNote(box, s, all);
      }
      return;
    }
    box.appendChild(outTable(spec.formulas[s.formula].outputs, r.result));
    ownNote(box, r.own);
    baseNote(box, s, all);
  }
  function outTable(keys, result) {
    var table = el("table", null, "eco-out");
    var body = el("tbody");
    keys.forEach(function (key) {
      var o = spec.outputs[key];
      var tr = el("tr");
      if (key === "total" || key === "unit_cost") tr.className = "strong";
      tr.appendChild(el("th", o.label)); tr.lastChild.scope = "row";
      tr.appendChild(el("td", format(result[key], o.digits) + " " + o.unit, "num"));
      body.appendChild(tr);
    });
    table.appendChild(body);
    return table;
  }
  function ownNote(box, own) {
    if (!own.length) return;
    box.appendChild(el("p", "这个结果含读者自填参数（" + own.length + " 个）：" + own.map(function (k) { return spec.params[k].label; }).join("；") +
      "。自填的数没有出处，结果只对你填的这组数成立。", "soft"));
  }
  function baseNote(box, s, all) {
    var base = data.scenarios.filter(function (x) { return x.baseline; })[0];
    if (!base || base.id === s.id) return;
    var b = all[base.id];
    var text = "对照：" + base.code + "（" + base.title + "）的参数还没有填全，暂时没有对照的数。";
    if (b.ok) text = "对照：" + base.code + "（" + base.title + "）按现在的参数，年电费合计 " + format(b.result.total, 2) + " 元，每度电综合成本 " + format(b.result.unit_cost, 4) + " 元/千瓦时。";
    else if (b.partial) text = "对照：" + base.code + "（" + base.title + "）按现在的参数，每度电综合成本 " + format(b.result ? b.result.unit_cost : b.partial.unit_cost, 4) + " 元/千瓦时；年电费合计要填齐用电规模才有。";
    box.appendChild(el("p", text, "soft"));
  }

  document.addEventListener("input", function (e) {
    var t = e.target;
    if (!t.matches || !t.matches("input[data-key]")) return;
    values[t.dataset.key] = t.value;
    touched[t.dataset.key] = true;
    paint();
  });
  document.addEventListener("click", function (e) {
    var t = e.target;
    if (t.matches && t.matches("[data-reset]")) { loadDefaults(true); paint(); }
  });
  if (regionSelect) regionSelect.addEventListener("change", function () { loadDefaults(false); paint(); });
  loadDefaults(true);
  paint();
})(typeof window !== "undefined" ? window : this);
