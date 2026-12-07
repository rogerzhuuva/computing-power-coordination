// 用 Node 跑页面脚本里的公式，对照 tests/data/formula_samples.json。由 tests/test_economics.py 调用。
const path = require("path");
const api = require(path.join(__dirname, "..", "src", "cpc", "static", "economics.js"));
const samples = require(path.join(__dirname, "data", "formula_samples.json"));
const out = samples.map((s) => api.FORMULAS[s.formula](s.inputs));
const perKwh = samples.map((s) => api.perKwh(s.formula, s.inputs));
process.stdout.write(JSON.stringify({ full: out, per_kwh: perKwh }));
