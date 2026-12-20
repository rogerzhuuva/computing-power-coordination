// 首页"按地区看"：切换方块上显示的内容；点一个方块只显示这个地区的面板。
// 没有脚本时方块仍是站内锚点，所有地区的面板依次排在下面。
(function () {
  "use strict";
  var root = document.getElementById("atlas");
  if (!root) return;
  var panels = root.querySelectorAll(".atlas-panel");
  var tiles = root.querySelectorAll("a.tile");
  var chips = root.querySelectorAll(".atlas-layers .chip");
  var layers = root.querySelector(".atlas-layers");
  root.classList.add("js");
  if (layers) layers.hidden = false;

  function setLayer(key) {
    root.dataset.layer = key;
    chips.forEach(function (c) { c.setAttribute("aria-pressed", c.dataset.layer === key ? "true" : "false"); });
  }
  chips.forEach(function (c) { c.addEventListener("click", function () { setLayer(c.dataset.layer); }); });

  function regionFromHash() {
    var id = decodeURIComponent(location.hash.slice(1));
    if (id.indexOf("r-") !== 0) return null;
    var el = document.getElementById(id);
    return el && el.classList.contains("atlas-panel") ? el.dataset.region : null;
  }
  function show(region) {
    panels.forEach(function (p) { p.hidden = p.dataset.region !== region; });
    tiles.forEach(function (t) {
      if (t.dataset.region === region) t.setAttribute("aria-current", "true"); else t.removeAttribute("aria-current");
    });
  }
  // 点方块不让页面跳动：自己改地址里的锚点，再换面板。
  root.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest('a[href^="#r-"]') : null;
    if (!a || !root.contains(a)) return;
    var id = a.getAttribute("href").slice(1);
    var el = document.getElementById(id);
    if (!el || !el.classList.contains("atlas-panel")) return;
    e.preventDefault();
    if (history.replaceState) history.replaceState(null, "", "#" + id); else location.hash = id;
    show(el.dataset.region);
    // 窄屏上面板排在方块下面，点了以后带读者过去。
    if (window.matchMedia && window.matchMedia("(max-width: 860px)").matches && el.scrollIntoView) el.scrollIntoView({ block: "start" });
  });
  window.addEventListener("hashchange", function () { var r = regionFromHash(); if (r) show(r); });
  show(regionFromHash() || "cn");
})();
